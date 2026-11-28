"""Contact receipts, cross-site author attribution, source provenance and private exports."""
import base64
import json
import sys
import tempfile
import unittest
from email.message import EmailMessage
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"app"))
import author_sources as src
import db
import export_report
import footprints as fp
import personal
import portable
import summary_ai
import engines

class PersonalTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.previous=db.DATA
        db.DATA=Path(self.tmp.name)
        db.init()
        self.qq="901234567"
        self.address=self.qq+"@qq.com"
        self.phone="13900001234"
        self.owner="https://github.com/orbit-notes"
        self.bili="https://space.bilibili.com/12345"
        self.source=self.owner+"/blob/main/README.md"
        self.inputs=[{"kind":"qq","value":self.qq,"derive_email":True},{"kind":"phone","value":"+86 139-0000-1234"}]
        self.job=db.new_job({"input":"orbit-notes","scope":"site","site":"GitHub","owner":self.owner,"contacts":self.inputs})
    def tearDown(self):
        db.DATA=self.previous
        self.tmp.cleanup()
    def eml(self,subject="Registration complete",to=None,delivery=None,text="Account created.",html=False):
        msg=EmailMessage()
        msg["From"]="Orbit <account@notifications.example.org>"
        msg["To"]=to or self.address
        msg["Subject"]=subject
        msg["Date"]="Wed, 12 Nov 2025 12:01:00 +0800"
        msg["Message-ID"]="<fake-fixture@notifications.example.org>"
        if delivery:
            msg["Delivered-To"]=delivery
        msg.set_content(text,subtype="html" if html else "plain")
        return {"eml":base64.b64encode(msg.as_bytes()).decode()}
    def test_typed_contacts_never_reach_username_queue_or_public_exports(self):
        self.assertEqual(db.job_info(self.job)["seeds"],["orbit-notes"])
        self.assertEqual(len(personal.private_rows(self.job)),3)
        r=fp.report(self.job)
        out=json.dumps([r,db.job_info(self.job),export_report.graph(r),db.event_page(self.job),summary_ai.packet(r)],ensure_ascii=False)+portable.html(r,db.job_info(self.job))+export_report.markdown(r)
        for value in (self.qq,self.phone,self.address):
            self.assertNotIn(value,out)
        self.assertIn("••••",out)
        self.assertEqual(next(c for c in r["private"]["contacts"] if c["kind"]=="email")["origin"],"derived")
        personal.update(self.job,{"contacts":[{"kind":"email","value":self.address}]})
        self.assertEqual(next(c for c in fp.report(self.job)["private"]["contacts"] if c["kind"]=="email")["origin"],"provided")
        with self.assertRaises(ValueError):
            db.new_job({"input":self.phone})
        personal_only=db.new_job({"contacts":self.inputs})
        self.assertFalse(db.job_info(personal_only)["tasks"])
        self.assertEqual(db.job_info(personal_only)["seeds"],[])
        self.assertIn(personal_only,[r["id"] for r in db.history()])
    def test_contact_in_author_field_cannot_expand_as_username_even_after_resume(self):
        db.claim("aliens")
        rep=engines.Reporter(self.job,"aliens","orbit-notes",["Example"],origin=self.owner)
        rep.clue("Example","https://example.org/public","公开字段",self.qq,source_url=self.owner)
        rep.clue("Example","https://example.org/"+self.phone,"公开字段",self.phone,source_url=self.owner)
        self.assertFalse(rep.next_handles)
        self.assertNotIn(self.qq,str(db.event_page(self.job)))
        self.assertNotIn(self.phone,str(db.event_page(self.job)))
    def test_mail_recipient_delivery_dedup_and_sensitive_body(self):
        payload=self.eml(text="Your account has been created. Internal text 723491",html=True)
        self.assertEqual(personal.import_mail(self.job,payload)["category"],"registered")
        self.assertEqual(personal.import_mail(self.job,payload)["saved"],0)
        skip=personal.import_mail(self.job,self.eml(delivery="other@example.org"))
        self.assertEqual(skip["saved"],0)
        for subject in ("Password reset","Registration verification code","欢迎订阅","每日优惠券","Fwd: Registration complete"):
            self.assertEqual(personal.import_mail(self.job,self.eml(subject=subject))["saved"],0)
        result=fp.report(self.job)
        self.assertEqual(len(result["private"]["registrations"]),1)
        self.assertEqual(result["private"]["registrations"][0]["service"],"notifications.example.org")
        self.assertNotIn("723491",json.dumps(result))
        for payload in ({"eml":"@"},{"eml":"a"*(personal.MAIL_LIMIT*2)}):
            with self.assertRaises(ValueError):
                personal.import_mail(self.job,payload)
    def test_activation_without_completed_registration_and_deletion(self):
        res=personal.import_mail(self.job,self.eml(subject="Verify your email",text="Click to activate your account."))
        self.assertEqual(res["category"],"activation")
        receipt=fp.report(self.job)["private"]["registrations"][0]
        personal.update(self.job,{"remove":receipt["contact"]})
        self.assertFalse(fp.report(self.job)["private"]["registrations"])
    def test_official_receipt_and_graph_reference_integrity(self):
        c=next(c for c in fp.report(self.job)["private"]["contacts"] if c["kind"]=="phone")
        for count in (2,0):
            personal.official_receipt(self.job,{"service":"测试平台","count":count,"contact":c["id"],"date":"2025-04-20"})
        r=fp.report(self.job)
        self.assertEqual(len(r["private"]["registrations"]),1)
        self.assertIn("0 个账号",r["private"]["registrations"][0]["detail"])
        graph=export_report.graph(r)
        ids={n["id"] for n in graph["nodes"]}
        self.assertTrue(all(e["source"] in ids and e["target"] in ids for e in graph["edges"]))
        self.assertIn("官方回执",portable.html(r,db.job_info(self.job)))
    def test_author_mirror_contacts_and_user_control_over_attribution(self):
        contacts=personal.private_rows(self.job)
        good=f"## 作者\n- GitHub {self.owner}\n- 我的主页 {self.bili}\n- QQ：{self.qq}\n## 项目镜像\n- Gitee 镜像 https://gitee.com/orbit-notes/orbit-repo\n## 参考教程\n- {self.bili}777\n- 群号 {self.qq}\n"
        src.scan_text(self.job,self.owner,self.source,good,contacts,"orbit-repo")
        r=fp.report(self.job)
        self.assertEqual(r["counts"]["linked"],2)
        self.assertEqual(r["counts"]["owned"],1)
        qq=next(c for c in r["private"]["contacts"] if c["kind"]=="qq")
        self.assertEqual({c["state"] for c in qq["checks"]},{"group","matched"})
        self.assertNotIn(self.qq,json.dumps(r))
        fp.evidence(self.job,self.bili,"video","https://example.org/video","算法讲解",source=self.source)
        self.assertEqual(fp.report(self.job)["counts"]["video"],1)
        fp.review(self.job,self.bili,"excluded")
        self.assertNotIn("video",fp.report(self.job)["counts"])
        fp.review(self.job,self.owner,"excluded")
        r=fp.report(self.job)
        self.assertEqual(r["counts"]["linked"],0)
        self.assertFalse(next(c for c in r["private"]["contacts"] if c["kind"]=="qq")["checks"])
    def test_author_and_group_collisions_and_source_refresh(self):
        rows=personal.private_rows(self.job)
        src.scan_text(self.job,self.owner,self.source,f"## 作者\nGitHub https://github.com/another\nB站 {self.bili}\nQQ群 {self.qq}\n",rows)
        self.assertFalse(fp.report(self.job)["counts"]["linked"])
        src.scan_text(self.job,self.owner,self.source,"## 作者\n其他信息",rows)
        self.assertFalse(next(c for c in fp.report(self.job)["private"]["contacts"] if c["kind"]=="qq")["checks"])
    def test_individual_video_and_collection_verify_uid_and_item_identity(self):
        src.linked(self.job,self.owner,self.bili,self.source,"author","作者链接")
        bvid="BV1234567890"
        def ep(code,mid,aid=42):
            return {"aid":42,"bvid":code,"arc":{"aid":aid,"author":{"mid":mid},"title":"公开视频 "+code,"pubdate":1700000000}}
        payload={"code":0,"data":{"bvid":bvid,"title":"课程讲解","owner":{"mid":12345},"pubdate":1700000000,
                 "ugc_season":{"mid":12345,"sections":[{"episodes":[ep("BVabcdefghij",12345),ep("BV0123456789",77777),ep("BVABCDEFGHIJ",12345,44)]}]}}}
        with patch.object(src,"read_public",return_value=payload):
            result=fp.video_links(self.job,{"urls":["https://www.bilibili.com/video/"+bvid]})
            self.assertEqual((result["verified"],result["season_verified"]),(1,1))
            self.assertEqual(fp.report(self.job)["counts"]["video"],2)
            payload["data"]["owner"]["mid"]=9999
            self.assertEqual(fp.video_links(self.job,{"urls":["https://www.bilibili.com/video/"+bvid]})["other"],1)
    def test_ai_cannot_receive_raw_contact_numbers_or_private_receipts(self):
        fp.evidence(self.job,self.owner,"project",self.owner+"/notes","工具 "+self.qq,"联系 "+self.phone+" "+self.address)
        personal.import_mail(self.job,self.eml())
        packet=json.dumps(summary_ai.packet(fp.report(self.job)),ensure_ascii=False)
        for prohibited in (self.qq,self.phone,self.address,"••","notifications.example.org"):
            self.assertNotIn(prohibited,packet)
    def test_collection_ownership_alone_cannot_attribute_bystander_video(self):
        catalog={"code":0,"data":{"items_lists":{"seasons_list":[{"meta":{"mid":12345},"archives":[
                 {"bvid":"BV1234567890"},{"bvid":"BVabcdefghij"}]},{"meta":{"mid":99999},"archives":[{"bvid":"BV0123456789"}]}]}}}
        def get(url):
            if "seasons_series_list" in url:
                return catalog
            code=url.split("=")[-1]
            self.assertNotEqual(code,"BV0123456789")
            return {"code":0,"data":{"bvid":code,"owner":{"mid":12345 if code=="BV1234567890" else 99999},
                         "title":"公开记录","copyright":2,"pubdate":1700000000}}
        src.linked(self.job,self.owner,self.bili,self.source,"author","作者链接")
        with patch.object(src,"read_public",side_effect=get):
            msg=src.public_collections(self.job,self.bili,[],set())
        self.assertIn("其他作者 1",msg)
        r=fp.report(self.job)
        self.assertEqual(r["counts"]["video"],1)
        self.assertIn("平台标记转载",r["evidence"][0]["tags"])
        self.assertTrue(any(row["anchor"]==self.bili for row in r["source_reads"]))
    def test_cache_needs_a_local_attribution_and_original_public_source(self):
        other=db.new_job({"input":"unrelated"})
        for idx,source in enumerate(("https://api.bilibili.com/x/web-interface/view?bvid=BV1234567890","https://example.org/user-note")):
            fp.evidence(other,self.bili,"video","https://www.bilibili.com/video/"+str(idx),"示例视频",source=source)
        self.assertEqual(src.reuse_verified_videos(self.job,self.bili),0)
        src.linked(self.job,self.owner,self.bili,self.source,"author","作者栏")
        self.assertEqual(src.reuse_verified_videos(self.job,self.bili),1)
        self.assertEqual(src.reuse_verified_videos(self.job,self.bili),0)
        fp.review(self.job,self.bili,"excluded")
        self.assertFalse(any(e["kind"]=="video" for e in fp.report(self.job)["evidence"]))
    def test_temporary_api_failure_preserves_dated_verified_result(self):
        url="https://gitee.com/orbit-notes"
        fp.audit(self.job,url,"exists","精确 ID",url)
        verified=next(a for a in fp.report(self.job)["accounts"] if a["url"]==url)["check"]
        fp.audit(self.job,url,"unavailable","临时访问失败",url)
        report=fp.report(self.job)
        self.assertEqual(verified,next(a for a in report["accounts"] if a["url"]==url)["check"])
        self.assertTrue(any(s["state"]=="unavailable" for s in report["source_reads"]))
    def test_qzone_shell_cannot_verify_identity_or_make_account(self):
        item=next(c for c in personal.private_rows(self.job) if c["kind"]=="qq")
        generic="<title>QQ空间</title><div>正在加载</div>"
        with patch.object(fp,"api",return_value=("https://user.qzone.qq.com/",generic)),patch.object(src,"read_public",return_value=("https://qzone.qq.com/","入口")):
            src.qzone(self.job,item)
        r=fp.report(self.job)
        self.assertEqual(next(c for c in r["private"]["contacts"] if c["kind"]=="qq")["checks"][0]["state"],"wall")
        self.assertFalse(r["counts"]["linked"])
