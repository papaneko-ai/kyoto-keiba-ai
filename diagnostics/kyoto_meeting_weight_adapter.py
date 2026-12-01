"""Schema adapter only: reuse production semantic/weight authority, not a second rule engine."""
import copy,json
from pathlib import Path
from hashlib import sha256
from datetime import timedelta
from diagnostics.kyoto_semantic_data import nonapplicable,digest,sha,utc
from diagnostics.kyoto_semantic_data import apply_first_starts,summarize
from diagnostics.kyoto_semantic_weight_replay import review
from diagnostics.kyoto_sp_weight_union import apply_sp_weights,FIELDS

def checked_weights(source):
    counts={f:{"expected":0,"verified":0,"unknown_denominator_races":0} for f in FIELDS}
    rows=[]
    for n,base in source["races"].items():
        row={"race":int(n),"state":"GAPS","missing":[],"bound_evidence":[]}
        rows.append(row)
        if base["state"]!="ROSTER_VERIFIED":
            row["state"]="ROSTER_OR_START_UNPROVED"
            for f in FIELDS:counts[f]["unknown_denominator_races"]+=1
            continue
        for h,fields in base["horses"].items():
            for f in FIELDS:
                p=fields[f]
                if p["state"]=="VERIFIED_NOT_APPLICABLE" and p.get("reason")=="OFFICIAL_PRESTART_CANCELLATION":
                    row.setdefault("weight_not_applicable",[]).append({k:v for k,v in p.items() if k!="state"})
                    continue
                counts[f]["expected"]+=1
                if p["state"]=="VERIFIED_NOT_APPLICABLE" and p.get("reason")=="OFFICIAL_FIRST_START":
                    row.setdefault("semantic_not_applicable",[]).append({k:v for k,v in p.items() if k!="state"})
                    continue
                if p["state"]=="SOURCE_VERIFIED":
                    row["bound_evidence"].append({**p,"family":f,"horse":h})
                    counts[f]["verified"]+=1
                elif p["state"]=="MISSING":row["missing"].append({"family":f,"horse":h})
        if not row["missing"]:row["state"]="ALL_REVIEWED_CELLS_PRESENT"
    return {"counts":counts,"races":rows,"all_reviewed_cells_present":False,"full_acquisition_certified":False}

def apply_numeric(source,checked,ledger):
    result=copy.deepcopy(source)
    conflicts={(str(x["race"]),str(x["horse"]),x["family"]) for x in ledger["conflicts"]}
    for row in checked["races"]:
        n=str(row["race"]);base=result["races"][n]
        if base["state"]!="ROSTER_VERIFIED":continue
        bound={(x["horse"],x["family"]):x for x in row["bound_evidence"]}
        for h,horse in base["horses"].items():
            for f in FIELDS:
                prior=horse[f]
                if prior["state"]=="VERIFIED_NOT_APPLICABLE":continue
                if (n,h,f) in conflicts:
                    if prior["state"]!="SAME_TIMESTAMP_CONFLICT":
                        result["totals"][f]-=int(prior["state"]=="SOURCE_VERIFIED")
                        if prior["state"]=="MISSING":base["missing"].remove(f"horse_{h}:{f}:MISSING")
                        horse[f]={"state":"SAME_TIMESTAMP_CONFLICT"}
                        base["missing"].append(f"horse_{h}:{f}:SAME_TIMESTAMP_CONFLICT")
                elif prior["state"]=="MISSING" and (h,f) in bound:
                    p=bound[h,f]
                    horse[f]={k:v for k,v in p.items() if k not in ("horse","family")}
                    horse[f]["state"]="SOURCE_VERIFIED"
                    result["totals"][f]+=1;base["missing"].remove(f"horse_{h}:{f}:MISSING")
    return result

def cancellation_proofs(day,source,archive_records):
    """Reopen the exact selected PC/aux card, not a producer cancellation flag."""
    from diagnostics.kyoto_g03_independent_partial import verify_partial
    from diagnostics.kyoto_g03_all_races import parse
    result={};errors=[];verified_cache={}
    for n,base in source["races"].items():
        if base.get("state")!="ROSTER_VERIFIED":continue
        c=base.get("racecard",{})
        if c.get("state")!="SOURCE_VERIFIED":continue
        if c.get("channel")=="SP":continue
        choices=[(lane,raw,info) for (rid,lane),(raw,info) in archive_records.items()
                 if str(rid)==str(c.get("run_id")) and lane in ("pc","auxiliary")]
        if len(choices)!=1:continue
        lane,raw,info=choices[0];root=Path(raw)
        try:
            aid=info["artifact_id"];archive=info["archive_sha256"]
            if type(aid) is not int or aid<=0 or not sha(archive):raise ValueError("archive identity")
            if root not in verified_cache:verified_cache[root]=verify_partial(root,expected_day=day)["verified_race_numbers"]
            if int(n) not in verified_cache[root]:raise ValueError("race proof")
            item=json.loads((root/"g03_receipt.json").read_text(encoding="utf8"))["races"][n]
            if item.get("state")=="ROSTER_AND_START_VERIFIED_OFFLINE" and not any(h.get("cancelled") is True for h in item["runners"]):continue
            path=root/f"g03_official_racecard_{int(n):02d}.html";original=path.read_bytes()
            raw_sha=sha256(original).hexdigest();cap=utc(item["captured_at_utc"]);start=utc(base["start_utc"])
            if raw_sha!=c["sha256"] or raw_sha!=item["original_sha256"] or cap!=utc(c["utc"]) or cap>=start or (cap+timedelta(hours=9)).strftime("%Y%m%d")!=day:
                raise ValueError("card source identity")
            parsed=parse(original,day,int(n),item["source_url"],item["captured_at_utc"])
            from datetime import datetime,timezone
            observed_start=datetime.fromisoformat(day[:4]+"-"+day[4:6]+"-"+day[6:]+"T"+parsed["start_time_jst"]+":00+09:00").astimezone(timezone.utc)
            runners=parsed["runners"];named=[(h["number"],h["frame"],h["name"]) for h in runners]
            full=[(h["number"],h["frame"],h["name"],h["profile_navigation"]) for h in runners]
            if observed_start!=start or digest(named)!=base["named_roster_digest"] or digest(full)!=base["roster_digest"] or set(map(str,(h["number"] for h in runners)))!=set(base["horses"]):
                raise ValueError("named roster identity")
            cancelled=sorted(h["number"] for h in runners if h.get("cancelled") is True)
            if cancelled:
                result[n]={"day":day,"race":int(n),"run_id":str(c["run_id"]),"artifact_id":aid,"archive_sha256":archive,
                  "sha256":raw_sha,"utc":cap.isoformat(),"start_utc":start.isoformat(),"named_roster_digest":base["named_roster_digest"],
                  "roster_digest":base["roster_digest"],"cancelled_horses":cancelled}
        except (KeyError,TypeError,ValueError,OSError,AttributeError,IndexError) as exc:
            errors.append({"race":int(n),"error_class":type(exc).__name__})
    return result,errors

def apply_cancellations(day,source,proofs):
    """Only missing weight fields of a proven cancellation are non-applicable.
    Preserve all prior numeric observations, conflicts and other families."""
    out=copy.deepcopy(source);applied=[]
    for n,p in sorted(proofs.items()):
        base=out["races"].get(n,{})
        c=base.get("racecard",{})
        try:
            if (base["state"]!="ROSTER_VERIFIED" or c["state"]!="SOURCE_VERIFIED" or p["day"]!=day or str(p["race"])!=n
                or any(str(p[k])!=str(c[k]) for k in ("run_id","sha256")) or utc(p["utc"])!=utc(c["utc"])
                or utc(p["start_utc"])!=utc(base["start_utc"]) or utc(p["utc"])>=utc(p["start_utc"])
                or (utc(p["utc"])+timedelta(hours=9)).strftime("%Y%m%d")!=day
                or any(p[k]!=base[k] for k in ("named_roster_digest","roster_digest")) or not sha(p["archive_sha256"])
                or type(p["artifact_id"]) is not int or p["artifact_id"]<=0):continue
            nums=p["cancelled_horses"]
            if not nums or any(type(x) is not int or str(x) not in base["horses"] for x in nums) or len(set(nums))!=len(nums) or len(nums)==len(base["horses"]):continue
        except (KeyError,TypeError,ValueError,AttributeError):continue
        for number in nums:
            h=str(number)
            for f in FIELDS:
                missing=f"horse_{h}:{f}:MISSING"
                if base["horses"][h][f]["state"]!="MISSING" or base["missing"].count(missing)!=1:continue
                claim=nonapplicable(f,"OFFICIAL_PRESTART_CANCELLATION",p);claim["horse"]=h
                base["horses"][h][f]={**claim,"state":claim["interpretation"]}
                base["missing"].remove(missing);applied.append({"race":int(n),**claim})
    return out,applied

def overlay(day,source,sp_slots,archive_records,named_candidates,key):
    """Consume already opened original archives; canonical review never downloads again.
    A missing archive digest cannot establish applicability, but does not veto
    numeric source evidence or any other family.
    """
    allowed={str(x["run_id"]) for x in sp_slots}
    numeric,ledger=apply_sp_weights(checked_weights(source),source,sp_slots,allowed,day)
    out=apply_numeric(source,numeric,ledger)
    cancel_proofs,cancel_errors=cancellation_proofs(day,out,archive_records)
    out,cancel_applied=apply_cancellations(day,out,cancel_proofs)
    checked=checked_weights(out)
    by={};meta={"two-source-production-observer.yml":{"runs":[]},"auxiliary-refresh.yml":{"runs":[]}}
    for (rid,lane),(raw,info) in archive_records.items():
        if not info.get("archive_sha256"):continue
        aid=info["artifact_id"];by[str(rid),lane,aid]=(raw,info["archive_sha256"])
        workflow="auxiliary-refresh.yml" if lane=="auxiliary" else "two-source-production-observer.yml"
        meta[workflow]["runs"].append({"id":rid,"artifacts":{lane:{"state":"PRESENT","ids":[aid]}}})
    # Use the same named roster that the generic union selected, not an
    # unrelated source's structural observation.
    from diagnostics.kyoto_semantic_data import digest
    roster={}
    for n,choices in named_candidates.items():
        selected=out["races"].get(str(n),{})
        for names in choices:
            if digest(names)==selected.get("named_roster_digest"):roster[n]=names;break
    def cached_read(day,rid,lane,aid,root,key,*,limit):
        return by[str(rid),lane,aid]
    replay=review(day,meta,checked,out,roster,key,read=cached_read)
    conflicts={(x["race"],str(x["horse"])) for x in ledger["conflicts"] if x["family"]=="body_weight_change_kg"}
    revised,meaning=apply_first_starts(checked,replay["proofs"],day,{k[0] for k in by},out,conflicts)
    for row in revised["races"]:
        base=out["races"][str(row["race"])]
        for claim in row.get("semantic_not_applicable",[]):
            h=claim["horse"];f=claim["family"]
            if base["horses"][h][f]["state"]!="MISSING":continue
            base["horses"][h][f]={**claim,"state":claim["interpretation"]}
            base["missing"].remove(f"horse_{h}:{f}:MISSING")
    return out,{"schema":"kyoto_meeting_weight_semantic_adapter.v1","sp_weight_union":ledger,
        "semantic_weight_replay":{**meaning,"replay_errors":replay["errors"]},
        "cancellation_replay":{"proofs":cancel_proofs,"applied":cancel_applied,"errors":cancel_errors,"source_http_requests":0},
        "semantic_data":summarize(revised),"source_http_requests":0,"full_acquisition_certified":False}
