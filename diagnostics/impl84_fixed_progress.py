"""Fixed-denominator progress derived from exact already verified evidence.
Historical missing observations and prospective repair are never equated.
Candidate closure is not production closure until the approved main runs.
"""
import hashlib,json,os,subprocess,sys,tempfile
from datetime import datetime,timezone
from pathlib import Path
import yaml
from diagnostics.impl78_fixed_evidence_integration import archive,member
from diagnostics.impl77_official_report_recovery import get
from diagnostics.kyoto_fixed_risk_worklist import worklist,REGISTER_BLOB
PIN="7a5cea97213df5aec0c4dfef832a31f845b70783"
REVIEW_RUN=46545045228
REVIEW_ARTIFACT=15439131215
REVIEW_SHA="93c0c986cb46b9f33b6a2f2f2d114a07e0adf9bf870cf2c08ecca3899961a6bc"
REVIEW_HEAD="07a5fb7eaec0db97dd4d3b034a4503a43995223f"
CANDIDATE_RUN=46554001369
REPO="papaneko-ai/kyoto-keiba-ai"
STAGE_EVIDENCE={
 "E01":("早期市場","VERIFIED_CANDIDATE",CANDIDATE_RUN,PIN),
 "E02":("発走前含水率","PRODUCTION_IMPLEMENTED",46368507109,"da8261c39e0e8a7dab1c9f1cabaf77c3fb93ea57"),
 "E03":("確定・訂正","ACTUAL_CONTENT_CORROBORATED",46551975889,"4eba004830264dbf1a903281f948ec06695045aa"),
 "E04":("連続性・原本保全","PRODUCTION_IMPLEMENTED",46552381219,"2ef2172267d0e7555d0c80726d26d5ca96d5213f"),
 "E05":("自己修復","PRODUCTION_IMPLEMENTED",46552381219,"2ef2172267d0e7555d0c80726d26d5ca96d5213f"),
 "E06":("固定リスク総合認定","VERIFIED_CANDIDATE",CANDIDATE_RUN,PIN)}
RISK_STAGES={"GAP-05":"E01","GAP-08":"E04","GAP-16":"E01","GAP-18":"E05","GAP-19":"E01","GAP-21":"E01","GAP-22":"E04","GAP-25":"E02"}
def stamp(v):
    t=datetime.fromisoformat(v.replace("Z","+00:00"))
    if t.tzinfo is None or t.utcoffset()!=timezone.utc.utcoffset(None):raise ValueError("not UTC")
    return t
def actual_cards(report):
    cr=report.get("cancellation_review",{})
    cv=report.get("coverage",{})
    if cr.get("schema")!="kyoto_independent_cancellation_review.v1" or cr.get("day")!="20261129":return []
    by={x["race"]:x for x in cv.get("races",[])}
    rows=[]
    for n in range(1,13):
        try:
            proof=cr["races"][str(n)];row=by[n]
            if proof.get("state")!="CANCELLATION_STATUS_FROM_REPLAYED_CARD" or proof["day"]!="20261129":continue
            card=[x for x in row["bound_evidence"] if x["family"]=="racecard"]
            if len(card)!=1 or any(str(proof[k])!=str(card[0][k]) for k in ("sha256","utc","run_id")):continue
            if proof["registered_horse_count"]!=row["registered_horses"]:continue
            t=stamp(proof["utc"]);start=stamp(proof["start_utc"])
            if not t<start or t.strftime("%Y%m%d")!="20261129":continue
            if not all(isinstance(proof[k],str) and len(proof[k])==64 and all(c in "0123456789abcdef" for c in proof[k]) for k in ("sha256","roster_digest","named_roster_digest")):continue
            rows.append({"race":n,"run_id":str(proof["run_id"]),"sha256":proof["sha256"],
                "original_utc":proof["utc"],"verified_start_utc":proof["start_utc"]})
        except (ValueError,KeyError,TypeError,AttributeError):continue
    return rows
def independent_absent_source_recheck(runtime):
    # Independent destructive simulated case; no network and no production
    # credentials. Missing directory does not establish a zero request count.
    source=r'''
import tempfile,json,os,socket
from pathlib import Path
from diagnostics.kyoto_weekend_capture import seal
from diagnostics.kyoto_nov15_encrypted_evidence import decrypt_evidence
def deny(*a,**kw):raise RuntimeError("network denied")
socket.socket.connect=deny;socket.create_connection=deny
os.environ["KYOTO_TARGET_DAY"]="20261129"
with tempfile.TemporaryDirectory() as tmp:
 p=Path(tmp);missing=p/"after_simulated_http";missing.mkdir()
 (missing/"original.html").write_bytes(b"simulated response")
 import shutil
 shutil.rmtree(missing)
 seal("20261129",str(missing),str(p/"stop"),key="",repo="papaneko-ai/kyoto-keiba-ai",run_id="1")
 absent=json.loads((p/"stop"/"safe_stop.json").read_text())
 raw=p/"raw";stage=raw/"pc_originals"/"g03_tmp";stage.mkdir(parents=True)
 (stage/"official_racecard_01.html").write_bytes(b"saved original")
 seal("20261129",str(raw),str(p/"sealed"),key="ab"*32,repo="papaneko-ai/kyoto-keiba-ai",run_id="2")
 decrypt_evidence(p/"sealed",p/"decoded",key_hex="ab"*32,repo="papaneko-ai/kyoto-keiba-ai",run_id="2")
 partial=json.loads((p/"decoded"/"receipt.json").read_text())
 assert absent["JRA_success"] is False and absent["actual_jra_http_requests"]=="UNKNOWN"
 assert partial["source_verified"] is False and partial["actual_http_attempts"]=="UNKNOWN"
 assert (p/"decoded"/"g03_official_racecard_01.html").read_bytes()==b"saved original"
 print(json.dumps({"absent_directory_http_count":absent["actual_jra_http_requests"],"interrupted_source_http_count":partial["actual_http_attempts"],"original_bytes_preserved":True,"independent_negative_recheck":True}))
'''
    env={**os.environ,"KYOTO_WEEKEND_HTTP_APPROVED":"NO","PYTHONPATH":str(runtime)}
    for k in ("ARCHIVE_KEY","GH_TOKEN","GITHUB_TOKEN"):env.pop(k,None)
    return json.loads(subprocess.check_output([sys.executable,"-c",source],cwd=runtime,env=env,text=True,timeout=25))
def historical_groups(fixed,verified_prior):
    """Count only uniquely identified, independently verified obligations.
    The original fixed inventory sizes are not changed by applicability.
    The previously verified ledger is input, not a hardcoded count."""
    expected={"prestart_moisture":48,"finality_correction":23,"early_market":17,"official_non_sale":1}
    if fixed.get("fixed")!={"stages":6,"items":89,"risks":25} or fixed.get("groups")!=expected:
        raise ValueError("fixed_inventory_changed")
    if not isinstance(verified_prior,dict) or verified_prior.get("fixed")!=fixed["fixed"] or verified_prior.get("groups")!=expected:
        raise ValueError("verified_prior_inventory_changed")
    closed=fixed.get("closed");verified=verified_prior.get("closed")
    if not isinstance(closed,list) or not isinstance(verified,list):raise ValueError("closed_records_invalid")
    prior={}
    for row in verified:
        if not isinstance(row,dict) or not isinstance(row.get("id"),str) or not row["id"] or row["id"] in prior:
            raise ValueError("duplicate_or_invalid_verified_item")
        prior[row["id"]]=row
    groups={k:{"total":v,"closed":0} for k,v in expected.items()}
    seen=set()
    for row in closed:
        if not isinstance(row,dict) or not isinstance(row.get("id"),str) or row["id"] in seen or prior.get(row["id"])!=row:
            raise ValueError("item_without_independent_proof_or_duplicate")
        g=row.get("group")
        if g not in groups:raise ValueError("unknown_item_group")
        seen.add(row["id"]);groups[g]["closed"]+=1
        if groups[g]["closed"]>groups[g]["total"]:raise ValueError("item_group_overcount")
    # No accidental regression of an independently closed item.
    if seen!=set(prior):raise ValueError("verified_item_dropped")
    return groups

def summarize_fixed(stages,groups,risk):
    total_items=sum(v["total"] for v in groups.values())
    closed_items=sum(v["closed"] for v in groups.values())
    if total_items!=89 or len(stages)!=6 or risk["total"]!=25:raise ValueError("fixed_inventory_changed")
    # Stage E06 has a direct fixed-risk completion condition. Other stages
    # retain their independent actual-execution requirements; the current
    # evidence does not meet those requirements, not a display constant.
    stages["E06"]["formally_closed"]=risk["independently_closed"]==risk["total"]
    return {"stages":{"total":len(stages),"closed":sum(x["formally_closed"] for x in stages.values())},
        "items":{"total":total_items,"closed":closed_items,"remaining":total_items-closed_items},
        "risks":{"total":risk["total"],"closed":risk["independently_closed"],"closure_eligible":risk["closure_eligible"]}}

def main():
    assert os.environ["GITHUB_REPOSITORY"]==REPO
    root=Path.cwd();runtime=(root/"verified-collector").resolve()
    assert subprocess.check_output(["git","rev-parse","HEAD"],cwd=runtime,text=True).strip()==PIN
    wf=yaml.load((root/".github/workflows/kyoto-meeting-source.yml").read_text(),Loader=yaml.BaseLoader)
    assert all(wf["jobs"][n]["env"]["COLLECTOR_SHA"]==PIN for n in ("pc","sp"))
    production=os.environ["GITHUB_EVENT_NAME"]=="push" and os.environ["GITHUB_REF"]=="refs/heads/main"
    stages={};seen={}
    for id,(name,state,rid,head) in STAGE_EVIDENCE.items():
        if rid not in seen:seen[rid]=get(f"actions/runs/{rid}")
        run=seen[rid]
        assert run["head_sha"]==head and run["conclusion"]=="success" and run["status"]=="completed"
        stages[id]={"id":id,"name":name,"stage":state,"proof_run":rid,"proof_head":head,"formally_closed":False}
        if production and state=="VERIFIED_CANDIDATE":stages[id]["stage"]="PRODUCTION_IMPLEMENTED"
    run=get(f"actions/runs/{REVIEW_RUN}")
    assert run["head_sha"]==REVIEW_HEAD and run["conclusion"]=="success" and run["head_branch"]=="main"
    report=member(archive(REVIEW_ARTIFACT,REVIEW_RUN,REVIEW_SHA),"review.json")
    assert report["day"]=="20261129" and report["coverage"]["counts"]["racecard"]["verified"]==12
    reg=(root/"fixed-risk-source/docs/diagnostics/KYOTO_REVERSE_FMEA_GAP_REGISTER_20261116.json").read_bytes()
    resolutions={"GAP-16":{"kind":"ABSENT_SOURCE_NEGATIVE_RECHECK","candidate_run":CANDIDATE_RUN,"collector_sha":PIN,**independent_absent_source_recheck(runtime)}}
    cards=actual_cards(report)
    if len(cards)==12:
        resolutions["GAP-21"]={"kind":"AUTHENTICATED_12_RACE_G03_REVIEW","review_run":REVIEW_RUN,"review_artifact":REVIEW_ARTIFACT,
            "review_archive_sha256":REVIEW_SHA,"candidate_run":CANDIDATE_RUN,"races":cards}
    risk=worklist(report,reg,resolutions=resolutions,stages={k:stages[v] for k,v in RISK_STAGES.items()},production=production)
    assert risk["register_blob"]==REGISTER_BLOB and risk["total"]==25
    fixed=json.loads((root/"audit/kyoto_fixed_emergency_progress.json").read_text())
    # Reuse the exact successful E78 main proof, not the current ledger's
    # own closed flag. Read the already-proved E81 result, not a literal 12.
    verified=member(archive(15439275094,46545045121,"d7dcc6c7fdc7ae52b2bafd34500fa455a682c6dfb1ef7bfacc81c3bd52e7905e"),"fixed_progress.json")
    groups=historical_groups(fixed,verified)
    result_proof=member(archive(15441357309,46551975889,"2604a48ef2303cf25be2a7c4209c4a1ffc7e4e20daa35ddb3876b29f7e5ec899"),"report.json")
    assert result_proof["day"]=="20261129" and result_proof["strict_finality_credit"]==0
    groups["finality_correction"].update(supporting_result_order_matches=result_proof["combined_order_matches"],strict_correction_history=result_proof["correction_history_certified"])
    groups["prestart_moisture"]["future_route"]="E02"
    groups["early_market"]["future_route"]="E01"
    unmet={"E01":"actual early prestart market coverage","E02":"actual prestart moisture coverage",
           "E03":"strict finality and correction chronology","E04":"actual runner-loss durable recovery",
           "E05":"actual autonomous cause repair and applied recovery","E06":"remaining fixed risk closures"}
    for k,v in stages.items():v["unmet_closure_requirement"]=unmet[k]
    result={"schema":"kyoto_fixed_convergence_progress.v2","day":"20261129","production":production,
        "fixed":summarize_fixed(stages,groups,risk),
        "stages":list(stages.values()),"historical_groups":groups,
        "risk_rows_with_stage_evidence":sum(bool(x["progress_evidence"]) for x in risk["rows"]),
        "actual_g03_card_bindings":len(cards),"source_http_requests":0,"fixed_denominator_changed":False,
        "full_data_acquisition_certified":False}
    out=root/"fixed-convergence";out.mkdir(exist_ok=True)
    for name,doc in (("fixed_progress.json",result),("fixed_risk_worklist.json",risk)):
        (out/name).write_text(json.dumps(doc,sort_keys=True,ensure_ascii=False)+"\n")
    print("FIXED_CONVERGENCE "+json.dumps(result,ensure_ascii=False,sort_keys=True))
    print("FIXED_RISK_CLOSURE_ELIGIBLE "+json.dumps([x["id"] for x in risk["rows"] if x["closure_eligible"]]))
    assert "GAP-16" in [x["id"] for x in risk["rows"] if x["closure_eligible"]]
if __name__=="__main__":main()
