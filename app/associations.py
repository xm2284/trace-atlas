"""Durable Aliens Eye profile signals and cross-alias groups. Groups are candidate links, never ownership."""
import json
import time
from pathlib import Path
import db

def remember(job,handle,row):
    site=str(row["site"])
    profile=((row.get("ai_analysis") or {}).get("signals") or {}).get("profile") or {}
    compact={k:str(profile.get(k) or "")[:limit] for k,limit in (("name",200),("bio",3000),("avatar",2000))}
    compact["name_from_profile"]=bool(profile.get("name_from_profile"))
    with db.connect() as con:
        con.execute("INSERT OR REPLACE INTO signals VALUES(?,?,?,?,?,?,?)",(job,handle,site,db.web_url(row.get("url")),
                    str(row["status"])[:30],json.dumps(compact,ensure_ascii=False),time.time()))

async def group(job):
    from aliens_eye import api
    variations={}
    with db.connect() as con:
        for row in con.execute("SELECT * FROM signals WHERE job=? AND status='Found'",(job,)):
            sites=variations.setdefault(row["handle"],{"sites":{}})["sites"]
            sites[row["site"]]={"status":"Found","url":row["url"],
                                "ai_analysis":{"signals":{"profile":json.loads(row["profile"])}}}
    total=sum(len(v["sites"]) for v in variations.values())
    groups=(await api.correlate({"variations":variations},timeout=5)).get("clusters",[]) if total>1 else []
    # Persist only the evidence for linking public profiles; omit image hashes and unrelated profile metadata.
    output=[]
    for cluster in groups:
        members=[{"site":str(m.get("site",""))[:180],"handle":str(m.get("variation",""))[:64],
                  "url":db.web_url(m.get("url"))} for m in cluster.get("members",[]) if db.web_url(m.get("url"))]
        if len(members)>1:
            output.append({"members":members,"reasons":[str(x)[:600] for x in cluster.get("reasons",[])][:30]})
    with db.connect() as con:
        con.execute("INSERT OR REPLACE INTO correlations VALUES(?,?,?)",(job,json.dumps(output,ensure_ascii=False),time.time()))
    return total,output

async def restore(job,catalog):
    """Read only earlier Found results lacking saved profile signals (for upgrades or interrupted writes)."""
    import logging
    import tempfile
    from aliens_eye.core.analyzer import FeatureExtractor
    from aliens_eye.core.config import ScannerConfig
    from aliens_eye.core.detector import Detector
    from aliens_eye.core.fingerprints import FingerprintStore
    from aliens_eye.core.scanner import UsernameScanner
    from rich.console import Console
    with db.connect() as con:
        missing=list(con.execute("""SELECT DISTINCT e.handle,e.site FROM events e LEFT JOIN signals s
            ON s.job=e.job AND s.handle=e.handle AND s.site=e.site
            WHERE e.job=? AND e.engine='aliens' AND e.status='found' AND s.site IS NULL""",(job,)))
    work={}
    for handle,site in missing:
        if site in catalog:
            work.setdefault(handle,[]).append(site)
    if work:
        log=logging.getLogger("panel.associations")
        model=Detector()
        model.load_model(log)
        with tempfile.TemporaryDirectory() as tmp:
            cfg=ScannerConfig(concurrent=8,timeout=10,retries=0,output_dir=Path(tmp),fingerprints_path=Path(tmp)/"fingerprints.json")
            fingerprints=FingerprintStore(cfg.fingerprints_path,cfg.max_fingerprints_per_label)
            for handle,sites in work.items():
                with db.connect() as con:
                    r=con.execute("SELECT MAX(round) FROM events WHERE job=? AND engine='aliens' AND handle=?",(job,handle)).fetchone()[0] or 0
                    db.lifecycle(con,job,"aliens",r,handle,"note","","补充读取旧版命中记录的关联字段 · "+"、".join(sites))
                scanner=UsernameScanner(sites_data=catalog.subset(sites),config=cfg,extractor=FeatureExtractor(),detector=model,
                    fingerprints=fingerprints,logger=log,on_result=lambda name,row:remember(job,name,row),console=Console(quiet=True))
                for row in await scanner.scan_all_sites(handle):
                    remember(job,handle,row)
    return await group(job)

