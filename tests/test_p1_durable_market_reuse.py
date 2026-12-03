import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from diagnostics.kyoto_g06_all12_capture import run_twelve
from diagnostics.kyoto_turso_capture_claims import TursoCaptureClaims
from diagnostics.kyoto_durable_original_checkpoint import DurableOriginalCheckpoint,TABLE
from diagnostics.kyoto_durable_market_reuse import DurableMarketReuse
from tests.test_kyoto_turso_capture_claims import FakeRemote,URL,TOKEN
from tests.test_kyoto_g06_claim_execution import records,capture_mock

KEY="v3:20261121:utc-0015:11:PC:racecard"

class DurableMarketTests(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.root=Path(t.name)
        self.path=self.root/"remote.sqlite"
        self.calls=[]
        db=self.client()
        db.prepare_schema()
        DurableOriginalCheckpoint(db,"ab"*32).prepare_schema()
    def client(self):
        return TursoCaptureClaims(url=URL,token=TOKEN,transport=FakeRemote(self.path))
    def batch(self,name,slot="utc-0015",owner="worker_one",reuse=True,client=None):
        db=client or self.client()
        durable=DurableMarketReuse(DurableOriginalCheckpoint(db,"ab"*32)) if reuse else None
        def collect(out,**kwargs):
            self.calls.append(kwargs["race_spec"].race_number)
            return capture_mock(out,**kwargs)
        with patch("diagnostics.kyoto_g06_all12_capture.capture_hybrid",side_effect=collect):
            return run_twelve(self.root/name,records=records(),authorized_live_http=True,
                claim_client=db,claim_slot=slot,claim_owner=owner,claim_now_epoch=10000,
                durable_reuse=durable)
    def test_second_runner_replays_originals_without_market_http(self):
        first=self.batch("first")
        second=self.batch("second",owner="worker_two")
        self.assertEqual(self.calls,[11])
        self.assertEqual(first["records"][10]["claim_commit_state"],"COMMITTED")
        self.assertEqual(second["records"][10]["state"],"DURABLE_ORIGINALS_REUSED")
        self.assertEqual(second["verified_dual_market_races"],1)
        self.assertEqual(second["downstream_source_ready_races"],1)
        for p in (self.root/"first"/"r11").rglob("*"):
            if p.is_file():
                self.assertEqual(p.read_bytes(),(self.root/"second"/"r11"/p.relative_to(self.root/"first"/"r11")).read_bytes())
        self.assertFalse(second["prediction_ready"])
    def test_missing_remote_archive_reopens_exact_generation(self):
        self.batch("first")
        with sqlite3.connect(self.path) as db:db.execute(f"DELETE FROM {TABLE}")
        result=self.batch("second",owner="worker_two")
        self.assertEqual(self.calls,[11,11])
        self.assertEqual(result["verified_dual_market_races"],1)
        self.assertEqual(self.client().observe(KEY)["generation"],2)
        self.assertEqual(self.batch("third",owner="worker_three")["verified_dual_market_races"],1)
        self.assertEqual(self.calls,[11,11])
    def test_next_slot_and_legacy_rollback_not_blocked(self):
        self.batch("first")
        self.batch("nextslot",slot="utc-0115",owner="worker_two")
        self.batch("old",reuse=False)
        self.assertEqual(self.calls,[11,11,11])
    def test_unknown_restore_does_not_reopen_or_start_uncoordinated_market(self):
        from diagnostics.kyoto_turso_capture_claims import TursoClaimUnconfirmed
        self.batch("first")
        with patch("diagnostics.kyoto_durable_market_reuse.DurableMarketReuse.restore",
                   side_effect=TursoClaimUnconfirmed("unknown")):
            result=self.batch("unknown",owner="worker_two")
        self.assertEqual(result["verified_dual_market_races"],0)
        self.assertEqual(self.calls,[11])
        self.assertEqual(self.client().observe(KEY)["generation"],1)
    def test_storage_failure_preserves_local_originals_and_releases(self):
        with patch("diagnostics.kyoto_durable_market_reuse.DurableMarketReuse.publish",side_effect=OSError("disk")):
            first=self.batch("first")
        self.assertEqual(first["verified_dual_market_races"],1)
        self.assertTrue((self.root/"first"/"r11"/"pc"/"receipt.json").is_file())
        self.assertEqual(self.client().observe(KEY)["state"],"LEASED")
        second=self.batch("second",owner="worker_two")
        self.assertEqual(second["verified_dual_market_races"],1)
        self.assertEqual(self.calls,[11,11])
