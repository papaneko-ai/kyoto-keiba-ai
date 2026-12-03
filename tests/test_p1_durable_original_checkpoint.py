import os
import sqlite3
import tempfile
import unittest
from pathlib import Path
from diagnostics.kyoto_durable_original_checkpoint import CHUNK,MAX_ORIGINAL,TABLE,DurableOriginalCheckpoint,CheckpointError
from diagnostics.kyoto_turso_capture_claims import TursoCaptureClaims,TursoClaimUnconfirmed
from tests.test_kyoto_turso_capture_claims import FakeRemote,URL,TOKEN

IDENTITY="20270104/utc-0015/pc/123/1/r01/official.html"

class DurableCheckpointTests(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.path=Path(t.name)/"remote.sqlite"
        self.remote=FakeRemote(self.path)
        self.client=TursoCaptureClaims(url=URL,token=TOKEN,transport=self.remote)
        self.a=DurableOriginalCheckpoint(self.client,"ab"*32)
        self.a.prepare_schema()
    def fresh(self,key="ab"*32):
        return DurableOriginalCheckpoint(TursoCaptureClaims(url=URL,token=TOKEN,transport=FakeRemote(self.path)),key)
    def count(self):
        with sqlite3.connect(self.path) as db:
            return db.execute(f"SELECT count(*) FROM {TABLE}").fetchone()[0]
    def test_new_runner_restores_exact_multichunk_bytes(self):
        data=os.urandom(CHUNK+137)
        receipt=self.a.put(IDENTITY,data)
        self.assertTrue(receipt["restored"])
        self.assertEqual(self.fresh().restore(IDENTITY),data)
        self.assertEqual(self.count(),3)
        self.assertTrue(self.fresh().put(IDENTITY,data)["reused"])
        self.assertEqual(self.count(),3)
        with self.assertRaises(CheckpointError):
            self.fresh().put(IDENTITY,b"other")
    def test_ciphertext_only_and_wrong_key(self):
        raw=b"private-original-not-plaintext-in-store"
        self.a.put(IDENTITY,raw)
        with sqlite3.connect(self.path) as db:
            payloads=db.execute(f"SELECT payload FROM {TABLE}").fetchall()
        self.assertTrue(all(raw.decode() not in row[0] for row in payloads))
        with self.assertRaisesRegex(CheckpointError,"authentication"):
            self.fresh("cd"*32).restore(IDENTITY)
    def test_tampered_and_missing_chunks_never_restore(self):
        self.a.put(IDENTITY,b"source")
        with sqlite3.connect(self.path) as db:
            db.execute(f"UPDATE {TABLE} SET payload='AAAA' WHERE part_no=0")
        with self.assertRaises(CheckpointError):self.fresh().restore(IDENTITY)
        with sqlite3.connect(self.path) as db:
            db.execute(f"DELETE FROM {TABLE} WHERE part_no=0")
        with self.assertRaisesRegex(CheckpointError,"part_missing"):self.fresh().restore(IDENTITY)
    def test_partial_write_without_manifest_not_credit(self):
        original=self.remote.post
        def fail_write(*args,**kw):
            if kw["json"]["requests"][0]["stmt"]["sql"].startswith("INSERT"):
                self.remote.fail_after_commit=True
            return original(*args,**kw)
        self.remote.post=fail_write
        with self.assertRaises(TursoClaimUnconfirmed):
            self.a.put(IDENTITY,b"source")
        self.assertIsNone(self.fresh().restore(IDENTITY))
        self.assertTrue(self.fresh().put(IDENTITY,b"source")["restored"])
        self.assertEqual(self.fresh().restore(IDENTITY),b"source")
    def test_size_and_identity_checked(self):
        for data in (b"",b"x"*(MAX_ORIGINAL+1)):
            with self.assertRaises(CheckpointError):self.a.put(IDENTITY,data)
        with self.assertRaises(CheckpointError):self.a.put("bad\nidentity",b"source")
        self.assertEqual(self.count(),0)
