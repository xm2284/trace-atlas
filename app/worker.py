"""One long-lived supervisor per engine; each scan runs in a cancellable child process."""
import asyncio
import importlib.metadata
import signal
import subprocess
import sys
import re
import threading
import time
import traceback
from pathlib import Path

import db

PACKAGES={"sherlock":"sherlock-project","aliens":"aliens-eye","maigret":"maigret"}
stopping=False

class Usage:
    def __init__(self):
        self.previous=None
    def sample(self):
        root=Path("/sys/fs/cgroup")
        try:
            memory=int((root/"memory.current").read_text().strip())
            limit=(root/"memory.max").read_text().strip()
            used=int(dict(line.split() for line in (root/"cpu.stat").read_text().splitlines())["usage_usec"])
            now=time.monotonic()
            percent=None
            if self.previous:
                last_time,last_used=self.previous
                percent=round(max(0,used-last_used)/1e6/max(.001,now-last_time)*100,1)
            self.previous=(now,used)
            return memory,(int(limit) if limit.isdigit() else None),percent
        except (OSError,ValueError,KeyError):
            return None,None,None

def signal_stop(*_):
    global stopping
    stopping=True

def is_active(job,engine,kind):
    with db.connect() as con:
        if kind=="seed":
            return con.execute("SELECT seed_state FROM jobs WHERE id=?",(job,)).fetchone()[0]=="resolving"
        return con.execute("SELECT state FROM tasks WHERE job=? AND engine=?",(job,engine)).fetchone()[0]=="running"

def child(engine,job,kind):
    from engines import run_scan, resolve_page
    try:
        info=db.job_info(job)
        if kind=="seed":
            handles, note=asyncio.run(resolve_page(info["input"],bool(info["follow"])))
            db.resolve(job,handles,note)
        else:
            note=asyncio.run(run_scan(engine,info))
            db.finish(job,engine,True,note)
    except Exception as exc:
        traceback.print_exc()
        note=f"{type(exc).__name__}: {exc}"[:500]
        if kind=="seed":
            db.resolve(job,[],note)
        else:
            db.finish(job,engine,False,note)
        return 1
    return 0

def collect_output(stream,job,engine):
    """Keep the scan child's emitted console lines with its job, including seed-stage errors."""
    with stream:
        for line in stream:
            line=re.sub(r"\x1b\[[0-9;?]*[A-Za-z]","",line).rstrip()
            if not line:
                continue
            line=re.sub(r"(?i)(bearer\s+|sk-)[A-Za-z0-9._-]+","[credential omitted]",line)
            with db.connect() as con:
                task=con.execute("SELECT round,handle FROM tasks WHERE job=? AND engine=?",(job,engine)).fetchone()
                db.lifecycle(con,job,engine,task["round"] if task else 0,task["handle"] if task else "",
                             "output","",line)

def supervise(engine):
    version=importlib.metadata.version(PACKAGES[engine])
    db.init()
    db.recover(engine)
    last_beat=0
    usage=Usage()
    print(f"{engine} {version} ready",flush=True)
    while not stopping:
        db.beat(engine,version,usage.sample())
        assignment=db.claim(engine)
        if not assignment:
            time.sleep(1)
            continue
        job,kind=assignment
        proc=subprocess.Popen([sys.executable,str(Path(__file__).resolve()),engine,job,kind],
                              stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,encoding="utf-8",errors="replace")
        reader=threading.Thread(target=collect_output,args=(proc.stdout,job,engine),daemon=True)
        reader.start()
        while proc.poll() is None:
            if time.monotonic()-last_beat>=2:
                db.beat(engine,version,usage.sample())
                last_beat=time.monotonic()
            if stopping or not is_active(job,engine,kind):
                proc.terminate()
                try:
                    proc.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()
                break
            time.sleep(.35)
        reader.join(timeout=3)
        if stopping:
            break  # boot recovery will mark an interrupted scan, retaining all committed rows
        if kind=="seed":
            db.resolve(job,[],"主页解析进程已退出，未取得可用网名")
        else:
            db.finish(job,engine,False,f"工具进程退出（代码 {proc.returncode}），已有记录已保存")
    with db.connect() as con:
        con.execute("DELETE FROM agents WHERE engine=?",(engine,))

if __name__=="__main__":
    if len(sys.argv)==4:
        raise SystemExit(child(*sys.argv[1:]))
    signal.signal(signal.SIGTERM,signal_stop)
    signal.signal(signal.SIGINT,signal_stop)
    supervise(sys.argv[1])
