"""Opt-in Turso shared source claim client for weekend G06.

All eight scheduled slots derive from the ACTUAL workflow cron, never from
guessing clock hours. When NOT explicitly activated the entire source
capture keeps its original, unrestricted path. No DB schema creation,
credential mutation or JRA HTTP happens during configuration.
"""
from __future__ import annotations
import json,os,re,time
from urllib.request import Request,build_opener,HTTPRedirectHandler
from diagnostics.kyoto_turso_capture_claims import TursoCaptureClaims
from diagnostics.kyoto_shared_capture_reservation import ReservationError,GENERIC_SLOTS
from diagnostics.kyoto_turso_isolated_virtual_store import EXPECTED_HOST

CRON_SLOTS={
 "20261121":{"15 0 21 11 *":0,"15 1 21 11 *":1,
             "5 2 21 11 *":2,"50 2 21 11 *":3},
 "20261122":{"15 0 22 11 *":0,"15 1 22 11 *":1,
             "10 2 22 11 *":2,"55 2 22 11 *":3},
 "20261128":{"15 0 28 11 *":0,"15 1 28 11 *":1,
             "5 2 28 11 *":2,"50 2 28 11 *":3},
 "20261129":{"15 0 29 11 *":0,"15 1 29 11 *":1,
             "10 2 29 11 *":2,"55 2 29 11 *":3},
}
class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args):
        raise ReservationError("coordinator_redirect_forbidden")
class Response:
    def __init__(self,status,raw):
        self.status_code=status
        self.raw=raw
    def json(self):
        return json.loads(self.raw)
class UrllibTransport:
    def __init__(self):
        self.client=build_opener(NoRedirect())
    def post(self,url,headers,json,timeout,allow_redirects):
        if allow_redirects is not False:
            raise ReservationError("redirects_must_be_disabled")
        body=__import__("json").dumps(json,separators=(",",":")).encode("utf8")
        request=Request(url,data=body,headers=headers,method="POST")
        with self.client.open(request,timeout=timeout) as reply:
            return Response(reply.status,reply.read(1_000_000))

def active_claims_for_weekend(day,*,environ=None,transport=None,now_epoch=None):
    env=environ if environ is not None else os.environ
    if env.get("KYOTO_SHARED_CLAIM_ACTIVATE")!="YES":
        return {"enabled":False,"reason":"OPTIONAL_NOT_CONFIGURED"}
    generic=env.get("GITHUB_EVENT_NAME")=="workflow_dispatch"
    if generic:
        from diagnostics.kyoto_acquisition_context import valid_meeting_day
        repo="papaneko-ai/kyoto-keiba-ai"
        if (env.get("GITHUB_REPOSITORY")!=repo or env.get("GITHUB_REF")!="refs/heads/main"
            or env.get("GITHUB_WORKFLOW_REF")!=repo+"/.github/workflows/kyoto-meeting-source.yml@refs/heads/main"
            or env.get("GITHUB_JOB")!="pc" or env.get("KYOTO_TARGET_DAY")!=day
            or not valid_meeting_day(day) or env.get("KYOTO_SLOT_ID") not in GENERIC_SLOTS):
            return {"enabled":False,"reason":"NON_SCHEDULED_EVENT_NO_ARBITRARY_SLOT"}
        slot=env["KYOTO_SLOT_ID"]
        if env.get("KYOTO_SHARED_CLAIM_TARGET")!="PRODUCTION":
            raise ReservationError("generic_claim_requires_approved_production_target")
    else:
        if day not in CRON_SLOTS or env.get("GITHUB_EVENT_NAME")!="schedule":
            return {"enabled":False,"reason":"NON_SCHEDULED_EVENT_NO_ARBITRARY_SLOT"}
        cron=env.get("GITHUB_EVENT_SCHEDULE","")
        if cron not in CRON_SLOTS[day]:
            raise ReservationError("scheduled_slot_not_recognized")
        slot=CRON_SLOTS[day][cron]
    run=env.get("GITHUB_RUN_ID","")
    job=env.get("GITHUB_JOB","")
    owner="github_"+run+"_"+job
    if generic:
        attempt=env.get("GITHUB_RUN_ATTEMPT","")
        if not re.fullmatch(r"[1-9][0-9]*",run) or not re.fullmatch(r"[1-9][0-9]*",attempt):raise ReservationError("unverified_lease_owner")
        owner+="_"+attempt
    if not re.fullmatch(r"[A-Za-z0-9_-]{5,100}",owner):
        raise ReservationError("unverified_lease_owner")
    client=_validated_claim_client(env,transport)
    return {"enabled":True,"claim_client":client,
            "claim_slot":slot,"claim_owner":owner,
            "claim_now_epoch":int(time.time()) if now_epoch is None else now_epoch,
            "claim_clock":time.time if now_epoch is None else (lambda: now_epoch)}

def _validated_claim_client(env,transport=None):
    url=env.get("KYOTO_SHARED_CLAIM_TURSO_URL","")
    target=env.get("KYOTO_SHARED_CLAIM_TARGET","LAB")
    if target=="LAB":
        if url!="libsql://"+EXPECTED_HOST:
            raise ReservationError("isolated_remote_database_not_approved")
    elif target=="PRODUCTION":
        if env.get("KYOTO_SHARED_CLAIM_PRODUCTION_APPROVED")!="YES":
            raise ReservationError("production_shared_claim_approval_required")
        approved_host=env.get("KYOTO_SHARED_CLAIM_APPROVED_PRODUCTION_HOST","")
        if (not re.fullmatch(r"[a-z0-9-]+(?:\.[a-z0-9-]+)*\.turso\.io",approved_host)
            or approved_host==EXPECTED_HOST):
            raise ReservationError("production_coordinator_host_not_approved")
        if url not in ("libsql://"+approved_host,"https://"+approved_host):
            raise ReservationError("production_coordinator_target_mismatch")
    else:
        raise ReservationError("shared_claim_target_invalid")
    token=env.get("KYOTO_SHARED_CLAIM_TURSO_TOKEN","")
    if not isinstance(token,str) or len(token)<16:
        raise ReservationError("shared_claim_token_missing")
    return TursoCaptureClaims(url=url,token=token,transport=transport or UrllibTransport())

def active_transport_for_meeting(day,*,environ=None,transport=None):
    """Explicit candidate transport opt-in, independent of per-race claims."""
    env=environ if environ is not None else os.environ
    if env.get("KYOTO_SHARED_TRANSPORT_ACTIVATE")!="YES":return None
    from diagnostics.kyoto_acquisition_context import valid_meeting_day
    from diagnostics.kyoto_shared_transport_lease import SharedTransportLease
    repo="papaneko-ai/kyoto-keiba-ai"
    job=env.get("GITHUB_JOB","")
    run=env.get("GITHUB_RUN_ID","")
    attempt=env.get("GITHUB_RUN_ATTEMPT","")
    if (env.get("GITHUB_REPOSITORY")!=repo or env.get("GITHUB_REF")!="refs/heads/main"
        or env.get("GITHUB_EVENT_NAME")!="workflow_dispatch"
        or env.get("GITHUB_WORKFLOW_REF")!=repo+"/.github/workflows/kyoto-meeting-source.yml@refs/heads/main"
        or job not in ("pc","sp","auxiliary") or env.get("KYOTO_TARGET_DAY")!=day
        or not valid_meeting_day(day) or env.get("KYOTO_SHARED_CLAIM_TARGET")!="PRODUCTION"
        or not re.fullmatch(r"[1-9][0-9]*",run) or not re.fullmatch(r"[1-9][0-9]*",attempt)):
        raise ReservationError("shared_transport_runtime_scope_invalid")
    return SharedTransportLease(_validated_claim_client(env,transport),
        "github_"+run+"_"+job+"_"+attempt)


def active_original_journal(day,root,lane,*,environ=None,transport=None,deadline=None):
    """Reuse the approved coordinator only in the exact source job.
    No schema creation or provider activation; a failure is recorded by caller.
    """
    env=os.environ if environ is None else environ
    if env.get("KYOTO_DURABLE_ORIGINAL_ACTIVATE")!="YES":return None
    from diagnostics.kyoto_acquisition_context import valid_meeting_day
    from diagnostics.kyoto_durable_original_checkpoint import DurableOriginalCheckpoint
    from diagnostics.kyoto_durable_raw_journal import RawOriginalJournal
    repo="papaneko-ai/kyoto-keiba-ai"
    run=env.get("GITHUB_RUN_ID","");attempt=env.get("GITHUB_RUN_ATTEMPT","")
    if (lane not in ("sp","auxiliary") or env.get("GITHUB_JOB")!=lane
        or env.get("GITHUB_REPOSITORY")!=repo or env.get("GITHUB_REF")!="refs/heads/main"
        or env.get("GITHUB_EVENT_NAME")!="workflow_dispatch"
        or env.get("GITHUB_WORKFLOW_REF")!=repo+"/.github/workflows/kyoto-meeting-source.yml@refs/heads/main"
        or env.get("KYOTO_TARGET_DAY")!=day or not valid_meeting_day(day)
        or env.get("KYOTO_SHARED_CLAIM_TARGET")!="PRODUCTION"
        or not re.fullmatch(r"[1-9][0-9]*",run) or not re.fullmatch(r"[1-9][0-9]*",attempt)):
        raise ReservationError("raw_journal_runtime_scope_invalid")
    permission={"sp":"KYOTO_WEEKEND_HTTP_APPROVED","auxiliary":"KYOTO_AUX_HTTP_APPROVED"}[lane]
    if env.get(permission)!="YES":raise ReservationError("raw_journal_source_permission_missing")
    checkpoint=DurableOriginalCheckpoint(_validated_claim_client(env,transport),env.get("ARCHIVE_KEY",""))
    return RawOriginalJournal(checkpoint,root,f"raw/{day}/{run}/{attempt}/{lane}",deadline=deadline)
