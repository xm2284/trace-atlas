"""Persistent job queue and site observations shared by the four Compose services."""
import json
import os
import re
import sqlite3
import time
import uuid
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import urlsplit

ENGINES = ("sherlock", "aliens", "maigret")
VERDICTS = ("found", "maybe", "miss", "error", "skip")
ACTIVE = ("queued", "running", "stopping")
DATA = Path(os.environ.get("PANEL_DATA", "/data"))
SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs(
 id TEXT PRIMARY KEY, input TEXT NOT NULL, scope TEXT NOT NULL, site TEXT NOT NULL,
 follow INTEGER NOT NULL, created REAL NOT NULL, seeds TEXT NOT NULL, seed_state TEXT NOT NULL,
 seed_note TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS tasks(
 job TEXT NOT NULL REFERENCES jobs(id), engine TEXT NOT NULL, state TEXT NOT NULL DEFAULT 'queued',
 phase TEXT NOT NULL DEFAULT '等待执行', handle TEXT NOT NULL DEFAULT '', round INTEGER NOT NULL DEFAULT 0,
 round_total INTEGER NOT NULL DEFAULT 0, round_done INTEGER NOT NULL DEFAULT 0,
 total INTEGER NOT NULL DEFAULT 0, done INTEGER NOT NULL DEFAULT 0,
 found INTEGER NOT NULL DEFAULT 0, maybe INTEGER NOT NULL DEFAULT 0, miss INTEGER NOT NULL DEFAULT 0,
 error INTEGER NOT NULL DEFAULT 0, skip INTEGER NOT NULL DEFAULT 0,
 last_site TEXT NOT NULL DEFAULT '', started REAL, ended REAL, last_at REAL, PRIMARY KEY(job,engine));
CREATE TABLE IF NOT EXISTS events(
 id INTEGER PRIMARY KEY, job TEXT NOT NULL, engine TEXT NOT NULL, round INTEGER NOT NULL,
 handle TEXT NOT NULL, status TEXT NOT NULL, site TEXT NOT NULL, url TEXT NOT NULL,
 reason TEXT NOT NULL, raw TEXT NOT NULL, code INTEGER, seconds REAL, score REAL, at REAL NOT NULL);
CREATE INDEX IF NOT EXISTS by_job ON events(job,id);
CREATE INDEX IF NOT EXISTS by_verdict ON events(job,status,id);
CREATE INDEX IF NOT EXISTS by_time ON events(job,at);
CREATE UNIQUE INDEX IF NOT EXISTS once_per_site ON events(job,engine,round,site)
 WHERE status IN ('found','maybe','miss','error','skip');
CREATE TABLE IF NOT EXISTS agents(engine TEXT PRIMARY KEY, version TEXT NOT NULL, at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS resources(engine TEXT PRIMARY KEY, memory INTEGER, cap INTEGER, cpu REAL);
CREATE TABLE IF NOT EXISTS batches(job TEXT NOT NULL, engine TEXT NOT NULL, round INTEGER NOT NULL,
 first_site INTEGER NOT NULL,last_site INTEGER NOT NULL, names TEXT NOT NULL, PRIMARY KEY(job,engine));
CREATE TABLE IF NOT EXISTS settings(job TEXT PRIMARY KEY REFERENCES jobs(id), value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS plans(job TEXT NOT NULL,engine TEXT NOT NULL,size INTEGER NOT NULL,
 PRIMARY KEY(job,engine));
CREATE TABLE IF NOT EXISTS resumes(job TEXT NOT NULL,engine TEXT NOT NULL,PRIMARY KEY(job,engine));
CREATE TABLE IF NOT EXISTS pending(job TEXT NOT NULL, engine TEXT NOT NULL, round INTEGER NOT NULL,
 site TEXT NOT NULL, state TEXT NOT NULL, at REAL NOT NULL, PRIMARY KEY(job,engine,round,site));
CREATE TABLE IF NOT EXISTS reviews(job TEXT NOT NULL REFERENCES jobs(id), url TEXT NOT NULL,
 state TEXT NOT NULL, source TEXT NOT NULL, at REAL NOT NULL, PRIMARY KEY(job,url));
CREATE TABLE IF NOT EXISTS evidence(id INTEGER PRIMARY KEY,job TEXT NOT NULL REFERENCES jobs(id),
 owner TEXT NOT NULL,kind TEXT NOT NULL,url TEXT NOT NULL,title TEXT NOT NULL,summary TEXT NOT NULL,
 occurred TEXT NOT NULL,tags TEXT NOT NULL,source TEXT NOT NULL,updated REAL NOT NULL,
 UNIQUE(job,owner,kind,url,title));
CREATE INDEX IF NOT EXISTS evidence_job ON evidence(job,id);
CREATE TABLE IF NOT EXISTS supplements(job TEXT PRIMARY KEY REFERENCES jobs(id), payload TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS sources(job TEXT NOT NULL,owner TEXT NOT NULL,message TEXT NOT NULL,
 at REAL NOT NULL, PRIMARY KEY(job,owner));
CREATE TABLE IF NOT EXISTS checks(job TEXT NOT NULL,url TEXT NOT NULL,status TEXT NOT NULL,
 detail TEXT NOT NULL,source TEXT NOT NULL,at REAL NOT NULL,PRIMARY KEY(job,url));
CREATE TABLE IF NOT EXISTS signals(job TEXT NOT NULL,handle TEXT NOT NULL,site TEXT NOT NULL,url TEXT NOT NULL,
 status TEXT NOT NULL,profile TEXT NOT NULL,at REAL NOT NULL,PRIMARY KEY(job,handle,site));
CREATE TABLE IF NOT EXISTS correlations(job TEXT PRIMARY KEY,groups_json TEXT NOT NULL,at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS contacts(job TEXT NOT NULL REFERENCES jobs(id), kind TEXT NOT NULL,
 value TEXT NOT NULL, origin TEXT NOT NULL, PRIMARY KEY(job,kind,value));
CREATE TABLE IF NOT EXISTS contact_checks(job TEXT NOT NULL,kind TEXT NOT NULL,value TEXT NOT NULL,
 anchor TEXT NOT NULL,source TEXT NOT NULL,state TEXT NOT NULL,detail TEXT NOT NULL,at REAL NOT NULL,
 PRIMARY KEY(job,kind,value,anchor,source,state),
 FOREIGN KEY(job,kind,value) REFERENCES contacts(job,kind,value) ON DELETE CASCADE);
CREATE TABLE IF NOT EXISTS registrations(job TEXT NOT NULL,kind TEXT NOT NULL,value TEXT NOT NULL,
 fingerprint TEXT NOT NULL,service TEXT NOT NULL,category TEXT NOT NULL,occurred TEXT NOT NULL,
 detail TEXT NOT NULL,PRIMARY KEY(job,kind,value,fingerprint),
 FOREIGN KEY(job,kind,value) REFERENCES contacts(job,kind,value) ON DELETE CASCADE);
CREATE TABLE IF NOT EXISTS public_links(job TEXT NOT NULL REFERENCES jobs(id),anchor TEXT NOT NULL,
 account TEXT NOT NULL,source TEXT NOT NULL,kind TEXT NOT NULL,detail TEXT NOT NULL,at REAL NOT NULL,
 PRIMARY KEY(job,anchor,account,source));
CREATE TABLE IF NOT EXISTS source_reads(job TEXT NOT NULL REFERENCES jobs(id),anchor TEXT NOT NULL,
 source TEXT NOT NULL,state TEXT NOT NULL,detail TEXT NOT NULL,at REAL NOT NULL, PRIMARY KEY(job,anchor,source));
CREATE INDEX IF NOT EXISTS by_engine ON events(job,engine,id);
"""

@contextmanager
def connect():
    con = sqlite3.connect(DATA / "panel.sqlite3", timeout=20)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys=ON")
    con.execute("PRAGMA synchronous=NORMAL")
    try:
        with con:
            yield con
    finally:
        con.close()

def init():
    DATA.mkdir(parents=True, exist_ok=True)
    with connect() as con:
        con.execute("PRAGMA journal_mode=WAL")
        con.executescript(SCHEMA)

def valid_handle(value):
    return isinstance(value, str) and bool(re.fullmatch(r"[\w](?:[\w.+ -]{0,62}[\w.-])?", value, re.UNICODE))

def web_url(value):
    if not isinstance(value, str) or len(value) > 2000 or any(ord(c) < 32 for c in value):
        return ""
    try:
        u = urlsplit(value)
        if u.scheme in ("http", "https") and u.hostname and not u.username and not u.password:
            return value
    except ValueError:
        pass
    return ""

def new_job(body):
    if not isinstance(body, dict):
        raise ValueError("任务格式无效")
    from personal import normalize_inputs, store_contacts
    contacts=normalize_inputs(body)
    value = str(body.get("input", "")).strip()
    personal_only=not value and bool(contacts)
    if personal_only:
        value="个人注册线索"
    url = web_url(value)
    if not valid_handle(value) and not url:
        raise ValueError("请输入 1–64 个字符的网名，或完整的公开主页网址")
    aliases=body.get("aliases",[])
    if not isinstance(aliases,list) or len(aliases)>11 or any(not valid_handle(a) for a in aliases):
        raise ValueError("可补充最多 11 个有效网名")
    seeds=[] if personal_only else distinct(([] if url else [value])+aliases)
    private_values={v for _,v,_ in contacts}
    if any(re.fullmatch(r"(?:\+86|0086)?1[3-9][0-9]{9}",s) or s in private_values for s in seeds):
        raise ValueError("手机号和联系方式请放入个人注册线索栏，数字平台 UID 可使用对应的主页网址")
    owner=body.get("owner","")
    if owner and (not web_url(owner) or urlsplit(owner).scheme!="https"):
        raise ValueError("本人主页请填写完整的 HTTPS 网址")
    requested = body.get("engines", list(ENGINES))
    if not isinstance(requested,list) or not requested or any(x not in ENGINES for x in requested):
        raise ValueError("请至少选择一个查询工具")
    scope = "personal" if personal_only else body.get("scope", "all")
    if scope not in ("all","common","china","site","retry") and not personal_only:
        raise ValueError("未知的查询范围")
    if personal_only:
        requested=[]
    retry=body.get("retry_of","")
    if scope=="retry":
        if not isinstance(retry,str) or not re.fullmatch("[a-f0-9]{16}",retry):
            raise ValueError("请指定要重试的任务")
        parent=job_info(retry)
        if any(t["state"] in ACTIVE for t in parent["tasks"]):
            raise ValueError("请等待原任务结束后重试")
        with connect() as con:
            errors=con.execute("SELECT DISTINCT engine,handle FROM events WHERE job=? AND status='error'",(retry,)).fetchall()
        requested=[e for e in requested if any(r["engine"]==e for r in errors)]
        if not requested:
            raise ValueError("所选工具没有可重试的异常站点")
        seeds=distinct([r["handle"] for r in errors if r["engine"] in requested])
        value=seeds[0]
        url=""
        owner=parent["options"].get("owner","")
    site = str(body.get("site","")).strip() if scope == "site" else ""
    if scope == "site" and (not site or len(site)>100):
        raise ValueError("请填写站点名称，例如 GitHub")
    follow = body.get("follow", False)
    if type(follow) is not bool:
        raise ValueError("关联查询设置无效")
    job = uuid.uuid4().hex[:16]
    origin=body.get("origin")
    if origin is not None:
        if not isinstance(origin,dict) or not isinstance(origin.get("job"),str) or type(origin.get("event")) is not int:
            raise ValueError("线索来源无效")
        with connect() as con:
            parent=con.execute("SELECT id FROM events WHERE job=? AND id=? AND status='clue'",(origin["job"],origin["event"])).fetchone()
            if not parent:
                raise ValueError("找不到原始线索记录")
        origin={"job":origin["job"],"event":origin["event"]}
    options={"aliases":aliases,"owner":owner,"retry_of":retry if scope=="retry" else "","origin":origin}
    with connect() as con:
        con.execute("INSERT INTO jobs(id,input,scope,site,follow,created,seeds,seed_state) VALUES(?,?,?,?,?,?,?,?)",
                    (job,value,scope,site,follow,time.time(),json.dumps(seeds,ensure_ascii=False),"queued" if url else "ready"))
        con.execute("INSERT INTO settings VALUES(?,?)",(job,json.dumps(options,ensure_ascii=False)))
        con.executemany("INSERT INTO tasks(job,engine) VALUES(?,?)", [(job,e) for e in ENGINES if e in requested])
        for engine in requested:
            lifecycle(con,job,engine,0,value,"note","","任务已排队")
        if options["retry_of"]:
            for table,columns in (("reviews","url,state,source,at"),("sources","owner,message,at"),
                                  ("checks","url,status,detail,source,at"),
                                  ("evidence","owner,kind,url,title,summary,occurred,tags,source,updated"),
                                  ("public_links","anchor,account,source,kind,detail,at"),
                                  ("source_reads","anchor,source,state,detail,at"),
                                  ("contacts","kind,value,origin"),("contact_checks","kind,value,anchor,source,state,detail,at"),
                                  ("registrations","kind,value,fingerprint,service,category,occurred,detail")):
                con.execute(f"INSERT INTO {table}(job,{columns}) SELECT ?,{columns} FROM {table} WHERE job=?",(job,retry))
        store_contacts(con,job,contacts)
    return job

def distinct(values):
    unique={}
    for value in values:
        unique.setdefault(value.casefold(),value)
    return list(unique.values())

def lifecycle(con,job,engine,rnd,handle,status,site,reason,at=None):
    con.execute("""INSERT INTO events(job,engine,round,handle,status,site,url,reason,raw,at)
                   VALUES(?,?,?,?,?,?,'',?,'',?)""",(job,engine,rnd,handle,status,site,reason,at or time.time()))

def plan(job,engine,size):
    with connect() as con:
        con.execute("INSERT OR REPLACE INTO plans VALUES(?,?,?)",(job,engine,size))

def claim(engine):
    with connect() as con:
        con.execute("BEGIN IMMEDIATE")
        if engine == "aliens":
            row = con.execute("""SELECT id FROM jobs WHERE seed_state='queued'
                 AND EXISTS(SELECT 1 FROM tasks WHERE job=jobs.id AND state='queued') ORDER BY created LIMIT 1""").fetchone()
            if row:
                con.execute("UPDATE jobs SET seed_state='resolving',seed_note='正在读取公开主页' WHERE id=?", (row[0],))
                return row[0],"seed"
        row = con.execute("""SELECT job FROM tasks JOIN jobs ON id=job WHERE engine=? AND state='queued'
                           AND seed_state='ready' ORDER BY created LIMIT 1""", (engine,)).fetchone()
        if row:
            con.execute("UPDATE tasks SET state='running',started=COALESCE(started,?),ended=NULL,phase='加载站点目录' WHERE job=? AND engine=?",
                        (time.time(),row[0],engine))
            return row[0],"scan"
    return None

def resolve(job, handles, message):
    with connect() as con:
        con.execute("BEGIN IMMEDIATE")
        if con.execute("SELECT seed_state FROM jobs WHERE id=?", (job,)).fetchone()[0] != "resolving":
            return
        prior=json.loads(con.execute("SELECT seeds FROM jobs WHERE id=?",(job,)).fetchone()[0])
        from personal import public_handle,scrub
        rows=[dict(r) for r in con.execute("SELECT kind,value FROM contacts WHERE job=?",(job,))]
        private_values={r["value"] for r in rows}
        handles=distinct([s for s in list(handles)+prior if public_handle(s,private_values)])
        message=scrub(message,rows)
        con.execute("UPDATE jobs SET seeds=?,seed_state=?,seed_note=? WHERE id=?",
                    (json.dumps(handles,ensure_ascii=False), "ready" if handles else "failed", message, job))
        if not handles:
            con.execute("UPDATE tasks SET state='failed',phase=?,ended=? WHERE job=? AND state='queued'",
                        (message,time.time(),job))

def begin_round(job, engine, handle, size):
    with connect() as con:
        row = con.execute("""UPDATE tasks SET round=round+1,round_done=0,round_total=?,total=total+?,
                      handle=?,phase='查询公开主页',last_site='' WHERE job=? AND engine=? AND state='running'
                      RETURNING round""", (size,size,handle,job,engine)).fetchone()
        if not row:
            raise RuntimeError("任务已停止")
        return row[0]

def queue_resume(job,engine=None):
    if engine is not None and engine not in ENGINES:
        raise ValueError("未知工具")
    with connect() as con:
        con.execute("BEGIN IMMEDIATE")
        rows=list(con.execute("""SELECT engine,round,handle FROM tasks WHERE job=? AND (? IS NULL OR engine=?)
                    AND state IN ('failed','interrupted','cancelled')""",(job,engine,engine)))
        if not rows:
            raise ValueError("没有可续查的中断工具")
        con.execute("UPDATE jobs SET seed_state='queued' WHERE id=? AND seed_state IN ('failed','cancelled')",(job,))
        for r in rows:
            con.execute("INSERT OR IGNORE INTO resumes VALUES(?,?)",(job,r["engine"]))
            con.execute("UPDATE tasks SET state='queued',ended=NULL,phase='等待断点续查' WHERE job=? AND engine=?",(job,r["engine"]))
            lifecycle(con,job,r["engine"],r["round"],r["handle"],"note","","请求断点续查，已回报站点将保留")
    return [r["engine"] for r in rows]

def checkpoint(job,engine,handle):
    with connect() as con:
        if not con.execute("SELECT 1 FROM resumes WHERE job=? AND engine=?",(job,engine)).fetchone():
            return None
        r=con.execute("SELECT MAX(round) FROM events WHERE job=? AND engine=? AND handle=? AND round>0",(job,engine,handle)).fetchone()[0]
        task=con.execute("SELECT round,handle FROM tasks WHERE job=? AND engine=?",(job,engine)).fetchone()
        if task["handle"]==handle and task["round"]>0:
            r=max(r or 0,task["round"])
        if not r:
            return None
        seen={row[0] for row in con.execute("SELECT site FROM events WHERE job=? AND engine=? AND round=? AND status IN ('found','maybe','miss','error','skip')",(job,engine,r))}
        return r,seen

def continue_round(job,engine,handle,size,checkpoint):
    rnd,seen=checkpoint
    with connect() as con:
        con.execute("""UPDATE tasks SET round=?,round_done=?,round_total=?,handle=?,phase='从已保存回执续查'
                    WHERE job=? AND engine=? AND state='running'""",(rnd,len(seen),size,handle,job,engine))
    return rnd

def phase(job,engine,message):
    with connect() as con:
        con.execute("UPDATE tasks SET phase=? WHERE job=? AND engine=? AND state='running'", (message,job,engine))

def batch(job,engine,rnd,first,names):
    names=list(names)
    with connect() as con:
        con.execute("BEGIN IMMEDIATE")
        task=con.execute("SELECT handle FROM tasks WHERE job=? AND engine=? AND round=? AND state='running'",(job,engine,rnd)).fetchone()
        if not task:
            return
        now=time.time()
        con.execute("INSERT OR REPLACE INTO batches VALUES(?,?,?,?,?,?)",
                    (job,engine,rnd,first,first+len(names)-1,json.dumps(names,ensure_ascii=False)))
        con.executemany("INSERT OR IGNORE INTO pending VALUES(?,?,?,?,'queued',?)",
                        ((job,engine,rnd,n,now) for n in names))
        for name in names:
            lifecycle(con,job,engine,rnd,task[0],"dispatch",name,"加入本批，等待工具处理",now)

def started(job,engine,rnd,handle,site):
    with connect() as con:
        now=time.time()
        changed=con.execute("""UPDATE pending SET state='checking',at=? WHERE job=? AND engine=? AND round=?
                    AND site=? AND state='queued' AND EXISTS(SELECT 1 FROM tasks WHERE job=? AND engine=? AND state='running')""",
                    (now,job,engine,rnd,site,job,engine)).rowcount
        if changed:
            lifecycle(con,job,engine,rnd,handle,"start",site,"工具开始处理，等待判定回调",now)

def record(job,engine,rnd,handle,status,site="",url="",reason="",raw="",code=None,seconds=None,score=None):
    """Only distinct per-site outcomes count. Notes and association evidence stay in the timeline."""
    if status not in (*VERDICTS,"note","clue","output"):
        raise ValueError("Unknown event status")
    now = time.time()
    with connect() as con:
        con.execute("BEGIN IMMEDIATE")
        row = con.execute("SELECT state,round FROM tasks WHERE job=? AND engine=?", (job,engine)).fetchone()
        if not row or row["state"] != "running" or rnd != row["round"]:
            return
        count = con.execute("""INSERT OR IGNORE INTO events(job,engine,round,handle,status,site,url,reason,raw,code,seconds,score,at)
                     VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (job,engine,rnd,handle,status,str(site)[:180],web_url(url),str(reason or "")[:3000],
                     str(raw or "")[:160],code,seconds,score,now)).rowcount
        if count and status in VERDICTS:
            con.execute("DELETE FROM pending WHERE job=? AND engine=? AND round=? AND site=?",(job,engine,rnd,site))
            con.execute(f"""UPDATE tasks SET done=done+1,round_done=round_done+1,{status}={status}+1,
                           last_site=?,last_at=? WHERE job=? AND engine=?""", (site,now,job,engine))

def finish(job,engine,success,reason=""):
    with connect() as con:
        con.execute("BEGIN IMMEDIATE")
        row = con.execute("SELECT state,done,total,round,handle FROM tasks WHERE job=? AND engine=?", (job,engine)).fetchone()
        if not row or row["state"] not in ("running","stopping"):
            return
        if row["state"]=="stopping":
            state, msg = "cancelled","已停止，已有记录已保存"
        elif not success:
            state, msg = "failed", reason or "工具异常退出"
        elif row["done"] != row["total"]:
            state, msg = "failed","部分站点没有回报，已保留收到的结果"
        else:
            state, msg = "done", reason or "查询完成"
        con.execute("UPDATE tasks SET state=?,phase=?,ended=? WHERE job=? AND engine=?", (state,msg,time.time(),job,engine))
        lifecycle(con,job,engine,row["round"],row["handle"],"note","",msg)
        con.execute("DELETE FROM pending WHERE job=? AND engine=?",(job,engine))

def stop(job,engine=None):
    with connect() as con:
        con.execute("BEGIN IMMEDIATE")
        for r in con.execute("SELECT * FROM tasks WHERE job=? AND (? IS NULL OR engine=?) AND state IN ('running','queued')",(job,engine,engine)):
            lifecycle(con,job,r["engine"],r["round"],r["handle"],"note","","用户请求停止")
        con.execute("""UPDATE tasks SET state=CASE state WHEN 'queued' THEN 'cancelled' ELSE 'stopping' END,
                    phase=CASE state WHEN 'queued' THEN '已取消排队' ELSE '正在停止' END,
                    ended=CASE WHEN state='queued' THEN ? ELSE ended END
                    WHERE job=? AND (? IS NULL OR engine=?) AND state IN ('queued','running')""",
                    (time.time(),job,engine,engine))
        if not con.execute("SELECT 1 FROM tasks WHERE job=? AND state IN ('queued','running','stopping') LIMIT 1",(job,)).fetchone():
            con.execute("UPDATE jobs SET seed_state='cancelled',seed_note='已停止读取' WHERE id=? AND seed_state IN ('queued','resolving')",(job,))

def beat(engine,version,metrics=(None,None,None)):
    with connect() as con:
        con.execute("INSERT OR REPLACE INTO agents VALUES(?,?,?)", (engine,version,time.time()))
        con.execute("INSERT OR REPLACE INTO resources VALUES(?,?,?,?)", (engine,*metrics))

def recover(engine):
    with connect() as con:
        con.execute("BEGIN IMMEDIATE")
        for r in con.execute("SELECT * FROM tasks WHERE engine=? AND state IN ('running','stopping')",(engine,)):
            lifecycle(con,r["job"],engine,r["round"],r["handle"],"note","","容器重启，保留已收到的回执")
        con.execute("DELETE FROM pending WHERE engine=?",(engine,))
        con.execute("UPDATE tasks SET state=CASE state WHEN 'stopping' THEN 'cancelled' ELSE 'interrupted' END,phase='容器已重启，已有记录已保存',ended=? WHERE engine=? AND state IN ('running','stopping')",(time.time(),engine))
        if engine == "aliens":
            con.execute("UPDATE jobs SET seed_state='queued',seed_note='重新读取公开主页' WHERE seed_state='resolving'")

def job_snapshot(con,job):
    row=con.execute("SELECT * FROM jobs WHERE id=?", (job,)).fetchone()
    if row is None:
        raise KeyError(job)
    result=dict(row)
    result["seeds"]=json.loads(result["seeds"])
    opt=con.execute("SELECT value FROM settings WHERE job=?",(job,)).fetchone()
    result["options"]=json.loads(opt[0]) if opt else {}
    result["log_count"]=con.execute("SELECT COUNT(*) FROM events WHERE job=?",(job,)).fetchone()[0]
    result["tasks"]=[dict(t) for t in con.execute("SELECT * FROM tasks WHERE job=?", (job,))]
    batches={r["engine"]:dict(r) for r in con.execute("SELECT * FROM batches WHERE job=?",(job,))}
    sizes=dict(con.execute("SELECT engine,size FROM plans WHERE job=?",(job,)))
    pending=[dict(r) for r in con.execute("SELECT engine,site,state,at FROM pending WHERE job=? ORDER BY at,site",(job,))]
    for task in result["tasks"]:
        task["planned"]=max(task["total"],sizes.get(task["engine"],0))
        task["pending"]=[r for r in pending if r["engine"]==task["engine"]]
        item=batches.get(task["engine"])
        if item and task["round"]==item["round"]:
            task["batch"]={"first":item["first_site"],"last":item["last_site"],"sites":json.loads(item["names"])}
    return result

def job_info(job):
    with connect() as con:
        con.execute("BEGIN")
        return job_snapshot(con,job)

def agents():
    with connect() as con:
        return {r["engine"]:{"version":r["version"],"online":time.time()-r["at"]<12,"at":r["at"],
                "memory":r["memory"],"cap":r["cap"],"cpu":r["cpu"]}
                for r in con.execute("SELECT agents.*, memory,cap,cpu FROM agents LEFT JOIN resources USING(engine)")}

def activity(job):
    boundary=int(time.time())//10*10-290
    buckets=[0]*30
    with connect() as con:
        rows=con.execute("""SELECT CAST((at-?)/10 AS INTEGER) AS bucket, COUNT(*) AS n FROM events
                  WHERE job=? AND at>=? AND status IN ('found','maybe','miss','error','skip') GROUP BY bucket""",
                  (boundary,job,boundary))
        for row in rows:
            if 0<=row["bucket"]<30:
                buckets[row["bucket"]]=row["n"]
        rate=con.execute("""SELECT COUNT(*) FROM events WHERE job=? AND at>=? AND status IN ('found','maybe','miss','error','skip')""",
                         (job,time.time()-60)).fetchone()[0]
    return {"buckets":buckets,"rate":rate}

def history(before=None):
    with connect() as con:
        return [dict(r) for r in con.execute("""SELECT id,input,scope,created, coalesce(sum(done),0) AS done,coalesce(sum(found),0) AS found,
                     coalesce(sum(state IN ('queued','running','stopping')),0) AS active,count(engine) AS tools
                     FROM jobs LEFT JOIN tasks ON job=id WHERE (? IS NULL OR created<?) GROUP BY id ORDER BY created DESC LIMIT 40""",(before,before))]

def event_page(job, engine="",status="",query="",before=None,limit=45):
    clauses,values=["job=?"],[job]
    if engine:
        clauses.append("engine=?")
        values.append(engine)
    if status:
        clauses.append("status=?")
        values.append(status)
    if query:
        clauses.append("(instr(lower(site),lower(?))>0 OR instr(lower(url),lower(?))>0 OR instr(lower(handle),lower(?))>0 OR instr(lower(reason),lower(?))>0)")
        values.extend([query[:100]]*4)
    if before:
        clauses.append("id<?")
        values.append(before)
    with connect() as con:
        rows=[dict(r) for r in con.execute("SELECT * FROM events WHERE "+" AND ".join(clauses)+" ORDER BY id DESC LIMIT ?",(*values,limit+1))]
    return {"events":rows[:limit],"more":len(rows)>limit}
