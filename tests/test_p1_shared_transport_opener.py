import signal
import unittest
from diagnostics.kyoto_shared_transport_opener import LeasedSourceOpener,SharedTransportUnavailable,_OperationTimer
from diagnostics.kyoto_turso_capture_claims import TursoClaimUnconfirmed

class Lease:
    def __init__(self):
        self.active=False
        self.release_error=False
        self.advance=lambda:None
    def acquire(self,**kw):
        assert not self.active
        self.active=True
        self.advance()
        return 1
    def release(self,generation):
        assert self.active and generation==1
        self.active=False
        if self.release_error:raise TursoClaimUnconfirmed("unknown")

class Timer:
    @staticmethod
    def check_available():pass
    def __init__(self,seconds):self.seconds=seconds
    def start(self):pass
    def stop(self):pass

class Response:
    def __init__(self,lease):self.lease=lease
    def read(self,*args):
        assert self.lease.active
        return b"official bytes"
    def close(self):assert self.lease.active

class OpenerTests(unittest.TestCase):
    def setUp(self):
        self.lease=Lease();self.calls=[];self.states=[];self.now=0
        self.source=type("Opener",(),{})()
        def open_source(request,timeout):
            self.assertTrue(self.lease.active)
            self.calls.append((request,timeout))
            return Response(self.lease)
        self.source.open=open_source
        self.wrapper=LeasedSourceOpener(self.source,self.lease,clock=lambda:self.now,
            deadline=lambda:20,report=self.states.append,timer_factory=Timer)
    def test_lease_covers_read_and_close(self):
        with self.wrapper.open("observed-source",timeout=30) as response:
            self.assertEqual(response.read(),b"official bytes")
            self.assertTrue(self.lease.active)
        self.assertFalse(self.lease.active)
        self.assertEqual(self.calls,[("observed-source",20)])
        self.assertIn("RELEASE_CONFIRMED",self.states)
    def test_wait_crosses_deadline_no_http(self):
        self.lease.advance=lambda:setattr(self,"now",20)
        with self.assertRaises(SharedTransportUnavailable):
            self.wrapper.open("observed-source",timeout=30)
        self.assertFalse(self.lease.active)
        self.assertEqual(self.calls,[])
    def test_original_open_error_preserved(self):
        def refuse(*args,**kwargs):raise OSError("official refusal")
        self.source.open=refuse
        self.lease.release_error=True
        with self.assertRaisesRegex(OSError,"official refusal"):
            self.wrapper.open("observed-source",timeout=10)
        self.assertIn("RELEASE_UNCONFIRMED:TursoClaimUnconfirmed",self.states)
    def test_valid_bytes_survive_release_failure(self):
        self.lease.release_error=True
        with self.wrapper.open("observed-source",timeout=10) as response:
            data=response.read()
        self.assertEqual(data,b"official bytes")
        self.assertIn("RELEASE_UNCONFIRMED:TursoClaimUnconfirmed",self.states)
    def test_real_timer_restores_prior_handler(self):
        old=signal.getsignal(signal.SIGALRM)
        timer=_OperationTimer(30)
        timer.start()
        try:
            with self.assertRaises(SharedTransportUnavailable):
                signal.raise_signal(signal.SIGALRM)
        finally:timer.stop()
        self.assertEqual(signal.getsignal(signal.SIGALRM),old)
        self.assertEqual(signal.getitimer(signal.ITIMER_REAL),(0.0,0.0))
