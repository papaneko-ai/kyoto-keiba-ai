"""Original discovery and per-family failure isolation across incomplete metadata."""
import copy,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from diagnostics import kyoto_final_odds_runtime as final
from diagnostics import kyoto_sale_report_union as sale
from diagnostics.kyoto_meeting_condition_union import combine
from diagnostics.kyoto_meeting_postrace_union import match_rosters
from tests.test_kyoto_final_odds_runtime import run,source,KEY,DAY
from tests.test_kyoto_meeting_condition_union import COV,DAY as CDAY,source as condition_source
from tests.test_kyoto_meeting_postrace_union import COVERAGE,NAMES
from tests.test_impl50_sale_report_union import run as sale_run,DAY as SDAY

class Progressive(unittest.TestCase):
    def test_parent_trigger_replayed_before_list_and_partial_page_before_failure(self):
        events=[];trigger=run(21,final.PARENT);prior=run(22,final.PARENT)
        def get(p):
            if p=="actions/runs/21":return trigger
            if "workflows/"+final.PARENT+"/runs?" in p:
                if "&page=2" in p:events.append("late_index");raise TimeoutError()
                events.append("page1");return {"total_count":101,"workflow_runs":[prior]+[{}]*99}
            if "workflows/"+final.GENERIC_PARENT+"/runs?" in p:return {"total_count":0,"workflow_runs":[]}
            raise AssertionError(p)
        def open_archive(root,day,rid,workflow,key,**kw):
            events.append("open"+str(rid));return root,{"run_id":rid}
        def reopen(path,*a,**kw):
            item=source(1);return {"r01_result.html":(item["raw"],item["meta"])},{},[]
        with tempfile.TemporaryDirectory() as tmp,patch.object(final,"open_archive",side_effect=open_archive),patch.object(final,"reopen_navigation",side_effect=reopen):
            selected,seeds,errors=final.parent_results(Path(tmp),DAY,21,KEY,get=get)
        self.assertEqual(events,["open21","page1","open22","late_index"])
        self.assertEqual(set(seeds),{(21,1),(22,1)});self.assertIn(1,selected)
        self.assertTrue(errors)
    def test_final_replay_retains_early_archive_before_later_index_timeout(self):
        events=[];rr=run(31,final.WORKFLOW);selected={1:source(1)};seeds={(21,1):selected[1]}
        def get(p):
            if "workflows/"+final.WORKFLOW+"/runs?" in p:
                if "&page=2" in p:events.append("late_index");raise TimeoutError()
                events.append("page1");return {"total_count":101,"workflow_runs":[rr]+[{}]*99}
            if "workflows/"+final.GENERIC_FINAL+"/runs?" in p:return {"total_count":0,"workflow_runs":[]}
            raise AssertionError(p)
        def open_archive(root,day,rid,workflow,key,**kw):
            events.append("open");root.mkdir()
            report={"schema":final.SCHEMA,"day":DAY,"races":{str(n):{} for n in final.RACES}}
            report["races"]["1"]["parent"]=selected[1]["source"]
            import json
            (root/"receipt.json").write_text(json.dumps(report))
            (root/final.flat(1,"receipt.json")).write_text("{}")
            return root,{"run_id":rid}
        with tempfile.TemporaryDirectory() as tmp,patch.object(final,"open_archive",side_effect=open_archive),patch.object(final,"replay_race",return_value={"quinella":{"matrix_sha256":"a"*64}}):
            found,errors=final.previous_markets(Path(tmp),DAY,"0",KEY,selected,seeds,get=get)
        self.assertEqual(events,["page1","open","late_index"]);self.assertIn((1,"quinella"),found);self.assertTrue(errors)
    def test_parent_index_malformed_timestamp_is_local(self):
        rr=run(21,final.PARENT);bad={**run(22,final.PARENT),"created_at":"2026-11-28Tbad"}
        e=[]
        rows=final.exact_runs(DAY,final.PARENT,get=lambda p:{"total_count":2,"workflow_runs":[bad,rr]},errors=e)
        self.assertEqual([r["id"] for r in rows],[21])
    def test_report_original_reopened_before_later_index_and_bad_sibling(self):
        events=[]
        def get(p):
            if "&page=2" in p:events.append("late_index");raise TimeoutError()
            events.append("page1");return {"total_count":101,"workflow_runs":[{**sale_run(42),"head_repository":None},sale_run(41)]+[{}]*98}
        def open_one(r,*a):
            events.append("open"+str(r["id"]))
            return {"run_id":r["id"],"artifact_id":99,"replay":{"races":{} }}
        with patch.object(sale,"open_one",side_effect=open_one):
            out=sale.build(SDAY,repo=sale.REPO,key=KEY,get=get,fetch_zip=None)
        self.assertEqual(events,["page1","open41","late_index"])
        self.assertEqual(len(out["sources"]),1);self.assertFalse(out["report_index_complete"])
    def test_bad_condition_sources_and_fields_are_local(self):
        invalid=condition_source(1,"cushion");invalid["run_id"]="garbage"
        good=condition_source(2,"moisture");good["observation"]["observations"].insert(0,{"measurement_utc":"2027-01-03T22:00:00Z","fields":None})
        good["observation"]["observations"].append({"measurement_utc":"2027-01-03T22:00:00Z","fields":{"cushion_value":"7","turf_moisture_finish_pct":True}})
        out=combine(CDAY,COV,[None,invalid,good,condition_source(3,"cushion")])
        self.assertEqual(len(out["errors"]),2)
        self.assertEqual(out["prestart_counts"]["turf_moisture_finish_pct"],2)
        self.assertEqual(out["prestart_counts"]["cushion_value"],2)
    def test_invalid_roster_candidate_does_not_veto_valid_sibling(self):
        roster,starts=match_rosters(COVERAGE,{1:[object(),NAMES]})
        self.assertEqual(roster[1],NAMES);self.assertIn(1,starts)

if __name__=="__main__":unittest.main()
