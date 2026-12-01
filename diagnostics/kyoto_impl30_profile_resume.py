"""Bounded same-day profile reuse from authenticated prior acquisition slots.

Never reuse a prior-day page, infer a link from a name, or trust a PASS flag
without binding it to the independently verified registered runner and bytes.
No JRA HTTP here. API or archive failures must not block the current slot.
"""
import json,re,subprocess,tempfile,time
from pathlib import Path
from hashlib import sha256
from diagnostics.kyoto_g03_independent_partial import verify_partial
from diagnostics.jra_pending_profile_plan import trusted_url
from diagnostics.kyoto_g04_all_horse_profiles import _utc,MAX_PROFILE,MAX_HORSES
from diagnostics.kyoto_nov15_encrypted_evidence import decrypt_evidence
from diagnostics.kyoto_meeting_source_index import source_run_batches,legacy_observer,legacy_auxiliary
from diagnostics.kyoto_acquisition_context import valid_meeting_day,observed_meeting_day
from datetime import datetime,timezone
from zoneinfo import ZoneInfo

def candidates(root,day,run_id,*,include_partial=False):
    """Return authenticated original candidates, optionally including parse failures.

    Partial originals are for independent field replay, not automatic reuse
    as verified full profiles. The default live resume contract is unchanged.
    """
    root=Path(root)
    card_proof=verify_partial(root,expected_day=day,include_records=True)
    verified=set(card_proof["verified_race_numbers"])
    g03={"races":card_proof["observed_records"]}
    g04=json.loads((root/"g04_receipt.json").read_text(encoding="utf8"))
    if g04.get("day")!=day or g04.get("schema")!="kyoto_g04_all_horses.v1":
        raise ValueError("prior_profile_day_or_schema")
    rows=g04["profiles"]
    if not isinstance(rows,list) or len(rows)>MAX_HORSES:raise ValueError("prior_profile_count")
    roster={(r,h["number"]):h for r in verified for h in g03["races"][str(r)]["runners"]}
    found={}
    seen=set()
    for row in rows:
        try:
            race,n=row["race"],row["horse_number"]
            if type(race) is not int or type(n) is not int or not 1<=race<=12 or not 1<=n<=18:continue
            k=(race,n)
            if k in seen:
                # Ambiguous identity: isolate this horse, not the whole slot.
                found.pop(k,None)
                continue
            seen.add(k)
            h=roster.get(k)
            if not h or (not include_partial and row.get("profile_verified") is not True):continue
            url=trusted_url(h["profile_navigation"],parent_host="www.jra.go.jp" if g03["races"][str(race)].get("source_url","").startswith("https://www.jra.go.jp/") else "jra.jp")
            if row.get("horse_name")!=h["name"] or row.get("source_url")!=url:continue
            name=f"g04_profile_r{race:02d}_h{n:02d}.html"
            if row.get("raw_original_file")!=name:continue
            p=root/name
            if p.is_symlink() or not p.is_file() or not 0<p.stat().st_size<=MAX_PROFILE:continue
            raw=p.read_bytes()
            if len(raw)!=row.get("source_bytes") or sha256(raw).hexdigest()!=row.get("source_sha256"):continue
            stamp=_utc(row["captured_at_utc"])
            start=g03["races"][str(race)]["start_time_jst"]
            cutoff=datetime.fromisoformat(f"{day[:4]}-{day[4:6]}-{day[6:]}T{start}:00").replace(tzinfo=ZoneInfo("Asia/Tokyo")).astimezone(timezone.utc)
            if observed_meeting_day(stamp)!=day or _utc(row["race_cutoff_utc"])!=cutoff or stamp>=cutoff:continue
            found[k]={"day":day,"name":h["name"],"url":url,"raw":raw,"sha256":row["source_sha256"],
                      "captured_at_utc":row["captured_at_utc"],"run_id":str(run_id),
                      "prior_capture_parser_verified":row.get("profile_verified") is True}
        except (KeyError,TypeError,ValueError,AttributeError,OSError):
            continue
    return found

def recover(day,repo,key,run_id,*,deadline,monotonic=time.monotonic,api=None,download=None):
    """Spend at most the remaining bounded resume window on GitHub, not JRA."""
    if not valid_meeting_day(day) or not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+",repo) or not str(run_id).isdigit():
        raise ValueError("resume_identity")
    def timeout(cap):
        remaining=deadline-monotonic()
        if remaining<=0:raise TimeoutError("resume_budget_exhausted")
        return min(cap,remaining)
    def default_api(path):
        return json.loads(subprocess.check_output(["gh","api",path],stderr=subprocess.DEVNULL,text=True,timeout=timeout(8)))
    def default_download(rid,name,cipher):
        subprocess.run(["gh","run","download",str(rid),"--repo",repo,"--name",name,"--dir",str(cipher)],
            stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,check=True,timeout=timeout(20))
    api=api or default_api;download=download or default_download
    found={};errors=[];opened=[]
    try:
        # Auxiliary repair archives contain the same independently bound G03/
        # G04 originals as ordinary PC slots. Search repair archives first
        # for historical meetings; generic pages contain both lanes. Process
        # each discovered page before the next; absent auxiliary data does not
        # veto PC originals.
        from itertools import chain
        historical=legacy_auxiliary(day)+legacy_observer(day)
        batches=source_run_batches(day,repo,api,("pc","auxiliary"),errors,
            legacy=historical,exclude_run_id=run_id)
        for rid,lane in chain.from_iterable(batches):
            if monotonic()>=deadline:break
            try:
                name=f"kyoto-{lane}-{rid}-{day}"
                listing=api(f"repos/{repo}/actions/runs/{rid}/artifacts?name={name}&per_page=100")
                arts=listing["artifacts"]
                if not isinstance(arts,list) or type(listing["total_count"]) is not int or listing["total_count"]!=len(arts):
                    raise ValueError("resume_artifact_index_incomplete")
                matches=[a for a in arts if isinstance(a,dict) and a.get("name")==name and a.get("expired") is False]
                if len(matches)!=1:continue
                binding=matches[0].get("workflow_run")
                if binding is not None and (not isinstance(binding,dict) or binding.get("id")!=rid):
                    raise ValueError("resume_artifact_run_mismatch")
                with tempfile.TemporaryDirectory(prefix="kyoto_profile_resume_") as d:
                    cipher=Path(d)/"cipher";cipher.mkdir();raw=Path(d)/"raw"
                    download(rid,name,cipher)
                    decrypt_evidence(cipher,raw,key_hex=key,repo=repo,run_id=str(rid),day=day)
                    items=candidates(raw,day,rid,include_partial=True)
                    opened.append({"run_id":str(rid),"lane":lane,"candidates":len(items)})
                    for k,item in items.items():
                        # Preserve newest independently bound raw observation.
                        # The live consumer still revalidates both parsers.
                        old=found.get(k)
                        def rank(x):return (x.get("prior_capture_parser_verified") is True,_utc(x["captured_at_utc"]),int(x["run_id"]))
                        if old is None or rank(item)>rank(old):
                            found[k]=item
            except Exception as exc:errors.append({"run_id":str(rid),"lane":lane,"error_class":type(exc).__name__})
    except Exception as exc:errors.append({"error_class":type(exc).__name__})
    return found,{"cached_candidates":len(found),"opened_sources":opened,"errors":errors}
