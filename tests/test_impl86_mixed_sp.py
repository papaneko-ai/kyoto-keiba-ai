import json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch,Mock
from datetime import datetime,timezone
from diagnostics.kyoto_g06_sp_bridge import ObservedSPFallback,recoverable_pc_gap
from diagnostics.kyoto_g06_all12_capture import run_twelve
from diagnostics.kyoto_weekend_capture import seal
from diagnostics.kyoto_nov15_encrypted_evidence import decrypt_evidence
from diagnostics.kyoto_meeting_handoff import gather
DAY="20261129";REPO="papaneko-ai/kyoto-keiba-ai";KEY="ab"*32
class MixedSP(unittest.TestCase):
    def test_refusal_and_local_gap(self):
        for error in ("HTTP Error 403","HTTP Error 429","redirect_forbidden","unverified_http_response"):
            self.assertFalse(recoverable_pc_gap({"state":"SOURCE_OR_PARSE_FAILED","error":"HTTPError","reason":error},{}))
        self.assertFalse(recoverable_pc_gap({"state":"OFFICIAL_LINK_NOT_OBSERVED"},{"error_code":"HTTP_403"}))
        self.assertTrue(recoverable_pc_gap({"state":"OFFICIAL_LINK_NOT_OBSERVED"},{}))
        self.assertTrue(recoverable_pc_gap({"state":"SOURCE_OR_PARSE_FAILED","error":"TimeoutError"},{}))
        self.assertTrue(recoverable_pc_gap({"state":"SOURCE_OR_PARSE_FAILED","error":"HTTPError","reason":"HTTP Error 503"},{}))
        self.assertFalse(recoverable_pc_gap({"state":"SOURCE_OR_PARSE_FAILED","error":"URLError"},{}))
    def test_raw_once_and_claim_abandon(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d);root=p/"sp_discovery";root.mkdir()
            tr=Mock(stop_reason=None);b=ObservedSPFallback(root,DAY,tr,Mock(),deadline=5,clock=lambda:1)
            b.state="DISCOVERY_ORIGINALS_REPLAYED";b.found={2:{"state":"VERIFIED_OBSERVED_SP_ANCHOR","url":"https://sp.jra.jp/JRADB/accessD.html?CNAME=observed"}}
            claim=Mock();claim.claim.return_value={"state":"ACQUIRED","must_fetch":True,"generation":7};claim.abandon.return_value={"released":True}
            def raw(out,**kw):
                (Path(out)/"official_sp_racecard.html").write_bytes(b"raw")
                return {"racecard_fetched":True,"sp_market_state":"BOTH_RAW_MARKET_ORIGINALS_CAPTURED_UNVALIDATED"}
            with patch("diagnostics.kyoto_sp_observed_source.capture_verified_sp_seed",side_effect=raw) as cap:
                result=b.capture_missing(2,claim_client=claim,claim_slot=0,claim_owner="owner",claim_now_epoch=1)
                self.assertEqual(result["state"],"SP_RAW_FALLBACK_RETAINED")
                self.assertFalse(result["both_markets_verified"])
                self.assertEqual(b.capture_missing(2)["state"],"SP_RAW_ALREADY_ATTEMPTED")
                cap.assert_called_once()
            claim.complete.assert_not_called();claim.abandon.assert_called_once()
            self.assertTrue((p/"sp_stage_02/official_sp_racecard.html").is_file())
    def test_incremental_missing_path_continues_and_respects_deadline(self):
        with tempfile.TemporaryDirectory() as d:
            calls=[];p=Path(d)
            report=run_twelve(p/"g06",records={n:None for n in range(1,13)},record_supplier=lambda n:None,
                expected_day=DAY,authorized_live_http=True,missing_record_capture=lambda n:calls.append(n) or {"state":"RAW"})
            self.assertEqual(calls,list(range(1,13)));self.assertEqual(report["verified_dual_market_races"],0)
            calls.clear()
            run_twelve(p/"late",records={n:None for n in range(1,13)},record_supplier=lambda n:None,
                expected_day=DAY,authorized_live_http=True,missing_record_capture=lambda n:calls.append(n),
                capture_deadline_monotonic=1,monotonic_clock=lambda:2)
            self.assertEqual(calls,[])
    def test_mixed_archive_uses_independent_reader_without_replacing_pc(self):
        # Real encryption/decryption, isolated adapter fixture for the
        # independent SP reader. The actual archive test runs separately.
        from diagnostics.kyoto_nov15_encrypted_evidence import encrypt_evidence
        from tests.test_kyoto_impl30_postrace_runtime import inputs
        import shutil
        day="20270104"
        with tempfile.TemporaryDirectory() as d:
            p=Path(d);raw=inputs(p/"raw",day)
            (raw/"receipt.json").write_text(json.dumps({"day":day,"channel":"PC"}))
            (raw/"sp_discovery_receipt.json").write_text("{}")
            (raw/"r02_sp_receipt.json").write_text("{}")
            enc=p/"enc";encrypt_evidence(raw,enc,key_hex=KEY,repo=REPO,run_id="101",day=day)
            def api(path):
                if "/artifacts?" in path:return {"total_count":1,"artifacts":[{"id":10,"name":"kyoto-pc-101-"+day,"expired":False,"workflow_run":{"id":101}}]}
                return {"id":101,"head_repository":{"full_name":REPO},"head_branch":"main","event":"workflow_dispatch","path":".github/workflows/kyoto-meeting-source.yml","status":"completed","conclusion":"failure"}
            def download(rid,name,target):
                for f in enc.iterdir():shutil.copyfile(f,target/f.name)
            fake={"day":day,"run_id":"101","races":{},"market_original_observations":[{"race":2,"state":"RAW"}]}
            with patch("diagnostics.kyoto_meeting_handoff.check_originals",return_value={"state":"DIGEST_UTC_CHECKED_ONLY"}),patch("diagnostics.kyoto_meeting_handoff.assess_checked",return_value={}),patch("diagnostics.kyoto_meeting_handoff.assess",return_value=fake):
                report=gather(day,repo=REPO,key=KEY,api=api,download=download)
            self.assertEqual(report["day_source_coverage"]["totals"]["racecards"],12)
            self.assertEqual(len(report["archive_receipts"]),1)
            self.assertEqual(report["archive_receipts"][0]["embedded_sp_market_originals"],1)
            self.assertFalse(report["full_data_acquisition_certified"])

    def test_sp_card_checkpoint_survives_market_parser_interrupt(self):
        from diagnostics.kyoto_sp_observed_source import capture_verified_sp_seed
        from hashlib import sha256
        with tempfile.TemporaryDirectory() as d:
            p=Path(d);raw=b"official test original";stamp="2026-11-29T00:01:00Z"
            url="https://sp.jra.jp/JRADB/accessD.html?CNAME=sw01dde0108202600010220261129%2FAA"
            response={"raw":raw,"sha256":sha256(raw).hexdigest(),"bytes":len(raw),"captured_at_utc":stamp}
            with patch("diagnostics.kyoto_sp_observed_source.http_fetch",return_value=response),patch("diagnostics.kyoto_sp_observed_source._capture_sp_observed_markets",side_effect=KeyboardInterrupt):
                with self.assertRaises(KeyboardInterrupt):
                    capture_verified_sp_seed(p,race_day=DAY,race_number=2,source_url=url,opener=Mock(),pacer=Mock(),include_odds=True)
            saved=json.loads((p/"sp_receipt.json").read_text())
            self.assertFalse(saved["capture_complete"]);self.assertTrue(saved["racecard_fetched"])
            self.assertEqual(saved["racecard_sha256"],sha256(raw).hexdigest())
            self.assertEqual(saved["racecard_captured_at_utc"],stamp)
            self.assertEqual((p/"official_sp_racecard.html").read_bytes(),raw)
