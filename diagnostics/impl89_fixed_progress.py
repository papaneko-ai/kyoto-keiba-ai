"""Integrate exact already-verified E89 profile and P2 evidence.
No source HTTP, no new historical cells, no model promotion.
"""
import copy,hashlib,io,json,os,re,subprocess,sys,zipfile
from datetime import datetime,timedelta
from zoneinfo import ZoneInfo
from pathlib import Path
import yaml
from diagnostics.impl78_fixed_evidence_integration import archive,member
from diagnostics.impl77_official_report_recovery import get
from diagnostics.kyoto_fixed_risk_worklist import IDS,REGISTER_BLOB,resolution_state
from diagnostics.impl84_fixed_progress import summarize_fixed
REPO="papaneko-ai/kyoto-keiba-ai";PIN="e3a71dbee061fab57ec489aeaddddf7ea81bd410"
PRIOR_HEAD="d42d4b89717e1ce167d0870fe090d9ffc7dbceee";PRIOR_RUN=46563669740;PRIOR_ARTIFACT=15445904455
PRIOR_SHA="fa72eb38f1fcc155303e8f01d2015156c1018e94b09a3a90f8a947f9b61bcae7"
P2_RUN=46564463783;P2_HEAD="a9db3a4575bb89ef888f070ba752a71dc9ec503e";P2_ART=15447118093
P2_ZIP="025ef326c4b1f13f53bfef25e7b3a202d81e40e4a4f8c5a0b04fba5d584bf2b1"
P2_DATA="0937b12ce16d5b1c6f1302f403ae5dadb0b6609101d3db5221660e97c736eee4"
P2_CIPHER="e4092bba910f56aa503ca572493cbc039e72960f66715d2b57cebfab7be811c1"
G04_RUN=46565086691;G04_ART=15446954416
G04_ZIP="ca3c0c6909119d1867d2f56fa502b47f7cfdaefb4c85b3a2ae90e0de0eaee2f8"
SOURCES={46205662799:(15288175085,"43b70abc77543b28eeecfb67758b314db92dd123930e744783647afb6997954f"),
46218138450:(15293191028,"43639b09126e5b41dbd5dc570960d549719bc71c7324a48b87808e6fae0691b6"),
46220809699:(15293907230,"12eb4c2a700b4721d7bc19c333490b49d0c15003bdc8884208eed618f93e0282"),
46233921159:(15299436164,"fd18ed9b3a9acbd37d5bff60336f484158b59b67d3664878eb870acacc742652")}
def good_run(rid,head):
    run=get(f"actions/runs/{rid}")
    assert run["id"]==rid and run["head_sha"]==head and run["conclusion"]=="success" and run["status"]=="completed"
    return run
def p2_proof():
    good_run(P2_RUN,P2_HEAD);raw=archive(P2_ART,P2_RUN,P2_ZIP)
    m=member(raw,"manifest.json");s=member(raw,"summary.json")
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        files=[n for n in z.namelist() if not n.endswith("/")]
        assert sorted(Path(n).name for n in files)==["feature_dataset.json.aesgcm","manifest.json","summary.json"]
        cipher=z.read(next(n for n in files if Path(n).name=="feature_dataset.json.aesgcm"))
    assert hashlib.sha256(cipher).hexdigest()==P2_CIPHER==m["ciphertext_sha256"]==s["ciphertext_sha256"]
    assert m["schema"]=="kyoto_p2_derived_aesgcm.v1" and m["dataset_sha256"]==P2_DATA==s["dataset_sha256"] and m["plaintext_uploaded"] is False
    assert m["aad"]==f"{REPO}|P2_DERIVED|20261129|{P2_RUN}"
    assert all(s.get(k)==v for k,v in {"day":"20261129","races":12,"runners":151,"feature_fields":18,
        "numeric_or_categorical_values":2446,"possible_cells":2718,"source_archive_count":4,"archive_errors":[],
        "roster_conflicts":[],"roundtrip_verified":True,"outcomes_included":False,"model_training_performed":False,
        "source_http_requests":0,"new_fixed_item_credit":0}.items())
    return s
def stamp(v):
    t=datetime.fromisoformat(v.replace("Z","+00:00"))
    if t.utcoffset()!=timedelta(0):raise ValueError("utc")
    return t
def profile_resolution(p):
    try:
        if not isinstance(p,dict) or any(p.get(k)!=v for k,v in {"kind":"ACTUAL_151_G04_ORIGINALS_AND_PENDING_RECOVERY",
            "collector":PIN,"proof_run":G04_RUN,"proof_artifact":G04_ART,"proof_archive_sha256":G04_ZIP,
            "p2_run":P2_RUN,"p2_artifact":P2_ART,"p2_dataset_sha256":P2_DATA}.items()):return False
        q=p["report"]
        if any(q.get(k)!=v for k,v in {"schema":"kyoto_e89_actual_g04_cutoff_continuity.v1","day":"20261129",
            "p2_run":P2_RUN,"p2_artifact":P2_ART,"p2_dataset_sha256":P2_DATA,"races":12,"registered_horses":151,
            "profile_originals_reopened":151,"prior_finish_horses":124,"no_valid_finish_horses":27,
            "nonfinish_rows":13,"administrative_events":11,"same_day_or_future_excluded":0,
            "current_jockey_present":150,"permanent_ids_verified":0,"selected_source_archives":4,
            "new_source_http_requests":0,"new_historical_credit":0}.items()):return False
        negative=q["independent_negative"]
        if any(negative.get(k) is not True for k in ("pending_g03_and_g04_recovered","corrupt_profile_only_rejected","false_cutoff_only_rejected","original_restored")) or negative["unaffected_peer_count"]!=150:return False
        rows=q["profile_proofs"]
        if len(rows)!=151 or len({(x["race"],x["horse"]) for x in rows})!=151 or {x["race"] for x in rows}!=set(range(1,13)):return False
        for race in range(1,13):
            nums=sorted(x["horse"] for x in rows if x["race"]==race)
            if nums!=list(range(1,len(nums)+1)):return False
        for x in rows:
            if (x["artifact_id"],x["archive_sha256"])!=SOURCES[x["run_id"]]:return False
            if any(not re.fullmatch(r"[0-9a-f]{64}",x[k]) for k in ("source_sha256","roster_digest")):return False
            if not stamp(x["source_utc"])<stamp(x["cutoff_utc"]):return False
            if any(stamp(x[k]).astimezone(ZoneInfo("Asia/Tokyo")).strftime("%Y%m%d")!="20261129" for k in ("source_utc","cutoff_utc")):return False
            if x["history_status"] not in ("HISTORY_TABLE_PARSED","NO_HISTORY_TABLE_WITH_IDENTITY_PROOF"):return False
            if any(type(x[k]) is not int or x[k]<0 for k in ("prior_finishes","nonfinish_rows","administrative_events","same_day_or_future_excluded")):return False
            if type(x["current_jockey_from_card_present"]) is not bool or x["permanent_id_verified"] is not False:return False
        return (sum(x["prior_finishes"]>0 for x in rows)==124 and sum(x["prior_finishes"]==0 for x in rows)==27
            and sum(x["current_jockey_from_card_present"] for x in rows)==150
            and all(sum(x[k] for x in rows)==q[k] for k in ("nonfinish_rows","administrative_events","same_day_or_future_excluded")))
    except (KeyError,TypeError,ValueError,AttributeError,IndexError):return False
def main():
    assert os.environ["GITHUB_REPOSITORY"]==REPO
    p2=p2_proof()
    if "--p2-only" in sys.argv:
        print("P2_EXISTING_PROOF_REUSED "+json.dumps({k:p2[k] for k in ("races","runners","feature_fields","numeric_or_categorical_values","possible_cells","dataset_sha256")}))
        return
    root=Path.cwd();runtime=root/"verified-collector"
    assert subprocess.check_output(["git","rev-parse","HEAD"],cwd=runtime,text=True).strip()==PIN
    for f,lanes in (("kyoto-meeting-source.yml",("pc","sp","auxiliary")),("kyoto-meeting-handoff.yml",("handoff",))):
        d=yaml.load((root/".github/workflows"/f).read_text(),Loader=yaml.BaseLoader)
        assert all(d["jobs"][n]["env"]["COLLECTOR_SHA"]==("3a769fb632ecfb6b2428bcfa30b56b3f506a142a" if f=="kyoto-meeting-handoff.yml" else "4d5eb3d044e26c0c615b3417ad1d01255d45c39c") for n in lanes)
    from diagnostics.kyoto_generic_source_recovery import READER
    assert READER==PIN
    production=os.environ["GITHUB_EVENT_NAME"]=="push" and os.environ["GITHUB_REF"]=="refs/heads/main"
    oldrun=good_run(PRIOR_RUN,PRIOR_HEAD);assert oldrun["head_branch"]=="main" and oldrun["event"]=="push"
    good_run(G04_RUN,PIN)
    b=archive(PRIOR_ARTIFACT,PRIOR_RUN,PRIOR_SHA);prior=member(b,"fixed_progress.json");risk=member(b,"fixed_risk_worklist.json")
    assert prior["production"] is True and prior["fixed"]["risks"]["closed"]==8
    reg=(root/"fixed-risk-source/docs/diagnostics/KYOTO_REVERSE_FMEA_GAP_REGISTER_20261116.json").read_bytes()
    assert hashlib.sha1(b"blob "+str(len(reg)).encode()+b"\0"+reg).hexdigest()==REGISTER_BLOB==risk["register_blob"]
    defs=json.loads(reg)["risks"];assert tuple(x["id"] for x in defs)==IDS
    rows=copy.deepcopy(risk["rows"]);assert tuple(x["id"] for x in rows)==IDS
    existing={x["id"] for x in rows if x["closed"]};assert existing=={"GAP-02","GAP-07","GAP-12","GAP-16","GAP-17","GAP-18","GAP-21","GAP-22"}
    q=member(archive(G04_ART,G04_RUN,G04_ZIP),"report.json")
    proof={"kind":"ACTUAL_151_G04_ORIGINALS_AND_PENDING_RECOVERY","collector":PIN,"proof_run":G04_RUN,"proof_artifact":G04_ART,"proof_archive_sha256":G04_ZIP,
        "p2_run":P2_RUN,"p2_artifact":P2_ART,"p2_dataset_sha256":P2_DATA,"report":q}
    assert profile_resolution(proof)
    for x,d in zip(rows,defs):
        assert x["severity"]==d["severity"] and x["required_evidence"]==d["required_evidence"] and x["surfaces"]==d["affected_surfaces"]
        if x["id"] in existing:assert resolution_state(x["id"],x["resolution_proof"])
        if x["id"]=="GAP-23":
            x.update(closed=production,closure_eligible=True,resolution_proof=proof,state="INDEPENDENTLY_CLOSED" if production else "VERIFIED_CANDIDATE_AWAITING_PRODUCTION",
                progress_evidence={"id":"E04","stage":"ACTUAL_ALL_G04_ORIGINALS_AND_LOCAL_RECOVERY_PROVED","proof_run":G04_RUN,"proof_head":PIN,"proof_artifact":G04_ART})
    risk.update(rows=rows,independently_closed=sum(x["closed"] for x in rows),closure_eligible=sum(x["closure_eligible"] for x in rows))
    stages={x["id"]:copy.deepcopy(x) for x in prior["stages"]};groups=copy.deepcopy(prior["historical_groups"])
    for n in ("E04","E05"):
        stages[n].update(stage="ACTUAL_G04_LOCAL_INTERRUPTION_RECOVERY_PROVED",proof_run=G04_RUN,proof_head=PIN,proof_artifact=G04_ART)
    result={**prior,"production":production,"fixed":summarize_fixed(stages,groups,risk),"stages":list(stages.values()),"historical_groups":groups,
        "risk_rows_with_stage_evidence":sum(bool(x["progress_evidence"]) for x in rows),
        "prior_production_ledger":{"run_id":PRIOR_RUN,"artifact_id":PRIOR_ARTIFACT,"sha256":PRIOR_SHA},
        "p2_actual_dataset":{"run_id":P2_RUN,"artifact_id":P2_ART,"archive_sha256":P2_ZIP,**p2},
        "g04_actual_profile_recovery":{k:v for k,v in q.items() if k!="profile_proofs"},"source_http_requests":0}
    assert result["fixed"]["items"]==prior["fixed"]["items"]
    out=root/"fixed-convergence";out.mkdir(exist_ok=True)
    for name,doc in (("fixed_progress.json",result),("fixed_risk_worklist.json",risk)):
        (out/name).write_text(json.dumps(doc,ensure_ascii=False,sort_keys=True)+"\n")
    print("FIXED_CONVERGENCE "+json.dumps(result,ensure_ascii=False,sort_keys=True))
    print("FIXED_RISK_CLOSURE_ELIGIBLE "+json.dumps([x["id"] for x in rows if x["closure_eligible"]]))
if __name__=="__main__":main()
