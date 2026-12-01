"""Route independently unestablished daily cells to exact evidence, not automatic closure.

The existing day union is the sole source of data credit. No new source HTTP,
no raw source values, no fabricated horse counts, no inferred root causes.
"""
import hashlib,json,copy
if __package__:
    from .kyoto_semantic_data import RULES, nonapplicable, sha as is_sha
    from .kyoto_postrace_observation_ledger import recovery_route
else:
    from kyoto_semantic_data import RULES, nonapplicable, sha as is_sha
    from kyoto_postrace_observation_ledger import recovery_route

SCHEMA="kyoto_day_item_repair_worklist.v1"
O="two-source-production-observer.yml"; A="auxiliary-refresh.yml"
W="workout-source.yml"; C="cushion-source.yml"; P="postrace-evidence.yml"
HORSE=("profile","prior_form","body_weight_kg","body_weight_change_kg","workout")
TRACK=("weather","turf_going","dirt_going","turf_moisture_finish_pct","turf_moisture_turn4_pct","dirt_moisture_finish_pct","dirt_moisture_turn4_pct")
MOISTURE=tuple(f for f in TRACK if "moisture" in f)
CONDITION="kyoto-meeting-condition-source.yml"
SALE_REPORT="kyoto-official-market-sale-report.yml"
MARKET=("quinella","bracket_quinella","paired_market_same_slot")
POST=("official_result","official_payout")
ROUTES={"racecard":((O,"pc"),(O,"sp"),(A,"auxiliary")),
        "profile":((O,"pc"),(O,"sp"),(A,"auxiliary")),
        "prior_form":((O,"pc"),(O,"sp"),(A,"auxiliary")),
        "body_weight_kg":((O,"pc"),(O,"sp"),(A,"auxiliary")),
        "body_weight_change_kg":((O,"pc"),(O,"sp"),(A,"auxiliary")),
        "workout":((W,"workout"),),
        **{f:((O,"pc"),(O,"sp"),(A,"auxiliary")) for f in TRACK},
        **{f:((CONDITION,"moisture"),(O,"pc"),(O,"sp"),(A,"auxiliary")) for f in MOISTURE},
        **{f:((O,"pc"),(O,"sp"),(A,"auxiliary")) for f in MARKET},
        **{f:((P,"postrace"),) for f in POST},
        "official_payout":((P,"postrace"),(SALE_REPORT,"sale-report")),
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
    w=workflows.get(workflow,{}) if isinstance(workflows,dict) else {}
    w=w if isinstance(w,dict) else {}
    rows=[];errors=[]
    run_rows=w.get("runs",[])
    if not isinstance(run_rows,list):run_rows=[];errors.append("INVALID_RUN_LIST")
    for r in run_rows:
        try:
            if type(r["id"]) is not int or r["id"]<=0:raise ValueError("run_id")
            a=r.get("artifacts",{}).get(lane,{})
            if lane=="workout" and r.get("other_target_day_artifact_ids") and not a:continue
            ids=a.get("ids",[])
            if not isinstance(ids,list) or any(type(x) is not int or x<=0 for x in ids):raise ValueError("artifact_ids")
            rows.append({"run_id":r["id"],"head_sha":r.get("head_sha"),"run_status":r.get("status"),
                         "artifact_state":a.get("state","INDEX_OR_RUN_UNFINISHED"),"artifact_ids":sorted(ids),
                         "job_id":a.get("job_id")})
        except (TypeError,ValueError,KeyError,AttributeError):errors.append("INVALID_ROUTE_RUN")
    by={}
    for row in rows:by.setdefault(row["run_id"],{})[sha(row)]=row
    rows=[]
    for rid,group in sorted(by.items()):
        if len(group)==1:rows.append(next(iter(group.values())))
        else:errors.append("CONFLICTING_ROUTE_RUN")
    out={"workflow":workflow,"lane":lane,"index_complete":w.get("index_complete") is True and not errors,"runs":rows}
    if errors:out["errors"]=sorted(errors)
    return out
def postrace_not_due(workflows):
    try:
        w=workflows.get(P,{})
        slots=w.get("native_slots",[])+w.get("external_dispatch_slots",[])
        return w.get("index_complete") is True and not w.get("runs") and bool(slots) and all(s["state"]=="NOT_DUE" for s in slots)
    except (TypeError,KeyError,AttributeError):return False
def moisture_recovery(report,race,f):
    """Historical observations are useful evidence, not a prestart success.
    A verified historical-only record selects the already-deployed independent
    condition collector for the next meeting, instead of endless same-byte replay.
    """
    ledger=report.get("independent_moisture_day_replay",{})
    if not isinstance(ledger,dict) or ledger.get("day")!=report["day"] or ledger.get("schema")!="kyoto_moisture_day_union.v1":
        return {}
    rows=ledger.get("historical_measurements",[])
    sources=ledger.get("authenticated_sources",[])
    if not isinstance(rows,list) or not isinstance(sources,list):return {}
    trusted={(str(x.get("run_id")),x.get("artifact_id"),x.get("artifact_sha256"),x.get("kind")) for x in sources if isinstance(x,dict)}
    proofs=[]
    for row in rows:
        if not isinstance(row,dict) or row.get("family")!=f or row.get("state")!="OBSERVED":continue
        for p in row.get("proofs",[]):
            if not isinstance(p,dict) or p.get("source_kind")!="HISTORICAL_RESEARCH":continue
            key=(str(p.get("run_id")),p.get("artifact_id"),p.get("archive_sha256"),p.get("source_kind"))
            if key not in trusted or not is_sha(p.get("sha256")) or not is_sha(p.get("archive_sha256")):continue
            proofs.append({k:p[k] for k in ("run_id","artifact_id","archive_sha256","sha256","utc","measurement_utc","source_kind") if k in p})
    current=ledger.get("races",{}).get(str(race),{}).get("fields",{}).get(f,{})
    if not proofs or current or ledger.get("added_prestart_by_field",{}).get(f)!=0:return {}
    if ledger.get("source_index_complete") is not True or ledger.get("source_errors") or ledger.get("replay_errors"):return {}
    return {"acquisition_state":"HISTORICAL_OBSERVATION_ONLY","next_action":"VERIFY_EXISTING_INDEPENDENT_CONDITION_CAPTURE_AT_NEXT_MEETING",
            "historical_source_proofs":sorted(proofs,key=sha),"prestart_certified":False,
            "recovery_workflow":CONDITION,"recovery_phase":"condition","repeat_same_original_required":False}

def build(report):
    day=report["day"]
    if day not in ("20261128","20261129") or report.get("schema")!="kyoto_weekend_closure_review.v1":
        raise ValueError("day_review_identity")
    coverage=report.get("coverage",{})
    rows=coverage.get("races",[])
    if not isinstance(rows,list):raise ValueError("day_review_race_inventory")
    # Race inventory errors are isolated; no untrusted duplicate row grants credit.
    grouped={n:[] for n in range(1,13)}
    invalid_rows=[]
    for row in rows:
        if not isinstance(row,dict) or type(row.get("race")) is not int or row["race"] not in grouped:
            invalid_rows.append({"state":"INVALID_RACE_ROW","digest":sha(row)});continue
        grouped[row["race"]].append(row)
    rows=[]
    for n,group in grouped.items():
        unique={sha(row):row for row in group}
        if len(unique)==1:rows.append(next(iter(unique.values())))
        else:
            invalid_rows.append({"race":n,"state":"MISSING_OR_CONFLICTING_RACE_ROW","digests":sorted(unique)})
            rows.append({"race":n,"state":"NOT_EVALUATED"})
    workflows=report.get("workflows",{})
    route_refs={f:[source_refs(workflows,r) for r in routes] for f,routes in ROUTES.items()}
    repair=[];verified=[];unknown=[];pending=[];not_applicable=[];semantic_not_applicable=[];weight_not_applicable=[];applicability=[];rejected_applicability=[];seen=set()
    cell_conflicts=[];invalid_cells=[]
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
        # Only missing source fields require original recovery. Existing
        # observations still need independent finality/correction review.
        if f in POST and state=="DAY_UNION_CELL_UNESTABLISHED":
            entry.update(recovery_route(report.get("postrace_observation_ledger"),race,f,day))
            if f=="official_payout" and entry.get("unestablished_families")==["bracket_quinella_payout"]:
                exemptions=[x for x in report.get("coverage",{}).get("races",[]) if x.get("race")==race]
                non_sale=(len(exemptions)==1 and any(
                    x.get("family")=="bracket_quinella" and x.get("reason")=="OFFICIAL_NONSALE_EXPLICIT_BOTH_SECTIONS"
                    and isinstance(x.get("evidence"),list) and bool(x["evidence"])
                    and all(isinstance(q,dict) and q.get("state")=="NOT_OFFERED_EXPLICIT_BOTH_SECTIONS"
                        and is_sha(q.get("archive_sha256")) and is_sha(q.get("pdf_sha256"))
                        and type(q.get("run_id")) is int and q["run_id"]>0
                        and type(q.get("artifact_id")) is int and q["artifact_id"]>0 for q in x["evidence"])
                    for x in exemptions[0].get("market_not_applicable",[])))
                if non_sale:
                    entry.update(next_action="RECONCILE_EXISTING_QUINELLA_FINALITY_WITH_OFFICIAL_NONSALE",
                                 non_sale_certified=True,repeat_observed_quinella_required=False)
                else:
                    entry.update(next_action="ACQUIRE_OFFICIAL_SALE_REPORT_AND_RECONCILE_EXISTING_PAYOUT",
                                 recovery_workflow=SALE_REPORT,recovery_phase="sale-report",
                                 non_sale_certified=False,repeat_observed_quinella_required=False)
        if f in MOISTURE and state=="DAY_UNION_CELL_UNESTABLISHED":
            entry.update(moisture_recovery(report,race,f))
        if state=="NOT_YET_DUE":pending.append(entry)
        elif state=="UNKNOWN_HORSE_DENOMINATOR":unknown.append(entry)
        else:repair.append(entry)
    def add_exemption(r,a,kind):
        race=r["race"];f=a["family"];h=a.get("horse");reason=a["reason"];key=cell_key(race,f,h)
        if key in seen or f not in RULES.get(reason,()):raise ValueError("applicability_identity")
        if kind=="market":
            if reason!="OFFICIAL_NONSALE_EXPLICIT_BOTH_SECTIONS" or h is not None:raise ValueError("market_applicability_identity")
            e=a.get("evidence")
            if not isinstance(e,list) or not e or any(not isinstance(x,dict) or x.get("state")!="NOT_OFFERED_EXPLICIT_BOTH_SECTIONS" or not is_sha(x.get("archive_sha256")) or not is_sha(x.get("pdf_sha256")) or type(x.get("run_id")) is not int or x["run_id"]<=0 or type(x.get("artifact_id")) is not int or x["artifact_id"]<=0 for x in e):
                raise ValueError("market_applicability_evidence")
            proof={"observations":e};target=not_applicable
        else:
            if not str(h).isdigit() or not 1<=int(h)<=18:raise ValueError("horse_applicability_identity")
            proof=a.get("evidence");target=semantic_not_applicable if kind=="semantic" else weight_not_applicable
            if kind=="semantic":
                if reason!="OFFICIAL_FIRST_START" or a.get("schema")!="kyoto_semantic_data.v1" or a.get("interpretation")!="VERIFIED_NOT_APPLICABLE" or a.get("numeric_credit") is not False:
                    raise ValueError("semantic_applicability_identity")
            else:
                if reason!="OFFICIAL_PRESTART_CANCELLATION" or r.get("cancellation_status_verified") is not True or not isinstance(proof,dict) or proof.get("state")!="CANCELLATION_STATUS_FROM_REPLAYED_CARD" or proof.get("day")!=day or int(h) not in proof.get("cancelled_horses",[]):
                    raise ValueError("cancellation_applicability_evidence")
                card=[x for x in r.get("bound_evidence",[]) if x.get("family")=="racecard"]
                if len(card)!=1 or any(proof.get(k)!=card[0].get(k) or proof.get(k) is None for k in ("run_id","sha256","utc")):
                    raise ValueError("cancellation_applicability_card_binding")
        state=nonapplicable(f,reason,proof)
        if h is not None:state["horse"]=str(h)
        seen.add(key);target.append({"race":race,**a});applicability.append({"race":race,**state})
    def normalize_row(r):
        """Isolate ambiguous claims by canonical cell, not by race or report.

        Preserve conflicting evidence in the ledger; never choose a side or
        increase legacy numeric coverage. The upstream domain validators remain
        authoritative for a unique, non-conflicting proof.
        """
        row=copy.deepcopy(r);race=row["race"]
        kinds=("unknown_horse_families","market_not_applicable","weight_not_applicable","semantic_not_applicable","missing","bound_evidence")
        claims={};blocked=set()
        for kind in kinds:
            seq=row.get(kind,[]);row[kind]=[]
            if not isinstance(seq,list):
                invalid_cells.append({"race":race,"section":kind,"state":"INVALID_CELL_LIST","digest":sha(seq)});continue
            for value in seq:
                try:
                    if kind=="unknown_horse_families":
                        if value not in HORSE:raise ValueError("unknown_horse_family")
                        f=value;h=None
                    else:
                        f=value["family"];h=value.get("horse")
                        if f not in ROUTES or f=="cushion":raise ValueError("invalid_family")
                        if f in HORSE:
                            if not str(h).isascii() or not str(h).isdigit() or not 1<=int(h)<=18:raise ValueError("invalid_horse_identity")
                            h=str(int(h));value={**value,"horse":h}
                        elif h is not None:raise ValueError("unexpected_horse_identity")
                    key=cell_key(race,f,h);claims.setdefault(key,[]).append((kind,value))
                except (TypeError,KeyError,ValueError,AttributeError) as exc:
                    invalid_cells.append({"race":race,"section":kind,"state":"INVALID_CELL_IDENTITY","digest":sha(value),"error":str(exc)[:100]})
        for key,items in sorted(claims.items(),key=lambda x:(x[0][1],x[0][2] or "")):
            unique={(kind,sha(v)):(kind,v) for kind,v in items}
            if len(unique)==1:
                kind,v=next(iter(unique.values()));row[kind].append(v);continue
            _,f,h=key;blocked.add(key)
            cell_conflicts.append({"race":race,"family":f,**({"horse":h} if h is not None else {}),"state":"CONFLICTING_CELL_CLAIMS","claims":[{"section":kind,"evidence":v} for (kind,_),(_,v) in sorted(unique.items())]})
        return row,blocked
    for original in sorted(rows,key=lambda x:x["race"]):
        r,blocked=normalize_row(original)
        race=r["race"]
        if r.get("state")=="NOT_EVALUATED":
            add(race,"day_coverage_unavailable",None,"REPLAY_UNAVAILABLE")
            continue
        for _,f,h in sorted(blocked,key=lambda x:(x[1],x[2] or "")):
            add(race,f,h,"CONFLICTING_CELL_CLAIMS")
        for f in r.get("unknown_horse_families",[]):
            if f not in HORSE:raise ValueError("unknown_horse_family")
            add(race,f,None,"UNKNOWN_HORSE_DENOMINATOR")
        # Applicability failures must be local to the cell.  Preserve unrelated
        # evidence; a rejected claim must never resolve the affected cell.
        for kind,field in (("market","market_not_applicable"),("weight","weight_not_applicable"),("semantic","semantic_not_applicable")):
            for a in r.get(field,[]):
                try:add_exemption(r,a,kind)
                except (ValueError,TypeError,KeyError,AttributeError) as exc:
                    a=a if isinstance(a,dict) else {}
                    f=a.get("family");h=a.get("horse")
                    rejected_applicability.append({"race":race,"family":f,"horse":h,"error":str(exc)[:100],"state":"APPLICABILITY_EVIDENCE_UNESTABLISHED"})
                    if isinstance(f,str) and f in ROUTES and f!="cushion" and ((h is None and f not in HORSE) or (f in HORSE and str(h).isdigit() and 1<=int(h)<=18)):
                        k=cell_key(race,f,h)
                        occupied={cell_key(race,x.get("family"),x.get("horse")) for field2 in ("missing","bound_evidence") for x in r.get(field2,[])}
                        if k not in seen and k not in occupied:add(race,f,h,"APPLICABILITY_EVIDENCE_UNESTABLISHED")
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
                             "proof":{k:b[k] for k in ("run_id","sha256","utc","value_digest","source_proofs","record_count","source_race","source_channel","source_card_sha256","source_start_utc","source_binding","source_scope","venue","day","target_start_utc","measurement_utc","artifact_id","archive_sha256","source_kind","observation_age_seconds","publication_time_independently_verified","race_time_value_verified","observation_scope","acquisition","applicability","interpretation") if k in b}})
    cushion=report.get("independent_cushion_day_replay",{})
    cushion=cushion if isinstance(cushion,dict) else {}
    cr=cushion.get("races",{})
    if (cushion.get("day")==day and cushion.get("schema")=="kyoto_impl36_cushion_day.v1" and
        isinstance(cr,dict) and cushion.get("full_data_acquisition_certified") is False):
        for n in range(1,13):
            v=cr.get(str(n))
            if not isinstance(v,dict):
                add(n,"cushion",None,"REPLAY_UNAVAILABLE");continue
            if v.get("state")=="SOURCE_VERIFIED_PRESTART":
                verified.append({"race":n,"family":"cushion","proof":{k:v[k] for k in ("run_id","sha256","utc","start_utc") if k in v}})
            else:add(n,"cushion",None,"DAY_UNION_CELL_UNESTABLISHED")
    else:
        for n in range(1,13):add(n,"cushion",None,"REPLAY_UNAVAILABLE")
    return {"schema":SCHEMA,"day":day,"observed_utc":report["observed_utc"],
            "coverage_sha256":sha(coverage),"coverage_counts":coverage.get("counts",{}),
            "route_evidence":route_refs,"repair_rows":repair,"unknown_denominator_rows":unknown,"not_due_rows":pending,
            "verified_bound_cells":verified,"market_not_applicable_rows":not_applicable,"semantic_not_applicable_rows":semantic_not_applicable,"weight_not_applicable_rows":weight_not_applicable,
            "applicability_rows":applicability,"rejected_applicability_rows":rejected_applicability,
            "cell_conflicts":cell_conflicts,"invalid_cell_claims":sorted(invalid_cells,key=sha),"invalid_race_rows":sorted(invalid_rows,key=sha),
            "legacy_coverage_counts_are_not_recertified":True,"full_acquisition_certified":False,"automatic_code_promotion":False,"root_causes_closed":0}

def compare_slot(worklist,slot_report):
    """Separate other-slot/lane compensation from still unestablished cells.
    The caller must authenticate the exact diagnostic artifact separately.
    """
    if worklist["day"]!=slot_report["day"] or slot_report.get("schema")!="kyoto_incident_item_replay.v1":
        raise ValueError("slot_comparison_identity")
    verified={cell_key(x["race"],x["family"],x.get("horse")):x["proof"] for x in worklist["verified_bound_cells"]}
    exempt={cell_key(x["race"],x["family"],x.get("horse")):x for x in worklist.get("applicability_rows",worklist.get("semantic_not_applicable_rows",[]))}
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
