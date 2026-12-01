import hashlib,json,os,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from diagnostics.kyoto_g03_all_races import iter_acquire_all
from diagnostics.kyoto_g03_independent_partial import verify_partial
from diagnostics.kyoto_g03_to_g06_input_adapter import records_from_g03
from diagnostics.kyoto_weekend_capture import seal
from diagnostics.kyoto_nov15_encrypted_evidence import decrypt_evidence
from tests.test_kyoto_g03_all_races import meeting,card,source_race
DAY="20261121";URL="https://jra.jp/JRADB/accessD.html?CNAME=pw01dli00%2FF3";STAMP="2026-11-21T00:00:00Z"
class ResumableG03(unittest.TestCase):
    def test_parser_interrupt_preserves_original_and_timestamp(self):
        import shutil
        from diagnostics.kyoto_g03_all_races import write_checkpoint
        with tempfile.TemporaryDirectory() as td,patch.dict(os.environ,{"KYOTO_TARGET_DAY":DAY}):
            p=Path(td);raw=p/"raw";pc=raw/"pc_originals";pc.mkdir(parents=True)
            (pc/"official_meeting.html").write_bytes(meeting())
            stream=iter_acquire_all(day=DAY,root=pc/"g03_tmp",meeting_raw=meeting(),meeting_url=URL,
                fetch=lambda url:card(3+source_race(url),race=source_race(url)),captured_at_utc=lambda:STAMP,allowed=True,
                checkpoint_sink=lambda report:write_checkpoint(pc/"g03_receipt.json",report))
            self.assertEqual(next(stream),1)
            with patch("diagnostics.kyoto_g03_all_races.parse",side_effect=KeyboardInterrupt):
                with self.assertRaises(KeyboardInterrupt):next(stream)
            stage=pc/"g03_tmp";receipt=json.loads((pc/"g03_receipt.json").read_text())
            self.assertEqual(len(receipt["races"]),12);self.assertFalse(receipt["complete"])
            self.assertEqual(receipt["races"]["2"]["state"],"ORIGINAL_SAVED_PENDING_PARSE")
            for n in (1,2):self.assertEqual(receipt["races"][str(n)]["captured_at_utc"],STAMP)
            # Simulated forced termination of producer before normal flatten.
            original=(stage/"official_racecard_02.html").read_bytes()
            out=p/"encrypted";restored=p/"restored"
            seal(DAY,str(raw),str(out),key="ab"*32,repo="papaneko-ai/kyoto-keiba-ai",run_id="42")
            decrypt_evidence(out,restored,key_hex="ab"*32,repo="papaneko-ai/kyoto-keiba-ai",run_id="42")
            self.assertEqual((restored/"g03_official_racecard_02.html").read_bytes(),original)
            got=verify_partial(restored,expected_day=DAY)
            self.assertEqual(got["verified_race_numbers"],[1,2]);self.assertFalse(got["all_12_races_verified"])
            canonical=json.loads((restored/"g03_receipt.json").read_text())
            checkpoint=json.loads((restored/"g03_g03_receipt.json").read_text())
            self.assertEqual(canonical["races"]["2"]["state"],"ROSTER_AND_START_VERIFIED_OFFLINE")
            self.assertEqual(checkpoint["races"]["2"]["state"],"ORIGINAL_SAVED_PENDING_PARSE")
            self.assertEqual(canonical["races"]["2"]["captured_at_utc"],STAMP)
            self.assertFalse(canonical["complete"])
            records=records_from_g03(restored,day=DAY,skip_invalid_races=True)
            self.assertEqual([n for n,v in records.items() if v is not None],[1,2])
            (restored/"g03_official_racecard_02.html").write_bytes(original+b"bad")
            self.assertEqual(verify_partial(restored,expected_day=DAY)["verified_race_numbers"],[1])
            self.assertIsNone(records_from_g03(restored,day=DAY,skip_invalid_races=True)[2])
    def test_mirror_failure_does_not_stop_other_races(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td);calls=[]
            def fetch(url):n=source_race(url);calls.append(n);return card(3+n,race=n)
            def broken(report):raise OSError("simulated mirror failure")
            stream=iter_acquire_all(day=DAY,root=p/"g03",meeting_raw=meeting(),meeting_url=URL,
                fetch=fetch,captured_at_utc=lambda:STAMP,allowed=True,checkpoint_sink=broken)
            self.assertEqual(list(stream),list(range(1,13)))
            self.assertEqual(calls,list(range(1,13)))
            self.assertTrue(json.loads((p/"g03/g03_receipt.json").read_text())["complete"])
