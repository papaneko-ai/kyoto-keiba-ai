"""Fixed 25-risk obligations linked to actual source runs; no self-certification."""
import hashlib,json
# Locked exact 25-risk register at the independently pinned postrace reader.
REGISTER_BLOB="525981682c56a87b9a674d942238eabef239e0dc"
IDS=tuple(f"GAP-{n:02d}" for n in range(1,26))
ROLE={"O":"two-source-production-observer.yml","A":"auxiliary-refresh.yml","P":"postrace-evidence.yml","H":"result-handoff.yml","W":"workout-source.yml","C":"cushion-source.yml"}
MAPPING=[
 ("O","racecard","same-race PC/SP named roster original agreement"),
 ("O","racecard","SP unique observed current-day candidates"),
 ("O","racecard","complete observed SP navigation graph"),
 ("O","racecard paired_market_same_slot","both lanes independent prestart UTC"),
 ("O","quinella bracket_quinella paired_market_same_slot","both complete odds matrices and cancellations"),
 ("OAC","","cross-lane request timeline and pacing"),
 ("O","","mixed or malformed archive destructive test and salvage"),
 ("O","","runner-loss durable recovery and restore"),
 ("OA","","concurrent dispatch lease and native execution"),
 ("O","","exact native/external slot receipt and latency"),
 ("OAPHWC","","long-term encrypted original restore"),
 ("OH","","authenticated actual cross-day handoff"),
 ("OH","","reproduced defect, fixed revision and applied policy"),
 ("O","paired_market_same_slot","every SP intermediate market original"),
 ("O","paired_market_same_slot","every PC intermediate market original"),
 ("O","","interrupted request attribution and absent-source evidence"),
 ("OAPHWC","","exact installed production dependency versions"),
 ("OH","","complete handoff API and failure replay"),
 ("O","paired_market_same_slot","early-race prestart actual coverage"),
 ("OA","racecard","real HTML and refusal boundary"),
 ("OA","racecard","all 12 same-day verified racecards"),
 ("O","racecard","live partial encryption roundtrip"),
 ("O","profile prior_form","all real horse profiles and cutoff"),
 ("OAW","body_weight_kg body_weight_change_kg workout","weight publication and independent workout"),
 ("OAC","weather turf_going dirt_going turf_moisture_finish_pct turf_moisture_turn4_pct dirt_moisture_finish_pct dirt_moisture_turn4_pct","actual track measurement date and prestart comparison")]
def resolution_state(risk_id,proof):
    # Only separately defined, evidence-bearing resolution rules can close
    # a fixed risk. A generic passed flag or coverage percentage cannot.
    if not isinstance(proof,dict):return False
    if risk_id=="GAP-16":
        return (proof.get("kind")=="ABSENT_SOURCE_NEGATIVE_RECHECK"
            and proof.get("candidate_run")==46554001369
            and proof.get("collector_sha")=="7a5cea97213df5aec0c4dfef832a31f845b70783"
            and proof.get("absent_directory_http_count")=="UNKNOWN"
            and proof.get("interrupted_source_http_count")=="UNKNOWN"
            and proof.get("original_bytes_preserved") is True
            and proof.get("independent_negative_recheck") is True)
    if risk_id=="GAP-21":
        races=proof.get("races")
        return (proof.get("kind")=="AUTHENTICATED_12_RACE_G03_REVIEW"
            and proof.get("review_run")==46545045228
            and proof.get("review_artifact")==15439131215
            and proof.get("review_archive_sha256")=="93c0c986cb46b9f33b6a2f2f2d114a07e0adf9bf870cf2c08ecca3899961a6bc"
            and proof.get("candidate_run")==46554001369
            and isinstance(races,list) and len(races)==12
            and {x.get("race") for x in races}==set(range(1,13))
            and all(isinstance(x.get("run_id"),str) and x["run_id"].isdigit()
                and isinstance(x.get("sha256"),str) and len(x["sha256"])==64
                and x.get("original_utc") and x.get("verified_start_utc") for x in races))
    if risk_id in ("GAP-07","GAP-22"):
        from diagnostics.impl85_fixed_progress import actual_recovery_proof
        return actual_recovery_proof(risk_id,proof)
    if risk_id in ("GAP-12","GAP-18"):
        from diagnostics.impl86_fixed_progress import handoff_resolution
        return handoff_resolution(risk_id,proof)
    if risk_id in ("GAP-02","GAP-17"):
        from diagnostics.impl88_fixed_progress import resolution
        return resolution(risk_id,proof)
    if risk_id=="GAP-23":
        from diagnostics.impl89_fixed_progress import profile_resolution
        return profile_resolution(proof)
    return False

def worklist(report,raw,expected_blob=REGISTER_BLOB,*,resolutions=None,stages=None,production=False):
    blob=hashlib.sha1(b"blob "+str(len(raw)).encode()+b"\0"+raw).hexdigest()
    if blob!=expected_blob:raise ValueError("risk_register_blob_mismatch")
    risks=json.loads(raw)["risks"]
    if tuple(r["id"] for r in risks)!=IDS or sum(r["severity"]=="BLOCKER" for r in risks)!=13 or len(MAPPING)!=25:raise ValueError("risk_inventory_changed")
    counts=report.get("coverage",{}).get("counts",{})
    resolutions=resolutions or {};stages=stages or {}
    if not isinstance(resolutions,dict) or not isinstance(stages,dict) or type(production) is not bool:
        raise ValueError("invalid_progress_evidence")
    if not set(resolutions)<=set(IDS) or not set(stages)<=set(IDS):raise ValueError("unknown_fixed_risk_id")
    out=[]
    for risk,(roles,families,proof) in zip(risks,MAPPING):
        evidence=[]
        for role in roles:
            w=report["workflows"].get(ROLE[role],{})
            evidence.append({"workflow":ROLE[role],"index_complete":w.get("index_complete") is True,"run_ids":[r["id"] for r in w.get("runs",[])],"artifact_ids":sorted({a for r in w.get("runs",[]) for v in r.get("artifacts",{}).values() for a in v.get("ids",[])}),"slots":w.get("native_slots",[]),"external_dispatch_slots":w.get("external_dispatch_slots",[])})
        resolution=resolutions.get(risk["id"])
        eligible=expected_blob==REGISTER_BLOB and resolution_state(risk["id"],resolution)
        closed=eligible and production
        out.append({"id":risk["id"],"severity":risk["severity"],"surfaces":risk["affected_surfaces"],"required_evidence":risk["required_evidence"],"specific_proof":proof,"evidence":evidence,"coverage":{f:counts.get(f,{"state":"NOT_EVALUATED"}) for f in families.split()},
            "closed":closed,"closure_eligible":eligible,"resolution_proof":resolution if eligible else None,
            "progress_evidence":stages.get(risk["id"],{}),
            "state":"INDEPENDENTLY_CLOSED" if closed else "VERIFIED_CANDIDATE_AWAITING_PRODUCTION" if eligible else "INDEPENDENT_CLOSURE_NOT_PROVED"})
    return {"schema":"kyoto_fixed_risk_worklist.v1","register_blob":blob,"total":25,"blockers":13,
        "independently_closed":sum(x["closed"] for x in out),"closure_eligible":sum(x["closure_eligible"] for x in out),"rows":out}

# A missing producer cannot trigger its own workflow_run diagnosis.
# Independent metadata checkpoint keeps those failures open without guessing
# provider causality, and does not confuse a skipped job with runner loss.
SLOT_ACTIONS={
 "DISPATCH_NOT_OBSERVED":("RECOVER_PROVIDER_DISPATCH_RECEIPT_AND_EXACT_RUN_INDEX","provider trigger/HTTP response, matching GitHub run or verified absence"),
 "DISPATCH_AMBIGUOUS":("RECONCILE_EXACT_DISPATCH_RECEIPT_TO_RUN","provider request ID and unique run binding"),
 "DISPATCH_UNSUCCESSFUL":("REOPEN_EXACT_RUN_JOBS_LOGS_AND_ARTIFACTS","job conclusions, logs and available originals"),
 "DISPATCH_INDEX_UNAVAILABLE":("RESTORE_COMPLETE_WORKFLOW_RUN_INDEX","complete authenticated run index; provider cause not inferred"),
 "DISPATCH_QUEUE_STATUS_OVERDUE":("REOPEN_EXACT_RUN_QUEUE_AND_PRODUCER_JOB_INDEX","registered run and exact job state; provider/runner cause not inferred"),
 "DISPATCH_UNFINISHED_OVERDUE":("RECOVER_EXACT_UNFINISHED_JOB_LOGS_AND_DURABLE_CHECKPOINT","current job state, timeout/cancellation evidence and last surviving original; no automatic repeat"),
}
ARTIFACT_ACTIONS={
 "JOB_SKIPPED_NO_ARTIFACT":("REOPEN_EXACT_JOB_CONDITION_AND_EVENT","exact job condition and triggering event; no runner loss inferred"),
 "MISSING_AFTER_JOB_SUCCESS":("RECOVER_UPLOAD_STEP_RECEIPT_AND_ARTIFACT_INDEX","exact upload logs and surviving original or backup"),
 "MISSING_AFTER_JOB_UNSUCCESSFUL":("RECOVER_RUNNER_JOB_LOGS_AND_LAST_DURABLE_CHECKPOINT","job failure/cancellation evidence and surviving encrypted originals"),
 "MISSING_JOB_STATE_UNVERIFIED":("RESTORE_EXACT_PRODUCER_JOB_INDEX","complete job index and exact job conclusion"),
 "MISSING_EXPIRED_OR_AMBIGUOUS":("RECOVER_ORIGINAL_BY_EXACT_ARTIFACT_ID_AND_DIGEST","artifact identity, digest, expiry and recoverable backup"),
}
def continuity_worklist(day,workflows):
    rows=[]
    def add(workflow,stage,code,next_action,needed,*,run_id=None,lane=None,due=None,run_ids=(),job_id=None,artifact_ids=(),head_sha=None):
        origin={"day":day,"workflow":workflow,"stage":stage,"run_id":run_id,"lane":lane,"due_utc":due}
        oid=hashlib.sha256(json.dumps(origin,sort_keys=True,separators=(",",":")).encode()).hexdigest()[:24]
        rows.append({**origin,"obligation_id":"CONT-"+oid,"state":"OPEN_REPAIR_REQUIRED","observed_code":code,
                     "root_cause_proved":False,"source_success_certified":False,"source_head_sha":head_sha,
                     "candidate_run_ids":sorted(run_ids),"job_id":job_id,"artifact_ids":sorted(artifact_ids),
                     "next_action":next_action,"missing_evidence":needed})
    for name,w in sorted(workflows.items()):
        if w.get("index_complete") is not True:
            add(name,"RUN_INDEX","RUN_INDEX_UNAVAILABLE","RESTORE_COMPLETE_WORKFLOW_RUN_INDEX","complete run index and provider receipt; absence not established")
        for s in w.get("external_dispatch_slots",[]):
            code=s["state"]
            if code in SLOT_ACTIONS:
                action,needed=SLOT_ACTIONS[code]
                add(name,"DISPATCH_SLOT",code,action,needed,due=s["due_utc"],run_ids=s.get("run_ids",[]))
                if code in ("DISPATCH_QUEUE_STATUS_OVERDUE","DISPATCH_UNFINISHED_OVERDUE") and isinstance(s.get("timing_evidence"),dict):
                    rows[-1]["timing_evidence"]=s["timing_evidence"]
                    rows[-1]["source_head_sha"]=s["timing_evidence"].get("source_head_sha")
        for r in w.get("runs",[]):
            if r.get("artifact_index_error"):
                add(name,"ARTIFACT_INDEX","ARTIFACT_INDEX_UNAVAILABLE","RESTORE_EXACT_RUN_ARTIFACT_INDEX","complete artifact index and upload receipt",run_id=r["id"],head_sha=r.get("head_sha"))
            for lane,a in sorted(r.get("artifacts",{}).items()):
                code=a["state"]
                if code=="PRESENT":continue
                action,needed=ARTIFACT_ACTIONS.get(code,("REOPEN_EXACT_RUN_ARTIFACT_AND_JOB","exact source job and artifact evidence"))
                add(name,"PRODUCER_ARTIFACT",code,action,needed,run_id=r["id"],lane=lane,job_id=a.get("job_id"),artifact_ids=a.get("ids",[]),head_sha=r.get("head_sha"))
                trigger=a.get("trigger_evidence")
                if (name=="cushion-source.yml" and lane=="cushion" and code=="JOB_SKIPPED_NO_ARTIFACT" and isinstance(trigger,dict)
                    and trigger.get("state")=="DIRECT_SKIP_CONDITION_VERIFIED" and trigger.get("gate_reasons")==["PARENT_HOUR_NOT_APPROVED"]
                    and trigger.get("producer_job_id")==a.get("job_id") and type(trigger.get("artifact_id")) is int
                    and trigger.get("source_success_certified") is False):
                    rows[-1].update(state="OPEN_REMEDIATION_REQUIRED",root_cause_proved=True,direct_skip_condition_proved=True,
                        trigger_evidence=trigger,next_action="VERIFY_INDEPENDENT_CONDITION_ROUTE_ON_NEXT_ELIGIBLE_MEETING",
                        missing_evidence="current independent condition route runtime and captured original; historical skipped run remains skipped")
    return {"schema":"kyoto_continuity_worklist.v1","day":day,"rows":rows,"root_causes_identified":sum(r["root_cause_proved"] for r in rows),"independently_closed":0,"new_source_http_requests":0}

def continuity_summary(doc):
    rows=doc["rows"]
    lines=[f"- 独立した起動・原本保全の未解決課題: {len(rows)}件（取得成功・原因閉鎖の認定なし）。"]
    for r in rows[:40]:
        lines.append(f"  - {r['obligation_id']} {r['workflow']} {r['observed_code']} / UTC {r['due_utc'] or '-'} / run {r['run_id'] or r['candidate_run_ids']} / job {r['job_id']} / lane {r['lane']} / artifact {r['artifact_ids']} / 次処置 {r['next_action']}")
    if len(rows)>40:lines.append(f"  - 残り{len(rows)-40}件は同じ実行のcontinuity_worklist.jsonに保全。")
    return lines
