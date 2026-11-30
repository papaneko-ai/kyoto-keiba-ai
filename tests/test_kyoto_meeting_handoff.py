"""Original-byte roundtrip and cross-workflow handoff tests. No source HTTP."""
import json,shutil,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from diagnostics.kyoto_meeting_handoff import gather,write_stage_checkpoint
from diagnostics.kyoto_nov15_encrypted_evidence import encrypt_evidence
from diagnostics.kyoto_impl30_nextday_adaptation import make,accept,recover
from tests.test_kyoto_impl30_postrace_runtime import inputs
REPO="papaneko-ai/kyoto-keiba-ai";KEY="b"*64;SHA="a"*40;DAY="20270104"

class GenericHandoff(unittest.TestCase):
    def test_reopen_actual_fixture_bytes_after_failed_run_and_bad_sibling(self):
        with tempfile.TemporaryDirectory() as d:
            base=Path(d)
            raw=inputs(base/"fixture",DAY)
            (raw/"receipt.json").write_text(json.dumps({"day":DAY,"channel":"PC"}))
            enc=base/"good"
            encrypt_evidence(raw,enc,key_hex=KEY,repo=REPO,run_id="101",day=DAY)
            wrong=base/"wrong"
            encrypt_evidence(raw,wrong,key_hex="c"*64,repo=REPO,run_id="102",day=DAY)
            arts=[{"id":10,"name":"kyoto-pc-101-"+DAY,"expired":False,"workflow_run":{"id":101}},
                  {"id":11,"name":"kyoto-pc-102-"+DAY,"expired":False,"workflow_run":{"id":102}},
                  {"id":12,"name":"kyoto-pc-103-20270105","expired":False,"workflow_run":{"id":103}}]
            def api(path):
                if "/artifacts?" in path:return {"total_count":104,"artifacts":arts}
                rid=int(path.rsplit("/",1)[1])
                return {"id":rid,"head_repository":{"full_name":REPO},"head_branch":"main",
                    "event":"workflow_dispatch","path":".github/workflows/meeting-capture.yml",
                    "created_at":"2027-01-05T01:00:00Z","status":"completed","conclusion":"failure"}
            calls=[]
            def download(rid,name,target):
                calls.append(rid)
                for f in (enc if rid==101 else wrong).iterdir():shutil.copyfile(f,target/f.name)
            report=gather(DAY,repo=REPO,key=KEY,api=api,download=download)
            self.assertEqual(calls,[101,102])
            self.assertEqual(report["day_source_coverage"]["totals"]["racecards"],12)
            self.assertEqual(report["day_source_coverage"]["totals"]["registered_horses_known"],36)
            self.assertEqual(len(report["archive_receipts"]),1)
            self.assertEqual(report["archive_errors"][0]["run_id"],102)
            self.assertFalse(report["github_run_listing_complete"])
            self.assertFalse(report["all_run_metadata_screened"])
            self.assertFalse(report["full_data_acquisition_certified"])
            self.assertIsNone(report["next_day"])
            doc=make(report,repo=REPO,run_id="201",collector_sha=SHA,key=KEY)
            self.assertEqual(doc["body"]["decision"]["mode"],"MARKET_OR_ROSTER_RECOVERY")
            self.assertFalse(doc["body"]["decision"]["source_coverage_proved"])
            self.assertEqual(accept(doc,report,repo=REPO,run_id="201",collector_sha=SHA,key=KEY),"MARKET_OR_ROSTER_RECOVERY")
            def policy_api(args,**kw):
                endpoint=args[-1]
                if "/actions/artifacts?" in endpoint:
                    return json.dumps({"total_count":1,"artifacts":[{"id":21,"name":"kyoto-handoff-201-"+DAY,"expired":False,"workflow_run":{"id":201}}]})
                return json.dumps({"id":201,"head_repository":{"full_name":REPO},"head_branch":"main",
                    "status":"completed","event":"workflow_dispatch","path":".github/workflows/meeting-handoff.yml","head_sha":SHA})
            def policy_download(args,**kw):
                p=Path(args[-1]);(p/"report.json").write_text(json.dumps(report));(p/"nextday_policy.json").write_text(json.dumps(doc))
            with patch("diagnostics.kyoto_impl30_nextday_adaptation.subprocess.check_output",side_effect=policy_api),patch("diagnostics.kyoto_impl30_nextday_adaptation.subprocess.run",side_effect=policy_download):
                self.assertEqual(recover("20270105",repo=REPO,collector_sha=SHA,key=KEY),("MARKET_OR_ROSTER_RECOVERY","AUTHENTICATED_REUSABLE_HANDOFF_201"))
    def test_prior_main_workflow_pin_survives_collector_upgrade(self):
        import base64,hashlib
        from diagnostics.kyoto_impl30_nextday_adaptation import approved_handoff_signer
        old="a"*40;new="b"*40;head="c"*40
        path=".github/workflows/kyoto-meeting-handoff.yml"
        raw=("jobs:\n  handoff:\n    env:\n      COLLECTOR_SHA: '"+old+"'\n").encode()
        blob=hashlib.sha1(("blob "+str(len(raw))+"\0").encode()+raw).hexdigest()
        obj={"encoding":"base64","path":path,"content":base64.b64encode(raw).decode(),"sha":blob}
        run={"head_sha":head,"path":path,"event":"workflow_dispatch"}
        self.assertTrue(approved_handoff_signer(run,old,new,REPO,lambda _:obj))
        self.assertFalse(approved_handoff_signer(run,"d"*40,new,REPO,lambda _:obj))
        self.assertFalse(approved_handoff_signer(run,old,new,REPO,lambda _:{**obj,"sha":"e"*40}))
        self.assertFalse(approved_handoff_signer({**run,"path":"other.yml"},old,new,REPO,lambda _:obj))
    def test_archive_index_failure_still_produces_research_receipt(self):
        def unavailable(_):raise TimeoutError("fixture")
        report=gather(DAY,repo=REPO,key=KEY,api=unavailable,download=lambda *a:self.fail("no artifact"))
        self.assertEqual(report["archive_errors"][0]["stage"],"ARTIFACT_INDEX")
        self.assertFalse(report["all_run_metadata_screened"])
        self.assertFalse(report["full_data_acquisition_certified"])
        self.assertEqual(make(report,repo=REPO,run_id="201",collector_sha=SHA,key=KEY)["body"]["decision"]["mode"],"BASELINE")
    def test_stage_checkpoint_before_later_interrupt(self):
        import hashlib
        class Interrupted(BaseException):pass
        with tempfile.TemporaryDirectory() as d:
            out=Path(d)/"out"
            def checkpoint(stage,payload):write_stage_checkpoint(out,stage,payload)
            def interrupted(*_):raise Interrupted()
            with self.assertRaises(Interrupted):
                gather(DAY,repo=REPO,key=KEY,api=lambda _:{"total_count":0,"artifacts":[]},
                    download=lambda *a:self.fail("no artifact"),stage_checkpoint=checkpoint,postrace_loader=interrupted)
            self.assertEqual([p.name for p in out.iterdir()],["checkpoint_daytime_condition.json"])
            doc=json.loads((out/"checkpoint_daytime_condition.json").read_text())
            raw=json.dumps(doc["payload"],ensure_ascii=False,sort_keys=True,separators=(",",":"),allow_nan=False).encode()
            self.assertEqual(doc["payload_sha256"],hashlib.sha256(raw).hexdigest())
            self.assertFalse(doc["complete_handoff"])
            self.assertFalse(doc["adaptation_policy_signed"])
            self.assertFalse(doc["full_acquisition_certified"])
            self.assertEqual(doc["payload"]["day"],DAY)
    def test_stage_failure_local_and_failed_postrace_mutation_isolated(self):
        saved=[]
        def checkpoint(stage,payload):
            saved.append((stage,payload))
            if stage=="daytime_condition":raise OSError("fixture")
        def broken(day,coverage,named):
            coverage["races"].clear()
            raise ValueError("fixture")
        report=gather(DAY,repo=REPO,key=KEY,api=lambda _:{"total_count":0,"artifacts":[]},
            download=lambda *a:self.fail("no artifact"),stage_checkpoint=checkpoint,postrace_loader=broken)
        self.assertEqual([x[0] for x in saved],["daytime_condition","postrace","workout"])
        self.assertEqual(saved[0][1]["day_source_coverage"],report["day_source_coverage"])
        self.assertEqual(report["postrace_union"]["state"],"LOCAL_REPLAY_FAILURE")
        self.assertEqual(report["archive_errors"][0]["stage"],"STAGE_CHECKPOINT")
        self.assertFalse(report["full_data_acquisition_certified"])
if __name__=="__main__":unittest.main()
