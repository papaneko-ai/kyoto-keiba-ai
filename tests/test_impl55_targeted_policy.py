"""Dedicated handoff discovery, authenticated originals, legacy recovery."""
import copy,json,unittest
from pathlib import Path
from diagnostics.kyoto_impl30_nextday_adaptation import recover_signed_history,make
from tests.test_kyoto_impl30_nextday_adaptation import MeetingIndependentAdaptation,REPO,KEY,SHA

DAY="20270104";SOURCE="20261129"
WORKFLOW=".github/workflows/kyoto-meeting-handoff.yml"
def run(rid=101,source=SOURCE,**kw):
    row={"id":rid,"head_repository":{"full_name":REPO},"head_branch":"main","status":"completed",
         "conclusion":"failure","event":"workflow_dispatch","head_sha":SHA,"path":WORKFLOW,
         "name":"Kyoto generic meeting research handoff","display_title":f"kyoto-handoff:{source}:slot-1"}
    row.update(kw);return row
def artifact(rid=101,source=SOURCE,**kw):
    row={"id":rid+1000,"name":f"kyoto-handoff-{rid}-{source}","expired":False,"workflow_run":{"id":rid}}
    row.update(kw);return row

class TargetedPolicy(unittest.TestCase):
    def simulate(self,runs,artifacts,*,global_rows=(),tampered=(),fail_scoped=False,wrong_target=()):
        calls=[];downloads=[]
        def api(ep):
            calls.append(ep)
            if "/actions/workflows/" in ep:
                if fail_scoped:raise OSError("dedicated metadata unavailable")
                return {"total_count":len(runs),"workflow_runs":runs}
            if "/actions/runs/" in ep and "/artifacts?" in ep:
                rid=int(ep.split("/actions/runs/")[1].split("/")[0])
                rows=artifacts.get(rid,[])
                if isinstance(rows,Exception):raise rows
                return {"total_count":len(rows),"artifacts":rows}
            if "/actions/artifacts?" in ep:return {"total_count":len(global_rows),"artifacts":list(global_rows)}
            rid=int(ep.rsplit("/",1)[1]);return next((x for x in runs if x["id"]==rid),run(rid))
        def download(rid,name,tmp):
            downloads.append(rid)
            source=name.rsplit("-",1)[1]
            report=MeetingIndependentAdaptation.report(source,"20270105" if rid in wrong_target else DAY,paired=2)
            doc=make(report,repo=REPO,run_id=rid,collector_sha=SHA,key=KEY)
            if rid in tampered:doc["body"]["decision"]["mode"]="PROFILE_RECOVERY"
            root=Path(tmp);(root/"report.json").write_text(json.dumps(report));(root/"nextday_policy.json").write_text(json.dumps(doc))
        result=recover_signed_history(DAY,repo=REPO,collector_sha=SHA,key=KEY,api=api,download=download,deadline=118,monotonic=lambda:100)
        return result,calls,downloads
    def test_scoped_before_unrelated_inventory_and_failed_run_usable(self):
        result,calls,downloads=self.simulate([run()],{101:[artifact()]})
        self.assertEqual(result,("MARKET_OR_ROSTER_RECOVERY","AUTHENTICATED_MEETING_HANDOFF_101"))
        self.assertEqual(downloads,[101]);self.assertEqual(len(calls),2)
        self.assertIn("/actions/workflows/",calls[0]);self.assertIn("/actions/runs/101/artifacts?",calls[1])
    def test_incomplete_sibling_does_not_block_prior_valid_policy(self):
        rows=[run(105,"20261205"),run(104,"20261204",head_branch="other"),run(103,"20261203"),run(102,"20261202"),run()]
        result,calls,downloads=self.simulate(rows,{105:TimeoutError(),103:[artifact(103,"20261203")],102:[artifact(102,"20261202")],101:[artifact()]},tampered=(103,),wrong_target=(102,))
        self.assertEqual(result[1],"AUTHENTICATED_MEETING_HANDOFF_101")
        self.assertEqual(downloads,[103,102,101])
        self.assertFalse(any("/runs/104/" in x for x in calls))
    def test_legacy_fallback_when_scoped_index_unavailable(self):
        result,calls,downloads=self.simulate([run()],{},global_rows=[artifact()],fail_scoped=True)
        self.assertEqual(result[1],"AUTHENTICATED_MEETING_HANDOFF_101")
        self.assertEqual(downloads,[101]);self.assertIn("/actions/artifacts?",calls[1])
    def test_duplicate_and_wrong_run_binding_do_not_reenter_fallback(self):
        rows=[run(103,"20261203"),run(102,"20261202"),run()]
        a=artifact(103,"20261203")
        result,calls,downloads=self.simulate(rows,{103:[a,{**a,"id":9999}],102:[artifact(102,"20261202",workflow_run={"id":999})]},global_rows=[a,artifact(102,"20261202"),artifact()])
        self.assertEqual(result[1],"AUTHENTICATED_MEETING_HANDOFF_101");self.assertEqual(downloads,[101])
    def test_future_same_day_and_unrelated_workflow_are_not_producers(self):
        rows=[run(104,DAY),run(103,"20270105"),run(102,"20261202",path="other.yml"),run(101,display_title="workflow_dispatch")]
        result,calls,downloads=self.simulate(rows,{})
        self.assertEqual(result,("BASELINE","NO_AUTHENTICATED_TARGET_HANDOFF"));self.assertEqual(downloads,[])
        self.assertFalse(any("/actions/runs/" in x for x in calls))
    def test_malformed_run_metadata_is_local(self):
        rows=[run(103,"20261203",head_repository=None),run(102,"20261202",head_repository="unknown"),run()]
        result,calls,downloads=self.simulate(rows,{101:[artifact()]})
        self.assertEqual(result[1],"AUTHENTICATED_MEETING_HANDOFF_101")
        self.assertEqual(downloads,[101]);self.assertEqual(len(calls),2)
    def test_scoped_endpoint_binds_optional_metadata_and_exact_name(self):
        a=artifact();a.pop("workflow_run")
        result,_,downloads=self.simulate([run()],{101:[artifact(source="20261128"),a]})
        self.assertEqual(result[1],"AUTHENTICATED_MEETING_HANDOFF_101");self.assertEqual(downloads,[101])

if __name__=="__main__":unittest.main()
