import sqlite3
import tempfile
import unittest
from pathlib import Path
from diagnostics.kyoto_shared_transport_lease import KEY,SharedTransportBusy,SharedTransportLease
from diagnostics.kyoto_turso_capture_claims import TABLE,TursoCaptureClaims,TursoClaimUnconfirmed
from tests.test_kyoto_turso_capture_claims import FakeRemote,URL,TOKEN

class TransportLease(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.path=Path(t.name)/"test.sqlite"
        self.remote=FakeRemote(self.path)
        self.client=TursoCaptureClaims(url=URL,token=TOKEN,transport=self.remote)
        self.client.prepare_schema()
        self.a=SharedTransportLease(self.client,"worker_one")
        self.b=SharedTransportLease(TursoCaptureClaims(url=URL,token=TOKEN,transport=self.remote),"worker_two")
    def expire(self):
        with sqlite3.connect(self.path) as db:
            db.execute(f"UPDATE {TABLE} SET expires_at=0 WHERE claim_key=?",(KEY,))
    def test_active_lease_and_cooldown_block_other_worker(self):
        with self.a.request(wait_seconds=0) as gen:
            self.assertEqual(gen,1)
            with self.assertRaises(SharedTransportBusy):
                self.b.acquire(wait_seconds=0)
        with self.assertRaises(SharedTransportBusy):
            self.b.acquire(wait_seconds=0)
        self.expire()
        self.assertEqual(self.b.acquire(wait_seconds=0),2)
    def test_expired_worker_fenced(self):
        gen=self.a.acquire(wait_seconds=0)
        self.expire()
        newer=self.b.acquire(wait_seconds=0)
        with self.assertRaises(TursoClaimUnconfirmed):
            self.a.release(gen)
        self.b.release(newer)
    def test_unknown_mutation_does_not_call_source(self):
        self.remote.fail_after_commit=True
        calls=[]
        with self.assertRaises(TursoClaimUnconfirmed):
            with self.a.request(wait_seconds=0):
                calls.append("source")
        self.assertEqual(calls,[])
        with self.assertRaises(SharedTransportBusy):
            self.b.acquire(wait_seconds=0)
    def test_original_source_error_not_masked(self):
        with self.assertRaisesRegex(OSError,"official refusal"):
            with self.a.request(wait_seconds=0):
                self.remote.fail_after_commit=True
                raise OSError("official refusal")
    def test_no_change_to_legacy_claim(self):
        from diagnostics.kyoto_shared_capture_reservation import key
        k=key(day="20261121",slot=0,race=1,channel="PC",market="racecard")
        self.assertTrue(self.client.claim(claim_key=k,owner="worker_one",now_epoch=10000)["must_fetch"])
        with self.a.request(wait_seconds=0):
            self.assertEqual(self.client.observe(k)["expires_at"],10180)
