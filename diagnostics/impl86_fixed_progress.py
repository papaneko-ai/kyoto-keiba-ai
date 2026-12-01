"""Use previously accepted actual replay and new affected-source proof.
Resolve only the specific metadata-only and incomplete-index failure modes,
not API availability or future acquisition success."""
import copy,hashlib,json,os,subprocess
from pathlib import Path
import yaml
from diagnostics.impl78_fixed_evidence_integration import archive,member
from diagnostics.impl77_official_report_recovery import get
from diagnostics.kyoto_fixed_risk_worklist import IDS,REGISTER_BLOB,resolution_state
from diagnostics.impl84_fixed_progress import summarize_fixed
from diagnostics.kyoto_generic_source_recovery import source_inventory,recover,REPO,SOURCE
PIN="2ea08cd5e60fac718390b3c3228ec2b5f297ab6c"
PRIOR_RUN=46556778073;PRIOR_ARTIFACT=15443198011
PRIOR_HEAD="1d8359a2115d128f2c214d8c872b013dc0c76249";PRIOR_SHA="32e617ba2ca48302bfa5bf88431768af280fc414bbdd73e85d06d75a68f8c892"
MIXED_RUN=46557832512;MIXED_ARTIFACT=15444915344
MIXED_SHA="4819e687ece69394892713faeac3e3f69369ee53246d78a5cb3558854946c42a"
E53_RUN=46316549994;E53_ARTIFACT=15332048355
E53_HEAD="30a147daa4cfecea4e3b7bf0b128bc35c5fb87c3"
E53_SHA="371cd97fb79b7227420b793c80cc853d094cb14235e0a7d27bb342f0267bf4c3"
def handoff_resolution(id,p):
    if id not in ("GAP-12","GAP-18") or not isinstance(p,dict):return False
    if any(p.get(k)!=v for k,v in {"kind":"EXACT_AUTHENTICATED_HANDOFF_AND_INDEX_FAILURE_RECHECK","e53_run":E53_RUN,
        "e53_artifact":E53_ARTIFACT,"e53_archive_sha256":E53_SHA,"mixed_run":MIXED_RUN,"mixed_artifact":MIXED_ARTIFACT,
        "mixed_archive_sha256":MIXED_SHA,"mixed_head":PIN}.items()):return False
    e=p.get("prior_e53",{});m=p.get("mixed",{});n=p.get("independent_negative",{})
    if not all(isinstance(x,dict) for x in (e,m,n)):return False
    if (e.get("authenticated_archives")!=3 or e.get("archive_ids")!=[15293191028,15292758159,15298355971]
        or e.get("market_counts")!={"quinella":7,"bracket_quinella":6,"paired_same_slot_races":6}
        or e.get("later_inventory_interrupted") is not True or e.get("originals_replayed_before_later_page") is not True
        or e.get("source_network_requests")!=0 or e.get("new_actual_coverage_credit")!=0):return False
    if (m.get("schema")!="kyoto_e86_mixed_actual_original_proof.v1" or m.get("source_run")!=46218138450
        or m.get("source_archives")!={"pc":[15293191028,"43639b09126e5b41dbd5dc570960d549719bc71c7324a48b87808e6fae0691b6"],"sp":[15292758159,"49de026887b88b582665f80f8b2c3c0729a7a343ace78c8a8831d4d1471dac0b"]}
        or m.get("mixed_replayed_sp_market_observations")!=13 or m.get("separate_reader_totals_match") is not True
        or m.get("pc_survives_sp_corruption") is not True or m.get("source_http_requests")!=0 or m.get("new_actual_coverage_credit")!=0):return False
    if id=="GAP-12":return n.get("wrong_zip_digest_rejected") is True and n.get("no_metadata_only_credit") is True
    return n.get("failed_full_index_valid_sibling_retained") is True and n.get("unavailable_sibling_not_absent") is True and n.get("no_complete_inventory_claim") is True

def negative_recheck():
    # Separate failure injections on the actual production recovery adapter.
    import io,zipfile,tempfile
    out=io.BytesIO()
    with zipfile.ZipFile(out,"w") as z:
        z.writestr("manifest.json","{}");z.writestr("originals.tar.gz.aesgcm",b"simulated")
    blob=out.getvalue();rid=99;day="20270104"
    a={"id":123,"name":f"kyoto-pc-{rid}-{day}","expired":False,"size_in_bytes":len(blob),"digest":"sha256:"+hashlib.sha256(blob).hexdigest(),"workflow_run":{"id":rid}}
    run={"id":rid,"head_repository":{"full_name":REPO},"head_branch":"main","event":"workflow_dispatch","status":"completed","conclusion":"failure","head_sha":"a"*40,"path":".github/workflows/"+SOURCE,"display_title":f"kyoto-meeting:{day}:daytime"}
    def api(path):
        if "&name=" not in path:raise TimeoutError("complete listing unavailable")
        if "&name=kyoto-pc-" in path:return {"total_count":1,"artifacts":[a]}
        raise TimeoutError("SP listing unavailable")
    inv,complete,errors=source_inventory(api,rid,day,("pc","sp"))
    assert complete is False and errors=={"sp":"ARTIFACT_INDEX_UNAVAILABLE"} and inv["artifacts"]==[a]
    def good_reader(day,**kw):
        with tempfile.TemporaryDirectory() as td:kw["download"](rid,a["name"],Path(td))
        return {"archive_receipts":[{"lane":"pc","authenticated_originals":True}]}
    result=recover(rid,run,inv,gather=good_reader,key="fixture",api=api,fetch_zip=lambda i:blob,deadline=1,inventory_complete=complete,inventory_errors=errors)
    assert result["lane_status"]["pc"]["state"]=="AUTHENTICATED_ORIGINAL_REPLAYED" and result["lane_status"]["sp"]["state"]=="ARTIFACT_INDEX_UNAVAILABLE"
    assert result["exact_run_inventory_complete"] is False and result["replay"]["full_data_acquisition_certified"] is False
    def negative_reader(day,**kw):
        with tempfile.TemporaryDirectory() as td:
            try:kw["download"](rid,a["name"],Path(td))
            except ValueError as exc:assert str(exc)=="artifact_zip_digest"
            else:raise AssertionError("wrong ZIP accepted")
        return {"archive_receipts":[]}
    bad=recover(rid,run,inv,gather=negative_reader,key="fixture",api=api,fetch_zip=lambda i:blob+b"x",deadline=1,inventory_complete=complete,inventory_errors=errors)
    assert bad["lane_status"]["pc"]["state"]=="ORIGINAL_REPLAY_UNESTABLISHED" and "verified_archive_sha256" not in bad["lane_status"]["pc"]
    return {"wrong_zip_digest_rejected":True,"no_metadata_only_credit":True,
        "failed_full_index_valid_sibling_retained":True,"unavailable_sibling_not_absent":True,"no_complete_inventory_claim":True}
def main():
    assert os.environ["GITHUB_REPOSITORY"]==REPO
    root=Path.cwd();runtime=root/"verified-collector"
    assert subprocess.check_output(["git","rev-parse","HEAD"],cwd=runtime,text=True).strip()==PIN
    for f,lanes in (("kyoto-meeting-source.yml",("pc","sp")),("kyoto-meeting-handoff.yml",("handoff",))):
        w=yaml.load((root/".github/workflows"/f).read_text(),Loader=yaml.BaseLoader)
        assert all(w["jobs"][n]["env"]["COLLECTOR_SHA"]==PIN for n in lanes)
    production=os.environ["GITHUB_EVENT_NAME"]=="push" and os.environ["GITHUB_REF"]=="refs/heads/main"
    for rid,head in ((PRIOR_RUN,PRIOR_HEAD),(E53_RUN,E53_HEAD),(MIXED_RUN,PIN)):
        r=get(f"actions/runs/{rid}")
        assert r["head_sha"]==head and r["conclusion"]=="success" and r["status"]=="completed"
        if rid==PRIOR_RUN:assert r["head_branch"]=="main" and r["event"]=="push"
    prior_blob=archive(PRIOR_ARTIFACT,PRIOR_RUN,PRIOR_SHA)
    prior=member(prior_blob,"fixed_progress.json");risk=member(prior_blob,"fixed_risk_worklist.json")
    assert prior["production"] is True and prior["fixed"]["risks"]["closed"]==4
    reg=(root/"fixed-risk-source/docs/diagnostics/KYOTO_REVERSE_FMEA_GAP_REGISTER_20261116.json").read_bytes()
    assert hashlib.sha1(b"blob "+str(len(reg)).encode()+b"\0"+reg).hexdigest()==REGISTER_BLOB==risk["register_blob"]
    defs=json.loads(reg)["risks"];assert tuple(x["id"] for x in defs)==IDS
    rows=copy.deepcopy(risk["rows"]);assert tuple(x["id"] for x in rows)==IDS
    existing={x["id"] for x in rows if x["closed"]};assert existing=={"GAP-07","GAP-16","GAP-21","GAP-22"}
    e=member(archive(E53_ARTIFACT,E53_RUN,E53_SHA),"summary.json")
    assert e["full_data_acquisition_certified"] is False and e["source_network_requests"]==0
    m=member(archive(MIXED_ARTIFACT,MIXED_RUN,MIXED_SHA),"report.json")
    p={"kind":"EXACT_AUTHENTICATED_HANDOFF_AND_INDEX_FAILURE_RECHECK","e53_run":E53_RUN,"e53_artifact":E53_ARTIFACT,"e53_archive_sha256":E53_SHA,
        "mixed_run":MIXED_RUN,"mixed_artifact":MIXED_ARTIFACT,"mixed_archive_sha256":MIXED_SHA,"mixed_head":PIN,
        "prior_e53":e["incremental"],"mixed":m,"independent_negative":negative_recheck()}
    for x,definition in zip(rows,defs):
        assert x["severity"]==definition["severity"] and x["required_evidence"]==definition["required_evidence"] and x["surfaces"]==definition["affected_surfaces"]
        if x["id"] in existing:assert resolution_state(x["id"],x["resolution_proof"])
        if x["id"] in ("GAP-12","GAP-18"):
            assert handoff_resolution(x["id"],p)
            x.update(closed=production,closure_eligible=True,resolution_proof=copy.deepcopy(p),state="INDEPENDENTLY_CLOSED" if production else "VERIFIED_CANDIDATE_AWAITING_PRODUCTION",
                progress_evidence={"id":"E05","stage":"ACTUAL_ORIGINAL_HANDOFF_AND_FAILURE_RECOVERY_PROVED","proof_run":MIXED_RUN,"proof_head":PIN,"proof_artifact":MIXED_ARTIFACT})
    risk.update(rows=rows,independently_closed=sum(x["closed"] for x in rows),closure_eligible=sum(x["closure_eligible"] for x in rows))
    stages={x["id"]:copy.deepcopy(x) for x in prior["stages"]}
    for n in ("E01","E05","E06"):
        stages[n].update(stage="PRODUCTION_IMPLEMENTED_ACTUAL_MIXED_REPLAY_PROVED" if production else "ACTUAL_MIXED_REPLAY_VERIFIED_CANDIDATE",
            proof_run=MIXED_RUN,proof_head=PIN,proof_artifact=MIXED_ARTIFACT)
    groups=copy.deepcopy(prior["historical_groups"])
    result={**prior,"production":production,"fixed":summarize_fixed(stages,groups,risk),"stages":list(stages.values()),"historical_groups":groups,
        "risk_rows_with_stage_evidence":sum(bool(x["progress_evidence"]) for x in rows),
        "prior_production_ledger":{"run_id":PRIOR_RUN,"artifact_id":PRIOR_ARTIFACT,"sha256":PRIOR_SHA},
        "mixed_actual_original_proof":m,"source_http_requests":0,"physical_runner_loss_proved":False}
    assert result["fixed"]["items"]==prior["fixed"]["items"]
    out=root/"fixed-convergence";out.mkdir(exist_ok=True)
    for name,doc in (("fixed_progress.json",result),("fixed_risk_worklist.json",risk)):
        (out/name).write_text(json.dumps(doc,ensure_ascii=False,sort_keys=True)+"\n")
    print("FIXED_CONVERGENCE "+json.dumps(result,ensure_ascii=False,sort_keys=True))
    print("FIXED_RISK_CLOSURE_ELIGIBLE "+json.dumps([x["id"] for x in rows if x["closure_eligible"]]))
if __name__=="__main__":main()
