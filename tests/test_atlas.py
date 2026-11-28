"""Regressions for old jobs, public evidence boundaries and live progress."""
import asyncio
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"app"))
import db
import footprints as fp
import summary_ai as ai
import engines
import export_report
import portable
import associations
from catalog import select_sites

class AtlasTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.previous=db.DATA
        db.DATA=Path(self.tmp.name)
        db.init()
        self.owner="https://github.com/fictional-example"
        self.job=db.new_job({"input":"fictional-example","aliases":["小星","FICTIONAL-EXAMPLE"],"owner":self.owner,"scope":"china"})
    def tearDown(self):
        db.DATA=self.previous
        self.tmp.cleanup()
    def scan(self):
        db.claim("aliens")
        r=engines.Reporter(self.job,"aliens","fictional-example",["One","Two"])
        r.dispatch(["One","Two"])
        return r
    def test_queued_processing_then_callback_and_terminal_cleanup(self):
        r=self.scan()
        r.start("One");r.start("One")
        a=db.job_info(self.job)["tasks"][0]
        self.assertEqual({v["site"]:v["state"] for v in a["pending"]},{"One":"checking","Two":"queued"})
        r.site("One","found",url=self.owner)
        self.assertEqual([v["site"] for v in db.job_info(self.job)["tasks"][0]["pending"]],["Two"])
        db.recover("aliens")
        self.assertFalse(db.job_info(self.job)["tasks"][0]["pending"])
        self.assertEqual(len(db.event_page(self.job,status="start")["events"]),1)
        self.assertEqual(len(db.event_page(self.job,status="dispatch")["events"]),2)
    def test_migrated_rows_without_metadata_and_stable_cursor(self):
        with db.connect() as con:
            con.execute("DELETE FROM settings WHERE job=?",(self.job,))
        db.init()
        self.assertEqual(db.job_info(self.job)["options"],{})
        r=self.scan()
        r.site("One","miss",reason="中文日志");r.site("Two","error")
        self.assertEqual(len(db.event_page(self.job,query="中文日志")["events"]),1)
        one=db.event_page(self.job,limit=1);two=db.event_page(self.job,before=one["events"][0]["id"],limit=1)
        self.assertTrue(one["more"]);self.assertLess(two["events"][0]["id"],one["events"][0]["id"])
    def test_chinese_platforms_resolved_by_domain_and_alias(self):
        catalog={"aliens-eye:zhihu":"https://www.zhihu.com/people/{}","regional":"https://example.cn/u/{}","gitee":"https://gitee.com/{}","Other":"https://zhihu.com.example.net/{}"}
        self.assertEqual(select_sites(catalog,"site","知乎"),["aliens-eye:zhihu"])
        self.assertEqual(select_sites(catalog,"china"),["aliens-eye:zhihu","regional","gitee"])
        self.assertEqual(select_sites(catalog,"site","gitee.com"),["gitee"])
        self.assertEqual(db.job_info(self.job)["seeds"],["fictional-example","小星"])
    def test_retry_targets_only_errors_and_observed_origin(self):
        r=self.scan();r.site("One","error");r.site("Two","miss")
        r.clue("One","https://example.org/new","本人披露","next",source_url=self.owner)
        evt=db.event_page(self.job,status="clue")["events"][0]
        child=db.new_job({"input":"next","origin":{"job":self.job,"event":evt["id"]}})
        self.assertEqual(db.job_info(child)["options"]["origin"]["job"],self.job)
        db.finish(self.job,"aliens",True);db.stop(self.job)
        ret=db.new_job({"input":"test","scope":"retry","retry_of":self.job})
        info=db.job_info(ret)
        self.assertEqual([t["engine"] for t in info["tasks"]],["aliens"])
        self.assertEqual(info["seeds"],["fictional-example"])
    def test_resume_skips_already_committed_verdicts_and_preserves_counts(self):
        r=self.scan()
        r.start("One");r.site("One","miss")
        db.recover("aliens")
        self.assertEqual(db.queue_resume(self.job,"aliens"),["aliens"])
        self.assertEqual(db.claim("aliens"),(self.job,"scan"))
        checkpoint=db.checkpoint(self.job,"aliens","fictional-example")
        self.assertEqual(checkpoint,(1,{"One"}))
        resumed=engines.Reporter(self.job,"aliens","fictional-example",["One","Two"],checkpoint=checkpoint)
        resumed.dispatch(["Two"])
        self.assertEqual(db.job_info(self.job)["tasks"][0]["batch"]["first"],2)
        resumed.start("Two");resumed.site("Two","found",url=self.owner)
        db.finish(self.job,"aliens",True)
        task=db.job_info(self.job)["tasks"][0]
        self.assertEqual((task["round"],task["done"],task["total"],task["state"]),(1,2,2,"done"))
    def test_ownership_dedup_unlink_and_safe_portable_report(self):
        r=self.scan()
        r.site("One","found",url="https://www.github.com/FICTIONAL-EXAMPLE/")
        other="https://example.org/maybe";r.site("Two","found",url=other)
        fp.evidence(self.job,other,"project",other,"Other candidate's campus software")
        fp.evidence(self.job,self.owner,"project",self.owner+"/tool","AI 校园软件","<script>alert(42)</script> AI 脚本")
        fp.evidence(self.job,self.owner,"fork",self.owner+"/fork","校园","自动化")
        r.clue("Two","https://example.org/link","网页提取","next",source_url=other)
        rep=fp.report(self.job)
        self.assertEqual(rep["counts"]["owned"],1);self.assertEqual(rep["counts"]["candidates"],1)
        self.assertEqual(len(rep["evidence"]),2);self.assertIn("AI 应用",rep["topics"])
        self.assertEqual(len(rep["topics"]["校园软件"]),1)
        self.assertFalse(rep["leads"][0]["owner_confirmed"]);self.assertEqual(rep["leads"][0]["origin"],other)
        self.assertTrue(any(x["kind"]=="主页披露的关联线索" for x in export_report.graph(rep)["edges"]))
        doc=portable.html(rep,db.job_info(self.job))
        self.assertNotIn("<script>alert(42)",doc);self.assertIn("&lt;script&gt;",doc)
        fp.review(self.job,other,"owned");self.assertEqual(len(fp.report(self.job)["evidence"]),3)
        fp.review(self.job,self.owner,"excluded");rep=fp.report(self.job)
        self.assertEqual(len(rep["evidence"]),1);self.assertNotIn("AI 应用",rep["topics"])
    def test_ai_limits_references_redacts_and_has_deterministic_fallback(self):
        fp.evidence(self.job,self.owner,"project",self.owner+"/p","AI 工具","联系 writer@example.org 或 https://example.org")
        fp.manual(self.job,{"title":"公开发言","url":"https://example.org/post","summary":"不向模型发送发言正文","kind":"post"})
        fp.manual(self.job,{"title":"本人自述","url":"https://example.org/school","kind":"school"})
        rep=fp.report(self.job);packet=ai.packet(rep)
        self.assertEqual(len(packet),2);self.assertNotIn("writer@",str(packet));self.assertNotIn("发言正文",str(packet))
        ids={x["id"] for x in packet};chosen=min(ids)
        with patch.object(ai,"choose_model",return_value="test"),patch.object(ai,"call",return_value={"choices":[{"message":{"content":json.dumps({"insights":[{"text":"项目介绍涉及 AI","evidence":[chosen,999999]}]})}}]}):
            result=ai.summarize(self.job)
        self.assertEqual(result["insights"][0]["evidence"],[chosen])
        fp.manual(self.job,{"title":"补充链接","url":"https://example.org/confirmed","kind":"link"})
        self.assertIsNone(fp.report(self.job)["ai"])
        with patch.dict(os.environ,{"PANEL_AI_BASE_URL":""}):
            with self.assertRaises(ValueError):ai.summarize(self.job)
        self.assertTrue(fp.report(self.job)["evidence"])
    def test_proven_authorship_not_repo_owner_and_bilibili_uid(self):
        async def fetch(url,**kwargs):
            if "comments/92" in url:
                return {"html":'{"user":{"login":"writer"}}',"status":200}
            if "issues/7" in url:
                return {"html":'{"user":{"login":"publisher"}}',"status":200}
            return {"html":'{"data":{"owner":{"mid":123456}}}',"status":200}
        for url,want in [("https://github.com/project-owner/repo/issues/7","publisher"),
                         ("https://github.com/project-owner/repo/issues/7#issuecomment-92","writer"),
                         ("https://www.bilibili.com/video/BV1234567890","123456")]:
            got=asyncio.run(engines.content_author(url,fetch));self.assertEqual(got[0],[want])
    def test_candidate_correlations_have_edges_but_cannot_create_owned_facts(self):
        r=self.scan()
        urls=["https://example.org/a","https://example.org/b"]
        for name,url in zip(("One","Two"),urls):
            r.site(name,"found",url=url)
            associations.remember(self.job,r.handle,{"site":name,"status":"Found","url":url,
                "ai_analysis":{"signals":{"profile":{"bio":"Example shared bio","name":"Example"}}}})
        groups=[{"members":[{"site":n,"url":u,"handle":r.handle} for n,u in zip(("One","Two"),urls)],"reasons":["public bio overlap"]}]
        with db.connect() as con:
            con.execute("INSERT INTO correlations VALUES(?,?,?)",(self.job,json.dumps(groups),1.0))
        rep=fp.report(self.job)
        self.assertEqual(rep["counts"]["owned"],1)
        self.assertFalse(rep["evidence"])
        self.assertEqual(next(a for a in rep["accounts"] if a["url"]==urls[0])["summary"],"Example shared bio")
        edges=export_report.graph(rep)["edges"]
        self.assertEqual(sum(e["target"]=="cluster:0" for e in edges),2)

if __name__=="__main__":
    unittest.main()

