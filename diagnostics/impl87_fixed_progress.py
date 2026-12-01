"""Record new source recovery evidence without inflating historical closure.
Reuse the exact previous production ledger and the new authenticated proof.
"""
import copy,hashlib,json,os,subprocess
from pathlib import Path
import yaml
from diagnostics.impl78_fixed_evidence_integration import archive,member
from diagnostics.impl77_official_report_recovery import get
from diagnostics.kyoto_fixed_risk_worklist import IDS,REGISTER_BLOB,resolution_state
from diagnostics.impl84_fixed_progress import summarize_fixed
REPO="papaneko-ai/kyoto-keiba-ai"
PIN="8c5e76e1bc31e4de67e12ad7980e5e36421453ed"
PRIOR_HEAD="7a265f0658484814fb76cb28fb06c2eeb681af10";PRIOR_RUN=46559447846;PRIOR_ARTIFACT=15444852299
PRIOR_SHA="c5384f841abc30375bac20a4ecfa0201f119c5a827d4023f71ee8c8119550d4a"
PROOF_RUN=46560269335;PROOF_ARTIFACT=15444473580
PROOF_SHA="46e3045761c380221031d63ae41efc57182f31e3f323ca5be6ba29ddd97d9e30"
def main():
    assert os.environ["GITHUB_REPOSITORY"]==REPO
    root=Path.cwd()
    assert subprocess.check_output(["git","rev-parse","HEAD"],cwd=root/"verified-collector",text=True).strip()==PIN
    for f,lanes in (("kyoto-meeting-source.yml",("pc","sp")),("kyoto-meeting-handoff.yml",("handoff",)),("kyoto-meeting-final-odds.yml",("final-market",))):
        w=yaml.load((root/".github/workflows"/f).read_text(),Loader=yaml.BaseLoader)
        assert all(w["jobs"][n]["env"]["COLLECTOR_SHA"]==PIN for n in lanes)
    from diagnostics.kyoto_generic_source_recovery import READER
    assert READER==PIN
    production=os.environ["GITHUB_EVENT_NAME"]=="push" and os.environ["GITHUB_REF"]=="refs/heads/main"
    for rid,head in ((PRIOR_RUN,PRIOR_HEAD),(PROOF_RUN,PIN)):
        r=get(f"actions/runs/{rid}")
        assert r["head_sha"]==head and r["conclusion"]=="success" and r["status"]=="completed"
        if rid==PRIOR_RUN:assert r["head_branch"]=="main" and r["event"]=="push"
    old=archive(PRIOR_ARTIFACT,PRIOR_RUN,PRIOR_SHA)
    prior=member(old,"fixed_progress.json");risk=member(old,"fixed_risk_worklist.json")
    assert prior["production"] is True and prior["fixed"]["risks"]["closed"]==6
    reg=(root/"fixed-risk-source/docs/diagnostics/KYOTO_REVERSE_FMEA_GAP_REGISTER_20261116.json").read_bytes()
    assert hashlib.sha1(b"blob "+str(len(reg)).encode()+b"\0"+reg).hexdigest()==REGISTER_BLOB==risk["register_blob"]
    defs=json.loads(reg)["risks"];assert tuple(x["id"] for x in defs)==IDS
    rows=copy.deepcopy(risk["rows"]);assert tuple(x["id"] for x in rows)==IDS
    existing={x["id"] for x in rows if x["closed"]};assert existing=={"GAP-07","GAP-12","GAP-16","GAP-18","GAP-21","GAP-22"}
    proof=member(archive(PROOF_ARTIFACT,PROOF_RUN,PROOF_SHA),"report.json")
    assert proof["schema"]=="kyoto_e87_actual_condition_and_final_recovery.v1" and proof["day"]=="20261129"
    assert proof["postrace_exact_name_recovery_races"]==list(range(1,13))
    assert proof["race12_original_sha256"]=="78751322d508cb17fb2e286e03c1191cf6e80ff44f80eeadaeaae3180d4f781a"
    assert proof["race12_start"]=="2026-11-29T07:15:00+00:00" and proof["header_proofs"]>=1
    assert proof["historical_moisture_fields"]==4 and proof["roster_not_certified"] is True
    assert proof["header_digest_negative_rejected"] is True and proof["injected_full_index_failure"] is True
    assert all(proof[k]==0 for k in ("source_http_requests","historical_prestart_credit","late_source_prestart_credit","new_historical_credit","strict_finality_credit"))
    scope={"proof_run":PROOF_RUN,"proof_head":PIN,"proof_artifact":PROOF_ARTIFACT,"stage":"ACTUAL_RECOVERY_PROVED_PRODUCTION" if production else "ACTUAL_RECOVERY_PROVED_CANDIDATE"}
    for x,d in zip(rows,defs):
        assert x["severity"]==d["severity"] and x["required_evidence"]==d["required_evidence"] and x["surfaces"]==d["affected_surfaces"]
        if x["id"] in existing:assert resolution_state(x["id"],x["resolution_proof"])
        if x["id"] in ("GAP-04","GAP-25","GAP-19"):
            # A single header proof is not a whole-meeting cutoff certificate;
            # future live improvement and publication chronology remain open.
            x["progress_evidence"]={**scope,"id":"E02" if x["id"]!="GAP-19" else "E01"}
    risk.update(rows=rows,independently_closed=sum(x["closed"] for x in rows),closure_eligible=sum(x["closure_eligible"] for x in rows))
    stages={x["id"]:copy.deepcopy(x) for x in prior["stages"]}
    for n in ("E01","E02","E03","E05"):
        stages[n].update(**scope)
    groups=copy.deepcopy(prior["historical_groups"])
    result={**prior,"production":production,"fixed":summarize_fixed(stages,groups,risk),"stages":list(stages.values()),"historical_groups":groups,
        "risk_rows_with_stage_evidence":sum(bool(x["progress_evidence"]) for x in rows),
        "prior_production_ledger":{"run_id":PRIOR_RUN,"artifact_id":PRIOR_ARTIFACT,"sha256":PRIOR_SHA},
        "independent_condition_and_final_recovery":proof,"source_http_requests":0}
    assert result["fixed"]==prior["fixed"]
    out=root/"fixed-convergence";out.mkdir(exist_ok=True)
    for name,doc in (("fixed_progress.json",result),("fixed_risk_worklist.json",risk)):
        (out/name).write_text(json.dumps(doc,ensure_ascii=False,sort_keys=True)+"\n")
    print("FIXED_CONVERGENCE "+json.dumps(result,ensure_ascii=False,sort_keys=True))
    print("FIXED_RISK_CLOSURE_ELIGIBLE "+json.dumps([x["id"] for x in rows if x["closure_eligible"]]))
if __name__=="__main__":main()
