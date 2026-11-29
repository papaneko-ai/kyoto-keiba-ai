"""Route independently unestablished daily cells to exact evidence, not automatic closure.

The existing day union is the sole source of data credit. No new source HTTP,
no raw source values, no fabricated horse counts, no inferred root causes.
"""
import hashlib,json

SCHEMA="kyoto_day_item_repair_worklist.v1"
O="two-source-production-observer.yml"; A="auxiliary-refresh.yml"
W="workout-source.yml"; C="cushion-source.yml"; P="postrace-evidence.yml"
HORSE=("profile","prior_form","body_weight_kg","body_weight_change_kg","workout")
TRACK=("weather","turf_going","dirt_going","turf_moisture_finish_pct","turf_moisture_turn4_pct","dirt_moisture_finish_pct","dirt_moisture_turn4_pct")
MARKET=("quinella","bracket_quinella","paired_market_same_slot")
POST=("official_result","official_payout")
ROUTES={"racecard":((O,"pc"),(O,"sp"),(A,"auxiliary")),
        "profile":((O,"pc"),(O,"sp"),(A,"auxiliary")),
        "prior_form":((O,"pc"),(O,"sp"),(A,"auxiliary")),
        "body_weight_kg":((O,"pc"),(O,"sp"),(A,"auxiliary")),
        "body_weight_change_kg":((O,"pc"),(O,"sp"),(A,"auxiliary")),
        "workout":((W,"workout"),),
        **{f:((O,"pc"),(O,"sp"),(A,"auxiliary")) for f in TRACK},
        **{f:((O,"pc"),(O,"sp")) for f in MARKET},
        **{f:((P,"postrace"),) for f in POST},
        "cushion":((C,"cushion"),)}
ACTIONS={"racecard":"REPLAY_EXACT_CARD_IDENTITY_START_AND_ROSTER",
         "profile":"REPLAY_EXACT_PROFILE_IDENTITY_AND_METADATA",
         "prior_form":"REPLAY_EXACT_HORSE_HISTORY_INDEPENDENT_OF_PROFILE",
         "body_weight_kg":"REPLAY_CARD_WEIGHT_PUBLICATION_AND_CANCELLATION",
         "body_weight_change_kg":"REPLAY_CARD_WEIGHT_CHANGE_AND_CANCELLATION",
         "workout":"REPLAY_WORKOUT_AND_NAMED_ROSTER_JOIN",
         **{f:"REPLAY_CURRENT_TRACK_SOURCE_AND_PRESTART_TIME" for f in TRACK},
         **{f:"REPLAY_OBSERVED_MARKET_MENU_AND_INDIVIDUAL_MATRIX" for f in MARKET},
         **{f:"REPLAY_RESULT_PAYOUT_AND_CORRECTION_HISTORY" for f in POST},
         "cushion":"REPLAY_OFFICIAL_CUSHION_DATE_VALUE_AND_PRESTART_TIME"}
def canon(x):
    return json.dumps(x,sort_keys=True,separators=(",",":"),ensure_ascii=True,allow_nan=False).encode()
def sha(x):
    return hashlib.sha256(canon(x)).hexdigest()
def cell_key(race,family,horse=None):
    return (race,family,str(horse) if horse is not None else None)
def source_refs(workflows,route):
    workflow,lane=route
    w=workflows.get(workflow,{})
    rows=[]
    for r in sorted(w.get("runs",[]),key=lambda v:v["id"]):
        a=r.get("artifacts",{}).get(lane,{})
        if lane=="workout" and r.get("other_target_day_artifact_ids") and not a:continue
        rows.append({"run_id":r["id"],"head_sha":r.get("head_sha"),"run_status":r.get("status"),
                     "artifact_state":a.get("state","INDEX_OR_RUN_UNFINISHED"),"artifact_ids":sorted(a.get("ids",[])),
                     "job_id":a.get("job_id")})
    return {"workflow":workflow,"lane":lane,"index_complete":w.get("index_complete") is True,"runs":rows}
def postrace_not_due(workflows):
    w=workflows.get(P,{})
    slots=w.get("native_slots",[])+w.get("external_dispatch_slots",[])
    return w.get("index_complete") is True and not w.get("runs") and bool(slots) and all(s["state"]=="NOT_DUE" for s in slots)
def build(report):
    day=report["day"]
    if day not in ("20261128","20261129") or report.get("schema")!="kyoto_weekend_closure_review.v1":
        raise ValueError("day_review_identity")
    coverage=report.get("coverage",{})
    rows=coverage.get("races",[])
    if not isinstance(rows,list) or sorted(r.get("race") for r in rows)!=list(range(1,13)):
        raise ValueError("day_review_race_inventory")
    workflows=report["workflows"]
    route_refs={f:[source_refs(workflows,r) for r in routes] for f,routes in ROUTES.items()}
    repair=[];verified=[];unknown=[];pending=[];not_applicable=[];semantic_not_applicable=[];seen=set()
    def add(race,f,horse,state):
        key=cell_key(race,f,horse)
        if key in seen:raise ValueError("duplicate_repair_cell")
        seen.add(key)
        identity={"day":day,"race":race,"family":f,**({"horse":str(horse)} if horse is not None else {})}
        entry={**identity,"cell_id":"DAYITEM-"+sha(identity)[:24],"state":state,"root_cause_proved":False,
               "routes":list(ROUTES[f]) if f in ROUTES else [],
               "next_action":("RECOVER_INDEPENDENT_ROSTER_AND_DENOMINATOR" if state=="UNKNOWN_HORSE_DENOMINATOR" else
                              "AWAIT_DUE_POSTRACE_SOURCE" if state=="NOT_YET_DUE" else
                              "REOPEN_EXACT_AUTHENTICATED_DAY_UNION" if state=="REPLAY_UNAVAILABLE" else ACTIONS[f]),
               "closure_requires":["EXACT_CAUSE_REPRODUCED","ISOLATED_FIX","NEGATIVE_CASE","DEPLOYMENT_CHECK","NEXT_ACTUAL_CAPTURE"]}
        if state=="NOT_YET_DUE":pending.append(entry)
        elif state=="UNKNOWN_HORSE_DENOMINATOR":unknown.append(entry)
        else:repair.append(entry)
    for r in sorted(rows,key=lambda x:x["race"]):
        race=r["race"]
        if r.get("state")=="NOT_EVALUATED":
            add(race,"day_coverage_unavailable",None,"REPLAY_UNAVAILABLE")
            continue
        for f in r.get("unknown_horse_families",[]):
            if f not in HORSE:raise ValueError("unknown_horse_family")
            add(race,f,None,"UNKNOWN_HORSE_DENOMINATOR")
        for a in r.get("market_not_applicable",[]):
            f=a["family"];key=cell_key(race,f)
            if f not in ("bracket_quinella","paired_market_same_slot") or key in seen or a["reason"]!="OFFICIAL_NONSALE_EXPLICIT_BOTH_SECTIONS":
                raise ValueError("market_applicability_identity")
            seen.add(key);not_applicable.append({"race":race,**a})
        for a in r.get("semantic_not_applicable",[]):
            f=a["family"];h=a.get("horse");key=cell_key(race,f,h)
            if (f!="body_weight_change_kg" or not str(h).isdigit() or not 1<=int(h)<=18 or key in seen
                or a.get("reason")!="OFFICIAL_FIRST_START" or a.get("schema")!="kyoto_semantic_data.v1"
                or a.get("interpretation")!="VERIFIED_NOT_APPLICABLE" or a.get("numeric_credit") is not False):
                raise ValueError("semantic_applicability_identity")
            seen.add(key);semantic_not_applicable.append({"race":race,**a})
        for m in r.get("missing",[]):
            f=m["family"];h=m.get("horse")
            if f not in ROUTES or f=="cushion" or (h is not None and (f not in HORSE or not str(h).isdigit() or not 1<=int(h)<=18)):
                raise ValueError("invalid_missing_cell")
            state="NOT_YET_DUE" if f in POST and postrace_not_due(workflows) else "DAY_UNION_CELL_UNESTABLISHED"
            add(race,f,h,state)
        # The existing coverage checker emits only independently bound proofs.
        # Do not convert pair flags or merely non-missing rows into new credit.
        for b in r.get("bound_evidence",[]):
            f=b["family"];h=b.get("horse")
            if f not in ROUTES:raise ValueError("invalid_bound_family")
            key=cell_key(race,f,h)
            if key in seen:raise ValueError("missing_and_verified_overlap")
            seen.add(key)
            verified.append({"race":race,"family":f,**({"horse":str(h)} if h is not None else {}),
                             "proof":{k:b[k] for k in ("run_id","sha256","utc","value_digest","source_proofs","record_count") if k in b}})
    cushion=report.get("independent_cushion_day_replay",{})
    cr=cushion.get("races",{})
    if (cushion.get("day")==day and cushion.get("schema")=="kyoto_impl36_cushion_day.v1" and
        set(cr)=={str(n) for n in range(1,13)} and cushion.get("full_data_acquisition_certified") is False):
        for n in range(1,13):
            v=cr[str(n)]
            if v.get("state")=="SOURCE_VERIFIED_PRESTART":
                verified.append({"race":n,"family":"cushion","proof":{k:v[k] for k in ("run_id","sha256","utc","start_utc") if k in v}})
            else:add(n,"cushion",None,"DAY_UNION_CELL_UNESTABLISHED")
    else:
        for n in range(1,13):add(n,"cushion",None,"REPLAY_UNAVAILABLE")
    return {"schema":SCHEMA,"day":day,"observed_utc":report["observed_utc"],
            "coverage_sha256":sha(coverage),"coverage_counts":coverage.get("counts",{}),
            "route_evidence":route_refs,"repair_rows":repair,"unknown_denominator_rows":unknown,"not_due_rows":pending,
            "verified_bound_cells":verified,"market_not_applicable_rows":not_applicable,"semantic_not_applicable_rows":semantic_not_applicable,"full_acquisition_certified":False,"automatic_code_promotion":False,"root_causes_closed":0}

def compare_slot(worklist,slot_report):
    """Separate other-slot/lane compensation from still unestablished cells.
    The caller must authenticate the exact diagnostic artifact separately.
    """
    if worklist["day"]!=slot_report["day"] or slot_report.get("schema")!="kyoto_incident_item_replay.v1":
        raise ValueError("slot_comparison_identity")
    verified={cell_key(x["race"],x["family"],x.get("horse")):x["proof"] for x in worklist["verified_bound_cells"]}
    exempt={cell_key(x["race"],x["family"],x.get("horse")):x for x in worklist.get("semantic_not_applicable_rows",[])}
    results=[]
    for c in slot_report["cells"]:
        if c["state"]!="NOT_INDEPENDENTLY_ESTABLISHED_IN_THIS_ARCHIVE":continue
        k=cell_key(c["race"],c["family"],c.get("horse"))
        p=verified.get(k)
        if k in exempt:
            results.append({"race":c["race"],"family":c["family"],**({"horse":c["horse"]} if "horse" in c else {}),
                            "state":"NOT_APPLICABLE_VERIFIED_IN_DAY_UNION","proof":exempt[k]["evidence"]})
            continue
        results.append({"race":c["race"],"family":c["family"],**({"horse":c["horse"]} if "horse" in c else {}),
                        "state":"COMPENSATED_IN_DAY_UNION" if p is not None else "NOT_ESTABLISHED_IN_DAY_UNION",
                        **({"proof":p} if p is not None else {})})
    return {"source_run_id":slot_report["run_id"],"rows":results,
            "compensated":sum(x["state"]=="COMPENSATED_IN_DAY_UNION" for x in results),
            "remaining":sum(x["state"]=="NOT_ESTABLISHED_IN_DAY_UNION" for x in results),
            "not_applicable":sum(x["state"]=="NOT_APPLICABLE_VERIFIED_IN_DAY_UNION" for x in results),
            "full_acquisition_certified":False}
