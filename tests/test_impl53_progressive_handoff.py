"""Verify that a late/failing inventory page cannot erase earlier original replay."""
import json,shutil,tempfile,unittest
from pathlib import Path
from diagnostics.kyoto_meeting_handoff import gather
from diagnostics.kyoto_nov15_encrypted_evidence import encrypt_evidence
from tests.test_kyoto_meeting_handoff import DAY,REPO,KEY,inputs

class ProgressiveHandoff(unittest.TestCase):
    def run_fixture(self,mode):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);raw=inputs(root/"fixture",DAY)
            (raw/"receipt.json").write_text(json.dumps({"day":DAY,"channel":"PC"}))
            enc=root/"sealed";encrypt_evidence(raw,enc,key_hex=KEY,repo=REPO,run_id="101",day=DAY)
            art={"id":10,"name":"kyoto-pc-101-"+DAY,"expired":False,"workflow_run":{"id":101}}
            events=[];now=[0]
            def api(path):
                if path.endswith("&page=1"):
                    events.append("page1")
                    return {"total_count":101,"artifacts":[art]+[{"name":"unrelated"}]*99}
                if path.endswith("&page=2"):
                    events.append("page2")
                    if mode=="timeout":
                        now[0]=601
                        raise TimeoutError("fixture")
                    return {"total_count":101,"artifacts":[{**art,"id":11} if mode=="conflict" else art]}
                return {"id":101,"head_repository":{"full_name":REPO},"head_branch":"main","event":"workflow_dispatch",
                        "path":".github/workflows/kyoto-meeting-source.yml","status":"completed","conclusion":"success"}
            def download(rid,name,target):
                events.append("original")
                for f in enc.iterdir():shutil.copyfile(f,target/f.name)
            report=gather(DAY,repo=REPO,key=KEY,api=api,download=download,clock=lambda:now[0],deadline=600)
            self.assertEqual(events,["page1","original","page2"])
            return report
    def test_inventory_timeout_preserves_verified_early_originals(self):
        r=self.run_fixture("timeout")
        self.assertEqual(r["day_source_coverage"]["totals"]["racecards"],12)
        self.assertEqual(len(r["archive_receipts"]),1)
        self.assertFalse(r["github_run_listing_complete"])
        self.assertFalse(r["all_run_metadata_screened"])
        self.assertFalse(r["full_data_acquisition_certified"])
    def test_cross_page_duplicate_conflict_removes_only_its_contribution(self):
        r=self.run_fixture("conflict")
        self.assertEqual(r["day_source_coverage"]["totals"]["racecards"],0)
        self.assertEqual(r["archive_receipts"],[])
        self.assertTrue(any(x["stage"]=="DUPLICATE_ARTIFACT_IDENTITY" for x in r["archive_errors"]))
    def test_identical_duplicate_no_second_download(self):
        r=self.run_fixture("duplicate")
        self.assertEqual(r["day_source_coverage"]["totals"]["racecards"],12)
        self.assertEqual(len(r["archive_receipts"]),1)
