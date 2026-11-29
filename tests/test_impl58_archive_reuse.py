"""Reuse authenticated auxiliary originals and exact older postflight records."""
import json,shutil,tempfile,unittest
from pathlib import Path
from hashlib import sha256
from unittest.mock import patch
from diagnostics.kyoto_impl30_profile_resume import recover
from diagnostics.kyoto_weekend_postflight import check_originals
from diagnostics.kyoto_weekend_day21_artifact_triage import assess_lane
from diagnostics.kyoto_impl31_sp_saved_roster_audit import assess_checked
from diagnostics.kyoto_nov15_encrypted_evidence import encrypt_evidence
from tests.test_kyoto_impl31_sp_saved_roster_audit import SPProof,DAY,STAMP,link
from tests.test_kyoto_meeting_source_index import row,REPO

KEY="ab"*32
class ReplayUpgrade(SPProof):
    def test_bad_discovery_page_is_local_and_legacy_record_replays(self):
        self.setup_sources([1,2])
        path=self.root/"sp_discovery_receipt.json"
        doc=json.loads(path.read_text())
        bad=b"bad";(self.root/"official_sp_discovery_2.html").write_bytes(bad)
        doc["attempts"].insert(0,{"file":"official_sp_discovery_2.html","url":"https://sp.jra.jp/","sha256":"0"*64,"captured_at_utc":STAMP})
        path.write_text(json.dumps(doc))
        old=check_originals(self.root,day=DAY,channel="SP",legacy_racewise=True)
        self.assertEqual(old["state"],"SP_PROVENANCE_REJECTED")
        self.assertEqual(old["source_rows"],[])
        fresh=check_originals(self.root,day=DAY,channel="SP")
        self.assertFalse(fresh["source_verified"])
        self.assertEqual(assess_checked(self.root,DAY,fresh)["structural_roster_races"],2)
        self.assertEqual(len(fresh["sp_discovery_rejected"]),1)
        (self.root/"receipt.json").write_text(json.dumps({"day":DAY,"channel":"SP"}))
        (self.root/"source_verification.json").write_text(json.dumps(old))
        with tempfile.TemporaryDirectory() as tmp:
            sealed=Path(tmp)/"sealed"
            encrypt_evidence(self.root,sealed,key_hex=KEY,repo=REPO,run_id="41",day=DAY)
            out=assess_lane(sealed,day=DAY,channel="SP",key=KEY,repo=REPO,run_id="41")
            self.assertEqual(out["sp_postflight_replay_upgrade"],"EXACT_LEGACY_RECOMPUTED")
            self.assertEqual(out["sp_saved_roster_audit"]["structural_roster_races"],2)
            self.assertFalse(out["official_live_market_accepted"])
            old["source_verified"]=True
            (self.root/"source_verification.json").write_text(json.dumps(old))
            forged=Path(tmp)/"forged"
            encrypt_evidence(self.root,forged,key_hex=KEY,repo=REPO,run_id="42",day=DAY)
            self.assertEqual(assess_lane(forged,day=DAY,channel="SP",key=KEY,repo=REPO,run_id="42")["state"],"SP_RACEWISE_POSTFLIGHT_MISMATCH")
    def test_legacy_racewide_rejection_upgrades_only_checked_siblings(self):
        self.setup_sources([1])
        p=self.root/"r01_sp_receipt.json";d=json.loads(p.read_text())
        d["sp_quinella_sha256"]="0"*64;d["sp_quinella_captured_at_utc"]=STAMP
        p.write_text(json.dumps(d));(self.root/"r01_official_sp_quinella_odds.html").write_bytes(b"bad")
        old=check_originals(self.root,day=DAY,channel="SP",legacy_racewise=True)
        self.assertEqual(old["sp_race_integrity"]["1"]["state"],"RACE_ORIGINAL_REJECTED")
        fresh=check_originals(self.root,day=DAY,channel="SP")
        self.assertEqual(fresh["sp_race_integrity"]["1"]["state"],"DIGEST_UTC_PARTIAL")
        (self.root/"receipt.json").write_text(json.dumps({"day":DAY,"channel":"SP"}))
        (self.root/"source_verification.json").write_text(json.dumps(old))
        with tempfile.TemporaryDirectory() as tmp:
            sealed=Path(tmp)/"sealed";encrypt_evidence(self.root,sealed,key_hex=KEY,repo=REPO,run_id="43",day=DAY)
            out=assess_lane(sealed,day=DAY,channel="SP",key=KEY,repo=REPO,run_id="43")
            self.assertEqual(out["sp_saved_roster_audit"]["structural_roster_races"],1)
            self.assertFalse(out["sp_race_integrity"]["1"]["both_market_originals_verified_bytes"])
    def test_conflicting_discovery_receipts_do_not_become_anchors(self):
        self.setup_sources([1]);p=self.root/"sp_discovery_receipt.json";d=json.loads(p.read_text())
        d["attempts"].append({**d["attempts"][0],"url":"https://app.jra.jp/"})
        p.write_text(json.dumps(d))
        out=check_originals(self.root,day=DAY,channel="SP")
        self.assertEqual(len(out["sp_discovery_rejected"]),2)
        self.assertEqual(assess_checked(self.root,DAY,out)["structural_roster_races"],0)
        self.assertFalse(out["source_verified"])

class ProfileRecovery(unittest.TestCase):
    def test_aux_and_pc_exact_names_day_binding_and_failed_sibling(self):
        day="20270104";events=[]
        def api(path):
            if "/workflows/" in path:return {"total_count":3,"workflow_runs":[row(105,"auxiliary"),row(104,"auxiliary"),row(103,"PC")]}
            rid=int(path.split("/actions/runs/")[1].split("/")[0])
            lane="pc" if rid==103 else "auxiliary"
            name=f"kyoto-{lane}-{rid}-{day}"
            self.assertIn("name="+name,path)
            return {"total_count":1,"artifacts":[{"id":rid+100,"name":name,"expired":False,"workflow_run":{"id":999 if rid==105 else rid}}]}
        def download(rid,name,cipher):events.append((rid,name))
        def decrypt(cipher,raw,**kw):
            self.assertEqual(kw["day"],day);raw.mkdir()
        def candidates(raw,day,rid):
            return {(1,2 if rid==104 else 1):{"run_id":str(rid),"captured_at_utc":"2027-01-04T01:00:00Z"}}
        with patch("diagnostics.kyoto_impl30_profile_resume.decrypt_evidence",side_effect=decrypt),patch("diagnostics.kyoto_impl30_profile_resume.candidates",side_effect=candidates):
            got,report=recover(day,REPO,KEY,106,deadline=100,monotonic=lambda:1,api=api,download=download)
        self.assertEqual(set(got),{(1,1),(1,2)})
        self.assertEqual([r for r,_ in events],[104,103])
        self.assertEqual([x["lane"] for x in report["opened_sources"]],["auxiliary","pc"])
        self.assertEqual(report["errors"][0]["run_id"],"105")
if __name__=="__main__":unittest.main()
