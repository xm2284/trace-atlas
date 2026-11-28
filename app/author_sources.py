"""Follow explicit author and project links from an owner-confirmed GitHub profile."""
import base64
import json
import re
import threading
from collections import OrderedDict
from urllib.error import HTTPError
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone, timedelta
from html import unescape
from urllib.parse import quote, urlsplit

import db
import footprints as fp
import personal

URLS = re.compile(r"""https?://[^\s<>"'\x60)\]，。；]+""",re.I)
AUTHOR = re.compile(r"作者|维护者|联系我|关于我|我的主页|个人主页|我的账号|author|maintainer|my (?:profile|channel)|contact me",re.I)
CREDIT = re.compile(r"致谢|参考资料|参考项目|参考链接|特别感谢|参考教程|第三方|credits|acknowledg|references|third.party",re.I)
GROUP = re.compile(r"QQ群|Q\s*群|群聊|群号|交流群|用户群|讨论群|开发群|加群|community group",re.I)
UID = re.compile(r"/([1-9][0-9]{0,15})/?$")
REPO_LIMIT = 80
_cache=OrderedDict()
_cache_lock=threading.Lock()
_source_locks=[threading.Lock() for _ in range(16)]

def read_public(url,html=False):
    """Coalesce concurrent requests for the same public document across jobs."""
    key=(url,html)
    with _source_locks[hash(key)%len(_source_locks)]:
        with _cache_lock:
            cached=_cache.get(key)
            if cached and cached[0]>time.monotonic():
                _cache.move_to_end(key)
                return cached[1]
        data=fp.api(url,html=html)
        ttl=90 if isinstance(data,dict) and data.get("code") not in (0,None) else 900
        with _cache_lock:
            _cache[key]=(time.monotonic()+ttl,data)
            _cache.move_to_end(key)
            while len(_cache)>96:
                _cache.popitem(last=False)
        return data

def record(job, owner, url, state, detail):
    with db.connect() as con:
        con.execute("INSERT OR REPLACE INTO source_reads VALUES(?,?,?,?,?,?)",(job,owner,url,state,detail,time.time()))

def linked(job, owner, account, source, kind, detail):
    with db.connect() as con:
        con.execute("INSERT OR REPLACE INTO public_links VALUES(?,?,?,?,?,?,?)",
                    (job,owner,fp.canonical(account),source,kind,detail,time.time()))

def raw_readme(login, repo):
    path = quote(login,safe="")+"/"+quote(repo["name"],safe="")
    ref = quote(repo.get("default_branch") or "main",safe="")
    url = "https://raw.githubusercontent.com/"+path+"/"+ref+"/README.md"
    try:
        _, text = read_public(url,html=True)
        return "https://github.com/"+path+"/blob/"+ref+"/README.md", text, None
    except Exception:
        try:
            meta = read_public("https://api.github.com/repos/"+path+"/readme")
            if meta.get("encoding")!="base64" or not fp.db.web_url(meta.get("html_url")):
                raise ValueError("README 无文本内容")
            raw = base64.b64decode(meta["content"])[:500000]
            return meta["html_url"],raw.decode("utf-8-sig",errors="replace"),None
        except Exception as exc:
            return "https://github.com/"+path, "", fp.failure(exc)

def match_line(text, item):
    val = item["value"]
    if item["kind"]=="email":
        pattern = r"(?<![\w.+-])"+re.escape(val)+r"(?![\w.-])"
    elif item["kind"]=="qq":
        pattern = r"(?<![0-9])"+re.escape(val)+r"(?![0-9@])"
    else:
        pattern = r"(?<![0-9])(?:\+86[- ]?)?"+val[:3]+r"[- ]?"+val[3:7]+r"[- ]?"+val[7:]+r"(?![0-9])"
    return re.search(pattern,text,re.I) is not None

def scan_text(job, owner, source, text, contacts, repo="", author_page=False):
    """Only allow an author context to establish a personal link. A mirrored repo must match its name."""
    section = ""
    links = set()
    lines=text.splitlines()
    login=fp.gh_login(owner)
    author_identity=False
    with db.connect() as con:
        con.execute("DELETE FROM contact_checks WHERE job=? AND anchor=? AND source=? AND state IN ('matched','mentioned','group')",(job,owner,source))
        con.execute("DELETE FROM public_links WHERE job=? AND anchor=? AND source=?",(job,owner,source))
    for index,line in enumerate(lines):
        line = unescape(line.strip())
        heading = re.match(r"^#{1,6}\s+(.+)",line)
        if heading:
            section = heading[1][:100]
            author_identity=False
            if AUTHOR.search(section):
                block=[]
                for following in lines[index+1:index+31]:
                    if re.match(r"^#{1,6}\s+",following.strip()):
                        break
                    block.append(following)
                ids={x.casefold() for x in re.findall(r"https://github\.com/([A-Za-z0-9-]+)(?=[)\s/>\x60]|$)","\n".join(block),re.I)}
                author_identity=ids=={login.casefold()}
        by_author = author_page or bool(AUTHOR.search(section) or AUTHOR.search(line))
        if CREDIT.search(section) or CREDIT.search(line):
            by_author = False
        for item in contacts:
            if not match_line(line,item):
                continue
            if item["kind"]=="qq" and GROUP.search(line):
                state,detail = "group","公开页面把这个号码标在群组位置，不能用作个人 QQ 凭据"
            else:
                state = "matched" if by_author else "mentioned"
                detail = ("已确认作品的作者联系区逐字匹配" if by_author else "本人公开作品中有相同字段，所指对象待核") + " · "+personal.LABELS[item["kind"]]
            personal.record_check(job,item,owner,source,state,detail)
        for address in URLS.findall(line):
            try:
                u = urlsplit(address)
            except ValueError:
                continue
            try:
                port=u.port
            except ValueError:
                continue
            if u.scheme!="https" or u.username or u.password or port not in (None,443):
                continue
            if u.hostname=="space.bilibili.com" and UID.fullmatch(u.path) and by_author and (author_identity or author_page or re.search(r"我的\s*[Bb]站",line)):
                account = "https://space.bilibili.com/"+UID.fullmatch(u.path)[1]
                linked(job,owner,account,source,"author","作品作者栏直接列出这个 B 站空间")
                links.add(account)
            elif u.hostname=="gitee.com" and repo:
                bits = u.path.strip("/").split("/")
                if (len(bits)==2 and bits[0].casefold()==login.casefold() and bits[1].removesuffix(".git").casefold()==repo.casefold()
                    and re.search(r"镜像|mirror",section+" "+line,re.I)):
                    account = "https://gitee.com/"+bits[0]
                    linked(job,owner,account,source,"mirror","本人项目 README 列出了同一项目的 Gitee 镜像 · "+repo)
                    links.add(account)
    return links

def inspect_pages(job, owner, login, repos, contacts):
    """One read of each public source for all identifiers. Never place an identifier in a search URL."""
    repos = [r for r in repos if not r.get("fork") and r.get("owner",{}).get("login","").casefold()==login.casefold()]
    anchors = set()
    visited = 0
    total = min(REPO_LIMIT,len(repos))
    for item in contacts:
        personal.record_check(job,item,owner,"","checking","正在核对本人作品中的公开联系字段")
    with ThreadPoolExecutor(max_workers=3,thread_name_prefix="author-readme") as pool:
        for repo,(url,text,error) in zip(repos[:REPO_LIMIT],pool.map(lambda r:raw_readme(login,r),repos[:REPO_LIMIT])):
            if error:
                record(job,owner,url,"unavailable","README 未取得 · "+error)
                continue
            visited += 1
            record(job,owner,url,"read","已读取本人项目 README")
            anchors.update(scan_text(job,owner,url,text,contacts,repo["name"]))
            # Only visit a GitHub Pages project path actually linked from the README on the owner's own host.
            host = login.lower()+".github.io"
            pages = set()
            for line in text.splitlines():
                if not AUTHOR.search(line):
                    continue
                for address in URLS.findall(unescape(line)):
                    if re.fullmatch("https://"+re.escape(host)+r"/[\w.-]{1,80}/?",address,re.I):
                        pages.add(address.rstrip("/")+"/")
            for page in sorted(pages)[:2]:
                if page in anchors:
                    continue
                anchors.add(page)
                try:
                    _,html = read_public(page,html=True)
                    record(job,owner,page,"read","已读取本人项目公开联系页")
                    scan_text(job,owner,page,html,contacts,author_page=True)
                except Exception as exc:
                    record(job,owner,page,"unavailable","公开联系页未取得 · "+fp.failure(exc))
    for item in contacts:
        with db.connect() as con:
            con.execute("DELETE FROM contact_checks WHERE job=? AND kind=? AND value=? AND anchor=? AND state IN ('scope','checking')",
                        (job,item["kind"],item["value"],owner))
            matches=con.execute("SELECT count(DISTINCT source) FROM contact_checks WHERE job=? AND kind=? AND value=? AND anchor=? AND state='matched'",
                                (job,item["kind"],item["value"],owner)).fetchone()[0]
        message=f"已读取 {visited}/{total} 份本人项目 README，作者联系区有 {matches} 个公开来源精确匹配。"
        personal.record_check(job,item,owner,"","scope",message)
    return anchors, f"本人项目 README 已读取 {visited}/{total} 份。"

def qzone(job, item):
    try:
        final, text = fp.api("https://user.qzone.qq.com/"+item["value"],html=True)
        _, control = read_public("https://qzone.qq.com/",html=True)
        title = re.search(r"<title\b[^>]*>(.*?)</title>",text,re.I|re.S)
        generic = not title or title[1].strip() in {"QQ空间","QQ 空间"} or re.search(r"登录|登陆|未开通",title[1])
        status = "wall" if generic or text==control or urlsplit(final).hostname!="user.qzone.qq.com" else "unverified"
        detail = "目标地址与官方入口都已访问。未取得带可核对署名的空间内容或日志，无法据此判断使用记录"
    except Exception as exc:
        status,detail="unavailable","QQ 空间公开页或入口对照未取得 · "+fp.failure(exc)
    with db.connect() as con:
        con.execute("DELETE FROM contact_checks WHERE job=? AND kind=? AND value=? AND source='https://qzone.qq.com/'",
                    (job,item["kind"],item["value"]))
    personal.record_check(job,item,"","https://qzone.qq.com/",status,detail)

def save_video(job,account,bvid,title,description,created,source,contacts,copyright=None):
    dest="https://www.bilibili.com/video/"+bvid+"/"
    when=datetime.fromtimestamp(created,timezone(timedelta(hours=8))).isoformat() if type(created) is int and 0<created<4000000000 else ""
    title=personal.scrub(unescape(str(title or bvid)),contacts)
    desc=personal.scrub(fp.clean(description,450),contacts)
    mode="简介标注转载" if re.search(r"转载(?:自|于|来源)|repost(?:ed)? from",desc,re.I) else {1:"平台标记自制",2:"平台标记转载"}.get(copyright)
    fp.evidence(job,account,"video",dest,title,desc,when,["B站投稿"]+([mode] if mode else []),source)

def season_videos(job,account,data,source,contacts):
    uid=urlsplit(account).path.strip("/")
    season=data.get("ugc_season") or {}
    if str(season.get("mid"))!=uid:
        return set()
    included=set()
    for section in (season.get("sections") or [])[:24]:
        for ep in (section.get("episodes") or [])[:200]:
            arc=ep.get("arc") or {}
            code=str(ep.get("bvid") or "")
            if (str(arc.get("author",{}).get("mid"))!=uid or not re.fullmatch(r"BV[A-Za-z0-9]{10}",code)
                or type(ep.get("aid")) is not int or ep["aid"]!=arc.get("aid") or not arc.get("title")):
                continue
            save_video(job,account,code,arc["title"],arc.get("desc"),arc.get("pubdate"),source,contacts,arc.get("copyright"))
            included.add(code)
    return included

def reuse_verified_videos(job,account):
    """Reuse immutable BV/uploader observations only when this task has its own attribution path."""
    with db.connect() as con:
        con.execute("BEGIN IMMEDIATE")
        opt=con.execute("SELECT value FROM settings WHERE job=?",(job,)).fetchone()
        reviews=fp.get_reviews(con,job,json.loads(opt[0]) if opt else {})
        links=fp.linked_accounts(con,job,reviews)
        if reviews.get(account,{}).get("state")!="owned" and (account in reviews or account not in links):
            return 0
        rows=con.execute("""WITH ranked AS (SELECT owner,kind,url,title,summary,occurred,tags,source,updated,
                          row_number() OVER(PARTITION BY url ORDER BY updated DESC,id DESC) AS n
                          FROM evidence WHERE owner=? AND kind='video' AND job<>?
                          AND source LIKE 'https://api.bilibili.com/x/%')
                     SELECT * FROM ranked r WHERE n=1 AND NOT EXISTS(SELECT 1 FROM evidence current
                          WHERE current.job=? AND current.owner=r.owner AND current.kind=r.kind AND current.url=r.url)""",
                         (account,job,job)).fetchall()
        con.executemany("""INSERT OR IGNORE INTO evidence(job,owner,kind,url,title,summary,occurred,tags,source,updated)
                           VALUES(?,?,?,?,?,?,?,?,?,?)""",[(job,*list(r)[:9]) for r in rows])
    return len(rows)

def public_collections(job,account,contacts,seen):
    """Check public playlists on the space and each video's actual uploader before attribution."""
    uid=urlsplit(account).path.strip("/")
    catalog=f"https://api.bilibili.com/x/polymer/web-space/seasons_series_list?mid={uid}&page_num=1&page_size=20"
    def log(state,detail):
        record(job,account,catalog,state,detail)
        return detail
    try:
        result=read_public(catalog)
        entries=(result.get("data") or {}).get("items_lists") or {}
        if result.get("code")!=0 or not entries:
            return log("unavailable","公开合集目录未取得")
    except Exception as exc:
        return log("unavailable","公开合集目录未取得 · "+fp.failure(exc))
    pending={}
    groups=0
    for group in ("seasons_list","series_list"):
        for item in (entries.get(group) or [])[:20]:
            meta=item.get("meta") or {}
            if str(meta.get("mid"))!=uid:
                continue
            groups+=1
            items=item.get("archives") or []
            series=meta.get("series_id")
            if group=="series_list" and type(series) is int and type(meta.get("total")) is int and meta["total"]>len(items):
                # This endpoint enumerates the BV IDs in a series. The per-video API supplies the uploader.
                for page in range(1,min(3,(meta["total"]+29)//30)+1):
                    page_url=f"https://api.bilibili.com/x/series/archives?mid={uid}&series_id={series}&pn={page}&ps=30"
                    try:
                        batch=read_public(page_url)
                        records=(batch.get("data") or {}).get("archives")
                        if batch.get("code")!=0 or not isinstance(records,list):
                            break
                        items=items+records
                    except Exception:
                        break
            for episode in items:
                bv=str(episode.get("bvid") or "")
                if re.fullmatch(r"BV[0-9A-Za-z]{10}",bv):
                    pending[bv]=True
    accepted=set()
    seen=set(seen)
    checked=other=failed=0
    limited=False
    for bv in pending:
        if bv in seen or bv in accepted:
            continue
        if checked>=120:
            break
        checked+=1
        source="https://api.bilibili.com/x/web-interface/view?bvid="+bv
        try:
            result=read_public(source)
            if result.get("code") in (-352,-412,-509,-799):
                limited=True
                break
            data=result.get("data") or {}
            if result.get("code")!=0 or data.get("bvid")!=bv:
                failed+=1
                continue
            if str((data.get("owner") or {}).get("mid"))!=uid:
                other+=1
                continue
            save_video(job,account,bv,data["title"],data.get("desc"),data.get("pubdate"),source,contacts,data.get("copyright"))
            accepted.add(bv)
            accepted.update(season_videos(job,account,data,source,contacts))
        except HTTPError as exc:
            if exc.code in (412,429):
                limited=True
                break
            failed+=1
        except Exception:
            failed+=1
    detail=f"公开合集及列表 {groups} 份，经详情或合集条目再核 {len(accepted)} 条投稿"
    if other or failed or limited:
        detail+=f"，其他作者 {other} 条、未取得 {failed} 条"+("，平台限流时已停止本轮详情读取" if limited else "")
    return log("read",detail+"。")

def bilibili(job, account, contacts):
    uid = UID.fullmatch(urlsplit(account).path)[1]
    reused = reuse_verified_videos(job,account)
    card_url = "https://api.bilibili.com/x/web-interface/card?mid="+uid
    payload = read_public(card_url)
    data = payload.get("data") or {}
    card = data.get("card") or {}
    if payload.get("code")!=0 or str(card.get("mid"))!=uid:
        raise ValueError("未取得与空间相同 UID 的公开资料")
    name = personal.scrub(fp.clean(card.get("name"),100),contacts)
    fp.audit(job,account,"exists","作者栏链接和 B 站资料接口返回相同 UID · "+name,card_url)
    fp.evidence(job,account,"profile",account,name,"B 站公开空间。作者栏与空间资料的 UID 一致。",source=card_url)
    count = 0
    declared = None
    seen = set()
    problem = ""
    for page in range(1,21):
        url = f"https://api.bilibili.com/x/space/arc/search?mid={uid}&pn={page}&ps=30"
        try:
            result = read_public(url)
            d = result.get("data") or {}
            if result.get("code")!=0 or d.get("is_risk") or not isinstance((d.get("list") or {}).get("vlist"),list):
                problem=f" · 第 {page} 页未取得（平台回执 {result.get('code')}，稍后可刷新）"
                break
            rows = d["list"]["vlist"]
            declared = (d.get("page") or {}).get("count")
            fresh = 0
            for row in rows:
                bvid = str(row.get("bvid",""))
                if str(row.get("mid"))!=uid or not re.fullmatch(r"BV[0-9A-Za-z]{10}",bvid) or bvid in seen:
                    continue
                save_video(job,account,bvid,row.get("title"),row.get("description"),row.get("created"),url,contacts,row.get("copyright"))
                seen.add(bvid)
                count+=1
                fresh+=1
            if not rows or len(rows)<30 or type(declared) is int and page*30>=declared:
                break
            if not fresh:
                problem = " · 平台返回重复页"
                break
        except Exception as exc:
            problem=" · 第 "+str(page)+" 页未取得（"+fp.failure(exc)+"）"
            break
    collections=public_collections(job,account,contacts,seen) if problem else ""
    with db.connect() as con:
        stored=con.execute("SELECT count(DISTINCT url) FROM evidence WHERE job=? AND owner=? AND kind='video'",(job,account)).fetchone()[0]
    message = f"空间署名「{name}」。本地已核对 {stored} 条公开投稿，本次从列表读取 {count} 条"
    if type(declared) is int:
        message += f"，本次投稿列表标示 {declared} 条"
    return message+"。"+problem+(" · "+collections if collections else "")+(f" · 沿用同一空间此前已核对的 {reused} 条投稿。" if reused else "")

def cross_platform(job, owner, login):
    contacts = personal.private_rows(job)
    url = "https://api.github.com/users/"+quote(login,safe="")+"/repos?type=owner&per_page=100"
    try:
        repos=read_public(url)
        _,message=inspect_pages(job,owner,login,repos,contacts)
        github_names={r["name"].casefold() for r in repos}
    except Exception as exc:
        with db.connect() as con:
            github_names={r[0].casefold() for r in con.execute("SELECT title FROM evidence WHERE job=? AND owner=? AND kind IN ('project','fork')",(job,owner))}
        message="项目目录本次未取得 · "+fp.failure(exc)+"。使用此前已核实的作者链接更新其他平台。"
    with db.connect() as con:
        accounts=list(con.execute("SELECT DISTINCT account,kind FROM public_links WHERE job=? AND anchor=?",(job,owner)))
        reviews=fp.get_reviews(con,job,db.job_info(job)["options"])
    for row in accounts:
        account=row["account"]
        if reviews.get(account,{}).get("state")=="excluded":
            continue
        try:
            if row["kind"]=="author":
                msg=bilibili(job,account,contacts)
            else:
                msg=fp.regional_profile(job,account)
                with db.connect() as con:
                    names=[r[0] for r in con.execute("SELECT title FROM evidence WHERE job=? AND owner=? AND kind IN ('project','fork')",(job,account))]
                overlap=sum(name.casefold() in github_names for name in names)
                msg=f"Gitee 公开目录收录 {len(names)} 个项目，{overlap} 个项目名也出现在本人 GitHub 公开目录。"
                fp.audit(job,account,"exists",msg,"https://gitee.com/api/v5/users/"+quote(urlsplit(account).path.strip("/"),safe=""))
            fp.save_source(job,account,msg)
        except Exception as exc:
            fp.save_source(job,account,"数据源读取未完成 · "+fp.failure(exc)+"。先前取得的作品保留。")
    return message
