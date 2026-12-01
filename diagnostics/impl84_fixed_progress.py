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
    assert fixed["fixed"]=={"stages":6,"items":89,"risks":25} and sum(fixed["groups"].values())==89
    assert len(fixed["closed"])==1 and fixed["closed"][0]["id"]=="R9_BRACKET_QUINELLA_OFFICIAL_NONSALE_EVIDENCE"
    result={"schema":"kyoto_fixed_convergence_progress.v2","day":"20261129","production":production,
        "fixed":{"stages":{"total":6,"closed":0},"items":{"total":89,"closed":1,"remaining":88},
                 "risks":{"total":25,"closed":risk["independently_closed"],"closure_eligible":risk["closure_eligible"]}},
        "stages":list(stages.values()),"historical_groups":{"prestart_moisture":{"total":48,"closed":0,"future_route":"E02"},
        "finality_correction":{"total":23,"closed":0,"supporting_result_order_matches":12,"strict_correction_history":False},
        "early_market":{"total":17,"closed":0,"future_route":"E01"},"official_non_sale":{"total":1,"closed":1}},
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
