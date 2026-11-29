"""Incremental tests for the shared family recovery connections."""
import json,shutil,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from diagnostics.kyoto_meeting_source_index import preferred_artifact_pages,GENERIC,CONDITION
from diagnostics.kyoto_meeting_handoff import gather
from diagnostics.kyoto_nov15_encrypted_evidence import encrypt_evidence
from diagnostics.kyoto_postrace_observation_ledger import build
from diagnostics.kyoto_meeting_postrace_union import build as union
from tests.test_kyoto_meeting_handoff import DAY,REPO,KEY,inputs
from tests.test_kyoto_meeting_source_index import row
from tests.test_kyoto_meeting_postrace_union import COVERAGE,NAMES

class GroupedRecovery(unittest.TestCase):
    def test_preferred_indexes_read_condition_and_core_before_unrelated_inventory(self):
        events=[];errors=[]
        condition=row(202,day=DAY,path=".github/workflows/"+CONDITION,
            display_title="kyoto-condition:"+DAY+":utc-0015")
        core=row(101,"PC",day=DAY)
        def api(path):
            events.append(path)
            if "/workflows/" in path:
                rows=[condition] if CONDITION in path else [core] if GENERIC in path else []
                return {"total_count":len(rows),"workflow_runs":rows}
            rid=int(path.split("/actions/runs/")[1].split("/")[0])
            lanes=("moisture","cushion") if rid==202 else ("pc",)
            return {"total_count":len(lanes),"artifacts":[{"id":rid*10+i,"name":f"kyoto-{lane}-{rid}-{DAY}","expired":False} for i,lane in enumerate(lanes)]}
        pages=list(preferred_artifact_pages(DAY,REPO,api,errors))
        self.assertEqual([len(x) for x in pages],[2,1])
        self.assertEqual(errors,[])
        self.assertIn("/actions/runs/202/artifacts",events[1])
        self.assertFalse(any("/actions/artifacts?" in x for x in events))
    def test_core_original_retained_when_other_indexes_fail_and_fallback_repeats(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);raw=inputs(root/"fixture",DAY)
            (raw/"receipt.json").write_text(json.dumps({"day":DAY,"channel":"PC"}))
            enc=root/"sealed";encrypt_evidence(raw,enc,key_hex=KEY,repo=REPO,run_id="101",day=DAY)
            art={"id":10,"name":"kyoto-pc-101-"+DAY,"expired":False,"workflow_run":{"id":101}}
            core=row(101,"PC",day=DAY);events=[]
            def api(path):
                if "/workflows/" in path:
                    if CONDITION in path:raise TimeoutError("condition")
                    rows=[core] if GENERIC in path else []
                    return {"total_count":len(rows),"workflow_runs":rows}
                if "/runs/101/artifacts" in path:return {"total_count":1,"artifacts":[art]}
                if path.endswith("/runs/101"):return core
                if "/actions/artifacts?" in path:
                    events.append("fallback");return {"total_count":1,"artifacts":[art]}
                raise ValueError(path)
            def download(rid,name,target):
                events.append("original")
                for f in enc.iterdir():shutil.copyfile(f,target/f.name)
            report=gather(DAY,repo=REPO,key=KEY,api=api,download=download,prefer_producer_indexes=True)
            self.assertEqual(events,["original","fallback"])
            self.assertEqual(report["day_source_coverage"]["totals"]["racecards"],12)
            self.assertEqual(len(report["archive_receipts"]),1)
            self.assertFalse(report["all_run_metadata_screened"])
    def test_reuse_postrace_ledger_with_authenticated_generic_archive_and_late_correction(self):
        day="20270104"
        ref={"run_id":201,"artifact_id":301,"workflow_head_sha":"a"*40,"archive_sha256":"b"*64}
        observation={"state":"OBSERVED_NOT_EXPLICIT_FINAL","run_id":"201","sha256":"c"*64,"utc":"2027-01-05T01:00:00Z","value_digest":"d"*64,"correction":True}
        item={"state":"UNESTABLISHED","observations":[observation]}
        chains={"schema":"kyoto_postrace_item_chains.v1","day":day,"settlement_authorized":False,"races":{"1":{"official_result":item}}}
        evidence=[{"run_id":201,"recomputed_races":1}]
        rev={"item_chains":chains,"run_evidence":evidence,"prior_artifact_index_complete":True}
        with patch("diagnostics.kyoto_meeting_postrace_union.parent_results",side_effect=lambda *a,**k:(k["opened"].append((201,Path("unused"),ref)) or ({},{},[]))),patch("diagnostics.kyoto_meeting_postrace_union.replay_history",return_value=rev),patch("diagnostics.kyoto_meeting_postrace_union.previous_markets",return_value=({},[])),patch("diagnostics.kyoto_meeting_postrace_union.include_postrace",return_value=COVERAGE):
            _,out=union(day,COVERAGE,{1:[NAMES]},repo=REPO,key=KEY,get=None,fetch_zip=None)
        ledger=out["postrace_observation_ledger"]
        self.assertEqual(ledger["counts"]["official_result"]["observed"],1)
        self.assertEqual(ledger["counts"]["official_result"]["published_or_explicit_chain"],0)
        self.assertEqual(ledger["races"]["1"]["official_result"]["observations"][0]["archive_sha256"],"b"*64)
        self.assertFalse(ledger["settlement_authorized"])
        status={"item_chains":chains,"history_evidence":evidence,"history_index_complete":True}
        self.assertEqual(build({"day":day,"postrace_isolated_replay":status},authenticated_refs=[{**ref,"run_id":999}])["counts"]["official_result"]["observed"],0)
        self.assertEqual(build({"day":day,"postrace_isolated_replay":status},authenticated_refs=[ref,{**ref,"artifact_id":999}])["counts"]["official_result"]["observed"],0)
if __name__=="__main__":unittest.main()
