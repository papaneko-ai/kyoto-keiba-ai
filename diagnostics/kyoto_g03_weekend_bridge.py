"""G03 same-session 12R collection after the existing official observer.

Only exact same-day URLs observed in the saved meeting original are followed.
All new originals are flattened into the existing AES-GCM staging directory.
"""
from datetime import datetime,timezone
from hashlib import sha256
from pathlib import Path
import json
from diagnostics.kyoto_g03_all_races import iter_acquire_all, CoverageRejected,write_checkpoint
from diagnostics.kyoto_nov15_two_original_observer import _read
from diagnostics.jra_one_shot_market_capture import RequestPacer

def iter_after_observer(*,original_root,day,opener,pacer=None,market_seed_cache=None):
    root=Path(original_root)
    meeting=root/"official_meeting.html"
    observer_receipt=root/"receipt.json"
    if not meeting.is_file() or not observer_receipt.is_file():
        return {"state":"G03_NO_SAVED_MEETING","complete":False,"network_requests_started":0}
    observer=json.loads(observer_receipt.read_text(encoding="utf8"))
    if observer.get("day")!=day or not observer.get("observed_meeting_url"):
        raise CoverageRejected("meeting_provenance_not_verified")
    race12_url=observer.get("observed_racecard_url")
    race12_file=root/"official_racecard.html"
    count=0
    reused=False
    last_utc=None
    pacing=pacer if pacer is not None else RequestPacer(min_gap_seconds=2.0)
    def fetch(url):
        nonlocal count,reused,last_utc
        if (url==race12_url and type(observer.get("racecard_number")) is int and 1<=observer["racecard_number"]<=12
            and observer.get("racecard_original_fetched") is True and race12_file.is_file()):
            raw=race12_file.read_bytes()
            if sha256(raw).hexdigest()!=observer.get("racecard_sha256"):
                raise CoverageRejected("saved_race12_sha_mismatch")
            recorded=observer.get("racecard_captured_at_utc")
            if not recorded:
                raise CoverageRejected("reused_race12_original_timestamp_missing")
            last_utc=recorded
            reused=True
            return raw
        pacing.before_request()
        count+=1
        raw=_read(opener,url)
        last_utc=datetime.now(timezone.utc).isoformat()
        # _read has validated exact URL, status 200, HTML and byte limits.
        # Same-process, same-opener only; never persist this cache or renew
        # the timestamp. G06 rechecks the saved roster and action.
        if market_seed_cache is not None:
            market_seed_cache[url]=(opener,{"raw":raw,"sha256":sha256(raw).hexdigest(),"bytes":len(raw),
                "captured_at_utc":last_utc,"http_status":200,"method":"GET","requested_url":url,
                "response_url":url,"observed_action_token":None,"post_body_sha256":None,"post_body_size":0})
        return raw
    staging=root/"g03_tmp"
    try:
        stream=iter_acquire_all(day=day,root=staging,meeting_raw=meeting.read_bytes(),
            meeting_url=observer["observed_meeting_url"],fetch=fetch,
            captured_at_utc=lambda:last_utc,allowed=True,
            checkpoint_sink=lambda report:write_checkpoint(root/"g03_receipt.json",report))
        while True:
            try:race=next(stream)
            except StopIteration as done:
                result=done.value
                break
            yield race,staging
    finally:
        if staging.is_dir() and not staging.is_symlink():
            for f in sorted(staging.iterdir()):
                if not f.is_file() or f.is_symlink():
                    raise CoverageRejected("unsafe_g03_staging_entry")
                dest=root/("g03_"+f.name)
                if dest.exists() or dest.is_symlink():
                    raise CoverageRejected("g03_destination_collision")
                f.rename(dest)
            staging.rmdir()
    result["network_requests_started"]=count
    result["race12_original_reused"]=reused and observer.get("racecard_number")==12
    result["observer_racecard_original_reused"]=reused
    result["prediction_ready"]=False
    write_checkpoint(root/"g03_receipt.json",result)
    return result


def collect_after_observer(**kwargs):
    stream=iter_after_observer(**kwargs)
    while True:
        try:next(stream)
        except StopIteration as done:return done.value
