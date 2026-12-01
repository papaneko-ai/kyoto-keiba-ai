"""Reusable, meeting-independent feature admission and semantic missingness.
This is a read-only consumer of authenticated acquisitions, not a capture gate.
Invalid or absent cells never erase valid peers or become numeric zero.
"""
import copy,math,re
from datetime import datetime,timedelta
from zoneinfo import ZoneInfo
from hashlib import sha256
import json
from diagnostics.kyoto_pair_research_fit import utc,MASS,DELTA,WORK_COUNT,WORK_REST,WORK_SPEED,require
JST=ZoneInfo("Asia/Tokyo")
def digest(v):return sha256(json.dumps(v,ensure_ascii=False,sort_keys=True,separators=(",",":"),allow_nan=False).encode()).hexdigest()
def valid_sha(s):return isinstance(s,str) and re.fullmatch(r"[a-f0-9]{64}",s) is not None
def same_day_proof(p,day,cutoff):
    try:
        t=utc(p.get("captured_at_utc",p.get("utc")))
        return t<utc(cutoff) and t.astimezone(JST).strftime("%Y%m%d")==day and valid_sha(p.get("source_sha256",p.get("sha256"))) and int(p["run_id"])>0
    except (ValueError,KeyError,TypeError,AttributeError):return False
def roster_digest(card):
    return digest(sorted((h["number"],h["frame"],h["name"]) for h in card["rows"]))
def admit_profile(card,profile_rows):
    out=copy.deepcopy(card);errors=[];count={}
    indexed={}
    for r in profile_rows:
        n=r.get("number")
        if n in indexed:raise ValueError("duplicate profile identity")
        indexed[n]=r
    for h in out["rows"]:
        n=h["number"];p=indexed.get(n)
        h["profile_feature_values"]={};h["profile_feature_sources"]={}
        if not p:continue
        if (p.get("day")!=card["day"] or p.get("race")!=card["race"] or p.get("horse_name")!=h["name"] or p.get("frame")!=h["frame"] or utc(p["start_utc"])!=utc(card["start"])):
            errors.append([n,"PROFILE_IDENTITY"]);continue
        for f,entry in p["fields"].items():
            if entry["value"] is None:continue
            if not same_day_proof(entry["source"],card["day"],card["start"]):
                errors.append([n,f,"PROFILE_TIME_OR_PROOF"]);continue
            h["profile_feature_values"][f]=entry["value"]
            h["profile_feature_sources"][f]=copy.deepcopy(entry["source"])
            count[f]=count.get(f,0)+1
    return out,count,errors
def admit_first_start(card,horse,proof):
    """First-start label must be a real source observation, never inferred from null."""
    from diagnostics.kyoto_semantic_data import weight_semantics
    try:
        parsed=weight_semantics(proof["observed_text"])
        return (proof["day"]==card["day"] and proof["race"]==card["race"] and str(proof["horse"])==str(horse["number"])
                and proof["named_roster_digest"]==roster_digest(card) and utc(proof["start_utc"])==utc(card["start"])
                and same_day_proof(proof,card["day"],card["start"])
                and valid_sha(proof["archive_sha256"]) and type(proof["artifact_id"]) is int and proof["artifact_id"]>0
                and parsed["state"]=="FIRST_START" and parsed["mass"]==horse["values"].get(MASS)
                and proof["value_digest"]==digest(parsed["mass"]) and horse["values"].get(DELTA) is None)
    except (ValueError,KeyError,TypeError,AttributeError):return False
def materialize(card,first_starts):
    out=copy.deepcopy(card);counts={f:{"VALUE":0,"NOT_APPLICABLE":0,"MISSING":0,"REJECTED":0} for f in (MASS,DELTA,WORK_COUNT,WORK_REST,WORK_SPEED)}
    errors=[]
    for h in out["rows"]:
        n=h["number"];v=h["values"];states={}
        for f in (MASS,DELTA):
            if h["cancelled"]:
                v.pop(f,None);states[f]={"state":"NOT_APPLICABLE","reason":"PRESTART_CANCELLED"}
            elif v.get(f) is not None:
                src=out.get("extra_provenance",{}).get(str(n),{}).get(f,{})
                x=v[f];valid=type(x) is int and (300<=x<=699 if f==MASS else -99<=x<=99)
                if valid and same_day_proof(src,out["day"],out["start"]):states[f]={"state":"VALUE","source":copy.deepcopy(src)}
                else:
                    v.pop(f,None);states[f]={"state":"REJECTED","reason":"INVALID_VALUE_OR_TIME"};errors.append([n,f])
            elif f==DELTA and str(n) in first_starts and admit_first_start(out,h,first_starts[str(n)]):
                states[f]={"state":"NOT_APPLICABLE","reason":"OFFICIAL_FIRST_START","source":copy.deepcopy(first_starts[str(n)])}
            else:states[f]={"state":"MISSING","reason":"NUMERIC_VALUE_UNESTABLISHED"}
            counts[f][states[f]["state"]]+=1
        for f in (WORK_COUNT,WORK_REST,WORK_SPEED):
            p=out.get("workout_provenance",{}).get(str(n),{})
            if h["cancelled"]:
                v.pop(f,None);states[f]={"state":"NOT_APPLICABLE","reason":"PRESTART_CANCELLED_FOR_MODEL"}
            elif v.get(f) is None:
                states[f]={"state":"MISSING","reason":"NO_COMPARABLE_WORKOUT" if f==WORK_SPEED else "WORKOUT_VALUE_UNESTABLISHED"}
            else:
                try:
                    proofs=p["source_proofs"];cut=utc(out["start"])
                    valid=bool(proofs) and valid_sha(p["value_digest"]) and digest(p["records"])==p["value_digest"] and all(valid_sha(s["sha256"]) and cut-timedelta(days=31)<=utc(s["utc"])<cut for s in proofs)
                    x=v[f];valid=valid and type(x) in (float,int) and math.isfinite(x)
                    if f==WORK_COUNT:valid=valid and type(x) is int and 1<=x<=300
                    if f==WORK_REST:valid=valid and type(x) is int and 0<=x<=14
                    if f==WORK_SPEED:valid=valid and -1<=x<=1 and p["speed_comparison_group"]["group_size"]>=2
                except (ValueError,KeyError,TypeError,AttributeError):valid=False
                if valid:states[f]={"state":"VALUE","record_digest":p["value_digest"],"source_proofs":copy.deepcopy(proofs)}
                else:
                    v.pop(f,None);states[f]={"state":"REJECTED","reason":"INVALID_WORKOUT_PROOF"};errors.append([n,f])
            counts[f][states[f]["state"]]+=1
        h["feature_states"]=states
    return out,counts,errors
def sum_counts(rows):
    result={}
    for row in rows:
        for f,counts in row.items():
            for state,n in counts.items():
                target=result.setdefault(f,{});target[state]=target.get(state,0)+n
    return result
