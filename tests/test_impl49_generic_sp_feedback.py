"""Generic same-day SP feedback replay, independent of a fixed date list."""
import json,unittest
from datetime import datetime,timezone
from unittest.mock import patch
from diagnostics.kyoto_impl31_sp_gap_plan import get_plan,generic_recent_runs
from diagnostics.kyoto_impl31_handoff_budget import _worker
from tests.test_kyoto_impl31_sp_gap_plan import pc

REPO="papaneko-ai/kyoto-keiba-ai";DAY="20270104"
NOW=datetime(2027,1,4,1,10,tzinfo=timezone.utc)
def run(i,minute,status="completed",phase="daytime",day=DAY,branch="main",repo=REPO):
    return {"id":i,"head_repository":{"full_name":repo},"head_branch":branch,
        "path":".github/workflows/kyoto-meeting-source.yml","event":"workflow_dispatch",
        "display_title":f"kyoto-meeting:{day}:{phase}:slot-{i}",
        "created_at":f"2027-01-04T00:{minute:02d}:00Z","status":status}
def current():
    p=json.loads(json.dumps(pc()).replace("20261129",DAY).replace("2026-11-29","2027-01-04"))
    p["day_coverage_slot"]["run_id"]="43"
    return p
def prior(rid,comparable=True):
    return {"ciphertext_authenticated":True,"source_original_sha_utc_checked":True,"channel":"SP","day":DAY,
        "sp_gap_feedback":{"day":DAY,"run_id":str(rid),"mode":"GAP_FIRST","official_market_success_claimed":False,
            "causal_effect_proved":False,"window_seconds":180,
            "measured_targets":{"3":{"cutoff_utc":"2027-01-04T01:50:00+00:00" if comparable else "2027-01-04T02:00:00+00:00",
                                     "outcome":"NO_PAIR_WITHIN_WINDOW"}}}}
class GenericFeedback(unittest.TestCase):
    def test_recent_trusted_candidates_only_even_if_other_meetings_interleave(self):
        rows=[run(43,55,"in_progress"),run(42,50),run(41,40),run(44,59),
            run(45,49,phase="PC"),run(46,49,day="20270105"),
            run(47,49,branch="other"),run(48,49,repo="other/repo")]
        self.assertEqual(generic_recent_runs({"total_count":1000,"workflow_runs":rows},DAY,REPO,43),[42,41])
        self.assertEqual(generic_recent_runs({"workflow_runs":rows[1:]},DAY,REPO,43),[])
        self.assertEqual(generic_recent_runs({"workflow_runs":rows+[run(43,54)]},DAY,REPO,43),[])
    def test_noncomparable_latest_does_not_hide_earlier_feedback(self):
        calls=[]
        def invoke(task,end):
            calls.append((task,end))
            if task[0]=="plan-pc":return current()
            if task[0]=="generic-index":return {"workflow_runs":[run(43,55,"in_progress"),run(42,50),run(41,40)]}
            return prior(task[3],task[3]==41)
        plan=get_plan(DAY,REPO,43,deadline=340,clock=lambda:100,wall=lambda:NOW,invoke=invoke)
        self.assertEqual(plan["mode"],"START_FIRST")
        self.assertEqual(plan["previous_same_day_failed_targets"],[3])
        self.assertEqual([t[0][3] for t in calls if t[0][0]=="lane"],[42,41])
        self.assertTrue(all(end==112 for _,end in calls))
        self.assertEqual(sorted(plan["race_order"]),list(range(1,13)))
        self.assertFalse(plan["official_market_success_claimed"])
    def test_missing_or_forged_prior_cannot_veto_current_pc(self):
        for mutation in ("cipher","run","day","late","index"):
            def invoke(task,end):
                if task[0]=="plan-pc":return current()
                if task[0]=="generic-index":
                    if mutation=="index":raise OSError("fixture")
                    return {"workflow_runs":[run(43,55,"in_progress"),run(42,50)]}
                value=prior(42,mutation!="late")
                if mutation=="cipher":value["ciphertext_authenticated"]=False
                if mutation=="run":value["sp_gap_feedback"]["run_id"]="41"
                if mutation=="day":value["day"]="20270105"
                return value
            plan=get_plan(DAY,REPO,43,deadline=340,clock=lambda:100,wall=lambda:NOW,invoke=invoke)
            self.assertEqual(plan["mode"],"GAP_FIRST")
            self.assertEqual(sorted(plan["race_order"]),list(range(1,13)))
    def test_worker_reads_only_generic_metadata(self):
        with patch("diagnostics.kyoto_impl25_c12_all_runs_handoff._gh",return_value={"workflow_runs":[]}) as gh:
            _worker("generic-index",DAY,REPO,0,"main")
            gh.assert_called_once_with("repos/"+REPO+"/actions/workflows/kyoto-meeting-source.yml/runs?branch=main&event=workflow_dispatch&per_page=100")
