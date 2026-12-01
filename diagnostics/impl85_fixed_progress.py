"""Advance the exact previous production fixed ledger without rerunning
already proved E84 cases. Two risk closures rely on different cases of one
actual-original experiment. Historical missing source times remain untouched.
"""
import copy,hashlib,json,os,subprocess
from pathlib import Path
import yaml
from diagnostics.impl78_fixed_evidence_integration import archive,member
from diagnostics.impl77_official_report_recovery import get
from diagnostics.kyoto_fixed_risk_worklist import IDS,REGISTER_BLOB,resolution_state
from diagnostics.impl84_fixed_progress import summarize_fixed
REPO="papaneko-ai/kyoto-keiba-ai"
PIN="45297698abffc17aaf230a6809875d4f55581626"
PRIOR_RUN=46555381688;PRIOR_ARTIFACT=15442358313
PRIOR_HEAD="ed80f2b89faf399efa2dd0d460537526f90f37e0"
PRIOR_SHA="28fed7e4aeecdd3eb5e50e32aaa0579d16a84f2f83fac0fd6e6b378686f3cb91"
PROOF_RUN=46555621241;PROOF_ARTIFACT=15443271484
PROOF_SHA="87d824a5eb1e45a82cb05fa9bda9165c1f06b1683a75adcd7d0b679afdcfe1fc"
SOURCE_SHA="78751322d508cb17fb2e286e03c1191cf6e80ff44f80eeadaeaae3180d4f781a"
SOURCE_UTC="2026-11-29T06:33:34.404970+00:00"
CHECKPOINT_SHA="a770637816241974e6722a5fcf35ba99efce35e00e101a7b4555545af38c81f6"
def actual_recovery_proof(risk_id,proof):
    if risk_id not in ("GAP-07","GAP-22") or not isinstance(proof,dict):return False
    if (proof.get("kind")!="ACTUAL_ORIGINAL_INTERRUPTION_AND_SALVAGE_RECHECK"
        or proof.get("candidate_run")!=PROOF_RUN or proof.get("candidate_head")!=PIN
        or proof.get("proof_artifact")!=PROOF_ARTIFACT or proof.get("proof_archive_sha256")!=PROOF_SHA):return False
    r=proof.get("report")
    if not isinstance(r,dict) or any(r.get(k)!=v for k,v in {
        "schema":"kyoto_e85_actual_interrupted_original_proof.v1",
        "source_run":46233921159,"source_artifact":15299436164,
        "source_head":"3cd78e1ae2cc43869c78a59186c4f41541c3828f",
        "archive_sha256":"fd18ed9b3a9acbd37d5bff60336f484158b59b67d3664878eb870acacc742652",
        "old_reader":"162377d6be654569fbbf05c6669a1d5b4d549852","original_day":"20261129",
        "source_http_requests":0,"new_live_coverage_credit":0,"physical_runner_loss_proved":False}.items()):return False
    cases=r.get("cases")
    if not isinstance(cases,list) or len(cases)!=2 or any(not isinstance(v,dict) for v in cases):return False
    by={v.get("mode"):v for v in cases}
    if set(by)!={"interrupted_before_parse","unexpected_member_and_missing_mirror"}:return False
    def exact(name,unknown):
        c=by[name]
        return (c.get("independent_old_reader_verified_races")==[12]
            and c.get("raw_sha256")==SOURCE_SHA and c.get("original_utc")==SOURCE_UTC
            and c.get("original_checkpoint_sha256")==CHECKPOINT_SHA
            and c.get("full_acquisition_certified") is False and c.get("unknown_member_excluded") is unknown)
    # GAP-07 concerns malformed member isolation; GAP-22 concerns G03
    # partial/incomplete encryption and timestamp continuity.
    return exact("unexpected_member_and_missing_mirror",True) and (
        risk_id=="GAP-07" or exact("interrupted_before_parse",False))

def extend_prior(prior,register,proof,*,production):
    if type(production) is not bool:raise ValueError("invalid_production_boundary")
    blob=hashlib.sha1(b"blob "+str(len(register)).encode()+b"\0"+register).hexdigest()
    if blob!=REGISTER_BLOB or prior.get("register_blob")!=blob:raise ValueError("register_mismatch")
    risks=json.loads(register)["risks"]
    if tuple(r["id"] for r in risks)!=IDS or sum(r["severity"]=="BLOCKER" for r in risks)!=13:raise ValueError("register_inventory")
    rows=copy.deepcopy(prior["rows"])
    if tuple(r["id"] for r in rows)!=IDS or prior.get("total")!=25:raise ValueError("prior_risk_inventory")
    existing={r["id"] for r in rows if r.get("closed") is True}
    if existing!={"GAP-16","GAP-21"} or prior.get("independently_closed")!=len(existing):raise ValueError("prior_production_closure_mismatch")
    for row,reg in zip(rows,risks):
        if any(row.get(k)!=reg.get(k) for k in ("severity","required_evidence")) or row.get("surfaces")!=reg.get("affected_surfaces"):
            raise ValueError("prior_definition_mismatch")
        if row["id"] in existing and not resolution_state(row["id"],row.get("resolution_proof")):raise ValueError("prior_resolution_invalid")
        if row["id"] in ("GAP-07","GAP-22"):
            if not actual_recovery_proof(row["id"],proof):raise ValueError("actual_recovery_not_proved")
            row.update(closure_eligible=True,closed=production,resolution_proof=copy.deepcopy(proof),
                state="INDEPENDENTLY_CLOSED" if production else "VERIFIED_CANDIDATE_AWAITING_PRODUCTION",
                progress_evidence={"id":"E04","stage":"ACTUAL_ORIGINAL_RECOVERY_PROVED",
                    "proof_run":PROOF_RUN,"proof_head":PIN,"proof_artifact":PROOF_ARTIFACT})
    return {**prior,"rows":rows,"independently_closed":sum(r.get("closed") is True for r in rows),
        "closure_eligible":sum(r.get("closure_eligible") is True for r in rows)}

def main():
    assert os.environ["GITHUB_REPOSITORY"]==REPO
    root=Path.cwd();runtime=root/"verified-collector"
    assert subprocess.check_output(["git","rev-parse","HEAD"],cwd=runtime,text=True).strip()==PIN
    wf=yaml.load((root/".github/workflows/kyoto-meeting-source.yml").read_text(),Loader=yaml.BaseLoader)
    assert all(wf["jobs"][n]["env"]["COLLECTOR_SHA"]==PIN for n in ("pc","sp"))
    production=os.environ["GITHUB_EVENT_NAME"]=="push" and os.environ["GITHUB_REF"]=="refs/heads/main"
    prev=get(f"actions/runs/{PRIOR_RUN}")
    assert prev["head_sha"]==PRIOR_HEAD and prev["head_branch"]=="main" and prev["event"]=="push" and prev["conclusion"]=="success"
    prior_blob=archive(PRIOR_ARTIFACT,PRIOR_RUN,PRIOR_SHA)
    prior=member(prior_blob,"fixed_progress.json")
    prior_risks=member(prior_blob,"fixed_risk_worklist.json")
    assert prior["production"] is True and prior["day"]=="20261129"
    assert prior["fixed"]["risks"]["closed"]==prior_risks["independently_closed"]
    run=get(f"actions/runs/{PROOF_RUN}")
    assert run["head_sha"]==PIN and run["status"]=="completed" and run["conclusion"]=="success"
    report=member(archive(PROOF_ARTIFACT,PROOF_RUN,PROOF_SHA),"report.json")
    proof={"kind":"ACTUAL_ORIGINAL_INTERRUPTION_AND_SALVAGE_RECHECK","candidate_run":PROOF_RUN,"candidate_head":PIN,
           "proof_artifact":PROOF_ARTIFACT,"proof_archive_sha256":PROOF_SHA,"report":report}
    reg=(root/"fixed-risk-source/docs/diagnostics/KYOTO_REVERSE_FMEA_GAP_REGISTER_20261116.json").read_bytes()
    risk=extend_prior(prior_risks,reg,proof,production=production)
    # No new historical observations were made. Reuse the verified fixed
    # historical ledger byte-for-byte at the logical data level.
    groups=copy.deepcopy(prior["historical_groups"])
    stages={x["id"]:copy.deepcopy(x) for x in prior["stages"]}
    for n in ("E04","E06"):
        stages[n].update(stage="PRODUCTION_IMPLEMENTED_ACTUAL_ORIGINAL_RECOVERY_PROVED" if production else "ACTUAL_ORIGINAL_RECOVERY_VERIFIED_CANDIDATE",
            proof_run=PROOF_RUN,proof_head=PIN,proof_artifact=PROOF_ARTIFACT)
    result={**prior,"production":production,"fixed":summarize_fixed(stages,groups,risk),
        "stages":list(stages.values()),"historical_groups":groups,
        "risk_rows_with_stage_evidence":sum(bool(x["progress_evidence"]) for x in risk["rows"]),
        "prior_production_ledger":{"run_id":PRIOR_RUN,"artifact_id":PRIOR_ARTIFACT,"sha256":PRIOR_SHA},
        "actual_interruption_recovery_cases":len(report["cases"]),
        "physical_runner_loss_proved":False,"source_http_requests":0}
    assert result["fixed"]["items"]==prior["fixed"]["items"]
    assert all(risk["rows"][IDS.index(n)]["closed"] for n in ("GAP-16","GAP-21"))
    out=root/"fixed-convergence";out.mkdir(exist_ok=True)
    for name,doc in (("fixed_progress.json",result),("fixed_risk_worklist.json",risk)):
        (out/name).write_text(json.dumps(doc,sort_keys=True,ensure_ascii=False)+"\n")
    print("FIXED_CONVERGENCE "+json.dumps(result,ensure_ascii=False,sort_keys=True))
    print("FIXED_RISK_CLOSURE_ELIGIBLE "+json.dumps([x["id"] for x in risk["rows"] if x["closure_eligible"]]))
if __name__=="__main__":main()
