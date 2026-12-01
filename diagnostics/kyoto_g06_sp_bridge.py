"""Lazy bridge to already established independent SP discovery.
No URL generation, no parallel source requests and no extra discovery on a
healthy PC path. Original SP discovery pages stay in the PC lane AES archive.
"""
import json,re,time
from pathlib import Path
from hashlib import sha256
from datetime import datetime,timezone
from zoneinfo import ZoneInfo
from urllib.parse import urlsplit
from diagnostics.kyoto_weekend_sp_discovery import discover,observed_kyoto_race_candidates
from diagnostics.kyoto_impl31_sp_saved_roster_audit import exact_mobile_race,utc

def anchors(root,day,now):
    root=Path(root);path=root/"sp_discovery_receipt.json"
    if path.is_symlink() or not path.is_file() or not 0<path.stat().st_size<=1_500_000:
        raise ValueError("sp_discovery_receipt")
    doc=json.loads(path.read_text(encoding="utf8"))
    if (doc.get("schema")!="kyoto_weekend_sp_independent_discovery.v1" or
        doc.get("day")!=day or doc.get("not_pc_derived") is not True):
        raise ValueError("sp_discovery_identity")
    if doc.get("stop_followup_http") is True:
        return "SP_ACCESS_OR_TRANSPORT_STOPPED",{}
    if doc.get("stop_followup_http") is not False or not isinstance(doc.get("attempts"),list):
        raise ValueError("sp_discovery_scope")
    found={n:{} for n in range(1,13)}
    for item in doc["attempts"]:
        try:
            name=item.get("file")
            if not isinstance(name,str) or not re.fullmatch(r"official_sp_discovery_[1-6]\.html",name):continue
            p=root/name
            if p.is_symlink() or not p.is_file() or not 0<p.stat().st_size<=1_500_000:continue
            raw=p.read_bytes();digest=sha256(raw).hexdigest();stamp=utc(item["captured_at_utc"])
            if digest!=item.get("sha256") or len(raw)!=item.get("bytes") or stamp>now or stamp.astimezone(ZoneInfo("Asia/Tokyo")).strftime("%Y%m%d")!=day:continue
            url=item["url"];u=urlsplit(url)
            if u.scheme!="https" or u.netloc not in ("sp.jra.jp","app.jra.jp") or u.path not in ("/","/JRADB/accessD.html") or u.fragment:continue
            for n,urls in observed_kyoto_race_candidates(raw,url,day).items():
                for target in urls:
                    n=int(n)
                    if not exact_mobile_race(target,day,n):continue
                    candidate={"state":"VERIFIED_OBSERVED_SP_ANCHOR","url":target,"source_sha256":digest,
                        "filename":name,"captured_at_utc":stamp.isoformat()}
                    prev=found[n].get(target)
                    if prev is None or (stamp,name)<(utc(prev["captured_at_utc"]),prev["filename"]):
                        found[n][target]=candidate
        except (ValueError,KeyError,TypeError,AttributeError,OSError):continue
    # Never select among contradictory same-race navigation links.
    return "DISCOVERY_ORIGINALS_REPLAYED",{n:next(iter(v.values())) for n,v in found.items() if len(v)==1}

def recoverable_pc_gap(row,observer):
    """No alternative source following a documented access refusal.
    A saved original or exact missing official link is a local data gap.
    Unknown network failure does not authorize a new alternate request."""
    if not isinstance(observer,dict):return False
    error=" ".join(str(observer.get(k,"")) for k in ("state","error_class","error_code","reason","http_status"))
    blocked=("401","403","429","redirect","forbidden","denied","unauthorized","permission","unverified_http_response")
    if any(t in error.lower() for t in blocked):return False
    if not isinstance(row,dict):
        # A failed observer may never create a G03 row. Recover on the
        # independently classified local navigation/transport gap, not on
        # an absent or unclassified receipt. Never bypass an access refusal.
        kind=observer.get("error_class");code=observer.get("error_code","")
        if observer.get("state")!="FAILED_CLOSED":return False
        if kind=="HTTPError":return bool(re.search(r"\b(?:404|408|500|502|503|504)\b",code))
        if kind in ("TimeoutError","ConnectionError","ConnectionResetError","ConnectionAbortedError","ConnectionRefusedError"):return True
        return kind=="ObservationRejected" and code in ("official_anchor_parse_rejected","day15_official_meeting_not_unique_or_missing",
            "html_encoding_invalid_after_original_preserved","observed_racecard_links_invalid","g03_official_race_links_invalid") and any(
                re.fullmatch(r"[0-9a-f]{64}",str(observer.get(k,""))) for k in ("navigation_home_sha256","selection_sha256","meeting_sha256"))
    reason=" ".join(str(row.get(k,"")) for k in ("error","reason","http_status"))
    if any(t in reason.lower() for t in blocked):return False
    if row.get("state")=="OFFICIAL_LINK_NOT_OBSERVED":return True
    if row.get("state")=="ROSTER_AND_START_VERIFIED_OFFLINE":return True
    if row.get("state")!="SOURCE_OR_PARSE_FAILED":return False
    if row.get("original_sha256") and row.get("captured_at_utc"):return True
    return row.get("error") in ("TimeoutError","ConnectionError","ConnectionResetError","ConnectionAbortedError","ConnectionRefusedError") or (row.get("error")=="HTTPError" and bool(re.search(r"\b(?:404|408|500|502|503|504)\b",reason)))

class ObservedSPFallback:
    def __init__(self,root,day,transport,pacer,*,deadline,clock=time.monotonic,wall=lambda:datetime.now(timezone.utc),discovery=discover):
        self.root=Path(root);self.day=day;self.transport=transport;self.pacer=pacer
        self.deadline=deadline;self.clock=clock;self.wall=wall;self.discovery=discovery
        self.state="NOT_YET_NEEDED";self.found={};self.raw_attempts=set()
    def __call__(self,spec,verified_start_utc):
        if spec.race_day!=self.day or spec.venue!="京都":return {"state":"SP_ANCHOR_WRONG_MEETING"}
        if self.wall()>=utc(verified_start_utc):return {"state":"SP_ANCHOR_NO_REMAINING_TIME"}
        result=self.anchor_for_race(spec.race_number)
        if self.wall()>=utc(verified_start_utc):return {"state":"SP_ANCHOR_NO_REMAINING_TIME"}
        return result
    def anchor_for_race(self,race):
        if type(race) is not int or not 1<=race<=12:return {"state":"SP_ANCHOR_INVALID_RACE"}
        if self.clock()>=self.deadline:return {"state":"SP_ANCHOR_NO_REMAINING_TIME"}
        if getattr(self.transport,"stop_reason",None) is not None:return {"state":"SP_ACCESS_OR_TRANSPORT_STOPPED"}
        if self.state=="NOT_YET_NEEDED":
            self.state="SP_DISCOVERY_ATTEMPTED"
            try:
                self.discovery(self.root,day=self.day,opener=self.transport,pacer=self.pacer)
                self.state,self.found=anchors(self.root,self.day,self.wall())
            except Exception:
                self.state="SP_ANCHOR_REPLAY_UNAVAILABLE"
        if getattr(self.transport,"stop_reason",None) is not None:return {"state":"SP_ACCESS_OR_TRANSPORT_STOPPED"}
        if self.state!="DISCOVERY_ORIGINALS_REPLAYED":return {"state":self.state}
        v=self.found.get(race)
        if v is None:return {"state":"SP_ANCHOR_NOT_UNIQUELY_OBSERVED"}
        if self.clock()>=self.deadline:return {"state":"SP_ANCHOR_NO_REMAINING_TIME"}
        return dict(v)

    def capture_missing(self,race,*,claim_client=None,claim_slot=None,claim_owner=None,claim_clock=None,claim_now_epoch=None):
        """Collect actual SP originals when PC cannot supply a usable input.
        Use the existing raw SP collector; never synthesize a cutoff or mark
        a raw collection verified. The day union independently reopens it.
        Keep the existing shared-lease rule, and never claim completion for
        uncertified market originals. No retries of the same race here."""
        from diagnostics.kyoto_sp_observed_source import capture_verified_sp_seed
        if race in self.raw_attempts:return {"state":"SP_RAW_ALREADY_ATTEMPTED"}
        if self.clock()>=self.deadline:return {"state":"SP_ANCHOR_NO_REMAINING_TIME"}
        if getattr(self.transport,"stop_reason",None) is not None:return {"state":"SP_ACCESS_OR_TRANSPORT_STOPPED"}
        result={"state":"SP_RAW_NOT_ATTEMPTED","both_markets_verified":False}
        lease=None;lease_key=None;now=None
        try:
            if claim_client is not None:
                from diagnostics.kyoto_shared_capture_reservation import key
                lease_key=key(day=self.day,slot=claim_slot,race=race,channel="SP",market="racecard")
                try:
                    now=int(claim_clock()) if claim_clock is not None else claim_now_epoch
                    if type(now) is not int or now<=0:raise ValueError("claim_clock_invalid")
                    lease=claim_client.claim(claim_key=lease_key,owner=claim_owner,now_epoch=now,lease_seconds=1800)
                    result["claim_state"]=lease["state"]
                except Exception as exc:
                    result.update(state="SP_RAW_COORDINATOR_UNCONFIRMED",claim_state="COORDINATOR_UNCONFIRMED",claim_error_class=type(exc).__name__)
                    return result
                if not lease.get("must_fetch"):
                    result["state"]="SHARED_SLOT_OWNED_OR_DONE_REUSE_NEXT_SLOT"
                    return result
            anchor=self.anchor_for_race(race)
            if anchor.get("state")!="VERIFIED_OBSERVED_SP_ANCHOR":
                result["state"]=anchor.get("state","SP_ANCHOR_UNAVAILABLE");return result
            self.raw_attempts.add(race)
            staging=self.root.parent/f"sp_stage_{race:02d}"
            staging.mkdir(exist_ok=False)
            try:
                captured=capture_verified_sp_seed(staging,race_day=self.day,race_number=race,
                    source_url=anchor["url"],opener=self.transport,pacer=self.pacer,include_odds=True)
                result.update(state="SP_RAW_FALLBACK_RETAINED" if captured.get("racecard_fetched") else "SP_RAW_FALLBACK_UNAVAILABLE",
                    racecard_fetched=captured.get("racecard_fetched") is True,
                    sp_market_state=captured.get("sp_market_state","NOT_ATTEMPTED"))
            except Exception as exc:
                result.update(state="SP_RAW_FALLBACK_EXCEPTION_ORIGINALS_RETAINED",error_class=type(exc).__name__)
        finally:
            if lease is not None and lease.get("must_fetch"):
                try:
                    released=claim_client.abandon(claim_key=lease_key,owner=claim_owner,generation=lease["generation"],
                        now_epoch=int(claim_clock()) if claim_clock is not None else now)
                    result["claim_commit_state"]="RELEASED_FOR_RETRY" if released["released"] else "FENCE_REJECTED"
                except Exception:
                    result["claim_commit_state"]="RELEASE_UNCONFIRMED_LEASE_EXPIRES"
        return result
