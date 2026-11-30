"""Explain the five historical producer skips without a new source request."""
import hashlib,json,subprocess,os
from pathlib import Path
import yaml
from diagnostics.kyoto_cushion_trigger_evidence import verify_archive
from diagnostics.kyoto_fixed_risk_worklist import continuity_worklist
REPO=os.environ["GITHUB_REPOSITORY"]
def gh(path,raw=False):
    b=subprocess.check_output(["gh","api",f"repos/{REPO}/{path}"],stderr=subprocess.DEVNULL,timeout=30)
    return b if raw else json.loads(b)
refs=[
(46214959025,15290884639,"44868a8e3c618be5f48bc6fb9bc15a67737b60f704ab194e45f20a7eb8901a17"),
(46218507732,15292768288,"551d6bf7d043f57ff9bb1c8f9f21a7f030ebca204882fa6b41aa261a87df47b9"),
(46225386709,15295367438,"6c6b766d58b5dff1a37fccebca5eb6028baa1b82e795fdaf2ff59eae1f0c6847"),
(46229701709,15297074157,"c97072c670274c25b1e18539a55c20891a7673dc0f5acee42ce55667258276a0"),
(46234055810,15298698455,"2fddc52ed55bf98270aee08f42ea5e06955d5e0b4c4732750bb410baf77f2d52")]
rows=[]
for rid,aid,d in refs:
    run=gh(f"actions/runs/{rid}");jobs=gh(f"actions/runs/{rid}/jobs?per_page=100");art=gh(f"actions/artifacts/{aid}")
    assert art["workflow_run"]["id"]==rid and art["digest"]=="sha256:"+d
    history=gh(f"contents/.github/workflows/kyoto-20261128-29-cushion-source.yml?ref={run['head_sha']}")
    assert history["sha"]=="6437f8fc81ee07be39b04c411b068cb29abd9fe2"
    p=verify_archive(gh(f"actions/artifacts/{aid}/zip",True),art,run,jobs,lambda i:gh(f"actions/runs/{i}"))
    assert p["state"]=="DIRECT_SKIP_CONDITION_VERIFIED" and p["gate_reasons"]==["PARENT_HOUR_NOT_APPROVED"]
    rows.append({"id":rid,"head_sha":run["head_sha"],"artifacts":{"cushion":{"state":"JOB_SKIPPED_NO_ARTIFACT","job_id":p["producer_job_id"],"ids":[],"trigger_evidence":p}}})
report=continuity_worklist("20261129",{"cushion-source.yml":{"index_complete":True,"runs":rows}})
assert report["root_causes_identified"]==5 and report["independently_closed"]==0
assert all(r["direct_skip_condition_proved"] and not r["source_success_certified"] for r in report["rows"])
workflow=yaml.load(Path(".github/workflows/kyoto-meeting-condition-source.yml").read_text(),Loader=yaml.BaseLoader)
assert set(workflow["on"])=={"workflow_dispatch"}
for j in workflow["jobs"].values():
    assert "workflow_dispatch" in j["if"] and "created_at" not in j["if"] and "contains(" not in j["if"]
assert "always()" in workflow["jobs"]["cushion"]["if"]
out=Path("common-runtime-proof");out.mkdir(exist_ok=True)
(out/"cushion_direct_skip_proof.json").write_text(json.dumps(report,sort_keys=True)+"\n")
print("E66_CUSHION_DIRECT_SKIP_PROOF",json.dumps({"direct_causes":5,"closed":0,"source_network_requests":0,"current_condition_route_hour_gate":False}))
