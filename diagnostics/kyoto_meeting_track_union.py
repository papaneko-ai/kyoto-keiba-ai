"""Share independently replayed meeting-scope conditions, not horse/market data.

A Kyoto racecard may show only the surface of that race. A same-meeting card
can supply an earlier *observation* of the other surface. The source time,
source race, digest, scope and age remain explicit. This is neither an
assertion of the condition at the target's start nor a new source request.
"""
import copy
if __package__:
    from .kyoto_semantic_data import digest,sha,utc,status,commit_verified_cell
else:
    from kyoto_semantic_data import digest,sha,utc,status,commit_verified_cell

FIELDS=("weather","turf_going","dirt_going")
VALUES={"weather":("晴","曇","雨","小雨","雪","小雪"),
        "turf_going":("良","稍重","重","不良"),
        "dirt_going":("良","稍重","重","不良")}
DIGESTS={f:{digest(v) for v in values} for f,values in VALUES.items()}
RACES={str(n) for n in range(1,13)}
SCHEMA="kyoto_meeting_track_union.v1"
SCOPE="KYOTO_SAME_MEETING_PRESTART_OBSERVATION"

def _same_day_utc(text,day):
    t=utc(text)
    if t.strftime("%Y%m%d")!=day:raise ValueError("wrong_day")
    return t

def _slots(slots,allowed,day):
    # Same run ID can be seen more than once. Do not let iteration order
    # decide which contradictory copy wins.
    accepted={};conflicts=set()
    for slot in slots:
        if not isinstance(slot,dict):continue
        rid=str(slot.get("run_id",""))
        if rid not in allowed or slot.get("day")!=day or not isinstance(slot.get("races"),dict):continue
        if rid in accepted and slot!=accepted[rid]:conflicts.add(rid)
        else:accepted[rid]=slot
    return [accepted[r] for r in sorted(accepted) if r not in conflicts],sorted(conflicts)

def _pc_identity(day,row):
    """Identity from the existing independently reopened PC/aux roster."""
    if not all(sha(row[k]) for k in ("roster_digest","named_roster_digest")):
        raise ValueError("roster_identity")
    c=row["racecard"]
    t=_same_day_utc(c["utc"],day);start=_same_day_utc(row["start_utc"],day)
    if (c.get("channel")=="SP" or not sha(c["sha256"]) or not sha(c["value_digest"]) or t>=start):
        raise ValueError("pc_card_identity")
    return (row["roster_digest"],row["named_roster_digest"],start.isoformat())

def _observations(day,slots,sp_slots,allowed,allowed_sp):
    out={f:[] for f in FIELDS};errors=[]
    pc,pc_conflicts=_slots(slots,allowed,day)
    mobile,sp_conflicts=_slots(sp_slots,allowed_sp,day)
    for channel,conflicts in (("PC_OR_AUX",pc_conflicts),("SP",sp_conflicts)):
        errors.extend({"channel":channel,"run_id":rid,"reason":"CONFLICTING_SLOT"} for rid in conflicts)
    identities={}
    for slot in pc:
        for race,row in slot["races"].items():
            if race not in RACES or not isinstance(row,dict):continue
            try:identities.setdefault(race,set()).add(_pc_identity(day,row))
            except (KeyError,ValueError,TypeError,AttributeError):continue
    for channel,group in (("PC_OR_AUX",pc),("SP",mobile)):
        for slot in group:
            rid=str(slot["run_id"])
            for race,row in sorted(slot["races"].items()):
                if race not in RACES or not isinstance(row,dict):continue
                try:
                    if not all(sha(row[k]) for k in ("roster_digest","named_roster_digest")):continue
                    start=_same_day_utc(row["start_utc"],day)
                    c=row.get("racecard")
                    if channel=="PC_OR_AUX":
                        _pc_identity(day,row)
                        binding="INDEPENDENT_PC_OR_AUX_CARD"
                    elif c is not None:
                        if (not isinstance(c,dict) or c.get("channel")!="SP" or c.get("source_kind")!="INDEPENDENT_SP_PRESTART_ROSTER"):continue
                        binding="INDEPENDENT_SP_CARD"
                    else:
                        # The pinned SP reader uses this shape after it has
                        # independently reopened SP original bytes, verified
                        # their SHA/UTC, and matched named runners to PC context.
                        # The absence of a redundant standalone card object
                        # is not missing track evidence. Bind to exact roster
                        # and start of a single independently accepted PC identity.
                        identity=(row["roster_digest"],row["named_roster_digest"],start.isoformat())
                        if identities.get(race)!= {identity}:continue
                        binding="INDEPENDENT_SP_CARD_MATCHED_PC_CONTEXT"
                    if c is not None:
                        t=_same_day_utc(c["utc"],day)
                        if not sha(c["sha256"]) or not sha(c["value_digest"]) or t>=start:continue
                except (KeyError,ValueError,TypeError,AttributeError):continue
                for field in FIELDS:
                    q=row.get("track",{}).get(field)
                    if not isinstance(q,dict):continue
                    try:
                        qt=_same_day_utc(q["utc"],day)
                        if not sha(q["sha256"]) or qt>=start or q["value_digest"] not in DIGESTS[field]:continue
                        if c is not None and (q["sha256"]!=c["sha256"] or qt!=t):continue
                        if channel=="SP" and (q.get("channel")!="SP" or q.get("source_kind")!="INDEPENDENT_SP_PRESTART_CARD"):continue
                        if channel=="PC_OR_AUX" and q.get("channel")=="SP":continue
                        out[field].append({"source_race":int(race),"run_id":rid,"sha256":q["sha256"],
                            "utc":qt.isoformat(),"value_digest":q["value_digest"],"source_channel":channel,
                            "source_card_sha256":q["sha256"],"source_start_utc":start.isoformat(),
                            "source_binding":binding,"source_scope":SCOPE,"venue":"京都","day":day})
                    except (KeyError,ValueError,TypeError,AttributeError):continue
    for field in out:out[field].sort(key=lambda v:(v["utc"],v["run_id"],v["source_race"],v["sha256"]))
    return out,errors

def apply(day,checked,raw,slots,sp_slots=(),*,allowed,allowed_sp=()):
    """Fill only a missing condition with a real, known pre-start observation.

    Existing target-race/independent-course facts and conflicts are protected.
    Raw slots are the output of the pinned authenticated source replay; never
    pass an unauthenticated receipt or use a race result after the cutoff.
    """
    if (raw.get("day")!=day or raw.get("schema")!="kyoto_impl30_day_source_coverage.v1" or
        set(raw.get("races",{}))!=RACES or sorted(r["race"] for r in checked.get("races",[]))!=list(range(1,13))):
        raise ValueError("meeting_track_identity")
    allowed=set(map(str,allowed));allowed_sp=set(map(str,allowed_sp))
    observations,errors=_observations(day,slots,sp_slots,allowed,allowed_sp)
    result=copy.deepcopy(checked)
    result.setdefault("counts_before_meeting_track_union",copy.deepcopy(checked["counts"]))
    added=[];unresolved=[]
    for row in sorted(result["races"],key=lambda r:r["race"]):
        race=row["race"];base=raw["races"][str(race)]
        try:
            if base["state"]!="ROSTER_VERIFIED" or row.get("state") in ("NOT_EVALUATED","ROSTER_OR_START_UNPROVED"):continue
            cutoff=_same_day_utc(base["start_utc"],day)
            # The target cutoff must already be tied to a verified card in
            # the independently checked day union, not merely a scheduled time.
            card=base["racecard"]
            bound=[p for p in row.get("bound_evidence",[]) if p.get("family")=="racecard"]
            if len(bound)!=1 or any(str(bound[0].get(k))!=str(card.get(k)) or card.get(k) is None for k in ("run_id","sha256","utc")):continue
            if not sha(card["sha256"]) or _same_day_utc(card["utc"],day)>=cutoff:continue
        except (KeyError,TypeError,ValueError,AttributeError):continue
        for field in FIELDS:
            gaps=[v for v in row.get("missing",[]) if v.get("family")==field and "horse" not in v]
            if len(gaps)!=1:continue
            current=base.get("track",{}).get(field,{})
            if current.get("state")!="MISSING":
                unresolved.append({"race":race,"family":field,"reason":"TARGET_EVIDENCE_OR_CONFLICT_PROTECTED"})
                continue
            if any(v.get("family")==field for v in row.get("bound_evidence",[])):continue
            eligible=[p for p in observations[field] if p["source_race"]!=race and utc(p["utc"])<cutoff]
            if not eligible:
                unresolved.append({"race":race,"family":field,"reason":"NO_AUTHENTICATED_PEER_OBSERVATION_BEFORE_START"})
                continue
            latest=max(utc(p["utc"]) for p in eligible)
            same=[p for p in eligible if utc(p["utc"])==latest]
            if len({p["value_digest"] for p in same})!=1:
                unresolved.append({"race":race,"family":field,"reason":"SIMULTANEOUS_MEETING_OBSERVATIONS_CONFLICT","source_proofs":same})
                continue
            p=max(same,key=lambda p:(p["run_id"],p["source_race"],p["sha256"]))
            evidence={"family":field,**p,"target_start_utc":cutoff.isoformat(),
                      "observation_age_seconds":int((cutoff-latest).total_seconds()),
                      "publication_time_independently_verified":False,"race_time_value_verified":False,
                      "observation_scope":SCOPE,**status("VERIFIED_VALUE")}
            outcome=commit_verified_cell(result,row,field,evidence)
            if outcome=="ADDED":added.append({"race":race,**evidence})
            elif outcome!="ALREADY_PRESENT":unresolved.append({"race":race,"family":field,"reason":outcome,"source_proofs":same})
        if row.get("state")=="GAPS" and not row["missing"]:row["state"]="ALL_REVIEWED_CELLS_PRESENT"
    ledger={"schema":SCHEMA,"day":day,"source_scope":SCOPE,"added":added,"unresolved":unresolved,
            "source_observation_counts":{f:len(observations[f]) for f in FIELDS},
            "added_by_field":{f:sum(p["family"]==f for p in added) for f in FIELDS},
            "errors":errors,"source_http_requests":0,"race_time_condition_certified":False,"model_promotion":False}
    return result,ledger
