"""Condition evidence union for the generic meeting reader.

Use the already established cushion and moisture original parsers. A source
capture is not itself a prediction-time certification. Keep historical
observations and per-field failures separate from other families.
"""
from datetime import datetime,timedelta,timezone
from decimal import Decimal,InvalidOperation
import re
from pathlib import Path
from hashlib import sha256
import json
from diagnostics.kyoto_acquisition_context import require_meeting_day
from diagnostics.kyoto_impl36_cushion_capture import replay as replay_cushion
from diagnostics.kyoto_impl44_moisture_capture import replay as replay_moisture,FIELDS as MOISTURE_FIELDS

JST=timezone(timedelta(hours=9))
FAMILIES=("cushion_value",*MOISTURE_FIELDS.values())
def utc(value):
    t=datetime.fromisoformat(value.replace("Z","+00:00"))
    if t.utcoffset()!=timedelta(0):raise ValueError("condition_utc")
    return t.astimezone(timezone.utc)
def read(lane,raw,day):
    require_meeting_day(day)
    if lane=="cushion":observation=replay_cushion(raw,day)
    elif lane=="moisture":observation=replay_moisture(raw,day)
    else:raise ValueError("condition_lane")
    if not isinstance(observation,dict) or observation.get("day")!=day:
        raise ValueError("condition_observation_unestablished")
    return observation
def cells(day,source):
    if not isinstance(source,dict):raise ValueError("condition_source_shape")
    rid=source["run_id"];aid=source["artifact_id"]
    if (type(rid) not in (int,str) or not re.fullmatch(r"[1-9][0-9]*",str(rid))
        or type(aid) is not int or aid<=0):raise ValueError("condition_source_identity")
    o=source["observation"];lane=source["lane"];captured=utc(o["captured_at_utc"])
    if o["day"]!=day or o.get("venue")!="京都" or not re.fullmatch(r"[a-f0-9]{64}",o["source_sha256"]):
        raise ValueError("condition_identity")
    if o.get("official_publication_time_verified") is not False or o.get("prediction_ready") is not False:
        raise ValueError("condition_certification_boundary")
    if lane=="cushion":
        rows=[{"measurement_utc":o["measurement_utc"],"fields":{"cushion_value":o["cushion_value"]}}]
    elif lane=="moisture":rows=o.get("observations",[])
    else:raise ValueError("condition_lane")
    if not isinstance(rows,list):raise ValueError("condition_rows")
    allowed={"cushion_value"} if lane=="cushion" else set(MOISTURE_FIELDS.values())
    for row in rows:
        try:
            measured=utc(row["measurement_utc"])
            if measured.astimezone(JST).strftime("%Y%m%d")!=day or measured>captured:continue
            fields=row.get("fields",{})
            if not isinstance(fields,dict):continue
        except (KeyError,TypeError,ValueError,AttributeError):continue
        for family,value in fields.items():
            if family not in allowed or type(value) not in (int,str,float):continue
            try:
                val=Decimal(value)
                if not val.is_finite() or not 0<=val<=100 or (family=="cushion_value" and val==0):continue
            except (InvalidOperation,TypeError,ValueError):continue
            yield {"family":family,"value":format(val.normalize(),"f"),"measurement_utc":measured.isoformat(),
                   "captured_at_utc":captured.isoformat(),"run_id":str(source["run_id"]),
                   "artifact_id":source["artifact_id"],"source_sha256":o["source_sha256"],"lane":lane,
                   "source_kind":source.get("source_kind","AUTHENTICATED_CAPTURE")}
def combine(day,coverage,sources):
    require_meeting_day(day)
    observations=[];errors=[]
    for source in sources:
        try:observations.extend(cells(day,source))
        except (KeyError,ValueError,TypeError,AttributeError) as exc:
            errors.append({"run_id":source.get("run_id") if isinstance(source,dict) else None,"error_class":type(exc).__name__})
    observations.sort(key=lambda x:(x["family"],x["measurement_utc"],x["captured_at_utc"],int(x["run_id"]),x["source_sha256"],x["value"]))
    per_race={};counts=dict.fromkeys(FAMILIES,0)
    for n,r in coverage.get("races",{}).items():
        out={};per_race[str(n)]={"fields":out}
        try:
            if coverage.get("day")!=day:raise ValueError("wrong_meeting")
            if r.get("state")=="ROSTER_VERIFIED":cutoff=utc(r["start_utc"])
            elif r.get("state")=="ROSTER_OR_START_CONFLICT" and r.get("independent_track_cutoff_utc"):
                # Course-level observations do not depend on horse identity.
                # Use only the earlier of all independently observed starts.
                cutoff=utc(r["independent_track_cutoff_utc"])
            elif r.get("state")=="NO_VERIFIED_ROSTER":
                p=r.get("condition_start_evidence")
                from diagnostics.kyoto_condition_cutoff_replay import validated_cutoff
                cutoff=validated_cutoff(day,str(n),p)
            else:raise ValueError("start_not_verified")
            if cutoff.astimezone(JST).strftime("%Y%m%d")!=day:raise ValueError("wrong_race_day")
        except (ValueError,KeyError,TypeError,AttributeError):
            per_race[str(n)]["unresolved_fields"]={f:"START_TIME_UNVERIFIED" for f in FAMILIES}
            continue
        unresolved={};per_race[str(n)]["unresolved_fields"]=unresolved
        for family in FAMILIES:
            matching=[x for x in observations if x["family"]==family]
            valid=[x for x in matching if x["source_kind"]=="AUTHENTICATED_CAPTURE" and utc(x["captured_at_utc"])<cutoff]
            if not valid:
                unresolved[family]=("NO_OBSERVATION" if not matching else
                    "ONLY_HISTORICAL_RESEARCH" if not any(x["source_kind"]=="AUTHENTICATED_CAPTURE" for x in matching)
                    else "NO_AUTHENTICATED_PRESTART_CAPTURE")
                continue
            latest=max(x["measurement_utc"] for x in valid)
            candidates=[x for x in valid if x["measurement_utc"]==latest]
            if len({x["value"] for x in candidates})!=1:
                out[family]={"state":"CONFLICT","proofs":candidates};unresolved[family]="CONFLICTING_OBSERVATIONS";continue
            chosen=max(candidates,key=lambda x:(x["captured_at_utc"],int(x["run_id"]),x["source_sha256"]))
            out[family]={"state":"SOURCE_VERIFIED_PRESTART","proof":chosen}
            counts[family]+=1
    return {"schema":"kyoto_meeting_condition_union.v1","day":day,"observations":observations,"races":per_race,
        "prestart_counts":counts,"errors":errors,"source_network_requests":0,"prediction_ready":False,
        "full_data_acquisition_certified":False}
