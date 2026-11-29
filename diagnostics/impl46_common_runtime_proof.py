"""Verify actual archived-source integration, not another live collection.

Use prior exact actual-source proof to select affected original archives.
Repository-wide inventory access is checked separately. The scoped replay
does not pretend to certify the entire inventory or all production data.
"""
import hashlib,io,json,os,subprocess,tempfile,zipfile
from pathlib import Path
from unittest.mock import patch
import yaml
from diagnostics.kyoto_meeting_handoff import gather
from diagnostics.kyoto_impl30_nextday_adaptation import make,accept

REPO=os.environ["GITHUB_REPOSITORY"];KEY=os.environ["ARCHIVE_KEY"];ROOT=Path(os.environ["GITHUB_WORKSPACE"])
DAY="20261129";PIN="4d8369ae89643602d49c6105effa757bd2933ee0"
PROOF_ID=15305015008
PROOF_DIGEST="5bbbc0e6cb88036f3b746cd8240c937fbf64ff833c9675fd1dff086c544a61d0"
def sha(b):return hashlib.sha256(b).hexdigest()
def gh(p):return subprocess.check_output(["gh","api",f"repos/{REPO}/{p}"],timeout=45,stderr=subprocess.DEVNULL)
def deny(*a,**kw):raise RuntimeError("source_network_forbidden")
def read_workflow(name):return yaml.load((ROOT/".github/workflows"/name).read_text(),Loader=yaml.BaseLoader)
def workflows():
    live=read_workflow("kyoto-meeting-source.yml");h=read_workflow("kyoto-meeting-handoff.yml")
    condition=read_workflow("kyoto-meeting-condition-source.yml")
    final=read_workflow("kyoto-meeting-final-odds.yml")
    workout=read_workflow("kyoto-meeting-workout.yml")
    for doc in (live,h,condition,final,workout):
        assert set(doc["on"])=={"workflow_dispatch"}
        assert doc["on"]["workflow_dispatch"]["inputs"]["race_day"]["type"]=="string"
        assert doc["permissions"]=={"contents":"read","actions":"read"}
        assert doc["concurrency"]["cancel-in-progress"]=="false"
        for job in doc["jobs"].values():
            assert "refs/heads/main" in job["if"] and "workflow_dispatch" in job["if"]
            assert job["env"]["COLLECTOR_SHA"]==PIN
            assert job["env"]["KYOTO_TARGET_DAY"]=="${{ inputs.race_day }}"
            assert any(s.get("with",{}).get("ref")=="${{ env.COLLECTOR_SHA }}" for s in job["steps"])
            assert any("require_meeting_day" in s.get("run","") for s in job["steps"])
    assert set(workout["jobs"])=={"source-only"}
    assert workout["concurrency"]["group"]!=live["concurrency"]["group"]
    assert all(workout["jobs"]["source-only"]["env"][k]=="NO" for k in ("KYOTO_WEEKEND_HTTP_APPROVED","KYOTO_AUX_HTTP_APPROVED","KYOTO_POSTRACE_HTTP_APPROVED","KYOTO_FINAL_ODDS_HTTP_APPROVED"))
    assert set(final["jobs"])=={"final-market"}
    assert final["concurrency"]["group"]==live["concurrency"]["group"]
    assert set(condition["jobs"])=={"cushion","moisture"}
    assert condition["concurrency"]["group"]==live["concurrency"]["group"]
    assert condition["jobs"]["moisture"]["needs"]=="cushion" and "always()" in condition["jobs"]["moisture"]["if"]
    assert set(live["jobs"])=={"pc","sp","auxiliary","postrace"}
    assert live["jobs"]["sp"]["needs"]=="pc" and "always()" in live["jobs"]["sp"]["if"]
    assert "inputs.phase == 'SP'" in live["jobs"]["sp"]["if"]
    for lane in ("pc","sp"):
        job=live["jobs"][lane]
        assert any(s.get("if")=="always()" and "--seal-only" in s.get("run","") for s in job["steps"])
        assert any(s.get("if")=="always()" and s.get("uses")=="actions/upload-artifact@v4" for s in job["steps"])
    for j in h["jobs"].values():
        assert all(j["env"][k]=="NO" for k in ("KYOTO_WEEKEND_HTTP_APPROVED","KYOTO_AUX_HTTP_APPROVED","KYOTO_POSTRACE_HTTP_APPROVED","KYOTO_FINAL_ODDS_HTTP_APPROVED"))
    assert "kyoto-research-handoff" in h["concurrency"]["group"]
    assert "kyoto-20261128-29-source" in live["concurrency"]["group"]
def actual():
    meta=json.loads(gh(f"actions/artifacts/{PROOF_ID}"));raw=gh(f"actions/artifacts/{PROOF_ID}/zip")
    assert meta["id"]==PROOF_ID and meta["workflow_run"]["id"]==46246836477
    assert meta["digest"]=="sha256:"+PROOF_DIGEST and sha(raw)==PROOF_DIGEST
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        names=[n for n in z.namelist() if Path(n).name=="details.json"]
        assert len(names)==1
        prior=json.loads(z.read(names[0]))
    assert prior["summary"]["day"]==DAY and prior["summary"]["independent_field_matches"] is True
    known={}
    for s in prior["sources"]:
        lane=s["lane"].lower()
        if lane in ("pc","auxiliary") and lane not in known and any(c["verified_prestart"] for c in s["cards"]):
            known[lane]=s
    assert "pc" in known
    items=[];original={}
    for lane,s in sorted(known.items()):
        rid=int(s["run_id"]);aid=s["artifact_id"]
        a=json.loads(gh(f"actions/artifacts/{aid}"))
        assert a["workflow_run"]["id"]==rid and a["expired"] is False
        assert a["name"]==f"kyoto-{lane}-{rid}-{DAY}"
        assert a["digest"]=="sha256:"+s["archive_sha256"]
        blob=gh(f"actions/artifacts/{aid}/zip")
        assert sha(blob)==s["archive_sha256"]
        items.append(a);original[(rid,a["name"])]=blob
    # Verify the real production API is reachable without a source-site call.
    inv=json.loads(gh("actions/artifacts?per_page=1&page=1"))
    assert isinstance(inv["artifacts"],list) and type(inv["total_count"]) is int
    def api(p):
        if "/actions/artifacts?" in p:
            # The scoped replay deliberately reuses only already verified
            # actual source references. No whole-repository completeness claim.
            return {"total_count":max(inv["total_count"],len(items)+1),"artifacts":items}
        return json.loads(subprocess.check_output(["gh","api",p],timeout=45,stderr=subprocess.DEVNULL))
    def download(rid,name,folder):
        with zipfile.ZipFile(io.BytesIO(original[(rid,name)])) as z:
            for n in z.namelist():
                p=Path(n)
                assert not p.is_absolute() and ".." not in p.parts
            z.extractall(folder)
    with patch("socket.socket.connect",side_effect=deny),patch("socket.create_connection",side_effect=deny):
        from diagnostics.kyoto_meeting_postrace_union import build
        from diagnostics.kyoto_final_odds_runtime import GENERIC_FINAL
        def postrace_loader(day,coverage,candidates):
            def get(path):
                # Isolated candidate proof: new final workflow not on main yet.
                if f"actions/workflows/{GENERIC_FINAL}/runs?" in path:
                    return {"total_count":0,"workflow_runs":[]}
                return json.loads(gh(path))
            return build(day,coverage,candidates,repo=REPO,key=KEY,get=get,fetch_zip=lambda aid:gh(f"actions/artifacts/{aid}/zip"))
        report=gather(DAY,repo=REPO,key=KEY,api=api,download=download,postrace_loader=postrace_loader)
    united=report["postrace_union"]
    assert united["roster_races"]==12 and united["result_seed_races"]==12,united.get("history_errors")
    assert united["item_observation_counts"]=={"official_result":12,"quinella_payout":12,"bracket_quinella_payout":11},united["item_observation_counts"]
    assert united["final_market_counts"]=={"quinella":12,"bracket_quinella":11},united["history_errors"]
    assert united["source_network_requests"]==0 and united["settlement_authorized"] is False
    assert len(report["archive_receipts"])==len(items),report["archive_errors"]
    assert not report["archive_errors"]
    assert report["day_source_coverage"]["totals"]["racecards"]>0
    assert report["full_data_acquisition_certified"] is False and report["source_network_requests"]==0
    doc=make(report,repo=REPO,run_id=os.environ["GITHUB_RUN_ID"],collector_sha=PIN,key=KEY)
    mode=accept(doc,report,repo=REPO,run_id=os.environ["GITHUB_RUN_ID"],collector_sha=PIN,key=KEY)
    assert mode==doc["body"]["decision"]["mode"]
    # Exercise the changed discovery and result roster readers using the same
    # authenticated existing originals. The index is explicitly scoped to
    # these actual run records, not a claim of complete repository history.
    from diagnostics.kyoto_meeting_source_index import source_runs,legacy_observer,legacy_auxiliary,GENERIC
    from diagnostics import kyoto_impl30_postrace_runtime as post
    from diagnostics import kyoto_impl30_auxiliary_refresh as aux
    actual_runs={int(a["workflow_run"]["id"]):json.loads(gh(f"actions/runs/{a['workflow_run']['id']}")) for a in items}
    def scoped(path):
        if "/actions/workflows/" in path and "/runs?" in path:
            filename=path.split("/actions/workflows/",1)[1].split("/runs?",1)[0]
            rows=[r for r in actual_runs.values() if r.get("path","").split("@",1)[0]==".github/workflows/"+filename]
            return {"total_count":len(rows),"workflow_runs":rows}
        if "/actions/runs/" in path and "/artifacts?" in path:
            rid=int(path.split("/actions/runs/",1)[1].split("/",1)[0])
            rows=[a for a in items if int(a["workflow_run"]["id"])==rid]
            return {"total_count":len(rows),"artifacts":rows}
        raise ValueError("unexpected_scoped_metadata_endpoint")
    def scoped_download(rid,name,folder,repo):
        assert repo==REPO
        download(rid,name,folder)
    index_errors=[]
    pc=list(source_runs(DAY,REPO,scoped,"pc",index_errors,legacy=legacy_observer(DAY)))
    auxiliary=list(source_runs(DAY,REPO,scoped,"auxiliary",index_errors,legacy=legacy_auxiliary(DAY)))
    assert int(known["pc"]["run_id"]) in pc and not index_errors
    if "auxiliary" in known:assert int(known["auxiliary"]["run_id"]) in auxiliary
    real_aux=post.auxiliary_inputs
    with patch("socket.socket.connect",side_effect=deny),patch("socket.create_connection",side_effect=deny),patch.object(post,"_gh",scoped),patch.object(post,"_download",scoped_download),patch.object(aux,"_gh",scoped),patch.object(aux,"_download",scoped_download),patch.object(post,"auxiliary_inputs",side_effect=lambda d,r,k:real_aux(d,r,k,api=scoped,download=scoped_download)):
        roster,starts,seed,proof=post.recover_inputs(DAY,REPO,KEY,include_coverage=True,allow_missing_seed=True)
    assert starts and len(proof["sources"])==len(starts)
    assert not proof.get("day_source_coverage_error")
    assert all(x["run_id"] in actual_runs for x in proof["sources"].values())
    return {"collector":PIN,"source_archives":[{"run_id":r["run_id"],"lane":r["lane"],"artifact_id":r["artifact_id"]} for r in report["archive_receipts"]],
        "source_archive_count":len(items),"repository_artifact_inventory_available":True,"scope":"PRIOR_AUTHENTICATED_ACTUAL_ARCHIVE_SAMPLE",
        "racecards":report["day_source_coverage"]["totals"]["racecards"],"history_reader_pc_runs":pc,"history_reader_auxiliary_runs":auxiliary,"history_reader_recovered_roster_races":len(starts),"history_reader_scope":"ACTUAL_HISTORICAL_ORIGINALS_SCOPED_INDEX","signed_policy_mode":mode,"postrace_observed":united["item_observation_counts"],"final_market_replayed":united["final_market_counts"],"source_network_requests":0,"full_data_acquisition_certified":False}
def main():
    assert subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip()==PIN
    workflows();result=actual()
    out=ROOT/"common-runtime-proof";out.mkdir()
    (out/"summary.json").write_text(json.dumps(result,sort_keys=True)+"\n")
    print("E46_COMMON_RUNTIME_PROOF",json.dumps(result,sort_keys=True))
if __name__=="__main__":main()
