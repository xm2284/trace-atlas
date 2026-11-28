"""Regressions that would otherwise inflate a live counter or damage partial results."""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"app"))
import db
from engines import Reporter

class ProgressTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.previous=db.DATA
        db.DATA=Path(self.tmp.name)
        db.init()
        self.job=db.new_job({"input":"panel-test","engines":["aliens","sherlock"],"scope":"all"})
        db.claim("aliens")
    def tearDown(self):
        db.DATA=self.previous
        self.tmp.cleanup()
    def test_distinct_site_rounds_and_metadata_do_not_inflate_counters(self):
        first=Reporter(self.job,"aliens","panel-test",["One","Two"])
        first.dispatch(["One","Two"])
        first.site("One","found")
        first.site("One","found")
        first.clue("One","https://example.org/profile","profile link","alias")
        first.site("Two","error")
        second=Reporter(self.job,"aliens","alias",["One"])
        second.dispatch(["One"])
        second.site("One","miss")
        first.site("Late response from round 1","error")
        db.finish(self.job,"aliens",True)
        a=next(t for t in db.job_info(self.job)["tasks"] if t["engine"]=="aliens")
        self.assertEqual((a["state"],a["done"],a["found"],a["miss"],a["error"],a["round_done"]),
                         ("done",3,1,1,1,1))
        self.assertEqual(a["batch"]["sites"],["One"])
        self.assertEqual(len(db.event_page(self.job,status="clue")["events"]),1)
    def test_single_cancel_preserves_partial_rows_and_other_worker(self):
        rep=Reporter(self.job,"aliens","panel-test",["One","Two"])
        rep.site("One","maybe")
        db.stop(self.job,"aliens")
        rep.site("Two","miss")
        db.finish(self.job,"aliens",True)
        self.assertEqual(db.claim("sherlock"),(self.job,"scan"))
        tasks={r["engine"]:r for r in db.job_info(self.job)["tasks"]}
        self.assertEqual((tasks["aliens"]["state"],tasks["aliens"]["done"]),("cancelled",1))
        self.assertEqual(tasks["sherlock"]["state"],"running")
    def test_restart_and_queue_cancellation(self):
        rep=Reporter(self.job,"aliens","panel-test",["One","Two"])
        rep.site("One","miss")
        db.recover("aliens")
        db.stop(self.job)
        tasks={r["engine"]:r for r in db.job_info(self.job)["tasks"]}
        self.assertEqual((tasks["aliens"]["state"],tasks["aliens"]["done"]),("interrupted",1))
        self.assertEqual(tasks["sherlock"]["state"],"cancelled")
    def test_missing_callbacks_do_not_show_completed(self):
        Reporter(self.job,"aliens","panel-test",["Missing"])
        db.finish(self.job,"aliens",True)
        self.assertEqual(db.job_info(self.job)["tasks"][0]["state"],"failed")
    def test_only_explicit_starting_profile_can_enqueue_other_names(self):
        rep=Reporter(self.job,"aliens","panel-test",[],origin="https://example.org/self")
        rep.clue("Other","https://example.org/other","external link","someone",source_url="https://example.org/namesake")
        rep.clue("Mine","https://example.org/mine","external link","own-alias",source_url="https://example.org/self/")
        self.assertEqual(list(rep.next_handles.values()),["own-alias"])
        self.assertEqual(len(db.event_page(self.job,status="clue")["events"]),2)

if __name__=="__main__":
    unittest.main()
