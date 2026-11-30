"""Use the deployed direct-script import mode and exact review metadata.
No repeated full day replay and no JRA HTTP."""
import hashlib,io,json,os,subprocess,sys,zipfile
from datetime import datetime,timezone
from pathlib import Path
# As in production: script directory, not diagnostics package.
from kyoto_weekend_closure_review import attach_cushion_trigger,REPO
from kyoto_market_applicability import replay_reports,WORKFLOW
from kyoto_fixed_risk_worklist import continuity_worklist
def gh(path,raw=False):
    b=subprocess.check_output(["gh","api",f"repos/{REPO}/{path}"],stderr=subprocess.DEVNULL,timeout=30)
    return b if raw else json.loads(b)
rid=46361650514;aid=15351240883;digest="b166c84681b5258a9cfdce2d17e1cb52bb8a5b54ac8a15a24cbb3c3f10d67969"
a=gh(f"actions/artifacts/{aid}");b=gh(f"actions/artifacts/{aid}/zip",True)
assert a["workflow_run"]["id"]==rid and a["digest"]=="sha256:"+digest and hashlib.sha256(b).hexdigest()==digest
with zipfile.ZipFile(io.BytesIO(b)) as z:d=json.loads(z.read("review.json"))
rows=d["workflows"]["cushion-source.yml"]["runs"];repaired=0
for r in rows:
    state=r["artifacts"]["cushion"]
    if state.get("state")!="JOB_SKIPPED_NO_ARTIFACT":continue
    assert state.pop("trigger_evidence_error")=="ModuleNotFoundError"
    jobs=gh(f"actions/runs/{r['id']}/jobs?per_page=100")
    arts=gh(f"actions/runs/{r['id']}/artifacts?per_page=100")
    attach_cushion_trigger(state,r,jobs,arts)
    assert state["trigger_evidence"]["gate_reasons"]==["PARENT_HOUR_NOT_APPROVED"]
    assert "trigger_evidence_error" not in state
    repaired+=1
assert repaired==5
work=continuity_worklist("20261129",d["workflows"])
assert work["root_causes_identified"]==5 and work["independently_closed"]==0
# Identify what actually exists today; never synthesize an official report.
now=datetime.now(timezone.utc)
original=gh(f"actions/workflows/{WORKFLOW}/runs?created=2026-11-29..{now.date().isoformat()}&per_page=100")
kinds={}
for row in original["workflow_runs"]:
    k=str(row.get("event"))+":"+str(row.get("head_branch")=="main")
    kinds[k]=kinds.get(k,0)+1
result=replay_reports("20261129",now,os.environ["ARCHIVE_KEY"],get=gh,download=lambda n:gh(f"actions/artifacts/{n}/zip",True))
summary={"repaired_runtime_imports":repaired,"root_causes_identified":5,"independently_closed":0,"original_index_kinds":kinds,"original_index_total":original["total_count"],"report_index_complete":result["index_complete"],"report_replay_state":result["state"],"report_count":len(result["reports"]),"report_errors":result["errors"],"source_network_requests":0}
out=Path("runtime-review-proof");out.mkdir(exist_ok=True)
(out/"summary.json").write_text(json.dumps(summary,sort_keys=True)+"\n")
print("E68_RUNTIME_REVIEW",json.dumps(summary,sort_keys=True))
