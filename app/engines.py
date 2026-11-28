"""Adapters for the pinned upstream packages. Site outcomes come from their own checkers."""
import asyncio
import itertools
import logging
import os
import re
import tempfile
from html.parser import HTMLParser
from collections import defaultdict, deque
from importlib.resources import files
from pathlib import Path
from urllib.parse import urljoin, urlsplit, quote, unquote, parse_qs
import json

import db
import personal
from catalog import select_sites

CONNECTIONS = min(32,max(1,int(os.environ.get("PANEL_CONNECTIONS","12"))))
TIMEOUT = 10
NORMAL = {"CLAIMED":"found","AVAILABLE":"miss","ILLEGAL":"skip","WAF":"error","UNKNOWN":"error"}
ALIENS_STATUS = {"Found":"found","Not Found":"miss","Maybe":"maybe","Skipped":"skip"}
LINKS = re.compile(r"https?://[^\s<>\"')]+", re.I)

def as_number(value):
    if hasattr(value,"total_seconds"):
        return value.total_seconds()
    if isinstance(value,(float,int)) and value>=0:
        return value
    return None

class SourcePage(HTMLParser):
    """Only the profile owner's explicit links (rel=me) are eligible for another automatic round."""
    def __init__(self,base):
        super().__init__(convert_charrefs=True)
        self.base=base
        self.handles=[]
        self.related=[]
    def handle_starttag(self,tag,attrs):
        attrs=dict(attrs)
        if tag=="meta" and (attrs.get("property") or attrs.get("name") or "").lower() in {"profile:username","twitter:creator"}:
            value=(attrs.get("content") or "").strip().lstrip("@")
            if db.valid_handle(value):
                self.handles.append(value)
        if tag in ("a","link") and "me" in (attrs.get("rel") or "").lower().split() and attrs.get("href"):
            self.related.append(urljoin(self.base,attrs["href"]))

async def content_author(url,fetch):
    """Use a public authorship field for recognized work/post URLs; a repository owner may differ from a post author."""
    u=urlsplit(url)
    host=(u.hostname or "").lower().removeprefix("www.")
    path=[unquote(x) for x in u.path.split("/") if x]
    endpoint=field=label=""
    if host=="github.com" and len(path)>=2 and re.fullmatch("[A-Za-z0-9-]{1,39}",path[0]) and re.fullmatch(r"[\w.-]{1,100}",path[1]):
        repo="https://api.github.com/repos/"+quote(path[0])+"/"+quote(path[1])
        if len(path)==2:
            endpoint,field,label=repo,"owner.login","仓库所有者"
        elif len(path)==4 and path[2] in ("issues","pull") and path[3].isdigit():
            if re.fullmatch(r"issuecomment-\d+",u.fragment):
                endpoint=repo+"/issues/comments/"+u.fragment.split("-")[1]
            elif u.fragment:
                return [],"未识别评论锚点，请补充作者主页或网名"
            else:
                endpoint=repo+"/issues/"+path[3]
            field,label="user.login","公开发言作者"
        else:
            return [],"请提供仓库、议题、合并请求或准确的个人主页链接"
    elif host=="v2ex.com" and len(path)==2 and path[0]=="t" and path[1].isdigit():
        endpoint,field,label="https://www.v2ex.com/api/topics/show.json?id="+path[1],"member.username","V2EX 主题作者"
    elif host=="bilibili.com" and len(path)>=2 and path[0]=="video" and re.fullmatch(r"BV[0-9A-Za-z]{10}",path[1]):
        endpoint,field,label="https://api.bilibili.com/x/web-interface/view?bvid="+path[1],"data.owner.mid","B 站公开投稿者 UID"
    elif host=="space.bilibili.com" and path and path[0].isdigit():
        return [path[0]],"按用户提供的 B 站空间网址识别公开 UID"
    elif host=="tieba.baidu.com" and u.path=="/home/main" and parse_qs(u.query).get("un"):
        handle=parse_qs(u.query)["un"][0]
        return ([handle],"按贴吧主页网址识别网名") if db.valid_handle(handle) else ([],"贴吧主页未提供有效网名")
    if not endpoint:
        return None
    page=await fetch(endpoint,timeout=TIMEOUT,max_bytes=750000)
    try:
        value=json.loads(page["html"])
        if isinstance(value,list):
            value=value[0]
        for key in field.split("."):
            value=value[key]
        handle=str(value)
        if db.valid_handle(handle):
            return [handle],f"从{label}字段识别 {handle} · 来源 {endpoint}"
    except (ValueError,KeyError,IndexError,TypeError):
        pass
    return [],f"{label}接口未提供可核对的账号（HTTP {page['status']}），可补充作者主页或网名"

async def resolve_page(url,follow=False):
    from aliens_eye import api
    from aliens_eye.core.urlmatch import matcher_for
    known=await content_author(url,api.fetch_page)
    if known is not None:
        return known
    matcher=matcher_for(api.load_sites(catalog="extended"))
    matches=matcher.match(url)
    primary=next((m.username for m in matches if db.valid_handle(m.username)),None)
    page=await api.fetch_page(url,timeout=TIMEOUT,max_bytes=750000)
    parser=SourcePage(page.get("final_url") or url)
    readable=bool(not page["error"] and 200<=page["status"]<300)
    if readable:
        parser.feed(page["html"])
        redirects=matcher.match(page["final_url"])
        primary=primary or next((m.username for m in redirects if db.valid_handle(m.username)),None)
        primary=primary or next(iter(parser.handles),None)
    handles=[primary] if primary else []
    sources=[]
    if follow and readable:
        for link in parser.related:
            matched=matcher.match(link)
            if not matched:
                continue
            handle=matched[0].username
            if db.valid_handle(handle) and handle.casefold() not in {x.casefold() for x in handles}:
                handles.append(handle)
                sources.append(f"{matched[0].site} → {handle}")
            if len(sources)>=3:
                break
    if not handles:
        detail=page["error"] or (f"HTTP {page['status']}" if not readable else "未识别主页中的用户名")
        return [],f"{detail}。可以改用主页上的准确账号 ID。"
    note="识别到 "+ "、".join(handles)
    if sources:
        note+=" · 主页自述链接 "+ "，".join(sources)
    if not readable:
        note+=" · 根据网址识别，页面读取失败："+str(page["error"] or page["status"])[:130]
    return handles,note

class Reporter:
    def __init__(self,job,engine,handle,sites,origin="",checkpoint=None):
        self.job,self.engine,self.handle=job,engine,handle
        self.origin=origin
        self.rnd=(db.continue_round(job,engine,handle,len(sites),checkpoint) if checkpoint else
                  db.begin_round(job,engine,handle,len(sites)))
        self.seen=set(checkpoint[1]) if checkpoint else set()
        self.dispatched=len(self.seen)
        self.clues=set()
        self.private=personal.private_rows(job)
        self.private_values={c["value"] for c in self.private}
        self.next_handles={}
        self.note(f"开始第 {self.rnd} 轮，共 {len(sites):,} 个站点"+(f"，复用 {len(self.seen)} 份已保存回执" if checkpoint else ""))
    def emit(self,status,site="",**data):
        db.record(self.job,self.engine,self.rnd,self.handle,status,site,**data)
    def site(self,name,status,**fields):
        if name not in self.seen:
            self.emit(status,name,**fields)
            self.seen.add(name)
    def note(self,text):
        self.emit("note",reason=text)
    def start(self,name):
        db.started(self.job,self.engine,self.rnd,self.handle,name)
    def clue(self,site,url,reason,alias="",source_url=""):
        if alias and not personal.public_handle(alias,self.private_values):
            alias=""
        if any(v in url for v in self.private_values):
            url=""
        if not url and not alias:
            return
        reason=personal.scrub(reason,self.private)
        key=(site,url,reason,alias)
        if key not in self.clues:
            self.emit("clue",site,url=url,reason=reason+(" · 来源 "+source_url if source_url else ""),raw=alias)
            self.clues.add(key)
            if (self.origin and source_url.rstrip("/")==self.origin.rstrip("/") and
                    db.valid_handle(alias) and alias.casefold()!=self.handle.casefold()):
                self.next_handles.setdefault(alias.casefold(),alias)
    def phase(self,text):
        db.phase(self.job,self.engine,text)
    def dispatch(self,names):
        db.batch(self.job,self.engine,self.rnd,self.dispatched+1,names)
        self.dispatched+=len(names)

def url_reason(status,extra=None):
    default={"found":"工具检测到公开主页","miss":"工具未匹配到主页","skip":"站点不支持此网名格式",
             "maybe":"工具报告可能匹配","error":"工具未取得明确结果"}
    return str(extra or default[status])

def load_catalog(engine):
    if engine=="sherlock":
        from sherlock_project.sites import SitesInformation
        catalog=SitesInformation(str(files("sherlock_project").joinpath("resources/data.json")))
        return {site.name:site.information for site in catalog}
    if engine=="maigret":
        from maigret.sites import MaigretDatabase
        logging.getLogger().setLevel(logging.ERROR)
        catalog=MaigretDatabase().load_from_path(str(files("maigret").joinpath("resources/data.json")))
        return {k:v for k,v in catalog.ranked_sites_dict(disabled=False,id_type="username").items() if not v.protocol}
    from aliens_eye import api
    return api.load_sites(catalog="extended")

def http_details(reporter,rows):
    updates=[(r["http_status"],reporter.job,reporter.engine,reporter.rnd,k) for k,r in rows.items()
             if isinstance(r,dict) and isinstance(r.get("http_status"),int) and 100<=r["http_status"]<=599]
    if updates:
        with db.connect() as con:
            con.executemany("""UPDATE events SET code=? WHERE job=? AND engine=? AND round=? AND site=? AND code IS NULL
                               AND status IN ('found','maybe','miss','error','skip')""",updates)

async def run_sherlock(rep,catalog,sites):
    import sherlock_project.sherlock as native
    class Notify:
        def start(self,*_):
            pass
        def update(self,r):
            status=NORMAL.get(r.status.name,"error")
            rep.site(r.site_name,status,url=r.site_url_user,raw=str(r.status),
                     reason=url_reason(status,r.context or ("站点拦截了访问" if r.status.name=="WAF" else None)),
                     seconds=as_number(r.query_time))
    # Bound the working set: Sherlock retains response bodies and futures until each call returns.
    original=native.SherlockFuturesSession.request
    def observed(session,method,url,*args,**kwargs):
        matches=probes.get(url)
        if matches:
            rep.start(matches.popleft())
        return original(session,method,url,*args,**kwargs)
    native.SherlockFuturesSession.request=observed
    try:
        for part in itertools.batched(sites,CONNECTIONS):
            rep.dispatch(part)
            probes=defaultdict(deque)
            subset={k:catalog[k].copy() for k in part}
            for name,data in subset.items():
                if data.get("regexCheck") and not re.search(data["regexCheck"],rep.handle):
                    continue
                probe=data.get("urlProbe")
                address=native.interpolate_string(probe or data["url"],rep.handle if probe else rep.handle.replace(" ","%20"))
                probes[address].append(name)
            rows=native.sherlock(rep.handle,subset,Notify(),timeout=TIMEOUT)
            http_details(rep,rows)
            del rows
    finally:
        native.SherlockFuturesSession.request=original

async def run_maigret(rep,catalog,sites):
    import maigret.checking as native
    original=native.check_site_for_username
    async def observed(site,*args,**kwargs):
        rep.start(site.name)
        return await original(site,*args,**kwargs)
    native.check_site_for_username=observed
    try:
        await maigret_batches(rep,catalog,sites,native.maigret)
    finally:
        native.check_site_for_username=original

async def maigret_batches(rep,catalog,sites,search):
    site_names={catalog[k].pretty_name:k for k in sites}
    class Notify:
        def start(self,*_):
            pass
        def finish(self):
            pass
        def warning(self,msg,*_,**__):
            rep.note(str(msg))
        def enrich(self,msg,*_,**__):
            rep.note(str(msg))
        def update(self,r,is_similar=False):
            status=NORMAL.get(r.status.name,"error")
            if status=="found" and is_similar:
                status="maybe"
            rep.site(site_names.get(r.site_name,r.site_name),status,url=r.site_url_user,raw=str(r.status),
                     reason=url_reason(status,r.error or r.context or ("工具返回近似匹配" if is_similar and status=="maybe" else None)),
                     seconds=as_number(r.query_time))
    notify=Notify()
    # Keep a waiting queue for the existing connection pool so a few slow sites
    # at the end of each chunk do not leave the other slots idle.
    for part in itertools.batched(sites,max(48,6*CONNECTIONS)):
        rep.dispatch(part)
        results=await search(username=rep.handle,site_dict={k:catalog[k] for k in part},logger=logging.getLogger("panel.maigret"),
                             query_notify=notify,max_connections=CONNECTIONS,timeout=TIMEOUT,retries=0,no_progressbar=True,
                             is_parsing_enabled=True,dns_resolver="threaded")
        for k,row in results.items():
            if k not in rep.seen and row.get("status"):
                notify.update(row["status"],catalog[k].similar_search)
            result=row.get("status")
            if result and result.status.name=="CLAIMED":
                for alias,kind in (row.get("ids_usernames") or {}).items():
                    if kind=="username" and db.valid_handle(alias) and alias.casefold()!=rep.handle.casefold():
                        rep.clue(k,result.site_url_user,"主页披露的其他公开网名",alias,source_url=result.site_url_user)
                for link in (row.get("ids_links") or [])[:12]:
                    if db.web_url(link):
                        rep.clue(k,link,"主页披露的外部链接",source_url=result.site_url_user)
        http_details(rep,results)
        del results

async def run_aliens(rep,catalog,sites):
    import associations
    from aliens_eye.core.analyzer import FeatureExtractor
    from aliens_eye.core.config import ScannerConfig
    from aliens_eye.core.detector import Detector
    from aliens_eye.core.fingerprints import FingerprintStore
    from aliens_eye.core.scanner import UsernameScanner
    from aliens_eye.core.urlmatch import matcher_for
    from rich.console import Console

    logger=logging.getLogger("panel.aliens")
    logger.setLevel(logging.ERROR)
    detector=Detector()
    detector.load_model(logger)
    matcher=matcher_for(catalog)
    class ObservedScanner(UsernameScanner):
        async def _scan_site(self,site_name,*args,**kwargs):
            rep.start(site_name)
            return await super()._scan_site(site_name,*args,**kwargs)
    def update(_,r):
        raw=r["status"]
        status=ALIENS_STATUS.get(raw,"error")
        analysis=r.get("ai_analysis") or {}
        reason=analysis.get("error") or (analysis.get("explanation") or {}).get("summary")
        code=r.get("code")
        rep.site(r["site"],status,url=r.get("url",""),raw=raw,reason=url_reason(status,reason),
                 code=code if isinstance(code,int) and code>0 else None,seconds=as_number(r.get("response_time")),
                 score=as_number(r.get("confidence")) if status in ("found","maybe","miss") else None)
        if status=="found":
            associations.remember(rep.job,rep.handle,r)
            profile=(analysis.get("signals") or {}).get("profile") or {}
            for link in LINKS.findall(str(profile.get("bio") or ""))[:12]:
                matches=matcher.match(link)
                alias=matches[0].username if matches else ""
                if db.web_url(link):
                    rep.clue(r["site"],link,"个人简介中的公开链接",alias if db.valid_handle(alias) else "",source_url=r.get("url",""))
    with tempfile.TemporaryDirectory() as directory:
        config=ScannerConfig(concurrent=CONNECTIONS,timeout=TIMEOUT,retries=0,output_dir=Path(directory),
                             fingerprints_path=Path(directory)/"fingerprints.json")
        fp=FingerprintStore(config.fingerprints_path,config.max_fingerprints_per_label)
        for part in itertools.batched(sites,96):
            rep.dispatch(part)
            scanner=ObservedScanner(sites_data=catalog.subset(part),config=config,extractor=FeatureExtractor(),
                                    detector=detector,fingerprints=fp,logger=logger,on_result=update,console=Console(quiet=True))
            rows=await scanner.scan_all_sites(rep.handle)
            for r in rows:
                if r["site"] not in rep.seen:
                    update(rep.handle,r)

async def run_scan(engine,info):
    catalog=load_catalog(engine)
    retry=info["options"].get("retry_of","")
    sites_by_alias={}
    if retry:
        with db.connect() as con:
            for name,site in con.execute("SELECT DISTINCT handle,site FROM events WHERE job=? AND engine=? AND status='error'",(retry,engine)):
                if site in catalog:
                    sites_by_alias.setdefault(name,[]).append(site)
    else:
        sites=select_sites(catalog,info["scope"],info["site"])
        sites_by_alias={name:sites for name in info["seeds"]}
    runners={"sherlock":run_sherlock,"maigret":run_maigret,"aliens":run_aliens}
    if not any(sites_by_alias.values()):
        return "本工具目录中没有适用站点"
    db.plan(info["id"],engine,sum(map(len,sites_by_alias.values())))
    initial=list(sites_by_alias)
    work=[(handle,True) for handle in initial]
    private_values={c["value"] for c in personal.private_rows(info["id"])}
    seen={handle.casefold() for handle in initial}
    remaining=max(0,4-len(initial)) if info["follow"] else 0
    starting_round=next(t["round"] for t in info["tasks"] if t["engine"]==engine)
    for handle,can_expand in work:
        sites=sites_by_alias[handle]
        checkpoint=db.checkpoint(info["id"],engine,handle)
        origin=info["options"].get("owner") or db.web_url(info["input"])
        # A completed earlier round requires no network calls on restart. Do not rewind the current task round.
        if checkpoint and checkpoint[0]<starting_round and set(sites)<=checkpoint[1]:
            if origin and remaining:
                with db.connect() as con:
                    for alias,reason in con.execute("SELECT raw,reason FROM events WHERE job=? AND engine=? AND round=? AND status='clue'",(info["id"],engine,checkpoint[0])):
                        if personal.public_handle(alias,private_values) and alias.casefold() not in seen and reason.endswith(" · 来源 "+origin) and remaining:
                            seen.add(alias.casefold())
                            work.append((alias,False))
                            sites_by_alias[alias]=sites
                            remaining-=1
            continue
        reporter=Reporter(info["id"],engine,handle,sites,origin=origin,checkpoint=checkpoint)
        left=[s for s in sites if s not in reporter.seen]
        if left:
            await runners[engine](reporter,catalog,left)
        reporter.note(f"第 {reporter.rnd} 轮收到 {len(reporter.seen):,} 条站点结果")
        if can_expand and remaining:
            for key,alias in reporter.next_handles.items():
                if key not in seen:
                    seen.add(key)
                    work.append((alias,False))
                    sites_by_alias[alias]=sites
                    db.plan(info["id"],engine,sum(map(len,sites_by_alias.values())))
                    remaining-=1
                    reporter.note(f"发现公开关联线索，将另开一轮查询 {alias}")
                    if not remaining:
                        break
    if engine=="aliens":
        import associations
        reporter.phase("比对不同网名和命中主页的公开线索")
        try:
            count,groups=await associations.restore(info["id"],catalog)
            for group in groups:
                names="、".join(m["site"] for m in group["members"])
                reporter.clue("Aliens Eye",group["members"][0]["url"],f"候选关联：{names}。依据："+" / ".join(group["reasons"]))
            reporter.note(f"比对 {count} 份公开主页信号，取得 {len(groups)} 组候选关联")
        except Exception as exc:
            reporter.note("站点回执已保存，公开线索比对未完成 · "+type(exc).__name__)
    return "查询完成"
