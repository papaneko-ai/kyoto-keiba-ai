import os,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from diagnostics import kyoto_nov15_encrypted_evidence as crypto
from diagnostics.kyoto_weekend_capture import seal
DAY="20261129";KEY="ab"*32;REPO="papaneko-ai/kyoto-keiba-ai"
class Tests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup);self.root=Path(tmp.name)
        self.src=self.root/"raw";self.src.mkdir();self.out=self.root/"sealed"
        (self.src/"receipt.json").write_bytes(b'{"state":"partial"}')
        (self.src/"official_meeting.html").write_bytes(b"original bytes")
        p=patch.dict(os.environ,{"KYOTO_TARGET_DAY":DAY});p.start();self.addCleanup(p.stop)
    def perform(self,**kwargs):
        return seal(DAY,str(self.src),str(self.out),key=KEY,repo=REPO,run_id="123",**kwargs)
    def test_strict_success_authenticates_every_byte_before_removing_original(self):
        real=crypto.decrypt_evidence
        calls=[]
        def checked(*args,**kwargs):
            self.assertTrue(self.src.is_dir());self.assertFalse(self.out.exists())
            calls.append("reopen")
            return real(*args,**kwargs)
        with patch.object(crypto,"decrypt_evidence",side_effect=checked):
            result=self.perform()
        self.assertEqual(calls,["reopen"])
        self.assertTrue(result["roundtrip_verified"])
        self.assertFalse(self.src.exists())
        real(self.out,self.root/"reopened",key_hex=KEY,repo=REPO,run_id="123")
        self.assertEqual((self.root/"reopened"/"official_meeting.html").read_bytes(),b"original bytes")
    def test_tampered_readback_retains_source_and_never_publishes_bad_strict_archive(self):
        real=crypto.decrypt_evidence
        def bad(*args,**kwargs):
            result=real(*args,**kwargs)
            (Path(args[1])/"official_meeting.html").write_bytes(b"wrong")
            return result
        with patch.object(crypto,"decrypt_evidence",side_effect=bad):
            with self.assertRaisesRegex(ValueError,"roundtrip_mismatch"):self.perform(salvage_partial=False)
        self.assertFalse(self.out.exists());self.assertEqual((self.src/"official_meeting.html").read_bytes(),b"original bytes")
    def test_strict_readback_failure_can_recover_using_existing_salvage(self):
        real=crypto.decrypt_evidence
        calls=[]
        def first_bad(*args,**kwargs):
            calls.append(1)
            if len(calls)==1:raise ValueError("simulated readback failure")
            return real(*args,**kwargs)
        with patch.object(crypto,"decrypt_evidence",side_effect=first_bad):
            result=self.perform()
        self.assertEqual(len(calls),2);self.assertTrue(result["roundtrip_verified"]);self.assertTrue(self.src.is_dir())
        self.assertEqual(result["salvage_receipt"]["state"],"PARTIAL_ARCHIVE_SALVAGED_NOT_SOURCE_VERIFIED")
        real(self.out,self.root/"reopened",key_hex=KEY,repo=REPO,run_id="123")
        self.assertEqual((self.root/"reopened"/"official_meeting.html").read_bytes(),b"original bytes")
