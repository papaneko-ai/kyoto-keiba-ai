"""Opt-in HTTP opener boundary for shared source transport.

GitHub Linux main-thread runtime only. Existing official navigation, HTTP
policy and no-redirect opener remain unchanged. The lease covers open, read,
and close. A release failure must not discard bytes or hide official refusal.
"""
from __future__ import annotations
from contextlib import contextmanager
from contextvars import ContextVar
import signal
import threading
import time
from diagnostics.kyoto_turso_capture_claims import TursoClaimUnconfirmed
from diagnostics.kyoto_shared_transport_lease import SharedTransportBusy

_REQUEST_GUARD=ContextVar("kyoto_source_request_guard",default=None)

@contextmanager
def request_start_guard(guard):
    """Compose per-request time/permission guards across nested source paths."""
    prior=_REQUEST_GUARD.get()
    def combined():
        if prior is not None:prior()
        if guard is not None:guard()
    token=_REQUEST_GUARD.set(combined)
    try:yield
    finally:_REQUEST_GUARD.reset(token)

def check_request_start_guard():
    guard=_REQUEST_GUARD.get()
    if guard is not None:guard()

class SharedTransportUnavailable(TimeoutError):
    pass

class _OperationTimer:
    def __init__(self, seconds):
        self.seconds=seconds
        self.previous=None
        self.active=False
    @staticmethod
    def check_available():
        if threading.current_thread() is not threading.main_thread():
            raise SharedTransportUnavailable("shared_transport_requires_main_thread")
        if not hasattr(signal,"setitimer") or signal.getitimer(signal.ITIMER_REAL)!=(0.0,0.0):
            raise SharedTransportUnavailable("shared_transport_existing_timer")
    def start(self):
        self.check_available()
        def expired(*_):
            raise SharedTransportUnavailable("shared_transport_operation_deadline")
        self.previous=signal.signal(signal.SIGALRM,expired)
        try:
            signal.setitimer(signal.ITIMER_REAL,self.seconds)
            self.active=True
        except BaseException:
            signal.signal(signal.SIGALRM,self.previous)
            raise
    def stop(self):
        if self.active:
            signal.setitimer(signal.ITIMER_REAL,0)
            signal.signal(signal.SIGALRM,self.previous)
            self.active=False

class _LeasedResponse:
    def __init__(self,response,finish):
        self._response=response
        self._finish=finish
        self._closed=False
    def __getattr__(self,name):
        return getattr(self._response,name)
    def __enter__(self):
        return self
    def close(self):
        if not self._closed:
            self._closed=True
            try:
                self._response.close()
            finally:
                self._finish()
    def __exit__(self,kind,value,tb):
        try:
            self.close()
        except Exception as exc:
            if value is None:raise
            value.add_note("transport_response_close:"+type(exc).__name__)
        return False

class LeasedSourceOpener:
    def __init__(self,opener,lease,*,clock=time.monotonic,deadline=None,
                 allowed=None,report=None,timer_factory=_OperationTimer):
        self.opener=opener
        self.lease=lease
        self.clock=clock
        self.deadline=deadline
        self.allowed=allowed
        self.report=report or (lambda state:print("SHARED_TRANSPORT="+state))
        self.timer_factory=timer_factory

    def _remaining(self):
        return float("inf") if self.deadline is None else self.deadline()-self.clock()

    def _check(self):
        check_request_start_guard()
        if (self.allowed is not None and not self.allowed()) or self._remaining()<=0:
            raise SharedTransportUnavailable("shared_transport_source_window_closed")

    def _report(self,state):
        try:self.report(state)
        except Exception:pass  # diagnostic sink must never destroy original bytes

    def open(self,request,timeout):
        self._check()
        self.timer_factory.check_available()
        started=self.clock()
        try:
            generation=self.lease.acquire(wait_seconds=min(10,max(0,self._remaining())),lease_seconds=120)
        except (SharedTransportBusy,TursoClaimUnconfirmed) as exc:
            self._report("ACQUISITION_UNCONFIRMED:"+type(exc).__name__)
            raise SharedTransportUnavailable("shared_transport_acquisition_unconfirmed") from None
        timer=None
        finished=False
        def finish():
            nonlocal finished
            if finished:return
            finished=True
            try:
                if timer is not None:timer.stop()
            finally:
                try:self.lease.release(generation)
                except Exception as exc:
                    self._report("RELEASE_UNCONFIRMED:"+type(exc).__name__)
                else:self._report("RELEASE_CONFIRMED")
        try:
            # Recheck after coordination wait, before official HTTP.
            self._check()
            remaining=min(45.0,90.0-(self.clock()-started),self._remaining())
            if remaining<=0:raise SharedTransportUnavailable("shared_transport_grant_budget_exhausted")
            self._report("ACQUIRED")
            timer=self.timer_factory(remaining)
            timer.start()
            response=self.opener.open(request,timeout=min(timeout,remaining))
        except BaseException:
            finish()
            raise
        return _LeasedResponse(response,finish)
