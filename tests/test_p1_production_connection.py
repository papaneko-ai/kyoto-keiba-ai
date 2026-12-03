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
