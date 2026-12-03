import unittest,tempfile,json
from pathlib import Path
from hashlib import sha256
from diagnostics.kyoto_impl30_postrace_day import collect_day
from diagnostics.kyoto_postrace_checkpoint import snapshot,restore_latest,versions
from diagnostics.kyoto_nov15_encrypted_evidence import decrypt_evidence
from diagnostics.kyoto_impl30_postrace_replay import reopen_navigation
from tests.test_kyoto_impl30_postrace_day import DAY,STAMP,ROSTER,SEED,RESULT_MENU,PAYOUT_MENU,MEETING,result,h
IDENTITY=dict(key_hex="a"*64,repo="papaneko-ai/kyoto-keiba-ai",run_id="123",day=DAY)
class Tests(unittest.TestCase):
    def test_interruption_and_authenticated_partial_replay(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);check=root/"check";check.mkdir();calls=[]
            def fetch(method,url,token):
                calls.append(token)
                if len(calls)==7:raise KeyboardInterrupt()
                if token=="pw01sli00/AF":raw=RESULT_MENU
                elif token=="pw01hli00/03":raw=PAYOUT_MENU
                elif "srl" in token:raw=MEETING
                elif "hde" in token:raw=h("payout")
                else:raw=result(int(token[-13:-11]))
                return dict(raw=raw,captured_at_utc=STAMP,requested_url=url,method=method,observed_action_token=token)
            with self.assertRaises(KeyboardInterrupt):
                collect_day(root/"raw",day=DAY,seed_raw=SEED,seed_sha256=sha256(SEED).hexdigest(),registered={r:ROSTER for r in range(1,13)},fetch=fetch,clock=lambda:STAMP,not_before_utc=STAMP,checkpoint=lambda p:snapshot(p,check,**IDENTITY))
            latest=versions(check)[-1]
            # Fault injection: newest encrypted version is corrupt; previous
            # completed checkpoint must remain recoverable.
            (latest/"originals.tar.gz.aesgcm").write_bytes(b"broken")
            restored=restore_latest(check,root/"sealed",**IDENTITY)
            self.assertEqual(restored["state"],"AUTHENTICATED_CHECKPOINT_RESTORED")
            decrypt_evidence(root/"sealed",root/"reopened",**IDENTITY)
            receipt=json.loads((root/"reopened"/"receipt.json").read_text())
            self.assertTrue(receipt["capture_in_progress"])
            self.assertEqual(len(receipt["requests"]),6)
            self.assertFalse(receipt["settlement_authorized"])
            pages,_,missing=reopen_navigation(root/"reopened",DAY)
            self.assertIn("r02_result.html",pages);self.assertIn("r03_result.html",missing)
            self.assertIn("payout_meeting.html",pages)
            self.assertEqual(restore_latest(check,root/"sealed",**IDENTITY)["state"],"FINAL_ARCHIVE_PRESERVED")
    def test_checkpoint_failure_does_not_stop_original_collection(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);calls=[]
            def fetch(method,url,token):
                calls.append(token)
                if token=="pw01sli00/AF":raw=RESULT_MENU
                elif token=="pw01hli00/03":raw=PAYOUT_MENU
                elif "srl" in token:raw=MEETING
                elif "hde" in token:raw=h("payout")
                else:raw=result(int(token[-13:-11]))
                return dict(raw=raw,captured_at_utc=STAMP,requested_url=url,method=method,observed_action_token=token)
            def fail(_):raise OSError("local storage")
            report=collect_day(root/"raw",day=DAY,seed_raw=SEED,seed_sha256=sha256(SEED).hexdigest(),registered={r:ROSTER for r in range(1,13)},fetch=fetch,clock=lambda:STAMP,not_before_utc=STAMP,checkpoint=fail)
            self.assertEqual(len(calls),16);self.assertEqual(report["raw_result_races"],12);self.assertFalse(report["capture_in_progress"]);self.assertTrue(report["checkpoint_errors"])
