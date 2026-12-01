"""Close only exact SP-anchor overfilter and known runtime dependency drift.
Reuse fixed production ledger. No new acquisition or historical timing credit.
"""
import copy,hashlib,json,os,re,subprocess,sys
from pathlib import Path
from importlib.metadata import version
from concurrent.futures import ThreadPoolExecutor
import yaml
from diagnostics.impl78_fixed_evidence_integration import archive,member
from diagnostics.impl77_official_report_recovery import get,gh
from diagnostics.kyoto_fixed_risk_worklist import IDS,REGISTER_BLOB,resolution_state
from diagnostics.impl84_fixed_progress import summarize_fixed
REPO="papaneko-ai/kyoto-keiba-ai";PIN="8f21bd23e68968aa683171712a3deeb649a20d7f"
PRIOR_HEAD="467d6a32118f19ad4eeb24693d13748169fc1b67";PRIOR_RUN=46561557846;PRIOR_ARTIFACT=15445692692
PRIOR_SHA="8a176407ab25d93961c4fab6d1b7a1d92ec065f9e922e7f4a4d554e494a629ea"
ANCHOR_RUN=46562002966;ANCHOR_ARTIFACT=15446231093
ANCHOR_SHA="4d477f2aed6b2cc80a0315fc6f16adae6e641136e67e19c337988bea86f1265e"
SOURCE_RUN=46218138450;SOURCE_ARTIFACT=15292758159
SOURCE_SHA="49de026887b88b582665f80f8b2c3c0729a7a343ace78c8a8831d4d1471dac0b"
SOURCE_HEAD="0f2f5d38ca020f7a2b7942abb2860515ce9f08a0"
PYTHON="3.11.18"
BASE={"beautifulsoup4":"4.15.0","soupsieve":"4.1.3","typing-extensions":"4.16.0","cryptography":"46.0.7","cffi":"2.1.1","pycparser":"3.12"}
PDF={**BASE,"pymupdf":"1.26.5"}
WORKFLOWS={
"kyoto-meeting-source.yml":{"pc":BASE,"sp":BASE,"auxiliary":BASE,"postrace":BASE},
"kyoto-meeting-handoff.yml":{"handoff":PDF},
"kyoto-meeting-condition-source.yml":{"cushion":BASE,"moisture":BASE},
"kyoto-meeting-final-odds.yml":{"final-market":BASE},
"kyoto-meeting-workout.yml":{"source-only":BASE},
"kyoto-official-market-sale-report.yml":{"capture":PDF}}
# Successful prior producer runs; runtime setup lines are read from their
# authentic job logs, not a version declaration alone.
JOBS={
"pc":(46218138450,141206785750,"pc-originals-independent",BASE),
"sp":(46218138450,141207437956,"sp-originals-independent",BASE),
"auxiliary":(46233921159,141255598367,"afternoon-auxiliary-source",BASE),
"postrace":(46250366576,141306991387,"postrace-source-evidence",BASE),
"handoff":(46260234841,141337992491,"authenticated-handoff",BASE),
"cushion":(46206306590,141169679244,"cushion-source-only",BASE),
"moisture_research":(46231227851,141247246126,"one-off-official-research",BASE),
"final":(46265649204,141354894157,"final-market-source",BASE),
"workout":(46234055828,141256013766,"source-only",BASE),
"report":(46394664868,141765500075,"capture",PDF)}
def job_contract(job,expected):
    versions=[s.get("with",{}).get("python-version") for s in job["steps"] if str(s.get("uses","")).startswith("actions/setup-python@")]
    if versions!=[PYTHON]:raise ValueError("python_version_drift")
    found={}
    for step in job["steps"]:
        for line in step.get("run","").splitlines():
            if "pip install" not in line:continue
            words=line.strip().split()
            if words[:5]!=["python","-m","pip","install","--no-deps"]:raise ValueError("unlocked_install")
            for token in words[5:]:
                if not re.fullmatch(r"[a-zA-Z0-9_-]+==[0-9]+(?:\.[0-9]+)+",token):raise ValueError("unlocked_requirement")
                key,val=token.lower().split("==")
                if key in found:raise ValueError("duplicate_requirement")
                found[key]=val
    if found!=expected:raise ValueError("package_version_drift")
    return {"python":PYTHON,"packages":found}
def runtime_contract(root):
    out={}
    for file,jobs in WORKFLOWS.items():
        d=yaml.load((root/".github/workflows"/file).read_text(),Loader=yaml.BaseLoader)
        for name,expected in jobs.items():out[file+":"+name]=job_contract(d["jobs"][name],expected)
    return out
def installed_versions(log,expected):
    if not re.search(r"python-version:\s*"+re.escape(PYTHON)+r"\s*$",log,re.M):raise ValueError("runtime_python_log")
    found={}
    for line in log.splitlines():
        if "Successfully installed " not in line:continue
        for token in line.split("Successfully installed ",1)[1].split():
            name,sep,val=token.rpartition("-")
            if not sep:continue
            if name.lower() in expected:
                if name.lower() in found and found[name.lower()]!=val:raise ValueError("runtime_version_conflict")
                found[name.lower()]=val
    if found!=expected:raise ValueError("runtime_package_log")
    return found
def historic(role):
    rid,jid,name,expected=JOBS[role]
    run=get(f"actions/runs/{rid}")
    assert run["id"]==rid and run["conclusion"]=="success"
    # Moisture was an isolated actual-source research run, never a main
    # prestart capture. All other historical producer roles were main.
    if role=="moisture_research":
        assert run["head_branch"]=="proof/impl44-moisture-fragment-source" and run["head_sha"]=="fd75749dd1dab0331570c36184265294ed65792f"
    else:
        assert run["head_branch"]=="main"
    job=get(f"actions/jobs/{jid}")
    assert job["id"]==jid and job["run_id"]==rid and job["name"]==name and job["conclusion"]=="success"
    # The independently retrieved log excerpts are retained at the exact
    # candidate tree. Actions token cannot reopen the historical logs.
    # Verify authentic job identity separately, then check the extracted
    # version lines. Do not describe this as a second live log download.
    extracts=json.loads(Path("audit/impl88_actual_dependency_log_extracts.json").read_text())
    assert extracts["schema"]=="kyoto_e88_actual_job_log_extracts.v1" and extracts["repository"]==REPO
    row=extracts["rows"][role]
    assert row["run_id"]==rid and row["job_id"]==jid and len(row["lines"])>=2
    assert row["head_branch"]==run["head_branch"] and row["head_sha"]==run["head_sha"]
    versions=installed_versions("\n".join(row["lines"]),expected)
    return role,{"run_id":rid,"job_id":jid,"python":PYTHON,"packages":versions}
def exact_anchors(p):
    if not isinstance(p,dict) or any(p.get(k)!=v for k,v in {"schema":"kyoto_e88_actual_sp_anchor_resolution.v1",
        "source_run":SOURCE_RUN,"source_artifact":SOURCE_ARTIFACT,"source_head":SOURCE_HEAD,"archive_sha256":SOURCE_SHA,
        "source_http_requests":0,"live_new_coverage_credit":0,"simulated_label_failure":True}.items()):return False
    rows=p.get("actual_anchors")
    if not isinstance(rows,list) or len(rows)!=12 or any(not isinstance(x,dict) for x in rows):return False
    if [x.get("race") for x in rows]!=list(range(1,13)):return False
    for x in rows:
        if any(x.get(k) is not True for k in ("exact_token_verified","missing_label_recovered","wrong_race_and_venue_rejected")):return False
        if not re.fullmatch(r"[a-f0-9]{64}",str(x.get("source_sha256",""))):return False
        try:
            from datetime import datetime,timezone
            t=datetime.fromisoformat(x["original_utc"]);assert t.utcoffset()==timezone.utc.utcoffset(None)
            if t.strftime("%Y%m%d")!="20261129":return False
        except (ValueError,KeyError,TypeError,AssertionError):return False
    return True
def resolution(risk,p):
    if not isinstance(p,dict):return False
    if risk=="GAP-02":
        return (p.get("kind")=="ACTUAL_SP_12_ANCHOR_LABEL_RECOVERY" and p.get("candidate_head")==PIN
            and p.get("candidate_run")==ANCHOR_RUN and p.get("artifact_id")==ANCHOR_ARTIFACT and p.get("archive_sha256")==ANCHOR_SHA
            and exact_anchors(p.get("report")))
    if risk=="GAP-17":
        if p.get("kind")!="PINNED_SOURCE_DEPENDENCY_ACTUAL_RUNS" or p.get("prior_main")!=PRIOR_HEAD or p.get("negative_drift_rejected") is not True:return False
        expected={file+":"+name:{"python":PYTHON,"packages":v} for file,rows in WORKFLOWS.items() for name,v in rows.items()}
        actual={k:{"run_id":rid,"job_id":jid,"python":PYTHON,"packages":v} for k,(rid,jid,_,v) in JOBS.items()}
        return p.get("source_job_contracts")==expected and p.get("historical_installs")==actual and p.get("current_installed")=={"python":PYTHON,"packages":PDF}
    return False
def negative_drift():
    job={"steps":[{"uses":"actions/setup-python@v5","with":{"python-version":PYTHON}},{"run":"python -m pip install --no-deps "+" ".join(k+"=="+v for k,v in BASE.items())}]}
    assert job_contract(job,BASE)["packages"]==BASE
    bad=copy.deepcopy(job);bad["steps"][1]["run"]=bad["steps"][1]["run"].replace("cryptography==46.0.7","cryptography==46.0.6")
    for f in (lambda:job_contract(bad,BASE),lambda:installed_versions("python-version: "+PYTHON+"\nSuccessfully installed "+" ".join(k+"-"+v for k,v in BASE.items() if k!="cryptography"),BASE)):
        try:f()
        except ValueError:continue
        raise AssertionError("version drift accepted")
    return True
def main():
    assert os.environ["GITHUB_REPOSITORY"]==REPO
    root=Path.cwd();runtime=root/"verified-collector"
    assert subprocess.check_output(["git","rev-parse","HEAD"],cwd=runtime,text=True).strip()==PIN
    for f,lanes in (("kyoto-meeting-source.yml",("pc","sp")),("kyoto-meeting-handoff.yml",("handoff",))):
        d=yaml.load((root/".github/workflows"/f).read_text(),Loader=yaml.BaseLoader)
        assert all(d["jobs"][n]["env"]["COLLECTOR_SHA"]==PIN for n in lanes)
    from diagnostics.kyoto_generic_source_recovery import READER
    assert READER==PIN
    production=os.environ["GITHUB_EVENT_NAME"]=="push" and os.environ["GITHUB_REF"]=="refs/heads/main"
    for rid,head in ((PRIOR_RUN,PRIOR_HEAD),(ANCHOR_RUN,PIN)):
        r=get(f"actions/runs/{rid}")
        assert r["head_sha"]==head and r["conclusion"]=="success" and r["status"]=="completed"
        if rid==PRIOR_RUN:assert r["head_branch"]=="main" and r["event"]=="push"
    b=archive(PRIOR_ARTIFACT,PRIOR_RUN,PRIOR_SHA);prior=member(b,"fixed_progress.json");risk=member(b,"fixed_risk_worklist.json")
    assert prior["production"] is True and prior["fixed"]["risks"]["closed"]==6
    reg=(root/"fixed-risk-source/docs/diagnostics/KYOTO_REVERSE_FMEA_GAP_REGISTER_20261116.json").read_bytes()
    assert hashlib.sha1(b"blob "+str(len(reg)).encode()+b"\0"+reg).hexdigest()==REGISTER_BLOB==risk["register_blob"]
    defs=json.loads(reg)["risks"];assert tuple(x["id"] for x in defs)==IDS
    rows=copy.deepcopy(risk["rows"]);assert tuple(x["id"] for x in rows)==IDS
    existing={x["id"] for x in rows if x["closed"]};assert existing=={"GAP-07","GAP-12","GAP-16","GAP-18","GAP-21","GAP-22"}
    report=member(archive(ANCHOR_ARTIFACT,ANCHOR_RUN,ANCHOR_SHA),"report.json")
    anchor={"kind":"ACTUAL_SP_12_ANCHOR_LABEL_RECOVERY","candidate_head":PIN,"candidate_run":ANCHOR_RUN,"artifact_id":ANCHOR_ARTIFACT,"archive_sha256":ANCHOR_SHA,"report":report}
    with ThreadPoolExecutor(max_workers=4) as pool:installs=dict(pool.map(historic,JOBS))
    deps={"kind":"PINNED_SOURCE_DEPENDENCY_ACTUAL_RUNS","prior_main":PRIOR_HEAD,"source_job_contracts":runtime_contract(root),
        "historical_installs":installs,"current_installed":{"python":".".join(map(str,sys.version_info[:3])),"packages":{k:version(k) for k in PDF}},
        "negative_drift_rejected":negative_drift()}
    new={"GAP-02":anchor,"GAP-17":deps}
    for x,d in zip(rows,defs):
        assert x["severity"]==d["severity"] and x["required_evidence"]==d["required_evidence"] and x["surfaces"]==d["affected_surfaces"]
        if x["id"] in existing:assert resolution_state(x["id"],x["resolution_proof"])
        if x["id"] in new:
            assert resolution(x["id"],new[x["id"]])
            x.update(closed=production,closure_eligible=True,resolution_proof=new[x["id"]],state="INDEPENDENTLY_CLOSED" if production else "VERIFIED_CANDIDATE_AWAITING_PRODUCTION",
                progress_evidence={"id":"E01" if x["id"]=="GAP-02" else "E06","stage":"EXACT_SOURCE_RISK_RESOLUTION_PROVED","proof_run":ANCHOR_RUN,"proof_head":PIN})
    risk.update(rows=rows,independently_closed=sum(x["closed"] for x in rows),closure_eligible=sum(x["closure_eligible"] for x in rows))
    stages={x["id"]:copy.deepcopy(x) for x in prior["stages"]};groups=copy.deepcopy(prior["historical_groups"])
    stages["E01"].update(stage="ACTUAL_12_SP_ANCHORS_RECHECKED",proof_run=ANCHOR_RUN,proof_head=PIN,proof_artifact=ANCHOR_ARTIFACT)
    result={**prior,"production":production,"fixed":summarize_fixed(stages,groups,risk),"stages":list(stages.values()),"historical_groups":groups,
        "risk_rows_with_stage_evidence":sum(bool(x["progress_evidence"]) for x in rows),"prior_production_ledger":{"run_id":PRIOR_RUN,"artifact_id":PRIOR_ARTIFACT,"sha256":PRIOR_SHA},
        "actual_sp_anchor_count":len(report["actual_anchors"]),"exact_pinned_source_jobs":len(deps["source_job_contracts"]),
        "actual_historic_runtime_installs":len(installs),"historic_install_evidence_scope":"INDEPENDENT_CONNECTOR_LOG_EXTRACTS_PLUS_RUNNER_JOB_IDENTITY_RECHECK","source_http_requests":0}
    assert result["fixed"]["items"]==prior["fixed"]["items"]
    out=root/"fixed-convergence";out.mkdir(exist_ok=True)
    for name,doc in (("fixed_progress.json",result),("fixed_risk_worklist.json",risk)):
        (out/name).write_text(json.dumps(doc,ensure_ascii=False,sort_keys=True)+"\n")
    print("FIXED_CONVERGENCE "+json.dumps(result,ensure_ascii=False,sort_keys=True))
    print("FIXED_RISK_CLOSURE_ELIGIBLE "+json.dumps([x["id"] for x in rows if x["closure_eligible"]]))
if __name__=="__main__":main()
