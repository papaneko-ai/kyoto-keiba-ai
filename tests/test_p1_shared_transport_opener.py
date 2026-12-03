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

class RuntimeScopeTests(unittest.TestCase):
    def test_explicit_generic_job_scope(self):
        from diagnostics.kyoto_weekend_remote_claim_runtime import active_transport_for_meeting
        from diagnostics.kyoto_shared_capture_reservation import ReservationError
        from tests.test_p1_generic_shared_claim import env,DAY
        e={**env(),"KYOTO_SHARED_TRANSPORT_ACTIVATE":"YES"}
        for job in ("pc","sp","auxiliary"):
            lease=active_transport_for_meeting(DAY,environ={**e,"GITHUB_JOB":job})
            self.assertTrue(lease.owner.endswith("_"+job+"_1"))
        self.assertIsNone(active_transport_for_meeting(DAY,environ=env()))
        for change in ({"GITHUB_REF":"refs/heads/test"},{"GITHUB_JOB":"postrace"},
                       {"GITHUB_RUN_ATTEMPT":"0"},{"KYOTO_SHARED_CLAIM_PRODUCTION_APPROVED":"NO"}):
            with self.assertRaises(ReservationError):
                active_transport_for_meeting(DAY,environ={**e,**change})
    def test_sp_actual_observed_source_opener_is_wrapped(self):
        import os,tempfile
        from pathlib import Path
        from unittest.mock import patch
        from diagnostics.kyoto_weekend_capture import capture
        lease=Lease()
        source=type("Opener",(),{})()
        seen=[]
        def open_source(request,timeout):
            self.assertTrue(lease.active)
            seen.append(request)
            return Response(lease)
        source.open=open_source
        def discover(root,*,day,opener,pacer):
            self.assertIsInstance(opener,LeasedSourceOpener)
            with opener.open("observed-SP-navigation",timeout=12) as response:
                self.assertEqual(response.read(),b"official bytes")
            Path(root).mkdir()
            (Path(root)/"official_sp_discovery_1.html").write_bytes(b"official bytes")
            return {"state":"SP_NO_LINK","network_requests_started":1,"racecard_url":""}
        with tempfile.TemporaryDirectory() as root,patch.dict(os.environ,
                {"KYOTO_TARGET_DAY":"20261121","GITHUB_EVENT_NAME":"workflow_dispatch",
                 "KYOTO_WEEKEND_HTTP_APPROVED":"YES","ARCHIVE_KEY":"ab"*32}),patch(
                "diagnostics.kyoto_weekend_remote_claim_runtime.active_transport_for_meeting",return_value=lease),patch(
                "diagnostics.kyoto_impl30_nextday_adaptation.recover",return_value=("BASELINE","TEST")),patch(
                "diagnostics.kyoto_weekend_sp_discovery.discover",side_effect=discover):
            out=capture("20261121","SP",str(Path(root)/"raw"),live=True,opener=source)
            self.assertEqual(out["state"],"SP_NO_LINK")
            self.assertEqual((Path(root)/"raw"/"official_sp_discovery_1.html").read_bytes(),b"official bytes")
        self.assertEqual(seen,["observed-SP-navigation"])
        self.assertFalse(lease.active)

class AuxiliaryLeaseDeadlineTests(unittest.TestCase):
    def test_auxiliary_wait_respects_track_reserve(self):
        from diagnostics.kyoto_impl30_auxiliary_refresh import bounded_auxiliary_fetch,KYOTO_TRACK_PAGE
        lease=Lease()
        clock=[0.0]
        source=type("Opener",(),{})()
        calls=[]
        def open_source(request,timeout):
            calls.append(request)
            return Response(lease)
        source.open=open_source
        wrapper=LeasedSourceOpener(source,lease,clock=lambda:clock[0],timer_factory=Timer)
        pacer=type("Pacer",(),{"before_request":lambda self:None})()
        def read(client,url):
            with client.open(url,timeout=12) as reply:return reply.read()
        fetch,state=bounded_auxiliary_fetch(wrapper,lambda:True,
            monotonic=lambda:clock[0],pacer=pacer,read=read)
        lease.advance=lambda:clock.__setitem__(0,165.0)
        with self.assertRaises(SharedTransportUnavailable):
            fetch("https://jra.jp/JRADB/accessD.html")
        self.assertEqual(calls,[])
        self.assertEqual(fetch(KYOTO_TRACK_PAGE),b"official bytes")
        self.assertEqual(calls,[KYOTO_TRACK_PAGE])
    def test_auxiliary_recovery_rechecks_race_start_after_wait(self):
        from datetime import datetime,timezone,timedelta
        from urllib.request import Request
        from diagnostics.kyoto_impl39_aux_gap_recovery import RecoveryTransport
        lease=Lease()
        clock=[0.0]
        now=datetime(2026,11,21,tzinfo=timezone.utc)
        source=type("Opener",(),{})()
        source.open=lambda *args,**kw:self.fail("official request past cutoff")
        wrapper=LeasedSourceOpener(source,lease,clock=lambda:clock[0],timer_factory=Timer)
        pacer=type("Pacer",(),{"before_request":lambda self:None})()
        transport=RecoveryTransport(wrapper,lambda:True,pacer,{"requests":0,"refused":False},
            start=0,monotonic=lambda:clock[0])
        transport.clock=lambda:(now+timedelta(seconds=clock[0])).isoformat()
        transport.race_cutoff=now+timedelta(seconds=3)
        lease.advance=lambda:clock.__setitem__(0,4.0)
        with self.assertRaises(SharedTransportUnavailable):
            transport.open(Request("https://jra.jp/JRADB/accessO.html"),timeout=12)
        self.assertFalse(lease.active)
