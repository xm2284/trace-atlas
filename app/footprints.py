"""Evidence from confirmed public profiles. Network adapters use fixed public API endpoints."""
from collections import Counter, defaultdict
from datetime import date
import hashlib
import json
import re
import threading
import time
from urllib.error import HTTPError
from urllib.parse import quote, unquote, urlencode, urlsplit, urlunsplit, parse_qs
from urllib.request import Request, build_opener, HTTPRedirectHandler

import db
import personal

KINDS={"profile":"公开主页","project":"公开项目","fork":"派生仓库","post":"公开发言","activity":"公开活动",
       "school":"本人公开自述","link":"主页自述链接","note":"本人补充","video":"公开投稿"}
TOPICS={
    "AI 应用":r"\bai\b|llm|大模型|人工智能|deepseek|chatgpt|ollama",
    "科研与文献工具":r"科研|研究工作流|论文|文献|bibliograph|zotero|endnote|pubmed",
    "校园软件":r"校园|校园网|campus|教务|课程表|词达人",
    "数据迁移与备份":r"数据迁移|导出|备份|exporter|migration|backup",
    "自动化与脚本":r"自动化|一键|脚本|automation|userscript|tampermonkey",
    "移动端开发":r"安卓|android|harmonyos|arkts|鸿蒙|flutter",
    "开发者工具":r"开发者工具|命令行|developer.tool|\bcli\b|codex|插件|浏览器扩展",
    "算法讲解与编程竞赛":r"蓝桥杯|算法讲解|深度优先|广度优先|动态规划|前缀和|二分查找",
    "程序设计教学":r"程序设计|编程教学|代码讲解|保姆级讲解",
    "中学学习资料":r"中考|初中物理|初中化学|高中物理|乐乐课堂",
}
PUBLIC_HOSTS={"api.github.com","github.com","gitee.com","gitlab.com","www.v2ex.com","v2ex.com",
              "weibo.com","www.weibo.com","passport.weibo.com","passport.weibo.cn","tieba.baidu.com","blog.sina.com.cn",
              "raw.githubusercontent.com","api.bilibili.com","user.qzone.qq.com","qzone.qq.com","i.qq.com"}
def public_endpoint(url,original=None):
    u=urlsplit(url)
    if u.scheme!="https" or u.username or u.password or u.port not in (None,443) or not u.hostname:
        return False
    if re.fullmatch(r"[a-z0-9][a-z0-9-]{0,38}\.github\.io",u.hostname):
        return original is None or u.hostname==urlsplit(original).hostname
    return u.hostname in PUBLIC_HOSTS
class PlatformRedirect(HTTPRedirectHandler):
    def redirect_request(self,req,fp,code,msg,headers,newurl):
        if not public_endpoint(newurl,req.full_url):
            raise ValueError("平台跳转到不支持的主机")
        return super().redirect_request(req,fp,code,msg,headers,newurl)
opener=build_opener(PlatformRedirect)

def clean(value,limit=600):
    if not isinstance(value,str):
        return ""
    return re.sub(r"\s+"," ",value).strip()[:limit]

def canonical(value):
    if not db.web_url(value):
        return ""
    try:
        u=urlsplit(value)
        h=u.hostname.casefold()
        if h.startswith("www.") and h[4:] in {"github.com","gitlab.com","gitee.com","weibo.com","v2ex.com"}:
            h=h[4:]
        if u.port and u.port not in (80,443):
            h=f"{h}:{u.port}"
        path=u.path.rstrip("/") or "/"
        # Re-encode Unicode only. Preserve encoded slashes and other reserved characters.
        path=quote(path,safe="/:@!$&'()*+,;=-._~%")
        path=re.sub(r"%[0-9a-fA-F]{2}",lambda m:m[0].upper(),path)
        if h in {"github.com","gitlab.com","gitee.com"} and len(path.strip("/").split("/"))==1:
            path=path.lower()
        return urlunsplit(("https",h,path,u.query,""))
    except ValueError:
        return ""

def gh_login(url):
    u=urlsplit(canonical(url))
    if u.hostname=="github.com" and re.fullmatch(r"/[A-Za-z0-9][A-Za-z0-9-]{0,38}",u.path):
        return u.path[1:]
    return ""

def api(url,html=False):
    if not public_endpoint(url):
        raise ValueError("没有这个平台的公开数据适配器")
    request=Request(url,headers={"User-Agent":"TraceAtlas-SelfAudit/1.0",
                                 "Accept":"text/html" if html else "application/json"})
    with opener.open(request,timeout=12) as response:
        content=response.read(500000 if html else 5000000)
        charset=response.headers.get_content_charset() or "utf-8"
        try:
            decoded=content.decode(charset)
        except (UnicodeError,LookupError):
            decoded=content.decode("gb18030",errors="replace")
        return (response.geturl(),decoded) if html else json.loads(decoded)

def evidence(job,owner,kind,url,title,summary="",occurred="",tags=(),source=""):
    if not db.web_url(url) or kind not in KINDS or not clean(title):
        raise ValueError("证据需要标题和完整来源网址")
    with db.connect() as con:
        if kind=="video":
            con.execute("BEGIN IMMEDIATE")
            old=con.execute("SELECT id,tags,source FROM evidence WHERE job=? AND owner=? AND kind='video' AND url=? ORDER BY id LIMIT 1",
                            (job,canonical(owner),url)).fetchone()
            if old:
                current_tags=list(tags)
                old_tags=json.loads(old["tags"])
                if len(current_tags)==1 and len(old_tags)>1:
                    current_tags=old_tags
                if "x/web-interface/view?" in old["source"] and "x/space/arc/search?" in source:
                    source=old["source"]
                con.execute("""UPDATE evidence SET title=?,summary=?,occurred=?,tags=?,source=?,updated=? WHERE id=?""",
                            (clean(title,180),clean(summary),clean(occurred,40),json.dumps(current_tags,ensure_ascii=False),source,time.time(),old["id"]))
                return
        con.execute("""INSERT INTO evidence(job,owner,kind,url,title,summary,occurred,tags,source,updated)
          VALUES(?,?,?,?,?,?,?,?,?,?) ON CONFLICT(job,owner,kind,url,title) DO UPDATE SET
          summary=excluded.summary,occurred=excluded.occurred,tags=excluded.tags,source=excluded.source,updated=excluded.updated""",
          (job,canonical(owner) if owner else "",kind,db.web_url(url),clean(title,180),clean(summary),
           clean(occurred,40),json.dumps([clean(x,65) for x in tags if clean(x,65)][:24],ensure_ascii=False),
           db.web_url(source) or url,time.time()))

def get_reviews(con,job,options):
    result={}
    seed=canonical(options.get("owner",""))
    if seed:
        result[seed]={"state":"owned","source":"创建任务时由本人提供"}
    result.update({r["url"]:dict(r) for r in con.execute("SELECT url,state,source FROM reviews WHERE job=?",(job,))})
    return result

def linked_accounts(con,job,reviews):
    links=defaultdict(list)
    for row in con.execute("SELECT account,anchor,kind,source,detail FROM public_links WHERE job=? ORDER BY kind,source",(job,)):
        if reviews.get(row["anchor"],{}).get("state")=="owned":
            links[row["account"]].append(dict(row))
    return links

def review(job,url,state):
    url=canonical(url)
    if state not in {"owned","candidate","excluded"} or not url:
        raise ValueError("无效的账号归属")
    info=db.job_info(job)
    current=report(job,info)
    if not any(c["url"]==url for c in current["accounts"]):
        raise ValueError("仅能复核本任务的主页")
    with db.connect() as con:
        con.execute("INSERT OR REPLACE INTO reviews VALUES(?,?,?,?,?)",(job,url,state,"用户在面板复核",time.time()))
        con.execute("DELETE FROM supplements WHERE job=?",(job,))
    return url

def manual(job,body):
    db.job_info(job)
    kind=body.get("kind","post")
    if kind not in {"post","school","link","note"}:
        raise ValueError("不支持这个证据类型")
    occurred=body.get("date","")
    if occurred:
        try:
            date.fromisoformat(occurred)
        except (ValueError,TypeError) as err:
            raise ValueError("日期格式应为 YYYY-MM-DD") from err
    title,url=body.get("title",""),body.get("url","")
    if not clean(title) or not canonical(url):
        raise ValueError("请输入标题与完整的来源网址")
    evidence(job,"",kind,url,title,body.get("summary",""),occurred,source=url)
    with db.connect() as con:
        con.execute("DELETE FROM supplements WHERE job=?",(job,))

def video_links(job,body):
    import author_sources
    urls=body.get("urls")
    if not isinstance(urls,list) or not 1<=len(urls)<=12 or any(not isinstance(u,str) for u in urls):
        raise ValueError("一次可核对 1–12 条完整的 B 站视频网址")
    bv=[]
    for url in urls:
        u=urlsplit(url)
        m=re.fullmatch(r"/video/(BV[A-Za-z0-9]{10})/?",u.path)
        if u.scheme!="https" or u.netloc not in ("www.bilibili.com","bilibili.com") or not m:
            raise ValueError("请输入 bilibili.com/video/BV… 的完整 HTTPS 网址")
        if m[1] not in bv:
            bv.append(m[1])
    rep=report(job)
    accounts={urlsplit(a["url"]).path.strip("/"):a["url"] for a in rep["accounts"] if a["state"] in ("owned","linked")
              and urlsplit(a["url"]).hostname=="space.bilibili.com"}
    if not accounts:
        raise ValueError("请先补充本人 B 站空间，或刷新能指向它的作品作者栏")
    saved=other=unavailable=0
    season=set()
    updated_owners=set()
    contacts=personal.private_rows(job)
    for code in bv:
        source="https://api.bilibili.com/x/web-interface/view?bvid="+code
        try:
            result=author_sources.read_public(source)
            data=result.get("data") or {}
            if result.get("code")!=0 or data.get("bvid")!=code:
                unavailable+=1
                continue
            owner=accounts.get(str((data.get("owner") or {}).get("mid")))
            if not owner:
                other+=1
                continue
            author_sources.save_video(job,owner,code,data["title"],data.get("desc",""),data.get("pubdate"),source,contacts,data.get("copyright"))
            season.update(author_sources.season_videos(job,owner,data,source,contacts))
            updated_owners.add(owner)
            saved+=1
        except Exception:
            unavailable+=1
    for owner in updated_owners:
        with db.connect() as con:
            existing=con.execute("SELECT message FROM sources WHERE job=? AND owner=?",(job,owner)).fetchone()
            n=con.execute("SELECT COUNT(DISTINCT url) FROM evidence WHERE job=? AND owner=? AND kind='video'",(job,owner)).fetchone()[0]
        if existing and re.search(r"本地已核对 [0-9]+ 条公开投稿",existing[0]):
            msg=re.sub(r"本地已核对 [0-9]+ 条公开投稿",f"本地已核对 {n} 条公开投稿",existing[0])
        else:
            msg=f"本地已核对 {n} 条公开投稿，作者 UID 来自公开投稿或合集回执。"
        save_source(job,owner,msg)
    return {"verified":saved,"season_verified":len(season),"other":other,"unavailable":unavailable}

EVENT_LABELS={"PushEvent":"推送代码","IssuesEvent":"处理议题","IssueCommentEvent":"议题评论","PullRequestEvent":"提交或更新合并请求",
              "PullRequestReviewEvent":"代码审阅","PullRequestReviewCommentEvent":"审阅评论","ReleaseEvent":"发布版本",
              "CreateEvent":"创建分支或标签","ForkEvent":"派生仓库","WatchEvent":"标星项目","DiscussionEvent":"参与讨论"}
def github(job,owner,login):
    base="https://api.github.com/users/"+quote(login,safe="")
    user=api(base)
    if user.get("login","").casefold()!=login.casefold():
        raise ValueError("公开 API 返回了其他账号")
    evidence(job,owner,"profile",owner,login,user.get("bio") or "GitHub 公开用户资料",user.get("created_at",""),source=base)
    bio=clean(user.get("bio"))
    declared=re.search(r"(?:我(?:目前|现在)?(?:就读于|毕业于)|本人(?:就读于|毕业于))([\u4e00-\u9fffA-Za-z· ]{2,32}(?:大学|学院|中学))",bio)
    if declared:
        evidence(job,owner,"school",owner,declared.group(1),declared.group(0),source=base)
    if db.web_url(user.get("blog")):
        evidence(job,owner,"link",user["blog"],"主页列出的网站",source=owner)
    count=0
    for n in range(1,11):
        source=f"{base}/repos?per_page=100&page={n}&type=owner"
        rows=api(source)
        for repo in rows:
            if repo["owner"]["login"].casefold()!=login.casefold():
                continue
            tags=list(repo.get("topics") or [])
            if repo.get("language"):
                tags.append(repo["language"])
            evidence(job,owner,"fork" if repo.get("fork") else "project",repo["html_url"],repo["name"],
                     repo.get("description") or "",repo.get("created_at",""),tags,repo["url"])
            count+=1
        if len(rows)<100:
            break
    events=0
    for n in range(1,4):
        source=f"{base}/events/public?per_page=100&page={n}"
        rows=api(source)
        for event in rows:
            if event.get("actor",{}).get("login","").casefold()!=login.casefold() or not event.get("public"):
                continue
            name=event["repo"]["name"]
            payload=event.get("payload") or {}
            event_type=event["type"]
            readable=EVENT_LABELS.get(event_type,event_type)
            item=payload.get("comment") or payload.get("issue") or payload.get("pull_request") or payload.get("release") or {}
            url=item.get("html_url") or "https://github.com/"+name
            if event_type=="PushEvent" and re.fullmatch(r"[a-fA-F0-9]{40}",str(payload.get("head",""))):
                url+="/commit/"+payload["head"]
            is_post=event_type in {"IssueCommentEvent","PullRequestReviewCommentEvent"} or (event_type=="IssuesEvent" and payload.get("action")=="opened")
            summary=clean(item.get("body") if is_post else item.get("title")) or readable
            # Event ID preserves separate operations having the same project, verb and timestamp.
            title=f"{readable} · {name} · {event['id']}"
            evidence(job,owner,"post" if is_post else "activity",url,title,summary,event["created_at"],(),source)
            events+=1
        if len(rows)<100:
            break
    published=0
    warnings=[]
    for kind in ("issue","pr"):
        try:
            for page in range(1,4):
                query=urlencode({"q":f"author:{login} is:{kind} is:public","per_page":100,"page":page})
                listing=api("https://api.github.com/search/issues?"+query)
                rows=listing.get("items",[])
                for item in rows:
                    if (item.get("user") or {}).get("login","").casefold()!=login.casefold():
                        continue
                    evidence(job,owner,"post",item["html_url"],item["title"],item.get("body") or "",
                             item.get("created_at",""),["GitHub Issue" if kind=="issue" else "GitHub Pull Request"],item["url"])
                    published+=1
                if len(rows)<100:
                    break
            if listing.get("incomplete_results"):
                warnings.append(kind+" 搜索结果不完整")
        except Exception as exc:
            warnings.append(kind+" 搜索 "+failure(exc))
    msg=f"读取 {count} 个公开仓库、{events} 条近期活动，以及 {published} 篇本人署名的公开议题或合并请求。活动接口最多提供近 30 天的 300 条。"
    return msg+(" · "+" / ".join(warnings) if warnings else "")

def regional_profile(job,owner):
    u=urlsplit(owner)
    slug=unquote(u.path.strip("/"))
    if u.hostname=="v2ex.com" and slug.startswith("member/"):
        handle=slug[7:]
        if not db.valid_handle(handle):
            return ""
        query=urlencode({"username":handle})
        source="https://www.v2ex.com/api/members/show.json?"+query
        profile=api(source)
        if profile.get("username","").casefold()!=handle.casefold():
            raise ValueError("未取得同名用户资料")
        evidence(job,owner,"profile",owner,handle,profile.get("bio") or "V2EX 公开主页",source=source)
        posts=api("https://www.v2ex.com/api/topics/show.json?"+query)
        for post in posts if isinstance(posts,list) else []:
            if post.get("member",{}).get("username","").casefold()==handle.casefold():
                evidence(job,owner,"post",post["url"],post["title"],post.get("content",""),
                         time.strftime("%Y-%m-%dT%H:%M:%SZ",time.gmtime(post["created"])),source=post["url"])
        return "已读取 V2EX 公开主页与接口返回的主题。"
    if u.hostname=="space.bilibili.com" and re.fullmatch(r"[1-9]\d{0,15}",slug):
        import author_sources
        return author_sources.bilibili(job,owner,personal.private_rows(job))
    if u.hostname in {"gitee.com","gitlab.com"} and db.valid_handle(slug):
        encoded=quote(slug,safe="")
        if u.hostname=="gitee.com":
            base="https://gitee.com/api/v5/users/"+encoded
            item=api(base)
            if item.get("login","").casefold()!=slug.casefold():
                raise ValueError("平台未返回同名账号")
            evidence(job,owner,"profile",owner,slug,item.get("bio") or "Gitee 公开用户资料",item.get("created_at",""),source=base)
            source=base+"/repos?per_page=100"
            for repo in api(source):
                if (repo.get("owner") or {}).get("login","").casefold()==slug.casefold():
                    evidence(job,owner,"fork" if repo.get("fork") else "project",repo["html_url"],repo["name"],
                             repo.get("description",""),repo.get("created_at",""),[repo.get("language")],source)
        else:
            base="https://gitlab.com/api/v4/users?username="+encoded
            item=next((v for v in api(base) if v.get("username","").casefold()==slug.casefold()),None)
            if not item:
                raise ValueError("平台未返回同名账号")
            evidence(job,owner,"profile",owner,slug,item.get("bio") or "GitLab 公开用户资料",item.get("created_at",""),source=base)
            source=f"https://gitlab.com/api/v4/users/{int(item['id'])}/projects?per_page=100"
            for repo in api(source):
                if (repo.get("namespace") or {}).get("full_path","").casefold()==slug.casefold():
                    evidence(job,owner,"fork" if repo.get("forked_from_project") else "project",repo["web_url"],repo["name"],
                             repo.get("description",""),repo.get("created_at",""),repo.get("topics") or [],source)
        return "已读取公开用户资料及接口首页（最多 100 个项目）。"
    return "已记录本人提供的主页。这个平台可以手动补充发言或作品链接。"

def save_source(job,owner,message):
    with db.connect() as con:
        con.execute("INSERT OR REPLACE INTO sources VALUES(?,?,?,?)",(job,owner,message,time.time()))

def failure(exc):
    return f"HTTP {exc.code}" if isinstance(exc,HTTPError) else type(exc).__name__

def platform_checks(job,handles):
    """Check only publicly returned usernames or a generic visitor wall. Keep the raw engine verdict."""
    for name in handles:
        key=quote(name,safe="")
        for host,endpoint in [("gitee.com","https://gitee.com/api/v5/users/"+key),("gitlab.com","https://gitlab.com/api/v4/users?username="+key)]:
            target=canonical(f"https://{host}/{key}")
            try:
                data=api(endpoint)
                names=[item.get("username","") for item in data] if isinstance(data,list) else [data.get("login","")]
                ok=name.casefold() in [x.casefold() for x in names if isinstance(x,str)]
                status="exists" if ok else "unverified"
                msg="公开用户接口返回准确的账号 ID" if ok else "公开用户接口没有返回该 ID"
                if ok and host=="gitlab.com":
                    item=next(x for x in data if str(x.get("username","")).casefold()==name.casefold())
                    try:
                        projects=api(f"https://gitlab.com/api/v4/users/{int(item['id'])}/projects?per_page=100")
                        owned=sum((p.get("namespace") or {}).get("full_path","").casefold()==name.casefold() for p in projects)
                        msg+=f"，目录首页有 {owned} 个该命名空间的公开项目；归属待核"
                    except Exception:
                        msg+="，公开项目数暂未取得"
            except Exception as exc:
                status,msg="unavailable","公开用户接口复核失败 · "+failure(exc)
            audit(job,target,status,msg,endpoint)
        for prefix in ("/n/","/"):
            target=canonical("https://weibo.com"+prefix+key)
            try:
                final,html=api(target,html=True)
                if "passport.weibo" in urlsplit(final).netloc or "Sina Visitor System" in html:
                    audit(job,target,"wall","跳转到微博访客验证页，无法确认该主页",target)
            except Exception as exc:
                audit(job,target,"unavailable","微博网页复核失败 · "+failure(exc),target)
        target=canonical("https://tieba.baidu.com/i/sys/user_json?un="+key+"&ie=utf-8")
        try:
            item=api(target)
            raw_name=clean(item.get("raw_name"))
            # Tieba can mix a UTF-8 username field into a GBK JSON document.
            names={raw_name.casefold()}
            try:
                names.add(raw_name.encode("gb18030").decode("utf-8").casefold())
            except UnicodeError:
                pass
            ok=name.casefold() in names and str(item.get("id","")).isdecimal()
            audit(job,target,"exists" if ok else "unverified","贴吧返回准确网名及公开 UID；该接口未提供发帖内容，归属待核" if ok else "贴吧返回的网名和输入未精确匹配，无法据此核验",target)
        except Exception as exc:
            audit(job,target,"unavailable","贴吧用户接口未返回可核对的数据 · "+failure(exc),target)
        target=canonical("https://blog.sina.com.cn/"+key)
        try:
            final,page=api(target,html=True)
            title=re.search(r"<title[^>]*>(.*?)</title>",page,re.I|re.S)
            label=clean(title[1],120) if title else ""
            if canonical(final)==target and label and "新浪博客" in label:
                audit(job,target,"page","读取到公开博客页面标题 · "+label,target)
        except Exception:
            pass  # The scanner's original error or miss remains available.

def audit(job,url,status,detail,source):
    with db.connect() as con:
        con.execute("BEGIN IMMEDIATE")
        now=time.time()
        con.execute("INSERT OR REPLACE INTO source_reads VALUES(?,?,?,?,?,?)",(job,"platforms",source,status,detail,now))
        previous=con.execute("SELECT status FROM checks WHERE job=? AND url=?",(job,url)).fetchone()
        if status=="unavailable" and previous and previous["status"] in ("exists","wall","page"):
            return
        con.execute("INSERT OR REPLACE INTO checks VALUES(?,?,?,?,?,?)",(job,url,status,detail,source,now))

lock=threading.Lock()
collecting=set()
pending_refresh={}
def busy(job):
    with lock:
        return job in collecting

def refresh(job,force=False):
    info=db.job_info(job)
    with lock:
        if job in collecting:
            pending_refresh[job]=bool(pending_refresh.get(job) or force)
            return False
        collecting.add(job)
    def work():
        try:
            import author_sources
            with db.connect() as con:
                reviews=get_reviews(con,job,info["options"])
                done={r[0]:r[1] for r in con.execute("SELECT owner,at FROM sources WHERE job=? AND message NOT LIKE '正在读取%' AND message NOT LIKE '数据源读取未完成%' ",(job,))}
            for owner,meta in reviews.items():
                if meta["state"]!="owned" or (not force and time.time()-done.get(owner,0)<86400):
                    continue
                save_source(job,owner,"正在读取本人确认的公开来源")
                try:
                    login=gh_login(owner)
                    msg=github(job,owner,login) if login else regional_profile(job,owner)
                except Exception as exc:
                    msg="数据源读取未完成 · "+failure(exc)+"。已取得的证据保留，可刷新重试。"
                save_source(job,owner,msg)
            for c in personal.private_rows(job):
                if c["kind"]=="qq":
                    author_sources.qzone(job,c)
            for owner,meta in reviews.items():
                login=gh_login(owner)
                if meta["state"]!="owned" or not login:
                    continue
                key="author:"+owner
                if not force and time.time()-done.get(key,0)<86400:
                    continue
                save_source(job,key,"正在读取本人作品的作者链接、镜像和公开联系字段")
                try:
                    msg=author_sources.cross_platform(job,owner,login)
                except Exception as exc:
                    msg="数据源读取未完成 · "+failure(exc)+"。已取得的跨站资料保留，可刷新重试。"
                save_source(job,key,msg)
            handles=db.job_info(job)["seeds"]
            if handles and (force or time.time()-done.get("platforms",0)>86400):
                platform_checks(job,handles)
                save_source(job,"platforms","已复核 Gitee、GitLab、贴吧用户接口、微博访客页和新浪博客页标题")
        finally:
            with lock:
                collecting.discard(job)
                again=pending_refresh.pop(job,None)
            if again is not None:
                refresh(job,force=again)
    threading.Thread(target=work,daemon=True,name="public-sources").start()
    return True

def report(job,info=None):
    info=info or db.job_info(job)
    by_url={}
    def account(url):
        return by_url.setdefault(url,{"url":url,"aliases":[],"sites":[],"engines":[],"ids":[],
                                      "found":0,"maybe":0,"state":"candidate","review":"","check":None})
    with db.connect() as con:
        con.execute("BEGIN")
        reviews=get_reviews(con,job,info["options"])
        links=linked_accounts(con,job,reviews)
        private=personal.projection(con,job,reviews)
        contact_rows=[dict(r) for r in con.execute("SELECT kind,value FROM contacts WHERE job=?",(job,))]
        reads=[dict(r) for r in con.execute("SELECT anchor,source,state,detail,at FROM source_reads WHERE job=? ORDER BY state,source",(job,))
               if r["anchor"]=="platforms" or reviews.get(r["anchor"],{}).get("state")=="owned" or r["anchor"] in links and r["anchor"] not in reviews]
        for row in con.execute("SELECT id,engine,handle,site,url,status FROM events WHERE job=? AND url!='' AND status IN ('found','maybe') ORDER BY id",(job,)):
            url=canonical(row["url"])
            if not url:
                continue
            a=account(url)
            a[row["status"]]+=1
            for key,val in (("engines",row["engine"]),("aliases",row["handle"]),("sites",row["site"])):
                if val not in a[key]:
                    a[key].append(val)
            a["ids"].append(row["id"])
        checks={r["url"]:dict(r) for r in con.execute("SELECT * FROM checks WHERE job=?",(job,))}
        signals={canonical(r["url"]):json.loads(r["profile"]) for r in con.execute(
            "SELECT url,profile FROM signals WHERE job=? AND status='Found'",(job,))}
        stored=con.execute("SELECT groups_json,at FROM correlations WHERE job=?",(job,)).fetchone()
        for url,check in checks.items():
            if check["status"]=="exists":
                a=account(url)
                if not a["aliases"]:
                    u=urlsplit(url)
                    a["aliases"].append(parse_qs(u.query).get("un",[unquote(u.path).strip("/")])[0])
        for url,v in reviews.items():
            a=account(url)
            a["state"],a["review"]=v["state"],v["source"]
        for url,origins in links.items():
            a=account(url)
            a["attribution"]=origins
            if url not in reviews:
                a["state"]="linked"
                a["review"]=origins[0]["detail"]
        for url,a in by_url.items():
            a["check"]=checks.get(url)
            source=signals.get(url,{})
            a["summary"]=personal.scrub(clean(source.get("bio"),260),contact_rows)
            if not a["summary"] and source.get("name_from_profile"):
                a["summary"]=clean(source.get("name"),180)
            if a["state"]=="candidate" and a["check"] and a["check"]["status"]=="wall":
                a["state"]="wall"
        leads=[]
        for row in con.execute("SELECT id,engine,site,handle,url,reason,raw FROM events WHERE job=? AND status='clue' ORDER BY id",(job,)):
            item=dict(row)
            reason,separator,origin=item["reason"].rpartition(" · 来源 ")
            item["origin"]=canonical(origin) if separator else ""
            if separator:
                item["reason"]=reason
            item["owner_confirmed"]=reviews.get(item["origin"],{}).get("state")=="owned"
            leads.append(item)
        facts=[dict(r) for r in con.execute("SELECT id,owner,kind,url,title,summary,occurred,tags,source FROM evidence WHERE job=? ORDER BY occurred DESC,id",(job,))
               if not r["owner"] or by_url.get(r["owner"],{}).get("state") in ("owned","linked")]
        posts={f["url"]:f["id"] for f in facts if f["kind"]=="post" and f["source"].startswith("https://api.github.com/repos/")}
        facts=[f for f in facts if f["kind"]!="post" or f["url"] not in posts or f["id"]==posts[f["url"]]]
        for fact in facts:
            fact["tags"]=json.loads(fact["tags"])
            fact["title"]=personal.scrub(fact["title"],contact_rows)
            fact["summary"]=personal.scrub(fact["summary"],contact_rows)
            fact["tags"]=[personal.scrub(tag,contact_rows) for tag in fact["tags"]]
        sources=[dict(r) for r in con.execute("SELECT owner,message,at FROM sources WHERE job=? ORDER BY owner",(job,))
                 if r["owner"]=="platforms" or by_url.get(r["owner"],{}).get("state") in ("owned","linked") or
                 r["owner"].startswith("author:") and reviews.get(r["owner"][7:],{}).get("state")=="owned"]
        ai=con.execute("SELECT payload FROM supplements WHERE job=?",(job,)).fetchone()
        groups=[dict(r) for r in con.execute("""SELECT engine,handle,status,count(*) AS count FROM events WHERE job=?
          AND status IN ('found','maybe','miss','error','skip') GROUP BY engine,handle,status""",(job,))]
        retries=[dict(r) for r in con.execute("""SELECT j.id,j.created,SUM(t.done) AS done,SUM(t.error) AS error,
            SUM(t.found) AS found,SUM(t.state IN ('queued','running','stopping')) AS active FROM jobs j
            JOIN settings o ON o.job=j.id JOIN tasks t ON t.job=j.id WHERE j.scope='retry'
            AND json_extract(o.value,'$.retry_of')=? GROUP BY j.id ORDER BY j.created DESC""",(job,))]
    topics=defaultdict(list)
    counted={}
    for fact in facts:
        if fact["kind"] in ("project","video"):
            fields=" ".join([fact["title"],fact["summary"],*fact["tags"]])
            for topic,pattern in TOPICS.items():
                identity=(topic,fact["kind"],fact["title"].casefold()) if fact["kind"]=="project" else (topic,fact["url"])
                if re.search(pattern,fields,re.I) and identity not in counted:
                    topics[topic].append(fact["id"])
                    counted[identity]=True
    ordered=sorted(by_url.values(),key=lambda a:(a["state"] not in ("linked","owned"),a["state"]!="linked",not(a["check"] and a["check"]["status"]=="exists"),
            a["state"] in ("excluded","wall"),-int(a["found"]>0),-len(a["engines"]),a["url"]))
    strong=[a for a in ordered if a["state"]=="candidate" and (a["found"] or a["check"] and a["check"]["status"]=="exists")]
    weak=sum(a["state"]=="candidate" for a in ordered)-len(strong)
    signature=hashlib.sha256(json.dumps([(f["id"],f["kind"],f["title"],f["summary"],f["tags"]) for f in facts],ensure_ascii=False).encode()).hexdigest()
    ai=json.loads(ai[0]) if ai else None
    return {"id":job,"input":info["input"],"aliases":info["seeds"],"scope":info["scope"],"accounts":ordered,
            "evidence":facts,"leads":leads,"correlations":json.loads(stored[0]) if stored else [],"correlated_at":stored[1] if stored else None,
            "topics":dict(sorted(topics.items(),key=lambda t:-len(t[1]))),"coverage":groups,
            "sources":sources,"source_reads":reads,"private":private,"retries":retries,"collecting":busy(job),"ai":ai if ai and ai.get("signature")==signature else None,"signature":signature,
            "counts":{"owned":sum(a["state"]=="owned" for a in ordered),"linked":sum(a["state"]=="linked" for a in ordered),"candidates":len(strong),"weak":weak,
                      "wall":sum(a["state"]=="wall" for a in ordered),"excluded":sum(a["state"]=="excluded" for a in ordered),
                      **dict(Counter(f["kind"] for f in facts))}}

