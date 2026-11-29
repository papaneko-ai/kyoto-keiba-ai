"""Consume the existing independently verified artifact; do not recollect."""
import hashlib,io,json,os,subprocess,zipfile
from pathlib import Path
from diagnostics.kyoto_repair_evidence_router import route,digest
REPO="papaneko-ai/kyoto-keiba-ai"
RUN=46265649187;AID=15312057711
ZIP_SHA="6610d14100ef059e4607cf28aa79441c1f802b237c5e389099079412bc0d05fd"
REPORT_SHA="faa0083fe474c5758a5f3b68e6a937fd211fad61f08b1df488016f347d391dff"
WORKLIST_SHA="be636660ac4a4282d620053560c9a8f2c7aee3385f78832e588a24484549d9ed"
def gh(path):
    return subprocess.check_output(["gh","api",f"repos/{REPO}/{path}"],stderr=subprocess.DEVNULL,timeout=45)
def main():
    meta=json.loads(gh(f"actions/artifacts/{AID}"))
    assert meta["id"]==AID and meta["workflow_run"]["id"]==RUN and meta["expired"] is False
    raw=gh(f"actions/artifacts/{AID}/zip")
    assert meta["digest"]=="sha256:"+ZIP_SHA and hashlib.sha256(raw).hexdigest()==ZIP_SHA
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        docs={}
        for name in ("review.json","day_item_repair_worklist.json","fixed_risk_worklist.json"):
            files=[i for i in z.infolist() if not i.is_dir() and Path(i.filename).name==name]
            assert len(files)==1 and 0<files[0].file_size<20_000_000
            docs[name]=json.loads(z.read(files[0]))
    report=docs["review.json"];worklist=docs["day_item_repair_worklist.json"]
    assert digest(report)==REPORT_SHA and digest(worklist)==WORKLIST_SHA
    out=route(report,worklist)
    assert out["repair_rows_preserved"]==89 and out["verified_bound_cells_unchanged"]==799
    assert out["groups"]=={"MOISTURE_TIMING":48,"POSTRACE_FINALITY_OR_APPLICABILITY":24,"PRESTART_MARKET":17},out["groups"]
    fixed=docs["fixed_risk_worklist.json"]
    assert fixed["register_blob"]=="525981682c56a87b9a674d942238eabef239e0dc" and len(fixed["rows"])==25
    out["fixed_risk_baseline"]={"rows":25,"independently_closed":fixed["independently_closed"],"sha256":digest(fixed)}
    out["source_artifact"]={"run_id":RUN,"artifact_id":AID,"zip_sha256":ZIP_SHA}
    target=Path("nov29-repair-proof");target.mkdir()
    (target/"repair_routes.json").write_text(json.dumps(out,sort_keys=True,ensure_ascii=False,indent=2)+"\n")
    summary={k:out[k] for k in ("repair_rows_preserved","verified_bound_cells_unchanged","groups","states","root_causes_closed","new_coverage_credit","source_network_requests","fixed_risk_baseline","source_artifact")}
    (target/"summary.json").write_text(json.dumps(summary,sort_keys=True)+"\n")
    print("E47_NOV29_REPAIR_ROUTING",json.dumps(summary,sort_keys=True))
if __name__=="__main__":main()
