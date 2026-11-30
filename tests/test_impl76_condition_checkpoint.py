import tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from diagnostics import kyoto_impl44_moisture_capture as moisture
from diagnostics import kyoto_impl36_cushion_capture as cushion
from diagnostics.kyoto_nov15_encrypted_evidence import encrypt_evidence,decrypt_evidence
from tests.test_kyoto_impl44_moisture_capture import fixture
from tests.test_kyoto_impl36_cushion_capture import RAW
KEY="11"*32
REPO="papaneko-ai/kyoto-keiba-ai"
CASES=((moisture,"20261129","2026-11-29T00:30:00Z",fixture(),"parse_original"),
       (cushion,"20261128","2026-11-28T00:31:00Z",RAW,"parse_official"))
class ConditionCheckpoint(unittest.TestCase):
    def test_interrupted_parser_leaves_authenticated_replayable_original(self):
        for module,day,stamp,raw,parser in CASES:
            with self.subTest(module=module.__name__),tempfile.TemporaryDirectory() as d:
                root=Path(d);sealed=root/"checkpoint";decoded=root/"decoded"
                calls=[]
                def fetch(url):
                    calls.append(url)
                    return raw
                def checkpoint(p):
                    encrypt_evidence(p,sealed,key_hex=KEY,repo=REPO,run_id="123",day=day)
                with patch.object(module,parser,side_effect=KeyboardInterrupt):
                    with self.assertRaises(KeyboardInterrupt):
                        module.capture(root/"raw",day,fetch,lambda:stamp,checkpoint=checkpoint)
                self.assertEqual(calls,[module.URL])
                decrypt_evidence(sealed,decoded,key_hex=KEY,repo=REPO,run_id="123",day=day)
                self.assertEqual((decoded/module.ORIGINAL).read_bytes(),raw)
                self.assertIsNotNone(module.replay(decoded,day))
                self.assertFalse(module.replay(decoded,day)["prediction_ready"])
    def test_checkpoint_failure_keeps_normal_capture(self):
        for module,day,stamp,raw,parser in CASES:
            with self.subTest(module=module.__name__),tempfile.TemporaryDirectory() as d:
                def failed(_):raise OSError()
                root=Path(d)/"raw"
                r=module.capture(root,day,lambda _:raw,lambda:stamp,checkpoint=failed)
                self.assertEqual(r["checkpoint_error_class"],"OSError")
                self.assertIsNotNone(r.get("observation"))
                self.assertIsNotNone(module.replay(root,day))
    def test_failed_http_does_not_create_original_checkpoint(self):
        for module,day,stamp,raw,parser in CASES:
            with self.subTest(module=module.__name__),tempfile.TemporaryDirectory() as d:
                def failed(_):raise TimeoutError()
                r=module.capture(Path(d)/"raw",day,failed,lambda:stamp,checkpoint=lambda _:self.fail("no original"))
                self.assertEqual(r["state"],"REQUEST_FAILED")
