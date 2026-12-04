import unittest
from datetime import datetime,timezone,timedelta
from types import SimpleNamespace
from unittest.mock import patch
from diagnostics.jra_one_shot_market_capture import http_fetch,SourceChainError
from diagnostics.kyoto_shared_transport_opener import LeasedSourceOpener,request_start_guard
from tests.test_p1_shared_transport_opener import Lease,Timer
from diagnostics.kyoto_durable_market_reuse import _extract
from diagnostics.kyoto_durable_original_checkpoint import CheckpointError
from pathlib import Path
import tempfile

URL="https://jra.jp/JRADB/accessD.html"
class StartBoundaryTests(unittest.TestCase):
    def setUp(self):
        self.lease=Lease()
        self.calls=[]
        self.now=0
        self.source=SimpleNamespace(open=self.open_source)
        self.opener=LeasedSourceOpener(self.source,self.lease,clock=lambda:self.now,timer_factory=Timer)
    def open_source(self,request,timeout):
        self.calls.append(request.full_url)
        raise AssertionError("unexpected actual HTTP")
    def guard(self):
        if self.now>=3:raise SourceChainError("cutoff_reached_during_acquisition")
    def test_local_pacer_crosses_start(self):
        pacer=SimpleNamespace(before_request=lambda:setattr(self,"now",4))
        with request_start_guard(self.guard),self.assertRaisesRegex(SourceChainError,"cutoff"):
            http_fetch(self.source,"PC",URL,pacer=pacer)
        self.assertEqual(self.calls,[])
    def test_lease_wait_crosses_start(self):
        self.lease.advance=lambda:setattr(self,"now",4)
        with request_start_guard(self.guard),self.assertRaisesRegex(SourceChainError,"cutoff"):
            http_fetch(self.opener,"PC",URL)
        self.assertEqual(self.calls,[])
        self.assertFalse(self.lease.active)
    def test_nested_guard_reset(self):
        from diagnostics.kyoto_shared_transport_opener import check_request_start_guard
        self.now=4
        with request_start_guard(self.guard):
            with request_start_guard(lambda:None),self.assertRaises(SourceChainError):
                check_request_start_guard()
        check_request_start_guard()
    def test_response_timestamp_precedes_remote_release(self):
        original=datetime(2026,12,5,0,0,tzinfo=timezone.utc)
        clock=[original]
        def release(gen):
            self.lease.active=False
            clock[0]+=timedelta(seconds=10)
        self.lease.release=release
        class Reply:
            status=200
            headers={"Content-Type":"text/html"}
            def read(self,size):return b"official bytes"
            def geturl(self):return URL
            def close(self):pass
        self.source.open=lambda request,timeout:Reply()
        with patch("diagnostics.jra_one_shot_market_capture.datetime") as dt:
            dt.now.side_effect=lambda tz:clock[0]
            page=http_fetch(self.opener,"PC",URL)
        self.assertEqual(page["captured_at_utc"],original.isoformat())
        self.assertFalse(self.lease.active)
    def test_authenticated_invalid_zip_classified_without_local_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(CheckpointError,"structure_invalid"):
                _extract(b"not a zip",Path(tmp),{})
            with patch("diagnostics.kyoto_durable_market_reuse._extract_unchecked",side_effect=OSError("local disk")):
                with self.assertRaises(OSError):_extract(b"x",Path(tmp),{})

class DurableJournalTests(unittest.TestCase):
    def test_original_write_and_independent_runner_recovery(self):
        from hashlib import sha256
        from diagnostics.jra_one_shot_market_capture import persist_original_once
        from diagnostics.kyoto_durable_original_checkpoint import DurableOriginalCheckpoint
        from diagnostics.kyoto_durable_raw_journal import RawOriginalJournal,journal_scope
        from diagnostics.kyoto_turso_capture_claims import TursoCaptureClaims
        from tests.test_kyoto_turso_capture_claims import FakeRemote,URL,TOKEN
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            def checkpoint():
                return DurableOriginalCheckpoint(TursoCaptureClaims(url=URL,token=TOKEN,transport=FakeRemote(root/"remote.sqlite")),"ab"*32)
            ck=checkpoint();ck.prepare_schema()
            rawroot=root/"raw";rawroot.mkdir()
            journal=RawOriginalJournal(ck,rawroot,"raw/20261205/100/1/pc",operation_seconds=None)
            content=b"exact official bytes"
            receipt={"sha256":sha256(content).hexdigest(),"bytes":len(content),"captured_at_utc":"2026-12-05T01:00:00Z"}
            with journal_scope(journal):
                persist_original_once(rawroot,"official_racecard.html",content,receipt)
                persist_original_once(rawroot,"official_odds_menu.html",content+b"x",{**receipt,"sha256":sha256(content+b"x").hexdigest(),"bytes":len(content)+1})
            self.assertEqual(journal.report()["confirmed"],2)
            import shutil
            shutil.rmtree(rawroot)
            recovered=RawOriginalJournal(checkpoint(),root/"lost","raw/20261205/100/1/pc",operation_seconds=None)
            result=recovered.recover(root/"restored")
            self.assertEqual(result["restored"],2)
            self.assertEqual((root/"restored"/"official_racecard.html").read_bytes(),content)
            self.assertFalse(result["full_batch_verified"])
    def test_partial_index_does_not_block_next_original(self):
        from hashlib import sha256
        from diagnostics.jra_one_shot_market_capture import persist_original_once
        from diagnostics.kyoto_durable_original_checkpoint import DurableOriginalCheckpoint
        from diagnostics.kyoto_durable_raw_journal import RawOriginalJournal,journal_scope
        from diagnostics.kyoto_turso_capture_claims import TursoCaptureClaims
        from tests.test_kyoto_turso_capture_claims import FakeRemote,URL,TOKEN
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);rawroot=root/"raw";rawroot.mkdir()
            remote=FakeRemote(root/"remote.sqlite")
            ck=DurableOriginalCheckpoint(TursoCaptureClaims(url=URL,token=TOKEN,transport=remote),"ab"*32)
            ck.prepare_schema()
            journal=RawOriginalJournal(ck,rawroot,"raw/20261205/100/1/pc",operation_seconds=None)
            raw=b"original";receipt={"sha256":sha256(raw).hexdigest(),"bytes":len(raw)}
            with journal_scope(journal):
                remote.fail_after_commit=True
                persist_original_once(rawroot,"first.html",raw,receipt)
                persist_original_once(rawroot,"second.html",raw,receipt)
            self.assertEqual(journal.report()["confirmed"],1)
            self.assertEqual((rawroot/"first.html").read_bytes(),raw)
            recovered=journal.recover(root/"recovered")
            self.assertEqual(recovered["restored"],1)
            self.assertIn("UNCONFIRMED",recovered["files"]["first.html"])
            self.assertEqual((root/"recovered"/"second.html").read_bytes(),raw)

class LiveRouteConnectionTests(unittest.TestCase):
    def test_live_pc_keeps_durable_reuse_when_sp_fallback_added(self):
        import os
        from diagnostics.kyoto_weekend_capture import capture
        from diagnostics.kyoto_durable_market_reuse import DurableMarketReuse
        from diagnostics.kyoto_durable_raw_journal import _ACTIVE,RawOriginalJournal
        from contextlib import ExitStack
        from tests.test_p1_generic_shared_claim import env
        from tests.test_kyoto_turso_capture_claims import FakeRemote,URL,TOKEN
        from diagnostics.kyoto_turso_capture_claims import TursoCaptureClaims
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);seen=[]
            day="20261205"
            db=TursoCaptureClaims(url=URL,token=TOKEN,transport=FakeRemote(root/"remote.sqlite"))
            def observe(path,**kw):
                Path(path).mkdir()
                return {"state":"OFFLINE_MOCK","http_requests_started":0}
            def run(path,**kw):
                seen.append((kw.get("durable_reuse"),kw.get("sp_resolver"),_ACTIVE.get()))
                return {"records":[],"verified_dual_market_races":0}
            ctx={"enabled":True,"claim_client":db,"claim_slot":"utc-0015","claim_owner":"worker_one","claim_now_epoch":10000}
            e={**env(),"KYOTO_TARGET_DAY":day,"GITHUB_EVENT_NAME":"workflow_dispatch","GITHUB_RUN_ID":"123","GITHUB_RUN_ATTEMPT":"1",
               "KYOTO_WEEKEND_HTTP_APPROVED":"YES","ARCHIVE_KEY":"ab"*32,
               "KYOTO_DURABLE_MARKET_ACTIVATE":"YES","KYOTO_DURABLE_ORIGINAL_ACTIVATE":"YES","KYOTO_SHARED_TRANSPORT_ACTIVATE":"NO"}
            with ExitStack() as stack:
                stack.enter_context(patch.dict(os.environ,e))
                stack.enter_context(patch("diagnostics.kyoto_impl30_nextday_adaptation.recover",return_value=("BASELINE","TEST")))
                stack.enter_context(patch("diagnostics.kyoto_nov15_two_original_observer.observe",side_effect=observe))
                stack.enter_context(patch("diagnostics.kyoto_g03_weekend_bridge.iter_after_observer",return_value=iter(())))
                stack.enter_context(patch("diagnostics.kyoto_weekend_remote_claim_runtime.active_claims_for_weekend",return_value=ctx))
                stack.enter_context(patch("diagnostics.kyoto_g06_all12_capture.run_twelve",side_effect=run))
                stack.enter_context(patch("diagnostics.kyoto_g05_official_track.capture_kyoto_track",side_effect=ValueError("offline")))
                capture(day,"PC",str(root/"raw"),live=True,opener=SimpleNamespace(open=lambda *a,**kw:self.fail("unexpected HTTP")))
            self.assertEqual(len(seen),1)
            self.assertIsInstance(seen[0][0],DurableMarketReuse)
            self.assertTrue(callable(seen[0][1]))
            self.assertIsInstance(seen[0][2],RawOriginalJournal)
            self.assertIsNone(_ACTIVE.get())

class ReadinessTests(unittest.TestCase):
    def test_only_approved_main_proof_reads_existing_database(self):
        from diagnostics.kyoto_p1_coordinator_readiness import inspect
        from diagnostics.kyoto_durable_original_checkpoint import DurableOriginalCheckpoint
        from diagnostics.kyoto_turso_capture_claims import TursoCaptureClaims
        from tests.test_p1_generic_shared_claim import env
        from tests.test_kyoto_turso_capture_claims import FakeRemote,URL,TOKEN
        with tempfile.TemporaryDirectory() as tmp:
            transport=FakeRemote(Path(tmp)/"remote.sqlite")
            client=TursoCaptureClaims(url=URL,token=TOKEN,transport=transport)
            client.prepare_schema();DurableOriginalCheckpoint(client,"ab"*32).prepare_schema()
            e={**env(),"GITHUB_EVENT_NAME":"push","GITHUB_JOB":"verify","GITHUB_WORKFLOW_REF":"papaneko-ai/kyoto-keiba-ai/.github/workflows/impl97-handoff-release.yml@refs/heads/main"}
            report=inspect(e,transport=transport)
            self.assertTrue(report["claim_schema_readable"])
            self.assertTrue(report["original_schema_readable"])
            self.assertGreater(report["allocated_db_bytes"],0)
            self.assertFalse(report["remote_write_verified"])
            self.assertFalse(report["provider_quota_verified"])
            for change in ({"GITHUB_REF":"refs/heads/test"},{"GITHUB_EVENT_NAME":"pull_request"},{"KYOTO_SHARED_CLAIM_PRODUCTION_APPROVED":"NO"}):
                result=inspect({**e,**change},transport=object())
                self.assertFalse(result["claim_schema_readable"])
                self.assertFalse(result["original_schema_readable"])


class DurableRecoveryIsolationTests(unittest.TestCase):
    def test_bad_index_entries_do_not_veto_valid_original(self):
        import json
        from hashlib import sha256
        from diagnostics.kyoto_durable_original_checkpoint import DurableOriginalCheckpoint
        from diagnostics.kyoto_durable_raw_journal import RawOriginalJournal,INDEX
        from diagnostics.kyoto_turso_capture_claims import TursoCaptureClaims
        from tests.test_kyoto_turso_capture_claims import FakeRemote,URL,TOKEN
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);rawroot=root/"raw";rawroot.mkdir()
            ck=DurableOriginalCheckpoint(TursoCaptureClaims(url=URL,token=TOKEN,transport=FakeRemote(root/"remote.sqlite")),"ab"*32)
            ck.prepare_schema()
            journal=RawOriginalJournal(ck,rawroot,"raw/20261205/100/1/pc",operation_seconds=None)
            raw=b"exact original";receipt={"sha256":sha256(raw).hexdigest(),"bytes":len(raw)}
            journal.record(rawroot/"valid.html",raw,receipt)
            self.assertEqual(journal.report()["confirmed"],1)
            original=ck.client._single
            def mixed(sql,*args):
                if sql==INDEX:
                    return [[json.dumps(["valid.html",{"bad":1},"../unsafe.html","valid.html",None])]]
                return original(sql,*args)
            with patch.object(ck.client,"_single",side_effect=mixed):
                result=journal.recover(root/"restored")
            self.assertEqual(result["restored"],1)
            self.assertEqual((root/"restored"/"valid.html").read_bytes(),raw)
            self.assertFalse((root/"unsafe.html").exists())
            self.assertEqual([x["state"] for x in result["index_issues"]],
                ["INVALID_INDEX_ENTRY","INVALID_INDEX_ENTRY","DUPLICATE_INDEX_ENTRY","INVALID_INDEX_ENTRY"])
            self.assertFalse(result["full_batch_verified"])
            self.assertFalse(result["prediction_ready"])

    def test_readiness_distinguishes_missing_and_present_schema(self):
        from diagnostics.kyoto_p1_coordinator_readiness import inspect
        from diagnostics.kyoto_durable_original_checkpoint import DurableOriginalCheckpoint
        from diagnostics.kyoto_turso_capture_claims import TursoCaptureClaims
        from tests.test_p1_generic_shared_claim import env
        from tests.test_kyoto_turso_capture_claims import FakeRemote,URL,TOKEN
        with tempfile.TemporaryDirectory() as tmp:
            transport=FakeRemote(Path(tmp)/"remote.sqlite")
            client=TursoCaptureClaims(url=URL,token=TOKEN,transport=transport)
            client.prepare_schema()
            e={**env(),"GITHUB_EVENT_NAME":"push","GITHUB_JOB":"verify","GITHUB_WORKFLOW_REF":"papaneko-ai/kyoto-keiba-ai/.github/workflows/impl97-handoff-release.yml@refs/heads/main"}
            before=inspect(e,transport=transport)
            self.assertEqual(before["claim_schema_state"],"PRESENT_READABLE")
            self.assertEqual(before["original_schema_state"],"ABSENT_FROM_READABLE_CATALOG")
            self.assertFalse(before["remote_write_verified"])
            DurableOriginalCheckpoint(client,"ab"*32).prepare_schema()
            after=inspect(e,transport=transport)
            self.assertEqual(after["original_schema_state"],"PRESENT_READABLE")
            self.assertFalse(after["provider_quota_verified"])

class SPDURABLEConnectionTests(unittest.TestCase):
    def test_sp_scope_and_actual_source_original_recovered(self):
        from diagnostics.kyoto_weekend_remote_claim_runtime import active_original_journal
        from diagnostics.kyoto_durable_original_checkpoint import DurableOriginalCheckpoint
        from diagnostics.kyoto_durable_raw_journal import journal_scope
        from diagnostics.kyoto_sp_observed_source import capture_verified_sp_seed
        from diagnostics.kyoto_turso_capture_claims import TursoCaptureClaims
        from tests.test_kyoto_turso_capture_claims import FakeRemote,URL,TOKEN
        from tests.test_p1_generic_shared_claim import env
        from hashlib import sha256
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);stage=root/"sp";stage.mkdir()
            db=FakeRemote(root/"remote.sqlite")
            DurableOriginalCheckpoint(TursoCaptureClaims(url=URL,token=TOKEN,transport=db),"ab"*32).prepare_schema()
            e={**env(),"GITHUB_JOB":"sp","GITHUB_RUN_ID":"123","GITHUB_RUN_ATTEMPT":"1",
               "KYOTO_TARGET_DAY":"20261205","KYOTO_WEEKEND_HTTP_APPROVED":"YES",
               "KYOTO_DURABLE_ORIGINAL_ACTIVATE":"YES","ARCHIVE_KEY":"ab"*32}
            journal=active_original_journal("20261205",stage,"sp",environ=e,transport=db)
            journal.operation_seconds=None
            raw=b"exact observed SP HTML"
            page={"raw":raw,"sha256":sha256(raw).hexdigest(),"bytes":len(raw),
                  "captured_at_utc":"2026-12-05T00:00:00Z"}
            with journal_scope(journal),patch("diagnostics.kyoto_sp_observed_source.http_fetch",return_value=page):
                result=capture_verified_sp_seed(stage,race_day="20261205",race_number=1,
                    source_url="https://sp.jra.jp/JRADB/accessD.html?CNAME=sw01race0120261205%2FAA",
                    opener=object())
            self.assertTrue(result["racecard_fetched"])
            self.assertEqual(journal.report()["confirmed"],1)
            recovered=journal.recover(root/"restored")
            self.assertEqual(recovered["restored"],1)
            self.assertEqual((root/"restored"/"official_sp_racecard.html").read_bytes(),raw)
            self.assertIsNone(active_original_journal("20261205",stage,"sp",
                environ={**e,"KYOTO_DURABLE_ORIGINAL_ACTIVATE":"NO"},transport=object()))
            for change in ({"GITHUB_JOB":"pc"},{"GITHUB_REF":"refs/heads/research"},{"KYOTO_WEEKEND_HTTP_APPROVED":"NO"}):
                with self.assertRaises(ValueError):
                    active_original_journal("20261205",stage,"sp",environ={**e,**change},transport=object())

    def test_auxiliary_track_original_uses_same_journal(self):
        from diagnostics.kyoto_weekend_remote_claim_runtime import active_original_journal
        from diagnostics.kyoto_durable_original_checkpoint import DurableOriginalCheckpoint
        from diagnostics.kyoto_durable_raw_journal import journal_scope
        from diagnostics.kyoto_g05_official_track import capture_kyoto_track
        from diagnostics.kyoto_turso_capture_claims import TursoCaptureClaims
        from tests.test_kyoto_turso_capture_claims import FakeRemote,URL,TOKEN
        from tests.test_p1_generic_shared_claim import env
        from tests.test_kyoto_g05_official_track import html,DAY
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);rawroot=root/"aux";rawroot.mkdir()
            db=FakeRemote(root/"remote.sqlite")
            DurableOriginalCheckpoint(TursoCaptureClaims(url=URL,token=TOKEN,transport=db),"ab"*32).prepare_schema()
            e={**env(),"GITHUB_JOB":"auxiliary","GITHUB_RUN_ID":"123","GITHUB_RUN_ATTEMPT":"1",
               "KYOTO_TARGET_DAY":DAY,"KYOTO_AUX_HTTP_APPROVED":"YES","KYOTO_WEEKEND_HTTP_APPROVED":"NO",
               "KYOTO_DURABLE_ORIGINAL_ACTIVATE":"YES","ARCHIVE_KEY":"ab"*32}
            journal=active_original_journal(DAY,rawroot,"auxiliary",environ=e,transport=db)
            journal.operation_seconds=None
            raw=html()
            with journal_scope(journal):
                result=capture_kyoto_track(rawroot,DAY,lambda _:raw,lambda:"2026-11-21T01:01:00Z",allowed=True)
            self.assertEqual(result["weather"],"晴")
            self.assertEqual(journal.report()["confirmed"],1)
            recovered=journal.recover(root/"restored")
            self.assertEqual(recovered["restored"],1)
            self.assertEqual((root/"restored"/"g05_official_kyoto_track.html").read_bytes(),raw)
            self.assertFalse(recovered["prediction_ready"])
