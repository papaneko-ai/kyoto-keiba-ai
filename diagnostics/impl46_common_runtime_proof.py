"""Verify actual archived-source integration, not another live collection.

Use prior exact actual-source proof to select affected original archives.
Repository-wide inventory access is checked separately. The scoped replay
does not pretend to certify the entire inventory or all production data.
"""
import hashlib,io,json,os,subprocess,tempfile,zipfile,time
from datetime import datetime
from pathlib import Path
from unittest.mock import patch
import yaml
from diagnostics.kyoto_meeting_handoff import gather
from diagnostics.kyoto_impl30_nextday_adaptation import make,accept

REPO=os.environ["GITHUB_REPOSITORY"];KEY=os.environ["ARCHIVE_KEY"];ROOT=Path(os.environ["GITHUB_WORKSPACE"])
DAY="20261129";PIN="162377d6be654569fbbf05c6669a1d5b4d549852"
CONDITION_PIN="da8261c39e0e8a7dab1c9f1cabaf77c3fb93ea57"
CONDITION_PROOF_RUN=46368507109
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
    # Independently prove the narrow, approved condition-only extension.
    # Keep the common reader and all other production workflow pins unchanged.
    commit=json.loads(gh(f"git/commits/{CONDITION_PIN}"))
    assert [p["sha"] for p in commit["parents"]]==[PIN]
    delta=json.loads(gh(f"compare/{PIN}...{CONDITION_PIN}"))
    assert delta["ahead_by"]==1 and delta["behind_by"]==0
    assert {f["filename"] for f in delta["files"]}=={
        "diagnostics/kyoto_impl44_moisture_capture.py",
        "diagnostics/kyoto_impl36_cushion_capture.py",
        "tests/test_impl76_condition_checkpoint.py",
        ".github/workflows/impl76-condition-original-checkpoint.yml"}
    run=json.loads(gh(f"actions/runs/{CONDITION_PROOF_RUN}"))
    assert run["head_sha"]==CONDITION_PIN and run["status"]=="completed" and run["conclusion"]=="success"
    # Reuse E88 anchor and E87 final/condition proof. New G03/G04
    # recovery applies to the PC, SP, auxiliary and handoff reader.
    market_pin="e3a71dbee061fab57ec489aeaddddf7ea81bd410"
    market_delta=json.loads(gh(f"compare/8f21bd23e68968aa683171712a3deeb649a20d7f...{market_pin}"))
    assert market_delta["ahead_by"]==4 and market_delta["behind_by"]==0
    assert {f["filename"] for f in market_delta["files"]}==set([".github/workflows/impl89-profile-continuity.yml","diagnostics/impl89_actual_g04_recovery.py","diagnostics/kyoto_g03_independent_partial.py","diagnostics/kyoto_g04_all_horse_profiles.py","diagnostics/kyoto_impl30_day_coverage.py","diagnostics/kyoto_impl30_profile_resume.py","diagnostics/kyoto_meeting_handoff.py","tests/test_impl89_profile_continuity.py","tests/test_kyoto_impl31_independent_track_union.py"])
    market_run=json.loads(gh("actions/runs/46565086691"))
    assert market_run["head_sha"]==market_pin and market_run["status"]=="completed" and market_run["conclusion"]=="success"
    handoff_pin="aead605246ef5df22754cb9d2a198a97e8fae0e9"
    handoff_delta=json.loads(gh(f"compare/{market_pin}...{handoff_pin}"))
    assert handoff_delta["behind_by"]==0 and handoff_delta["ahead_by"]==2
    assert {f["filename"] for f in handoff_delta["files"]}=={"diagnostics/kyoto_meeting_weight_adapter.py","diagnostics/kyoto_semantic_data.py","diagnostics/kyoto_sp_weight_union.py","tests/test_impl96_generic_weight_cancellation.py"}
    handoff_run=json.loads(gh("actions/runs/46570215485"))
    assert handoff_run["head_sha"]=="6ef2b9ddf26daf0f51d28e9e36a6f8f655e52394" and handoff_run["status"]=="completed" and handoff_run["conclusion"]=="success"
    collection_pin="02c80585434db08fb55c5d00678cebe6c019411b"
    reader_pin="5be3941a6d418aa31bee134e1303c4f7e34ba9aa"
    common={"diagnostics/kyoto_g06_item_level_recovery.py","diagnostics/kyoto_g06_missing_market_retry.py","tests/test_p1_market_navigation_continuity.py"}
    for parent,head,ahead,runid,files in (
        (market_pin,collection_pin,2,47040929828,common|{".github/workflows/p1-market-navigation-continuity.yml","diagnostics/p1_market_original_regression.py"}),
        (handoff_pin,reader_pin,1,47041079132,common|{".github/workflows/p1-market-handoff-continuity.yml"})):
        delta=json.loads(gh(f"compare/{parent}...{head}"))
        assert delta["ahead_by"]==ahead and delta["behind_by"]==0
        assert {f["filename"] for f in delta["files"]}==files
        run=json.loads(gh(f"actions/runs/{runid}"))
        assert run["head_sha"]==head and run["status"]=="completed" and run["conclusion"]=="success"
    for path in common:
        a=json.loads(gh(f"contents/{path}?ref={collection_pin}"))
        b=json.loads(gh(f"contents/{path}?ref={reader_pin}"))
        assert a["sha"]==b["sha"]
    hybrid_pin="4b314be289051e9682bb8cdc88b9d67448fc4ab4"
    hybrid_reader_pin="015ab702b6e142bd14f95c31d4c9f79b7c128710"
    hybrid_common={"diagnostics/kyoto_impl31_sp_gap_plan.py","diagnostics/kyoto_impl30_day_coverage.py","tests/test_p1_early_hybrid_planning.py"}
    for parent,head,runid,files in (
        (collection_pin,hybrid_pin,47044161564,hybrid_common|{"diagnostics/kyoto_impl30_auxiliary_refresh.py","tests/test_p1_aux_full_budget.py",".github/workflows/p1-early-hybrid-planning.yml"}),
        (reader_pin,hybrid_reader_pin,47044209373,hybrid_common|{".github/workflows/p1-early-hybrid-handoff.yml"})):
        delta=json.loads(gh(f"compare/{parent}...{head}"))
        assert delta["ahead_by"]==1 and delta["behind_by"]==0
        assert {f["filename"] for f in delta["files"]}==files
        run=json.loads(gh(f"actions/runs/{runid}"))
        assert run["head_sha"]==head and run["status"]=="completed" and run["conclusion"]=="success"
    for path in hybrid_common:
        a=json.loads(gh(f"contents/{path}?ref={hybrid_pin}"))
        b=json.loads(gh(f"contents/{path}?ref={hybrid_reader_pin}"))
        assert a["sha"]==b["sha"]
    shared_claim_pin="c0c8a5a9935b5317835a170c2814b8ea76ef035a"
    shared_claim_delta=json.loads(gh(f"compare/{hybrid_pin}...{shared_claim_pin}"))
    assert shared_claim_delta["ahead_by"]==2 and shared_claim_delta["behind_by"]==0
    assert {f["filename"] for f in shared_claim_delta["files"]}==set([".github/workflows/p1-generic-shared-claim-proof.yml","diagnostics/kyoto_g06_all12_capture.py","diagnostics/kyoto_impl23_claim_preflight.py","diagnostics/kyoto_shared_capture_reservation.py","diagnostics/kyoto_turso_capture_claims.py","diagnostics/kyoto_weekend_capture.py","diagnostics/kyoto_weekend_remote_claim_runtime.py","tests/test_kyoto_weekend_interruption_and_pacing.py","tests/test_p1_generic_shared_claim.py","tests/test_p1_strict_seal_roundtrip.py"])
    shared_claim_run=json.loads(gh("actions/runs/47046711785"))
    assert shared_claim_run["head_sha"]==shared_claim_pin and shared_claim_run["status"]=="completed" and shared_claim_run["conclusion"]=="success"
    durable_source_pin="993dfc184fd0fe9a625cad4b214b97357acd8407"
    durable_delta=json.loads(gh(f"compare/{shared_claim_pin}...{durable_source_pin}"))
    assert durable_delta["ahead_by"]==29 and durable_delta["behind_by"]==0
    assert {f["filename"] for f in durable_delta["files"]}==set([".github/workflows/p1-shared-transport-boundary-proof.yml","diagnostics/kyoto_durable_market_reuse.py","diagnostics/kyoto_durable_original_checkpoint.py","diagnostics/kyoto_g06_all12_capture.py","diagnostics/kyoto_impl30_auxiliary_refresh.py","diagnostics/kyoto_impl39_aux_gap_recovery.py","diagnostics/kyoto_shared_capture_reservation.py","diagnostics/kyoto_shared_transport_lease.py","diagnostics/kyoto_shared_transport_opener.py","diagnostics/kyoto_turso_capture_claims.py","diagnostics/kyoto_weekend_capture.py","diagnostics/kyoto_weekend_remote_claim_runtime.py","tests/test_p1_durable_market_reuse.py","tests/test_p1_durable_original_checkpoint.py","tests/test_p1_lazy_sealing_deadline.py","tests/test_p1_shared_transport_lease.py","tests/test_p1_shared_transport_opener.py"])
    durable_run=json.loads(gh("actions/runs/47051175278"))
    assert durable_run["head_sha"]==durable_source_pin and durable_run["status"]=="completed" and durable_run["conclusion"]=="success"
    connection_source_pin="a2f765ce83c238558111bba94eea72e0fe232c46"
    connection_delta=json.loads(gh(f"compare/{durable_source_pin}...{connection_source_pin}"))
    assert connection_delta["ahead_by"]==15 and connection_delta["behind_by"]==0
    assert {f["filename"] for f in connection_delta["files"]}==set([".github/workflows/p1-shared-transport-boundary-proof.yml","diagnostics/jra_one_shot_market_capture.py","diagnostics/kyoto_durable_market_reuse.py","diagnostics/kyoto_durable_raw_journal.py","diagnostics/kyoto_g06_missing_market_retry.py","diagnostics/kyoto_p1_coordinator_readiness.py","diagnostics/kyoto_shared_transport_opener.py","diagnostics/kyoto_weekend_capture.py","tests/test_p1_production_connection.py"])
    connection_run=json.loads(gh("actions/runs/47061301696"))
    assert connection_run["head_sha"]==connection_source_pin and connection_run["status"]=="completed" and connection_run["conclusion"]=="success"
    recovery_source_pin="4d5eb3d044e26c0c615b3417ad1d01255d45c39c"
    recovery_delta=json.loads(gh(f"compare/{connection_source_pin}...{recovery_source_pin}"))
    assert recovery_delta["ahead_by"]==19 and recovery_delta["behind_by"]==0
    assert {f["filename"] for f in recovery_delta["files"]}==set([".github/workflows/p1-shared-transport-boundary-proof.yml","diagnostics/kyoto_durable_raw_journal.py","diagnostics/kyoto_g03_all_races.py","diagnostics/kyoto_g04_all_horse_profiles.py","diagnostics/kyoto_g05_official_track.py","diagnostics/kyoto_impl30_auxiliary_refresh.py","diagnostics/kyoto_p1_coordinator_readiness.py","diagnostics/kyoto_sp_all12_observed_capture.py","diagnostics/kyoto_sp_observed_source.py","diagnostics/kyoto_weekend_capture.py","diagnostics/kyoto_weekend_remote_claim_runtime.py","diagnostics/kyoto_weekend_sp_discovery.py","tests/test_kyoto_sp_all12_observed_capture.py","tests/test_p1_production_connection.py"])
    recovery_run=json.loads(gh("actions/runs/47244351714"))
    assert recovery_run["head_sha"]==recovery_source_pin and recovery_run["status"]=="completed" and recovery_run["conclusion"]=="success"
    postrace_pin="13c5eeb532b28e2c5f6a590d456196501e7b6720"
    postrace_delta=json.loads(gh(f"compare/{PIN}...{postrace_pin}"))
    assert postrace_delta["ahead_by"]==1 and postrace_delta["behind_by"]==0
    assert {f["filename"] for f in postrace_delta["files"]}=={
        "diagnostics/kyoto_impl30_postrace_day.py","diagnostics/kyoto_impl30_postrace_runtime.py",
        "diagnostics/kyoto_postrace_checkpoint.py","tests/test_kyoto_postrace_checkpoint.py",
        ".github/workflows/p1-postrace-checkpoint-proof.yml"}
    postrace_run=json.loads(gh("actions/runs/47029954349"))
    assert postrace_run["head_sha"]==postrace_pin and postrace_run["status"]=="completed" and postrace_run["conclusion"]=="success"
    complement_post="4a1bbad63efa3b44a2736d73ea70d871e3c3a5ca"
    complement_reader="3a769fb632ecfb6b2428bcfa30b56b3f506a142a"
    shared={"diagnostics/kyoto_impl30_postrace_replay.py","diagnostics/kyoto_meeting_postrace_union.py","diagnostics/kyoto_postrace_crossrun.py","tests/test_p1_postrace_crossrun.py"}
    changed=shared|{"diagnostics/kyoto_impl30_day_coverage.py"}
    for parent,head,runid,files in (
        (postrace_pin,complement_post,47045258539,changed|{"tests/test_kyoto_impl31_independent_track_union.py",".github/workflows/p1-postrace-crossrun-proof.yml"}),
        (hybrid_reader_pin,complement_reader,47045358891,changed|{"diagnostics/p1_crossrun_actual_proof.py",".github/workflows/p1-postrace-crossrun-handoff-proof.yml"})):
        delta=json.loads(gh(f"compare/{parent}...{head}"))
        assert delta["ahead_by"]==2 and delta["behind_by"]==0
        assert {f["filename"] for f in delta["files"]}==files
        run=json.loads(gh(f"actions/runs/{runid}"))
        assert run["head_sha"]==head and run["status"]=="completed" and run["conclusion"]=="success"
    for path in shared:
        assert json.loads(gh(f"contents/{path}?ref={complement_post}"))["sha"]==json.loads(gh(f"contents/{path}?ref={complement_reader}"))["sha"]
    import base64
    def coverage_code(pin):
        return base64.b64decode(json.loads(gh(f"contents/diagnostics/kyoto_impl30_day_coverage.py?ref={pin}"))["content"])
    for parent,head in ((postrace_pin,complement_post),(hybrid_reader_pin,complement_reader)):
        assert coverage_code(parent).split(b"def include_postrace",1)[0]==coverage_code(head).split(b"def include_postrace",1)[0]
    assert coverage_code(complement_post).split(b"def include_postrace",1)[1]==coverage_code(complement_reader).split(b"def include_postrace",1)[1]
    post_steps=live["jobs"]["postrace"]["steps"]
    capture=next(s for s in post_steps if s.get("name","").startswith("Capture postrace"))
    fallback=next(s for s in post_steps if s.get("name","").startswith("Recover latest authenticated postrace"))
    assert "--checkpoint-out postrace_checkpoint" in capture["run"] and "960 - 120 - elapsed" in capture["run"]
    assert fallback["if"]=="always()" and "--restore postrace_checkpoint --out postrace_sealed" in fallback["run"]
    assert post_steps.index(capture)<post_steps.index(fallback)
    assert all(post_steps.index(fallback)<post_steps.index(s) and s["with"]["path"]=="postrace_sealed/" for s in post_steps if s.get("uses")=="actions/upload-artifact@v4")
    for doc in (live,h,condition,final,workout):
        assert set(doc["on"])=={"workflow_dispatch"}
        assert doc["on"]["workflow_dispatch"]["inputs"]["race_day"]["type"]=="string"
        assert doc["permissions"]=={"contents":"read","actions":"read"}
        assert doc["concurrency"]["cancel-in-progress"]=="false"
        for name,job in doc["jobs"].items():
            assert "refs/heads/main" in job["if"] and "workflow_dispatch" in job["if"]
            assert job["env"]["COLLECTOR_SHA"]==(CONDITION_PIN if doc is condition else "8c5e76e1bc31e4de67e12ad7980e5e36421453ed" if doc is final else complement_reader if doc is h else recovery_source_pin if (doc is live and name in ("pc","sp","auxiliary")) else complement_post if doc is live and name=="postrace" else PIN)
            assert job["env"]["KYOTO_TARGET_DAY"]=="${{ inputs.race_day }}"
            assert any(s.get("with",{}).get("ref")=="${{ env.COLLECTOR_SHA }}" for s in job["steps"])
            assert any("require_meeting_day" in s.get("run","") for s in job["steps"])
    assert set(workout["jobs"])=={"source-only"}
    assert workout["concurrency"]["group"]!=live["concurrency"]["group"]
    assert all(workout["jobs"]["source-only"]["env"][k]=="NO" for k in ("KYOTO_WEEKEND_HTTP_APPROVED","KYOTO_AUX_HTTP_APPROVED","KYOTO_POSTRACE_HTTP_APPROVED","KYOTO_FINAL_ODDS_HTTP_APPROVED"))
    assert set(final["jobs"])=={"final-market"}
    assert final["concurrency"]["group"]==live["concurrency"]["group"]
    assert set(condition["jobs"])=={"cushion","moisture"}
    assert condition["concurrency"]["group"]!=live["concurrency"]["group"]
    assert condition["concurrency"]["group"]!=workout["concurrency"]["group"]
    assert "kyoto-condition-source-" in condition["concurrency"]["group"]
    assert "needs" not in condition["jobs"]["moisture"]
    assert condition["jobs"]["cushion"]["needs"]=="moisture" and "always()" in condition["jobs"]["cushion"]["if"]
    for lane,other in (("moisture","cushion"),("cushion","moisture")):
        env=condition["jobs"][lane]["env"]
        assert all(env[k]=="NO" for k in ("KYOTO_WEEKEND_HTTP_APPROVED","KYOTO_AUX_HTTP_APPROVED","KYOTO_POSTRACE_HTTP_APPROVED","KYOTO_FINAL_ODDS_HTTP_APPROVED"))
        assert env["KYOTO_"+lane.upper()+"_HTTP_APPROVED"]=="YES"
        assert env["KYOTO_"+other.upper()+"_HTTP_APPROVED"]=="NO"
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
def actual_market_planning():
    """Measure local archived-original replay, not provider transport."""
    from diagnostics.kyoto_weekend_day21_artifact_triage import assess_lane
    from diagnostics.kyoto_impl31_sp_gap_plan import plan_from_pc
    refs=[
        (46205662799,15288175085,"43b70abc77543b28eeecfb67758b314db92dd123930e744783647afb6997954f","2026-11-29T00:24:33+00:00"),
        (46218138450,15293191028,"43639b09126e5b41dbd5dc570960d549719bc71c7324a48b87808e6fae0691b6","2026-11-29T03:00:36+00:00"),
    ]
    rows=[]
    for rid,aid,expected,at in refs:
        meta=json.loads(gh(f"actions/artifacts/{aid}"))
        assert meta["id"]==aid and meta["workflow_run"]["id"]==rid and meta["expired"] is False
        assert meta["name"]==f"kyoto-pc-{rid}-{DAY}" and meta["digest"]=="sha256:"+expected
        raw=gh(f"actions/artifacts/{aid}/zip")
        assert sha(raw)==expected
        with tempfile.TemporaryDirectory() as td:
            root=Path(td)
            with zipfile.ZipFile(io.BytesIO(raw)) as z:
                assert set(z.namelist())=={"manifest.json","originals.tar.gz.aesgcm"}
                z.extractall(root)
            with patch("socket.socket.connect",side_effect=deny),patch("socket.create_connection",side_effect=deny):
                start=time.perf_counter()
                full=assess_lane(root,day=DAY,channel="PC",key=KEY,repo=REPO,run_id=str(rid))
                full_ms=round(1000*(time.perf_counter()-start),2)
                start=time.perf_counter()
                fast=assess_lane(root,day=DAY,channel="PC",key=KEY,repo=REPO,run_id=str(rid),planning_only=True)
                fast_ms=round(1000*(time.perf_counter()-start),2)
            assert full["ciphertext_authenticated"] and full["source_original_sha_utc_checked"],full.get("state")
            assert fast["ciphertext_authenticated"] and fast["source_original_sha_utc_checked"],fast.get("state")
            a=full["day_coverage_slot"]["races"];b=fast["market_planning_slot"]["races"]
            assert set(a)==set(b) and a
            for n in a:
                for k in ("start_utc","racecard","markets","paired_same_slot","roster_digest","named_roster_digest"):
                    assert a[n].get(k)==b[n].get(k),(rid,n,k)
            instant=datetime.fromisoformat(at)
            plan=plan_from_pc(fast,DAY,rid,instant);reference=plan_from_pc(full,DAY,rid,instant)
            assert plan==reference and plan is not None
            assert sorted(plan["race_order"])==list(range(1,13)) and plan["official_market_success_claimed"] is False
            rows.append({"run_id":rid,"artifact_id":aid,"racecards":len(a),"paired":sum(x.get("paired_same_slot") is True for x in a.values()),"full_replay_ms":full_ms,"market_plan_replay_ms":fast_ms,"race_order":plan["race_order"],"same_market_and_roster_proofs":True,"source_http_requests":0})
    return {"scope":"TWO_AUTHENTICATED_ACTUAL_PC_ARCHIVES_LOCAL_REPLAY_ONLY","rows":rows,"live_capture_improvement_proved":False}
def reuse_prior():
    """Reuse the exact already successful integrated proof, not a new full replay."""
    aid=15319048887;rid=46284947918
    approved="16ab3f7bbd416196d69cda80f917b3f0a13f1c4f"
    expected="e87b661b5d53314650b54df41a41acbe138e77167e3deba2e75eff560f02b1aa"
    run=json.loads(gh(f"actions/runs/{rid}"))
    assert run["head_sha"]==approved and run["status"]=="completed" and run["conclusion"]=="success"
    meta=json.loads(gh(f"actions/artifacts/{aid}"));blob=gh(f"actions/artifacts/{aid}/zip")
    assert meta["workflow_run"]["id"]==rid and meta["digest"]=="sha256:"+expected and sha(blob)==expected
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        assert z.namelist()==["summary.json"]
        prior=json.loads(z.read("summary.json"))
    assert prior["collector"]=="a515ee9e9a85143a3d18cb151dbb0665684f8e94"
    assert prior["source_network_requests"]==0 and prior["full_data_acquisition_certified"] is False
    assert len(prior["market_planning"]["rows"])==2
    assert all(x["same_market_and_roster_proofs"] for x in prior["market_planning"]["rows"])
    return prior,{"run_id":rid,"artifact_id":aid,"archive_sha256":expected,"approved_head":approved,"scope":"REUSED_PRIOR_INTEGRATED_PROOF_NOT_NEW_REPLAY"}

def original_archive(root,rid,aid,expected,lane):
    meta=json.loads(gh(f"actions/artifacts/{aid}"))
    assert meta["id"]==aid and meta["workflow_run"]["id"]==rid and meta["expired"] is False
    assert meta["name"]==f"kyoto-{lane}-{rid}-{DAY}" and meta["digest"]=="sha256:"+expected
    blob=gh(f"actions/artifacts/{aid}/zip");assert sha(blob)==expected
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        assert set(z.namelist())=={"manifest.json","originals.tar.gz.aesgcm"}
        z.extractall(root)
def incremental(prior):
    """Exercise only the newly changed original-bound checkpoint/bridge paths."""
    from diagnostics.kyoto_weekend_day21_artifact_triage import assess_lane
    from diagnostics.kyoto_impl31_sp_gap_plan import plan_from_pc
    from diagnostics.kyoto_nov15_encrypted_evidence import decrypt_evidence
    from diagnostics.kyoto_g06_sp_bridge import anchors
    refs={46205662799:(15288175085,"43b70abc77543b28eeecfb67758b314db92dd123930e744783647afb6997954f","2026-11-29T00:24:33+00:00"),
        46218138450:(15293191028,"43639b09126e5b41dbd5dc570960d549719bc71c7324a48b87808e6fae0691b6","2026-11-29T03:00:36+00:00")}
    records=[]
    for old in prior["market_planning"]["rows"]:
        rid=old["run_id"];aid,expected,at=refs[rid];instant=datetime.fromisoformat(at)
        with tempfile.TemporaryDirectory() as td:
            root=Path(td);original_archive(root,rid,aid,expected,"pc")
            checkpoints=[];started=time.perf_counter()
            def remember(v):checkpoints.append((v,round(1000*(time.perf_counter()-started),2)))
            with patch("socket.socket.connect",side_effect=deny),patch("socket.create_connection",side_effect=deny):
                fast=assess_lane(root,day=DAY,channel="PC",key=KEY,repo=REPO,run_id=str(rid),planning_only=True,planning_checkpoint=remember)
            assert len(checkpoints)==1
            early,early_ms=checkpoints[0]
            assert early["ciphertext_authenticated"] and early["source_original_sha_utc_checked"]
            assert early["market_planning_slot"]["market_replay_complete"] is False
            plan=plan_from_pc(early,DAY,rid,instant);final=plan_from_pc(fast,DAY,rid,instant)
            assert plan is not None and plan["targets"]=={} and plan["official_market_success_claimed"] is False
            assert sorted(plan["race_order"])==list(range(1,13))
            assert final is not None and final["race_order"]==old["race_order"]
            a=early["market_planning_slot"]["races"];b=fast["market_planning_slot"]["races"]
            assert set(a)==set(b) and len(a)==old["racecards"]
            assert sum(x.get("paired_same_slot") is True for x in b.values())==old["paired"]
            for n in a:
                for k in ("start_utc","racecard","roster_digest","named_roster_digest"):
                    assert a[n][k]==b[n][k],(rid,n,k)
            records.append({"run_id":rid,"artifact_id":aid,"verified_race_starts":len(a),"early_checkpoint_ms":early_ms,
                "full_plan_ms":round(1000*(time.perf_counter()-started),2),"prior_final_order_reproduced":True,"partial_market_claim":False})
    rid=46205662799;aid=15288085488
    with tempfile.TemporaryDirectory() as td:
        root=Path(td);cipher=root/"cipher";cipher.mkdir();raw=root/"raw"
        original_archive(cipher,rid,aid,"df34b15f1272f0b1ab5fd37daabab2c01fc73919fe4be87ec67d6912fc7ef3d7","sp")
        with patch("socket.socket.connect",side_effect=deny),patch("socket.create_connection",side_effect=deny):
            decrypt_evidence(cipher,raw,key_hex=KEY,repo=REPO,run_id=rid,day=DAY)
            state,found=anchors(raw,DAY,datetime.fromisoformat("2026-11-29T08:00:00+00:00"))
        assert state=="DISCOVERY_ORIGINALS_REPLAYED",state
        assert set(found)==set(range(1,13)),sorted(found)
        assert all(x["state"]=="VERIFIED_OBSERVED_SP_ANCHOR" for x in found.values())
    return {"pc_checkpoints":records,"sp_archive":{"run_id":rid,"artifact_id":aid,"unique_race_anchors":len(found),"original_replay":True},"source_network_requests":0,"live_capture_improvement_proved":False}
def reuse_e50():
    aid=15330964997;rid=46315060806;expected="9660ca4d768a94a171821558458ab90b8f9f6fc084131c69d50b2da7f29d7a1f"
    approved="90cb1bbff6ad78268c79078e02589895bf7ceefd"
    run=json.loads(gh(f"actions/runs/{rid}"))
    assert run["head_sha"]==approved and run["status"]=="completed" and run["conclusion"]=="success"
    meta=json.loads(gh(f"actions/artifacts/{aid}"));blob=gh(f"actions/artifacts/{aid}/zip")
    assert meta["workflow_run"]["id"]==rid and meta["digest"]=="sha256:"+expected and sha(blob)==expected
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        assert z.namelist()==["summary.json"]
        prior=json.loads(z.read("summary.json"))
    assert prior["collector"]=="fb681ccdfc152c0884c0a30afc2142fb544ace48"
    assert prior["source_network_requests"]==0 and prior["full_data_acquisition_certified"] is False
    assert prior["incremental"]["sp_archive"]["unique_race_anchors"]==12
    assert len(prior["incremental"]["pc_checkpoints"])==2
    return {"run_id":rid,"artifact_id":aid,"archive_sha256":expected,"approved_head":approved,"scope":"REUSED_APPROVED_INTEGRATED_PROOF"}
def current_union():
    """New union only: authenticated same-run PC/SP and historical moisture."""
    from diagnostics.kyoto_nov15_encrypted_evidence import decrypt_evidence
    from diagnostics.kyoto_impl30_day_coverage import extract_slot,combine,digest
    from diagnostics.kyoto_weekend_postflight import check_originals
    from diagnostics.kyoto_impl31_sp_saved_roster_audit import assess_checked
    from diagnostics.kyoto_impl39_sp_market_union import assess,context
    from diagnostics.kyoto_meeting_condition_union import read,combine as conditions
    rid=46218138450
    with tempfile.TemporaryDirectory() as td:
        root=Path(td)
        for lane,aid,expected in (("pc",15293191028,"43639b09126e5b41dbd5dc570960d549719bc71c7324a48b87808e6fae0691b6"),("sp",15292758159,"49de026887b88b582665f80f8b2c3c0729a7a343ace78c8a8831d4d1471dac0b")):
            cipher=root/(lane+"-cipher");cipher.mkdir()
            original_archive(cipher,rid,aid,expected,lane)
            decrypt_evidence(cipher,root/lane,key_hex=KEY,repo=REPO,run_id=rid,day=DAY)
        with patch("socket.socket.connect",side_effect=deny),patch("socket.create_connection",side_effect=deny):
            pc=extract_slot(root/"pc",DAY,rid,market_planning_only=True)
            post=check_originals(root/"sp",day=DAY,channel="SP")
            assert post["state"]!="SP_PROVENANCE_REJECTED"
            sp=assess(root/"sp",DAY,rid,post,assess_checked(root/"sp",DAY,post),context([pc],DAY))
            pc_only=combine(DAY,[pc]);both=combine(DAY,[pc],sp_slots=[sp])
            assert both==combine(DAY,[pc],sp_slots=[sp])
            assert pc_only["totals"]["paired_same_slot_races"]==6
            inventory=[]
            for n,row in both["races"].items():
                for pair in row.get("same_slot_market_pairs",[]):
                    assert pair["run_id"]==str(rid) and pair["simultaneous_snapshot_asserted"] is False and pair["prediction_ready"] is False
                    for family,proof in pair["markets"].items():
                        assert proof in [s.get("races",{}).get(n,{}).get("markets",{}).get(family) for s in (pc,sp)]
                    assert pair["markets"]["quinella"]["cancelled_horses"]==pair["markets"]["bracket_quinella"]["cancelled_horses"]
                    inventory.append({"race":int(n),"mixed_channel":pair["mixed_channel"],"capture_span_seconds":pair["capture_span_seconds"]})
            assert both["prediction_ready"] is False
        moisture_run=46231227851;moisture_aid=15298355971
        cipher=root/"moisture-cipher";cipher.mkdir()
        original_archive(cipher,moisture_run,moisture_aid,"d56418405594ff9ca771b26b61abdbfbbeab6b25441929f377bd4913bbf8cf3d","moisture-research")
        decrypt_evidence(cipher,root/"moisture",key_hex=KEY,repo=REPO,run_id=moisture_run,day=DAY)
        with patch("socket.socket.connect",side_effect=deny),patch("socket.create_connection",side_effect=deny):
            obs=read("moisture",root/"moisture",DAY)
            assert obs["source_sha256"]=="ad462a714b8602f1ff504ea8a3f01ff564385c9c2f2adaad06c7371c1eb99a7e"
            c=conditions(DAY,both,[{"run_id":moisture_run,"artifact_id":moisture_aid,"lane":"moisture","observation":obs,"source_kind":"HISTORICAL_RESEARCH"}])
        assert c["observations"] and not any(c["prestart_counts"].values())
        return {"pc_run":rid,"pc_artifact_id":15293191028,"sp_artifact_id":15292758159,
            "pc_only_market_counts":{m:pc_only["totals"][m] for m in ("quinella","bracket_quinella","paired_same_slot_races")},
            "combined_market_counts":{m:both["totals"][m] for m in ("quinella","bracket_quinella","paired_same_slot_races")},
            "same_slot_original_pairs":inventory,"historical_moisture_observations":len(c["observations"]),
            "historical_moisture_prestart_credit":0,"moisture_artifact_id":moisture_aid,"source_network_requests":0,
            "live_capture_improvement_proved":False}
def reuse_e51():
    aid=15332175771;rid=46315603288
    expected="109161cf403c980384d46f2a189561cbaf03be0c47e95ce5335b67981ebee0c6"
    approved="dc31923552d197bf7a6970cd06cc79b581633b7f"
    run=json.loads(gh(f"actions/runs/{rid}"))
    assert run["head_sha"]==approved and run["status"]=="completed" and run["conclusion"]=="success"
    meta=json.loads(gh(f"actions/artifacts/{aid}"));blob=gh(f"actions/artifacts/{aid}/zip")
    assert meta["workflow_run"]["id"]==rid and meta["digest"]=="sha256:"+expected and sha(blob)==expected
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        assert z.namelist()==["summary.json"]
        prior=json.loads(z.read("summary.json"))
    assert prior["collector"]=="0f770f02adf5f33f58dda5bde30159a2194adfb6"
    assert prior["source_network_requests"]==0 and prior["full_data_acquisition_certified"] is False
    assert prior["incremental"]["combined_market_counts"]=={"quinella":7,"bracket_quinella":6,"paired_same_slot_races":6}
    assert prior["incremental"]["historical_moisture_observations"]==4 and prior["incremental"]["historical_moisture_prestart_credit"]==0
    return {"run_id":rid,"artifact_id":aid,"archive_sha256":expected,"approved_head":approved,"scope":"REUSED_APPROVED_INTEGRATED_PROOF"}
def postrace_reader():
    """Only re-open actual saved pages through the changed legacy/new seed reader."""
    from diagnostics.kyoto_nov15_encrypted_evidence import decrypt_evidence
    from diagnostics.kyoto_impl30_postrace_replay import reopen_navigation
    from diagnostics.kyoto_impl30_postrace_runtime import retain_role_seeds
    rid=46250366576;aid=15306080815
    with tempfile.TemporaryDirectory() as t:
        root=Path(t);cipher=root/"cipher";cipher.mkdir();raw=root/"raw"
        original_archive(cipher,rid,aid,"647accb928afa18890b86cf1933b73cf4d337f589a12dc80aab5691163fbe247","postrace")
        decrypt_evidence(cipher,raw,key_hex=KEY,repo=REPO,run_id=rid,day=DAY)
        with patch("socket.socket.connect",side_effect=deny),patch("socket.create_connection",side_effect=deny):
            pages,_,missing=reopen_navigation(raw,DAY)
            only,_,_=reopen_navigation(raw,DAY,only_results=True)
            receipt=json.loads((raw/"receipt.json").read_text())
            roles={};retain_role_seeds(roles,(raw/"postrace_seed.html").read_bytes(),receipt.get("seed_origin","https://jra.jp"))
        assert not missing,missing
        assert set(pages)=={"results_menu.html","results_meeting.html","payout_menu.html","payout_meeting.html"}|{f"r{n:02d}_result.html" for n in range(1,13)}
        assert set(only)==set(pages)-{"payout_menu.html","payout_meeting.html"}
        assert set(roles)=={"results","payout"}
        for name,item in pages.items():
            original,meta=item
            assert sha(original)==meta["sha256"] and len(original)==meta["bytes"]
            if name in only:assert only[name]==item
        return {"run_id":rid,"artifact_id":aid,"legacy_original_pages":len(pages),
            "result_pages":12,"payout_meeting_pages":1,"independently_observed_seed_roles":sorted(roles),
            "result_only_pages":len(only),"legacy_compatibility":True,
            "source_network_requests":0,"new_actual_coverage_credit":0,"settlement_authorized":False}
def reuse_e52():
    aid=15331647659;rid=46316077767
    expected="82aaaa55ddc99eb658ba03ff484af11b883007943ae64928d7724c721ac476df"
    approved="68f24ffb0e2699ff922dc60a330c18c1df222179"
    run=json.loads(gh(f"actions/runs/{rid}"))
    assert run["head_sha"]==approved and run["status"]=="completed" and run["conclusion"]=="success"
    meta=json.loads(gh(f"actions/artifacts/{aid}"));blob=gh(f"actions/artifacts/{aid}/zip")
    assert meta["workflow_run"]["id"]==rid and meta["digest"]=="sha256:"+expected and sha(blob)==expected
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        assert z.namelist()==["summary.json"]
        prior=json.loads(z.read("summary.json"))
    assert prior["collector"]=="b14fe715b69a13ac506676602a6241b09d43457e"
    assert prior["source_network_requests"]==0 and prior["full_data_acquisition_certified"] is False
    assert prior["incremental"]["legacy_original_pages"]==16
    return {"run_id":rid,"artifact_id":aid,"archive_sha256":expected,"approved_head":approved,"scope":"REUSED_APPROVED_INTEGRATED_PROOF"}
def progressive_handoff():
    """Real authenticated original replay under deliberately interrupted inventory."""
    refs=[
        (46218138450,"pc",15293191028,"43639b09126e5b41dbd5dc570960d549719bc71c7324a48b87808e6fae0691b6"),
        (46218138450,"sp",15292758159,"49de026887b88b582665f80f8b2c3c0729a7a343ace78c8a8831d4d1471dac0b"),
        (46231227851,"moisture-research",15298355971,"d56418405594ff9ca771b26b61abdbfbbeab6b25441929f377bd4913bbf8cf3d"),
    ]
    arts=[];by_name={};events=[];clock=[0]
    for rid,lane,aid,expected in refs:
        m=json.loads(gh(f"actions/artifacts/{aid}"))
        name=f"kyoto-{lane}-{rid}-{DAY}"
        assert m["id"]==aid and m["name"]==name and m["workflow_run"]["id"]==rid and m["expired"] is False and m["digest"]=="sha256:"+expected
        arts.append(m);by_name[name]=(rid,lane,aid,expected)
    def api(endpoint):
        if endpoint.endswith("&page=1"):
            events.append("page1")
            return {"total_count":101,"artifacts":arts+[{"name":"unrelated"}]*97}
        if endpoint.endswith("&page=2"):
            events.append("page2")
            clock[0]=601
            raise TimeoutError("deliberately interrupted later inventory")
        prefix=f"repos/{REPO}/"
        assert endpoint.startswith(prefix+"actions/runs/")
        return json.loads(gh(endpoint[len(prefix):]))
    def download(rid,name,target):
        wanted,lane,aid,expected=by_name[name]
        assert rid==wanted
        original_archive(target,rid,aid,expected,lane)
        events.append(lane)
    with patch("socket.socket.connect",side_effect=deny),patch("socket.create_connection",side_effect=deny):
        report=gather(DAY,repo=REPO,key=KEY,api=api,download=download,clock=lambda:clock[0],deadline=600)
    assert events==["page1","pc","moisture-research","sp","page2"],events
    assert not report["github_run_listing_complete"] and not report["all_run_metadata_screened"]
    assert len(report["archive_receipts"])==3,report["archive_errors"]
    assert any(e["stage"]=="ARTIFACT_INDEX" for e in report["archive_errors"])
    t=report["day_source_coverage"]["totals"]
    counts={m:t[m] for m in ("quinella","bracket_quinella","paired_same_slot_races")}
    assert counts=={"quinella":7,"bracket_quinella":6,"paired_same_slot_races":6},counts
    conditions=report["condition_union"]
    assert len(conditions["observations"])==4 and not any(conditions["prestart_counts"].values())
    doc=make(report,repo=REPO,run_id=os.environ["GITHUB_RUN_ID"],collector_sha=PIN,key=KEY)
    mode=accept(doc,report,repo=REPO,run_id=os.environ["GITHUB_RUN_ID"],collector_sha=PIN,key=KEY)
    assert mode=="MARKET_OR_ROSTER_RECOVERY"
    return {"authenticated_archives":len(report["archive_receipts"]),"archive_ids":[a[2] for a in refs],
        "market_counts":counts,"historical_condition_fields":4,"historical_prestart_credit":0,
        "later_inventory_interrupted":True,"originals_replayed_before_later_page":True,"signed_next_meeting_mode":mode,
        "source_network_requests":0,"new_actual_coverage_credit":0}
def reuse_e53():
    """Reuse the exact approved progressive handoff proof without reopening source originals."""
    aid=15332048355;rid=46316549994
    expected="371cd97fb79b7227420b793c80cc853d094cb14235e0a7d27bb342f0267bf4c3"
    approved="30a147daa4cfecea4e3b7bf0b128bc35c5fb87c3"
    run=json.loads(gh(f"actions/runs/{rid}"))
    assert run["head_sha"]==approved and run["status"]=="completed" and run["conclusion"]=="success"
    meta=json.loads(gh(f"actions/artifacts/{aid}"));blob=gh(f"actions/artifacts/{aid}/zip")
    assert meta["workflow_run"]["id"]==rid and meta["digest"]=="sha256:"+expected and sha(blob)==expected
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        assert z.namelist()==["summary.json"]
        prior=json.loads(z.read("summary.json"))
    assert prior["collector"]=="4ba3b7116454f0eb1b75a5a243c90cfbce6e31b0"
    assert prior["source_network_requests"]==0 and prior["full_data_acquisition_certified"] is False
    evidence=prior["incremental"]
    assert evidence["authenticated_archives"]==3 and evidence["later_inventory_interrupted"] is True
    assert evidence["market_counts"]=={"quinella":7,"bracket_quinella":6,"paired_same_slot_races":6}
    assert evidence["historical_prestart_credit"]==0 and evidence["signed_next_meeting_mode"]=="MARKET_OR_ROSTER_RECOVERY"
    return {"run_id":rid,"artifact_id":aid,"archive_sha256":expected,"approved_head":approved,"scope":"REUSED_APPROVED_INTEGRATED_PROOF"}
def targeted_policy_route():
    """Verify the newly changed consumer/producer connection and exact test receipt."""
    import inspect
    from diagnostics.kyoto_impl30_nextday_adaptation import recover_signed_history,budgets
    from diagnostics.kyoto_weekend_capture import capture
    h=read_workflow("kyoto-meeting-handoff.yml")
    assert "kyoto-handoff:{0}:{1}" in h["run-name"] and "kyoto-handoff:{0}" in h["run-name"]
    job=h["jobs"]["handoff"]
    assert any("kyoto-handoff-" in s.get("with",{}).get("name","") for s in job["steps"])
    consumer=inspect.getsource(capture);reader=inspect.getsource(recover_signed_history)
    assert "recover(day,repo=" in consumer and "budgets(policy)" in consumer
    assert "actions/workflows/{workflow}/runs?" in reader and "actions/runs/{rid}/artifacts?" in reader
    assert reader.index("actions/workflows/{workflow}/runs?")<reader.index("actions/artifacts?per_page=100")
    assert budgets("MARKET_OR_ROSTER_RECOVERY")== (720,360)
    candidate_run=46318544302
    run=json.loads(gh(f"actions/runs/{candidate_run}"))
    assert run["head_sha"]==PIN and run["status"]=="completed" and run["conclusion"]=="success"
    # Query the actual GitHub metadata endpoint; an outage is not acquisition veto.
    # A successful empty index is NOT a proof that a previous policy exists.
    result={"candidate_run_id":candidate_run,"candidate_tests":36,"consumer_producer_connection":True,
            "source_network_requests":0,"new_actual_coverage_credit":0,"actual_policy_adoption_proved":False}
    try:
        index=json.loads(gh("actions/workflows/kyoto-meeting-handoff.yml/runs?branch=main&event=workflow_dispatch&per_page=100&page=1"))
        if not isinstance(index.get("workflow_runs"),list) or type(index.get("total_count")) is not int:
            raise ValueError("handoff_index_shape")
        result["dedicated_metadata_available"]=True
        result["dedicated_run_count"]=index["total_count"]
    except Exception as exc:
        result["dedicated_metadata_available"]=False
        result["metadata_error_class"]=type(exc).__name__
    return result
def reuse_e55():
    """Reuse the approved targeted policy proof, without repeating prior research."""
    aid=15332813152;rid=46318668403
    expected="a6058317822154fa1643d2e611ced1c4e122db0d02ae7f4160b7198e801bd7f3"
    approved="f31b81af1e69dae73b16f72a55759e23722888d8"
    run=json.loads(gh(f"actions/runs/{rid}"))
    assert run["head_sha"]==approved and run["status"]=="completed" and run["conclusion"]=="success"
    meta=json.loads(gh(f"actions/artifacts/{aid}"));blob=gh(f"actions/artifacts/{aid}/zip")
    assert meta["workflow_run"]["id"]==rid and meta["digest"]=="sha256:"+expected and sha(blob)==expected
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        assert z.namelist()==["summary.json"]
        prior=json.loads(z.read("summary.json"))
    assert prior["collector"]=="1e22d965de2111e06c2c6ebd73cea1bcb0e8f7ed"
    assert prior["source_network_requests"]==0 and prior["full_data_acquisition_certified"] is False
    assert prior["incremental"]["consumer_producer_connection"] is True
    assert prior["incremental"]["candidate_tests"]==36
    return {"run_id":rid,"artifact_id":aid,"archive_sha256":expected,"approved_head":approved,"scope":"REUSED_APPROVED_INTEGRATED_PROOF"}

def progressive_postrace():
    """Exercise only changed archive traversal, using actual preserved original bytes."""
    from diagnostics import kyoto_final_odds_runtime as final
    candidate_run=46318928532
    run=json.loads(gh(f"actions/runs/{candidate_run}"))
    assert run["head_sha"]==PIN and run["status"]=="completed" and run["conclusion"]=="success"
    parent=46250366576;market=46250567518
    refs={parent:(15306080815,"647accb928afa18890b86cf1933b73cf4d337f589a12dc80aab5691163fbe247",final.PARENT),
          market:(15305334277,"5fe0d358c010ceb6f4e3d927cc4222330ad7ec5a631389a896bea74114e62a6b",final.WORKFLOW)}
    runs={};items={};events=[]
    for rid,(aid,expected,workflow) in refs.items():
        run=json.loads(gh(f"actions/runs/{rid}"));final.run_identity(run,rid,DAY,workflow)
        meta=json.loads(gh(f"actions/artifacts/{aid}"))
        assert meta["id"]==aid and meta["workflow_run"]["id"]==rid and meta["expired"] is False
        assert meta["digest"]=="sha256:"+expected
        runs[rid]=run;items[rid]=meta
    def get(path):
        if path.startswith("actions/workflows/"):
            filename=path.split("/")[2]
            matches=[r for r in runs.values() if final.workflow_of(r)==filename]
            if not matches:return {"total_count":0,"workflow_runs":[]}
            if "&page=2" in path:
                events.append("late:"+filename);raise TimeoutError("simulated later index failure")
            events.append("index:"+filename)
            return {"total_count":101,"workflow_runs":matches+[{}]*99}
        if path.startswith("actions/runs/"):
            rid=int(path.split("/")[2])
            if "/artifacts?" in path:return {"total_count":1,"artifacts":[items[rid]]}
            return runs[rid]
        raise ValueError("unexpected scoped path")
    def fetch(aid):
        rid=next(r for r,v in refs.items() if v[0]==aid)
        raw=gh(f"actions/artifacts/{aid}/zip")
        assert sha(raw)==refs[rid][1]
        events.append("open:"+str(rid));return raw
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp);opened=[]
        with patch("socket.socket.connect",side_effect=deny),patch("socket.create_connection",side_effect=deny):
            selected,seeds,pe=final.parent_results(root,DAY,parent,KEY,get=get,fetch_zip=fetch,opened=opened)
            markets,fe=final.previous_markets(root,DAY,"0",KEY,selected,seeds,get=get,fetch_zip=fetch)
        assert len(selected)==12 and len(opened)==1,(len(selected),pe)
        counts={m:sum(k[1]==m for k in markets) for m in final.MARKETS}
        assert counts=={"quinella":12,"bracket_quinella":11},(counts,fe)
        assert events.index("open:"+str(parent))<events.index("index:"+final.PARENT)
        assert events.index("open:"+str(market))<events.index("late:"+final.WORKFLOW)
        assert pe and fe
    return {"candidate_run_id":candidate_run,"candidate_tests":28,"result_archive":refs[parent][0],
        "final_archive":refs[market][0],"actual_result_seed_races":len(selected),"actual_historical_market_counts":counts,
        "later_index_failure_simulated":True,"early_originals_retained":True,"history_complete":False,
        "source_network_requests":0,"new_actual_coverage_credit":0,"settlement_authorized":False}
def reuse_e56():
    aid=15333490752;rid=46319010716
    expected="9063049c8791ef37bd05162d0e863e8c63a5291eaf1ddb078036a9ca5e8ef23a"
    approved="e016feb4b9dbff875fc14d87237856584e00aa89"
    run=json.loads(gh(f"actions/runs/{rid}"))
    assert run["head_sha"]==approved and run["status"]=="completed" and run["conclusion"]=="success"
    meta=json.loads(gh(f"actions/artifacts/{aid}"));blob=gh(f"actions/artifacts/{aid}/zip")
    assert meta["workflow_run"]["id"]==rid and meta["digest"]=="sha256:"+expected and sha(blob)==expected
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        assert z.namelist()==["summary.json"]
        prior=json.loads(z.read("summary.json"))
    assert prior["collector"]=="ac2151aa0469a04022b19dc54aea930e331578be" and prior["source_network_requests"]==0
    assert prior["incremental"]["actual_historical_market_counts"]=={"quinella":12,"bracket_quinella":11}
    assert prior["incremental"]["early_originals_retained"] is True and prior["full_data_acquisition_certified"] is False
    return {"run_id":rid,"artifact_id":aid,"archive_sha256":expected,"approved_head":approved,"scope":"REUSED_APPROVED_INTEGRATED_PROOF"}

def market_family_priority():
    from datetime import datetime
    from diagnostics.kyoto_nov15_encrypted_evidence import decrypt_evidence
    from diagnostics.kyoto_weekend_day21_artifact_triage import assess_lane
    from diagnostics.kyoto_impl31_sp_gap_plan import plan_from_pc,utc
    from diagnostics.kyoto_weekend_postflight import check_originals
    from diagnostics.kyoto_impl31_sp_saved_roster_audit import assess_checked
    from diagnostics.kyoto_impl39_sp_market_union import assess,context
    import inspect
    from diagnostics.kyoto_weekend_capture import capture
    from diagnostics.kyoto_sp_all12_observed_capture import capture_all
    from diagnostics.kyoto_sp_observed_source import capture_verified_sp_seed
    candidate_run=46320240732
    run=json.loads(gh(f"actions/runs/{candidate_run}"))
    assert run["head_sha"]==PIN and run["status"]=="completed" and run["conclusion"]=="success"
    assert "market_order_by_race" in inspect.getsource(capture)
    assert "market_order" in inspect.getsource(capture_all) and "market_order=market_order" in inspect.getsource(capture_verified_sp_seed)
    rid=46218138450
    with tempfile.TemporaryDirectory() as td:
        root=Path(td)
        for lane,aid,expected in (("pc",15293191028,"43639b09126e5b41dbd5dc570960d549719bc71c7324a48b87808e6fae0691b6"),("sp",15292758159,"49de026887b88b582665f80f8b2c3c0729a7a343ace78c8a8831d4d1471dac0b")):
            cipher=root/(lane+"-cipher");cipher.mkdir()
            original_archive(cipher,rid,aid,expected,lane)
        with patch("socket.socket.connect",side_effect=deny),patch("socket.create_connection",side_effect=deny):
            pc=assess_lane(root/"pc-cipher",day=DAY,channel="PC",key=KEY,repo=REPO,run_id=str(rid),planning_only=True)
            assert pc["ciphertext_authenticated"] and pc["source_original_sha_utc_checked"]
            slot=pc["market_planning_slot"]
            stamps=[utc(row["racecard"]["utc"]) for row in slot["races"].values()]
            stamps.extend(utc(m["utc"]) for row in slot["races"].values() for m in row.get("markets",{}).values())
            now=max(stamps)
            p=plan_from_pc(pc,DAY,rid,now)
            assert p is not None and sorted(p["race_order"])==list(range(1,13))
            orders=p.get("market_order_by_race",{})
            candidates=[n for n,row in slot["races"].items() if now<utc(row["start_utc"]) and set(row.get("markets",{}))=={"quinella"}]
            assert candidates and set(orders)==set(candidates),(candidates,orders)
            assert all(o==["bracket_quinella","quinella"] for o in orders.values())
            decrypt_evidence(root/"sp-cipher",root/"sp",key_hex=KEY,repo=REPO,run_id=str(rid),day=DAY)
            before=check_originals(root/"sp",day=DAY,channel="SP")
            options=[n for n,row in before["sp_race_integrity"].items() if row.get("racecard_verified_bytes") and row.get("both_market_originals_verified_bytes")]
            assert options, "no actual SP sibling sample"
            n=options[0];prefix=f"r{int(n):02d}_"
            copied=root/"sp"/(prefix+"official_sp_bracket_quinella_odds.html")
            original=copied.read_bytes()
            # Destructive check on a temporary decrypted copy, never on the stored archive.
            copied.write_bytes(original+b"simulated_corruption")
            after=check_originals(root/"sp",day=DAY,channel="SP")
            valid_names={r["filename"] for r in after["source_rows"]}
            assert after["sp_race_integrity"][n]["state"]=="DIGEST_UTC_PARTIAL"
            assert not after["sp_race_integrity"][n]["both_market_originals_verified_bytes"]
            assert prefix+"official_sp_racecard.html" in valid_names
            assert prefix+"official_sp_quinella_odds.html" in valid_names
            assert copied.name not in valid_names and after["source_verified"] is False
            for other,row in before["sp_race_integrity"].items():
                if other!=n:assert after["sp_race_integrity"][other]==row
            copied.write_bytes(original)
            assert before==check_originals(root/"sp",day=DAY,channel="SP")
    return {"candidate_run_id":candidate_run,"candidate_tests":69,"actual_pc_archive":15293191028,
        "actual_sp_archive":15292758159,"market_order_by_race":orders,"both_families_retained_in_order":True,
        "actual_sp_destructive_race":int(n),"valid_siblings_retained":True,"other_races_unchanged":True,"restored_equal":True,
        "source_network_requests":0,"new_actual_coverage_credit":0,"live_capture_improvement_proved":False}
def reuse_e57():
    aid=15333672123;rid=46320357954
    expected="fe4ae66978d8d8e5e1792d95d38e4537f1f401807448c94be5a45f7e11a4986b"
    approved="f7dcec851f91ceb7e6e826746f197fae0b8063dc"
    run=json.loads(gh(f"actions/runs/{rid}"))
    assert run["head_sha"]==approved and run["status"]=="completed" and run["conclusion"]=="success"
    meta=json.loads(gh(f"actions/artifacts/{aid}"));blob=gh(f"actions/artifacts/{aid}/zip")
    assert meta["workflow_run"]["id"]==rid and meta["digest"]=="sha256:"+expected and sha(blob)==expected
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        assert z.namelist()==["summary.json"]
        prior=json.loads(z.read("summary.json"))
    assert prior["collector"]=="016ae933d35d7ac95ac809a85609d04970652433" and prior["source_network_requests"]==0
    assert prior["incremental"]["market_order_by_race"]=={"9":["bracket_quinella","quinella"]}
    assert prior["incremental"]["valid_siblings_retained"] is True and prior["full_data_acquisition_certified"] is False
    return {"run_id":rid,"artifact_id":aid,"archive_sha256":expected,"approved_head":approved,"scope":"REUSED_APPROVED_INTEGRATED_PROOF"}

def archive_reuse():
    import shutil
    from diagnostics.kyoto_nov15_encrypted_evidence import decrypt_evidence,encrypt_evidence
    from diagnostics.kyoto_impl30_profile_resume import recover,candidates
    from diagnostics.kyoto_g04_all_horse_profiles import _utc
    from diagnostics.kyoto_weekend_postflight import check_originals
    from diagnostics.kyoto_weekend_day21_artifact_triage import assess_lane
    from diagnostics.kyoto_impl31_sp_saved_roster_audit import assess_checked
    from diagnostics.kyoto_meeting_source_index import legacy_observer,legacy_auxiliary
    candidate_run=46320699142
    run=json.loads(gh(f"actions/runs/{candidate_run}"))
    assert run["head_sha"]==PIN and run["status"]=="completed" and run["conclusion"]=="success"
    pc=46205662799;aux=46220809699;sp=46218138450
    refs={
      pc:(15288175085,"43b70abc77543b28eeecfb67758b314db92dd123930e744783647afb6997954f","pc"),
      aux:(15293907230,"12eb4c2a700b4721d7bc19c333490b49d0c15003bdc8884208eed618f93e0282","auxiliary")}
    with tempfile.TemporaryDirectory() as td:
        root=Path(td);runs={};listings={};expected={};per_source={}
        for rid,(aid,digest,lane) in refs.items():
            cipher=root/str(rid);cipher.mkdir()
            original_archive(cipher,rid,aid,digest,lane)
            runs[rid]=json.loads(gh(f"actions/runs/{rid}"))
            name=f"kyoto-{lane}-{rid}-{DAY}"
            inventory=json.loads(gh(f"actions/runs/{rid}/artifacts?name={name}&per_page=100"))
            assert inventory["total_count"]==len(inventory["artifacts"]) and any(x["id"]==aid and x["name"]==name for x in inventory["artifacts"])
            listings[rid]=inventory
            raw=root/("raw-"+str(rid))
            decrypt_evidence(cipher,raw,key_hex=KEY,repo=REPO,run_id=str(rid),day=DAY)
            items=candidates(raw,DAY,rid)
            per_source[lane]=len(items)
            for k,item in items.items():
                old=expected.get(k)
                if old is None or (_utc(item["captured_at_utc"]),int(item["run_id"]))>(_utc(old["captured_at_utc"]),int(old["run_id"])):
                    expected[k]=item
        def api(path):
            if "/actions/workflows/" in path:
                f=path.split("/actions/workflows/",1)[1].split("/",1)[0]
                matches=[r for r in runs.values() if r["path"].split("@",1)[0]==".github/workflows/"+f]
                return {"total_count":len(matches),"workflow_runs":matches}
            rid=int(path.split("/actions/runs/",1)[1].split("/",1)[0])
            assert "name=kyoto-"+refs[rid][2] in path
            return listings[rid]
        def download(rid,name,cipher):
            assert name==f"kyoto-{refs[rid][2]}-{rid}-{DAY}"
            for p in (root/str(rid)).iterdir():shutil.copyfile(p,cipher/p.name)
        with patch("socket.socket.connect",side_effect=deny),patch("socket.create_connection",side_effect=deny):
            got,report=recover(DAY,REPO,KEY,"0",deadline=time.monotonic()+120,api=api,download=download)
        assert got==expected and per_source["pc"]>0,(per_source,report)
        assert {x["lane"] for x in report["opened_sources"]}=={"pc","auxiliary"},report
        assert not report["errors"],report
        assert recover(DAY,REPO,KEY,"0",deadline=time.monotonic()+120,api=api,download=download)[0]==got
        sp_cipher=root/"sp-cipher";sp_cipher.mkdir()
        original_archive(sp_cipher,sp,15292758159,"49de026887b88b582665f80f8b2c3c0729a7a343ace78c8a8831d4d1471dac0b","sp")
        raw=root/"sp";decrypt_evidence(sp_cipher,raw,key_hex=KEY,repo=REPO,run_id=str(sp),day=DAY)
        normal=check_originals(raw,day=DAY,channel="SP")
        roster=assess_checked(raw,DAY,normal)
        names=[x["filename"] for x in normal["source_rows"] if x["filename"].startswith("official_sp_discovery_")]
        assert len(names)>=2
        # Destructive test of an actual original only on an ephemeral copy.
        # Select a discovery page whose absence leaves independent anchors.
        chosen=None
        for name in names:
            path=raw/name;data=path.read_bytes()
            path.write_bytes(data+b"simulated_discovery_corruption")
            fresh=check_originals(raw,day=DAY,channel="SP")
            checked=assess_checked(raw,DAY,fresh)
            count=checked["structural_roster_races"]+checked["split_layout_races"]
            if count>0:
                chosen=name;break
            path.write_bytes(data)
        assert chosen and fresh["source_verified"] is False and fresh["sp_discovery_rejected"]
        assert chosen not in {x["filename"] for x in fresh["source_rows"]}
        old=check_originals(raw,day=DAY,channel="SP",legacy_racewise=True)
        assert old["state"]=="SP_PROVENANCE_REJECTED"
        (raw/"source_verification.json").write_text(json.dumps(old))
        synthetic=root/"legacy-copy"
        encrypt_evidence(raw,synthetic,key_hex=KEY,repo=REPO,run_id=os.environ["GITHUB_RUN_ID"],day=DAY)
        with patch("socket.socket.connect",side_effect=deny),patch("socket.create_connection",side_effect=deny):
            replay=assess_lane(synthetic,day=DAY,channel="SP",key=KEY,repo=REPO,run_id=os.environ["GITHUB_RUN_ID"])
        assert replay["sp_postflight_replay_upgrade"]=="EXACT_LEGACY_RECOMPUTED"
        assert replay["sp_saved_roster_audit"]==checked and replay["official_live_market_accepted"] is False
        assert replay["sp_racewise_partial_integrity"] is True
    return {"candidate_run_id":candidate_run,"candidate_tests":84,
        "actual_profile_archives":{"pc":refs[pc][0],"auxiliary":refs[aux][0]},
        "profile_candidates_by_lane":per_source,"union_profile_candidates":len(got),
        "exact_artifact_name_api_verified":True,"deterministic_recovery":True,
        "actual_sp_archive":15292758159,"simulated_discovery_corruption":chosen,
        "legacy_report_exact_recomputed":True,"independent_sp_roster_observations_preserved":count,
        "source_network_requests":0,"new_actual_coverage_credit":0,"live_capture_improvement_proved":False}

def reused_semantic_proof():
    rid=46322890747;aid=15335056640;head="fa1009b9e7bdf1990fd0317301f59e0cc9cb8e1f"
    expected="f6f65bf8bb665ede61b4fdf160f86235ede5825a34f630a2624a9d63a7d17855"
    run=json.loads(gh(f"actions/runs/{rid}"))
    assert run["head_sha"]==head and run["status"]=="completed" and run["conclusion"]=="success"
    meta=json.loads(gh(f"actions/artifacts/{aid}"));blob=gh(f"actions/artifacts/{aid}/zip")
    assert meta["workflow_run"]["id"]==rid and meta["digest"]=="sha256:"+expected and sha(blob)==expected
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        assert z.namelist()==["summary.json"];prior=json.loads(z.read("summary.json"))
    assert prior["collector"]=="b4b39adbc895f4c243cb66d7c5171a4e74372fe2" and prior["source_network_requests"]==0
    assert prior["incremental"]["numeric_counts"]=={"body_weight_kg":72,"body_weight_change_kg":45}
    assert len(prior["incremental"]["first_start_evidence"])==27
    return prior,{"run_id":rid,"artifact_id":aid,"archive_sha256":expected,"head":head}

def semantic_connection(prior):
    from diagnostics.kyoto_semantic_weight_replay import get_archive
    # Only verify the newly connected generic handoff, not the four-slot
    # historical semantic study or the already verified domain rules.
    run=json.loads(gh("actions/runs/46324076599"))
    assert run["head_sha"]==PIN and run["status"]=="completed" and run["conclusion"]=="success"
    rid=46210472820
    meta=json.loads(gh(f"actions/runs/{rid}"))
    refs={"pc":(15289746344,"732f0e641fccf6e7ecbe2a82639f1ee090f793177aaaa0220c36c51eb6d3e68e"),
          "sp":(15290036042,"a146cf3faa6da8e19648f4cda974e464673c2aadf721362a27dbf25a7864576f")}
    artifacts=[]
    for lane,(aid,expected) in refs.items():
        a=json.loads(gh(f"actions/artifacts/{aid}"))
        assert a["workflow_run"]["id"]==rid and a["digest"]=="sha256:"+expected and a["name"]==f"kyoto-{lane}-{rid}-{DAY}"
        artifacts.append(a)
    def api(path):
        if "/actions/artifacts?" in path:return {"total_count":len(artifacts),"artifacts":artifacts}
        if path.endswith(f"/actions/runs/{rid}"):return meta
        raise ValueError("unexpected scope")
    calls=[]
    def read(day,r,lane,aid,folder,key):
        calls.append((r,lane,aid))
        raw,digest=get_archive(day,r,lane,aid,folder,key,limit=45)
        assert digest==refs[lane][1]
        return raw,digest
    def no_fallback(*args):raise AssertionError("archive fallback unexpected")
    with patch("socket.socket.connect",side_effect=deny),patch("socket.create_connection",side_effect=deny):
        report=gather(DAY,repo=REPO,key=KEY,api=api,download=no_fallback,read_archive=read)
    assert len(calls)==2 and {x[1] for x in calls}=={"pc","sp"}
    assert not report["archive_errors"],report["archive_errors"]
    sem=report["weight_semantic_union"]
    assert sem["schema"]=="kyoto_meeting_weight_semantic_adapter.v1",sem
    assert sem["source_http_requests"]==0 and not sem["full_acquisition_certified"]
    first=sem["semantic_weight_replay"]["first_start_rows"]
    observed={(x["race"],int(x["horse"])) for x in first}
    expected={(x["race"],x["horse_number"]) for x in prior["incremental"]["first_start_evidence"] if x["run_id"]==rid}
    assert expected and expected<=observed,(sorted(expected),sorted(observed),sem["semantic_weight_replay"]["replay_errors"])
    for x in first:
        assert x["numeric_credit"] is False and x["interpretation"]=="VERIFIED_NOT_APPLICABLE"
        assert x["evidence"]["artifact_id"] in {v[0] for v in refs.values()}
    return {"candidate_run_id":46324076599,"candidate_connection_tests":7,"sample_run_id":rid,
        "sample_archive_ids":[v[0] for v in refs.values()],"prior_sample_first_starts":len(expected),
        "connected_sample_first_starts":len(observed),"archive_reads":len(calls),"source_network_requests":0,
        "new_actual_coverage_credit":0,"full_acquisition_certified":False}

def reuse_e59():
    rid=46324262093;aid=15335247672
    expected="0add3e4d6e6a53c87ac91ca679e9f6ea2202568bd41e01c047656a7bd5280f84"
    head="7fc21abfb836852dae7a34368bb3c668c5ac5a9a"
    run=json.loads(gh(f"actions/runs/{rid}"))
    assert run["head_sha"]==head and run["status"]=="completed" and run["conclusion"]=="success"
    meta=json.loads(gh(f"actions/artifacts/{aid}"));blob=gh(f"actions/artifacts/{aid}/zip")
    assert meta["workflow_run"]["id"]==rid and meta["digest"]=="sha256:"+expected and sha(blob)==expected
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        assert z.namelist()==["summary.json"];prior=json.loads(z.read("summary.json"))
    assert prior["collector"]=="0bd19efb2a7c90fe114bdd56df2bbcccf718aab7" and prior["source_network_requests"]==0
    assert prior["incremental"]["connected_sample_first_starts"]==13
    return {"run_id":rid,"artifact_id":aid,"archive_sha256":expected,"approved_head":head}

def family_connection():
    """Exercise only newly connected discovery and observation-ledger paths."""
    from diagnostics.kyoto_semantic_weight_replay import get_archive
    from diagnostics.kyoto_meeting_postrace_union import build
    from diagnostics.kyoto_meeting_source_index import CONDITION
    from diagnostics import kyoto_final_odds_runtime as final
    candidate_run=46325668207
    run=json.loads(gh(f"actions/runs/{candidate_run}"))
    assert run["head_sha"]==PIN and run["status"]=="completed" and run["conclusion"]=="success"
    core=46205662799;moisture=46231227851;postrace=46265393176
    refs={(core,"pc"):(15288175085,"43b70abc77543b28eeecfb67758b314db92dd123930e744783647afb6997954f"),
          (core,"sp"):(15288085488,"df34b15f1272f0b1ab5fd37daabab2c01fc73919fe4be87ec67d6912fc7ef3d7"),
          (moisture,"moisture-research"):(15298355971,"d56418405594ff9ca771b26b61abdbfbbeab6b25441929f377bd4913bbf8cf3d"),
          (postrace,"postrace"):(15312355523,"3fbbdf50402fbe627d8194643d76eaf947507047b4c32fbc4bbd7da5825b3ebc")}
    runs={rid:json.loads(gh(f"actions/runs/{rid}")) for rid in (core,moisture,postrace)}
    items={}
    for (rid,lane),(aid,expected) in refs.items():
        meta=json.loads(gh(f"actions/artifacts/{aid}"))
        assert meta["id"]==aid and meta["workflow_run"]["id"]==rid and meta["expired"] is False
        assert meta["digest"]=="sha256:"+expected
        items[rid,lane]=meta
    events=[]
    def api(path):
        if "/actions/workflows/" in path:
            filename=path.split("/actions/workflows/")[1].split("/")[0]
            events.append("producer:"+filename)
            rows=[runs[core]] if filename==final.workflow_of(runs[core]) else []
            return {"total_count":len(rows),"workflow_runs":rows}
        if "/actions/artifacts?" in path:
            events.append("repository-fallback")
            rows=[items[core,"pc"],items[core,"sp"],items[moisture,"moisture-research"]]
            return {"total_count":len(rows),"artifacts":rows}
        rid=int(path.split("/actions/runs/")[1].split("/")[0])
        if "/artifacts?" in path:
            return {"total_count":2,"artifacts":[items[core,"pc"],items[core,"sp"]]}
        return runs[rid]
    def read(day,rid,lane,aid,folder,key):
        events.append("original:"+lane)
        raw,digest=get_archive(day,rid,lane,aid,folder,key,limit=45)
        assert digest==refs[int(rid),lane][1]
        return raw,digest
    def download(rid,name,folder):
        lane="moisture-research"
        assert rid==moisture and name==items[rid,lane]["name"]
        aid,expected=refs[rid,lane];raw=gh(f"actions/artifacts/{aid}/zip")
        assert sha(raw)==expected
        events.append("original:"+lane)
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            files=[f for f in z.infolist() if not f.is_dir()]
            assert len(files)==2 and {Path(f.filename).name for f in files}=={"manifest.json","originals.tar.gz.aesgcm"}
            for f in files:(folder/Path(f.filename).name).write_bytes(z.read(f))
    def post_loader(day,coverage,named):
        def get(path):
            if path.startswith("actions/workflows/"):
                file=path.split("/")[2]
                rows=[runs[postrace]] if file==final.workflow_of(runs[postrace]) else []
                return {"total_count":len(rows),"workflow_runs":rows}
            rid=int(path.split("/")[2])
            assert rid==postrace
            if "/artifacts?" in path:return {"total_count":1,"artifacts":[items[rid,"postrace"]]}
            return runs[rid]
        def fetch(aid):
            assert aid==refs[postrace,"postrace"][0]
            raw=gh(f"actions/artifacts/{aid}/zip")
            assert sha(raw)==refs[postrace,"postrace"][1]
            events.append("original:postrace")
            return raw
        return build(day,coverage,named,repo=REPO,key=KEY,get=get,fetch_zip=fetch)
    with patch("socket.socket.connect",side_effect=deny),patch("socket.create_connection",side_effect=deny):
        report=gather(DAY,repo=REPO,key=KEY,api=api,download=download,read_archive=read,
            postrace_loader=post_loader,prefer_producer_indexes=True)
    assert events.index("original:pc")<events.index("repository-fallback"),events
    assert events.index("original:sp")<events.index("repository-fallback"),events
    assert all(events.count("original:"+lane)==1 for lane in ("pc","sp","moisture-research","postrace")),events
    assert report["day_source_coverage"]["totals"]["racecards"]==12
    cond=report["condition_union"];families={x["family"] for x in cond["observations"]}
    assert len(families)==4 and all(cond["prestart_counts"][f]==0 for f in families)
    post=report["postrace_union"];ledger=post["postrace_observation_ledger"]
    counts={f:x["observed"] for f,x in ledger["counts"].items()}
    assert counts=={"official_result":12,"quinella_payout":12,"bracket_quinella_payout":11},(counts,post.get("history_errors"),post.get("roster_races"))
    for row in ledger["races"].values():
        for field in row.values():
            for obs in field["observations"]:
                assert obs["run_id"]==postrace and obs["artifact_id"]==refs[postrace,"postrace"][0] and obs["archive_sha256"]==refs[postrace,"postrace"][1]
    assert ledger["settlement_authorized"] is False
    return {"candidate_run_id":candidate_run,"candidate_tests":23,"actual_original_archives":[v[0] for v in refs.values()],
        "core_archives_read_before_repository_fallback":2,"each_archive_read_once":True,"historical_moisture_fields":len(families),
        "historical_moisture_prestart_credit":0,"authenticated_postrace_observation_counts":counts,
        "source_network_requests":0,"new_actual_coverage_credit":0,"full_acquisition_certified":False}

def reuse_e60():
    rid=46325799878;aid=15335957168
    expected="7e7c06109cad0ca5bdfcdccbbac3c3411a71fcc69ecdb64d37089f57c3f78e20"
    head="8e56f3e06a97fcde2bf7bdd63caa5a06c244ef84"
    run=json.loads(gh(f"actions/runs/{rid}"))
    assert run["head_sha"]==head and run["status"]=="completed" and run["conclusion"]=="success"
    meta=json.loads(gh(f"actions/artifacts/{aid}"));blob=gh(f"actions/artifacts/{aid}/zip")
    assert meta["workflow_run"]["id"]==rid and meta["digest"]=="sha256:"+expected and sha(blob)==expected
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        assert z.namelist()==["summary.json"];prior=json.loads(z.read("summary.json"))
    assert prior["collector"]=="5b6bd4aedb15e27ebedef523dc03c9b3161b5a01" and prior["source_network_requests"]==0
    assert prior["incremental"]["authenticated_postrace_observation_counts"]=={"official_result":12,"quinella_payout":12,"bracket_quinella_payout":11}
    return {"run_id":rid,"artifact_id":aid,"archive_sha256":expected,"approved_head":head}

def auxiliary_pair_connection():
    """Only the changed recovery planner is evaluated on historical original cards.
    A per-race as-of clock replays the available evidence before that race starts;
    it is not a claim about a later live dispatch or measured HTTP savings."""
    from diagnostics.kyoto_nov15_encrypted_evidence import decrypt_evidence
    from diagnostics.kyoto_impl30_day_coverage import extract_slot,same_slot_market_pairs
    from diagnostics.kyoto_g03_to_g06_input_adapter import records_from_g03
    from diagnostics.kyoto_weekend_postflight import check_originals
    from diagnostics.kyoto_impl31_sp_saved_roster_audit import assess_checked
    from diagnostics.kyoto_impl39_sp_market_union import assess,context
    from diagnostics.kyoto_impl39_aux_gap_recovery import missing_records,_utc,MARKETS
    candidate_run=46345086467
    run=json.loads(gh(f"actions/runs/{candidate_run}"))
    assert run["head_sha"]==PIN and run["status"]=="completed" and run["conclusion"]=="success"
    # Earlier three slots have no verified SP market originals. Reuse the
    # exact prior failed integration's stage evidence rather than replay them.
    failed_run=46331867545;failed_artifact=15338805272
    expected="7718524f63e53b4dd6a2d5e60115952f9a1eac55263f95bfd1f6c263beaaa89b"
    run=json.loads(gh(f"actions/runs/{failed_run}"))
    assert run["head_sha"]=="99358831444f5a621abfd0b94b021bb7dd8ae44d" and run["conclusion"]=="failure"
    meta=json.loads(gh(f"actions/artifacts/{failed_artifact}"));blob=gh(f"actions/artifacts/{failed_artifact}/zip")
    assert meta["workflow_run"]["id"]==failed_run and meta["digest"]=="sha256:"+expected and sha(blob)==expected
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        previous=json.loads(z.read("market_stage_evidence.json"))
        previous_plans=json.loads(z.read("planner_evidence.json"))
    assert [x["run_id"] for x in previous]==[46205662799,46210472820,46214697481,46218138450]
    for x in previous[:3]:
        assert all(p is None for r in x["stages"] for p in r["sp_raw_markets"].values())
    assert sum(p=="PRESTART" for r in previous[3]["stages"] for p in r["sp_market_timing"].values())==13
    refs={
      46218138450:{"pc":(15293191028,"43639b09126e5b41dbd5dc570960d549719bc71c7324a48b87808e6fae0691b6"),"sp":(15292758159,"49de026887b88b582665f80f8b2c3c0729a7a343ace78c8a8831d4d1471dac0b")}}
    summaries=previous_plans[:3]
    out=ROOT/"common-runtime-proof";out.mkdir(exist_ok=True)
    details=previous[:3]
    with tempfile.TemporaryDirectory() as td:
        root=Path(td)
        for rid,lanes in refs.items():
            paths={}
            for lane,(aid,expected) in lanes.items():
                cipher=root/f"{rid}-{lane}-cipher";cipher.mkdir()
                original_archive(cipher,rid,aid,expected,lane)
                raw=root/f"{rid}-{lane}"
                decrypt_evidence(cipher,raw,key_hex=KEY,repo=REPO,run_id=str(rid),day=DAY)
                paths[lane]=raw
            with patch("socket.socket.connect",side_effect=deny),patch("socket.create_connection",side_effect=deny):
                pc=extract_slot(paths["pc"],DAY,rid)
                post=check_originals(paths["sp"],day=DAY,channel="SP")
                rosters=assess_checked(paths["sp"],DAY,post)
                sp=assess(paths["sp"],DAY,rid,post,rosters,context([pc],DAY))
                # The real source layout was established in run46341530547.
                # Reuse it; now measure numeric recovery on the affected slot.
                observations=sp.get("market_original_observations",[])
                numeric=[]
                # Keep the successful quinella baseline, rather than treating
                # a bracket issue as a failure of those seven markets.
                for obs in observations:
                    certified=sp["races"].get(str(obs["race"]),{}).get("markets",{}).get(obs["market"])
                    numeric.append({"race":obs["race"],"market":obs["market"],"source_sha256":obs["source_sha256"],
                        "observed_pair_cells":obs["observed_pair_cells"],"observed_numeric_cells":obs["observed_numeric_cells"],
                        "unresolved_pair_rows":obs["unresolved_pair_rows"],"unassigned_numeric_cells":obs.get("unassigned_numeric_cells",0),
                        "certified_pairs":certified["pair_count"] if certified else 0,
                        "certified_market":bool(certified)})
                (out/"sp_market_observations.json").write_text(json.dumps(observations,sort_keys=True)+"\n")
                (out/"sp_numeric_recovery.json").write_text(json.dumps(numeric,sort_keys=True)+"\n")
                print("E62_SP_NUMERIC_RECOVERY",json.dumps(numeric,sort_keys=True),flush=True)
                assert len(observations)==13 and all(x["cell_count"]>0 for x in observations), "market original research observation incomplete"
                # The previous real-original proof established these seven
                # quinella counts. This comparison guards existing success.
                previous_q={6:91,7:105,8:78,9:28,10:78,11:66,12:136}
                assert {v["race"]:v["certified_pairs"] for v in numeric if v["market"]=="quinella"}==previous_q
                # Bracket results are reported individually without suppressing
                # the positive quinella or research observations.

                # Retain source-stage evidence even if the positive integration
                # assertion fails; never publish names, links or raw pages.
                stages=[]
                for n in map(str,range(1,13)):
                    row=pc["races"].get(n,{})
                    mobile=sp["races"].get(n,{})
                    prefix=f"r{int(n):02d}_"
                    raw_markets={m:next(({"utc":r["captured_at_utc"],"sha256":r["sha256"]}
                        for r in post.get("source_rows",[]) if r["filename"]==prefix+f"official_sp_{m}_odds.html"),None) for m in MARKETS}
                    start=row.get("start_utc") or mobile.get("start_utc")
                    timing={m:("NO_VERIFIED_ORIGINAL" if p is None else "UNKNOWN_START" if start is None
                        else "PRESTART" if _utc(p["utc"])<_utc(start) else "AT_OR_AFTER_START") for m,p in raw_markets.items()}
                    stages.append({"race":n,"pc_start_utc":row.get("start_utc"),"pc_card_utc":row.get("racecard",{}).get("utc"),
                        "pc_markets":sorted(row.get("markets",{})),"sp_integrity":post.get("sp_race_integrity",{}).get(n,{}).get("state"),
                        "sp_roster_state":rosters["races"][n]["state"],"sp_card_utc":rosters["races"][n].get("captured_at_utc"),
                        "sp_raw_markets":raw_markets,"sp_market_timing":timing,"sp_accepted_markets":sorted(mobile.get("markets",{})),
                        "sp_context_state":mobile.get("pc_context_state")})
                details.append({"run_id":rid,"stages":stages})
                (out/"market_stage_evidence.json").write_text(json.dumps(details,sort_keys=True)+"\n")
                print("E61_MARKET_STAGE_EVIDENCE",json.dumps(details[-1],sort_keys=True),flush=True)
                records=records_from_g03(paths["pc"],day=DAY,skip_invalid_races=True)
                roster=json.loads((paths["pc"]/"g03_receipt.json").read_text())["races"]
                checked=[];baseline=[];after=[];reused=[];fallback=[];sp_rows=0
                for n,item in records.items():
                    row=pc["races"].get(str(n))
                    if item is None or row is None:continue
                    start=_utc(item["verified_start_utc"]);stamps=[_utc(row["racecard"]["utc"])]
                    mobile=sp["races"].get(str(n),{})
                    for src in (row,mobile):
                        for p in src.get("markets",{}).values():
                            try:
                                stamp=_utc(p["utc"])
                                if stamp<start:stamps.append(stamp)
                            except (KeyError,ValueError,TypeError,AttributeError):continue
                    now=max(stamps)
                    if now>=start:continue
                    current={str(n):row};one={n:item};clock=lambda:now.isoformat()
                    control={"slots":[pc],"sp_slots":[]}
                    combined={"slots":[pc],"sp_slots":[sp]}
                    b=missing_records(one,current,control,roster,clock)[n]
                    v=missing_records(one,current,combined,roster,clock)[n]
                    assert b is None or b is item
                    assert v is None or v is item
                    assert not (b is None and v is not None)
                    assert missing_records(one,{},combined,roster,clock)[n] is item
                    checked.append(n);fallback.append(n)
                    if mobile.get("markets"):sp_rows+=1
                    if b is not None:baseline.append(n)
                    if v is not None:after.append(n)
                    if b is not None and v is None:
                        assert mobile["named_roster_digest"]==row["named_roster_digest"]
                        assert _utc(mobile["start_utc"])==start
                        pairs=same_slot_market_pairs([(rid,row),(rid,mobile)],DAY,start)
                        assert pairs
                        cancelled=sorted(h["number"] for h in roster[str(n)]["runners"] if h.get("cancelled") is True)
                        assert any(all(sorted(pair["markets"][m]["cancelled_horses"])==cancelled and _utc(pair["markets"][m]["utc"])<=now for m in MARKETS) for pair in pairs)
                        reused.append(n)
                assert checked and fallback==checked
                assert sorted(set(baseline)-set(after))==sorted(reused)
                summaries.append({"run_id":rid,"archive_ids":[v[0] for v in lanes.values()],"eligible_races":checked,"sp_market_rows":sp_rows,
                    "pc_only_recovery_targets":baseline,"combined_recovery_targets":after,"additional_reuse_races":reused,
                    "secondary_coverage_failure_kept_races":fallback})
    (out/"planner_evidence.json").write_text(json.dumps(summaries,sort_keys=True)+"\n")
    assert sum(x["sp_market_rows"] for x in summaries)>0, "no eligible SP market row; inspect retained stage and planner evidence"
    return {"candidate_run_id":candidate_run,"candidate_tests":18,"samples":summaries,"sp_numeric_recovery":numeric,
        "additional_reuse_races_in_sample":sum(len(x["additional_reuse_races"]) for x in summaries),
        "eligible_records_kept_after_coverage_loss":sum(len(x["secondary_coverage_failure_kept_races"]) for x in summaries),
        "source_network_requests":0,"actual_http_savings_measured":False,"new_actual_coverage_credit":0,"full_acquisition_certified":False}

def reuse_e62():
    rid=46345200848;aid=15343158647
    expected="770445771264375b57d380c46420df94965990a297ef55b15f834df650ec86f9"
    head="14a790b5ca5cae93e94f00e9fd81a8e017a8e54d"
    run=json.loads(gh(f"actions/runs/{rid}"))
    assert run["head_sha"]==head and run["status"]=="completed" and run["conclusion"]=="success"
    meta=json.loads(gh(f"actions/artifacts/{aid}"));blob=gh(f"actions/artifacts/{aid}/zip")
    assert meta["workflow_run"]["id"]==rid and meta["digest"]=="sha256:"+expected and sha(blob)==expected
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        prior=json.loads(z.read("summary.json"))
    rows=prior["incremental"]["sp_numeric_recovery"]
    assert len(rows)==13 and all(r["certified_market"] and r["unresolved_pair_rows"]==0 for r in rows)
    assert sum(r["certified_pairs"] for r in rows)==785
    return {"run_id":rid,"artifact_id":aid,"archive_sha256":expected,"approved_head":head,"recovered_sp_markets":13,"valid_prices":785}

def condition_postrace_connection():
    """Exercise only newly connected discovery and observation-ledger paths."""
    from diagnostics.kyoto_semantic_weight_replay import get_archive
    from diagnostics.kyoto_meeting_postrace_union import build
    from diagnostics.kyoto_meeting_source_index import CONDITION
    from diagnostics import kyoto_final_odds_runtime as final
    candidate_run=46346141521
    run=json.loads(gh(f"actions/runs/{candidate_run}"))
    assert run["head_sha"]==PIN and run["status"]=="completed" and run["conclusion"]=="success"
    core=46205662799;moisture=46231227851;postrace=46265393176
    refs={(core,"pc"):(15288175085,"43b70abc77543b28eeecfb67758b314db92dd123930e744783647afb6997954f"),
          (core,"sp"):(15288085488,"df34b15f1272f0b1ab5fd37daabab2c01fc73919fe4be87ec67d6912fc7ef3d7"),
          (moisture,"moisture-research"):(15298355971,"d56418405594ff9ca771b26b61abdbfbbeab6b25441929f377bd4913bbf8cf3d"),
          (postrace,"postrace"):(15312355523,"3fbbdf50402fbe627d8194643d76eaf947507047b4c32fbc4bbd7da5825b3ebc")}
    runs={rid:json.loads(gh(f"actions/runs/{rid}")) for rid in (core,moisture,postrace)}
    items={}
    for (rid,lane),(aid,expected) in refs.items():
        meta=json.loads(gh(f"actions/artifacts/{aid}"))
        assert meta["id"]==aid and meta["workflow_run"]["id"]==rid and meta["expired"] is False
        assert meta["digest"]=="sha256:"+expected
        items[rid,lane]=meta
    events=[]
    def api(path):
        if "/actions/workflows/" in path:
            filename=path.split("/actions/workflows/")[1].split("/")[0]
            events.append("producer:"+filename)
            rows=[runs[core]] if filename==final.workflow_of(runs[core]) else []
            return {"total_count":len(rows),"workflow_runs":rows}
        if "/actions/artifacts?" in path:
            events.append("repository-fallback")
            rows=[items[core,"pc"],items[core,"sp"],items[moisture,"moisture-research"]]
            return {"total_count":len(rows),"artifacts":rows}
        rid=int(path.split("/actions/runs/")[1].split("/")[0])
        if "/artifacts?" in path:
            return {"total_count":2,"artifacts":[items[core,"pc"],items[core,"sp"]]}
        return runs[rid]
    def read(day,rid,lane,aid,folder,key):
        events.append("original:"+lane)
        raw,digest=get_archive(day,rid,lane,aid,folder,key,limit=45)
        assert digest==refs[int(rid),lane][1]
        return raw,digest
    def download(rid,name,folder):
        lane="moisture-research"
        assert rid==moisture and name==items[rid,lane]["name"]
        aid,expected=refs[rid,lane];raw=gh(f"actions/artifacts/{aid}/zip")
        assert sha(raw)==expected
        events.append("original:"+lane)
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            files=[f for f in z.infolist() if not f.is_dir()]
            assert len(files)==2 and {Path(f.filename).name for f in files}=={"manifest.json","originals.tar.gz.aesgcm"}
            for f in files:(folder/Path(f.filename).name).write_bytes(z.read(f))
    def post_loader(day,coverage,named):
        def get(path):
            if path.startswith("actions/workflows/"):
                file=path.split("/")[2]
                rows=[runs[postrace]] if file==final.workflow_of(runs[postrace]) else []
                return {"total_count":len(rows),"workflow_runs":rows}
            rid=int(path.split("/")[2])
            assert rid==postrace
            if "/artifacts?" in path:return {"total_count":1,"artifacts":[items[rid,"postrace"]]}
            return runs[rid]
        def fetch(aid):
            assert aid==refs[postrace,"postrace"][0]
            raw=gh(f"actions/artifacts/{aid}/zip")
            assert sha(raw)==refs[postrace,"postrace"][1]
            events.append("original:postrace")
            return raw
        return build(day,coverage,named,repo=REPO,key=KEY,get=get,fetch_zip=fetch)
    with patch("socket.socket.connect",side_effect=deny),patch("socket.create_connection",side_effect=deny):
        report=gather(DAY,repo=REPO,key=KEY,api=api,download=download,read_archive=read,
            postrace_loader=post_loader,prefer_producer_indexes=True)
    assert events.index("original:pc")<events.index("repository-fallback"),events
    assert events.index("original:sp")<events.index("repository-fallback"),events
    assert all(events.count("original:"+lane)==1 for lane in ("pc","sp","moisture-research","postrace")),events
    assert report["day_source_coverage"]["totals"]["racecards"]==12
    cond=report["condition_union"];families={x["family"] for x in cond["observations"]}
    assert len(families)==4 and all(cond["prestart_counts"][f]==0 for f in families)
    post=report["postrace_union"];ledger=post["postrace_observation_ledger"]
    counts={f:x["observed"] for f,x in ledger["counts"].items()}
    assert counts=={"official_result":12,"quinella_payout":12,"bracket_quinella_payout":11},(counts,post.get("history_errors"),post.get("roster_races"))
    for row in ledger["races"].values():
        for field in row.values():
            for obs in field["observations"]:
                assert obs["run_id"]==postrace and obs["artifact_id"]==refs[postrace,"postrace"][0] and obs["archive_sha256"]==refs[postrace,"postrace"][1]
    assert ledger["settlement_authorized"] is False
    # The new handoff must carry the independent-market recovery basis.
    assert report["recovery_basis"]=="INDEPENDENT_MARKET_FAMILIES_V1"
    from diagnostics.kyoto_impl30_nextday_adaptation import derive
    decision=derive(report)
    assert decision["mode"]=="MARKET_OR_ROSTER_RECOVERY"
    assert decision["independent_market_gaps"]
    doc=make(report,repo=REPO,run_id=core,collector_sha=PIN,key=KEY)
    assert accept(doc,report,repo=REPO,run_id=core,collector_sha=PIN,key=KEY)==decision["mode"]
    return {"candidate_run_id":candidate_run,"candidate_tests":44,"actual_original_archives":[v[0] for v in refs.values()],
        "core_archives_read_before_repository_fallback":2,"each_archive_read_once":True,"historical_moisture_fields":len(families),
        "historical_moisture_prestart_credit":0,"authenticated_postrace_observation_counts":counts,
        "independent_market_gaps":decision["independent_market_gaps"],"adaptive_mode":decision["mode"],"source_network_requests":0,"new_actual_coverage_credit":0,"full_acquisition_certified":False}

def reuse_e63():
    rid=46346447657;aid=15344093086
    expected="b5db8f3b6924bb9a525aa3a020b5d900499c5acd28747b6d62a0a70ca5408d5b"
    head="2890f9726b11cbab966775b6c3937603088776f3"
    run=json.loads(gh(f"actions/runs/{rid}"))
    assert run["head_sha"]==head and run["status"]=="completed" and run["conclusion"]=="success"
    meta=json.loads(gh(f"actions/artifacts/{aid}"));blob=gh(f"actions/artifacts/{aid}/zip")
    assert meta["workflow_run"]["id"]==rid and meta["digest"]=="sha256:"+expected and sha(blob)==expected
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        prior=json.loads(z.read("summary.json"))
    assert prior["reused_proof"]["valid_prices"]==785 and prior["reused_proof"]["recovered_sp_markets"]==13
    assert prior["incremental"]["authenticated_postrace_observation_counts"]=={"official_result":12,"quinella_payout":12,"bracket_quinella_payout":11}
    assert prior["incremental"]["historical_moisture_fields"]==4
    return {"run_id":rid,"artifact_id":aid,"archive_sha256":expected,"approved_head":head,"recovered_sp_markets":13,"valid_prices":785}

def replay_planner_connection():
    from diagnostics.kyoto_nov15_encrypted_evidence import decrypt_evidence
    from diagnostics.kyoto_g03_to_g06_input_adapter import records_from_g03
    from diagnostics import kyoto_impl39_aux_gap_recovery as aux
    from types import SimpleNamespace
    candidate_run=46347332864
    run=json.loads(gh(f"actions/runs/{candidate_run}"))
    assert run["head_sha"]==PIN and run["status"]=="completed" and run["conclusion"]=="success"
    rid=46205662799;aid=15288175085
    with tempfile.TemporaryDirectory() as td:
        root=Path(td);cipher=root/"cipher";cipher.mkdir()
        original_archive(cipher,rid,aid,"43b70abc77543b28eeecfb67758b314db92dd123930e744783647afb6997954f","pc")
        decrypt_evidence(cipher,root/"pc",key_hex=KEY,repo=REPO,run_id=rid,day=DAY)
        raw=root/"pc"
        records=records_from_g03(raw,day=DAY,skip_invalid_races=True)
        starts=[aux._utc(x["verified_start_utc"]) for x in records.values() if x]
        assert starts
        from datetime import timedelta
        now=(min(starts)-timedelta(seconds=1)).isoformat()
        eligible=sorted(n for n,x in records.items() if x and aux._utc(x["verified_start_utc"])>aux._utc(now))
        transport=SimpleNamespace(state={"refused":False,"requests":0},initial=0,pacer=None,market_end=1000,monotonic=lambda:0,end=1000)
        prior={"slots":[],"sp_slots":[],"errors":[],"profiles":{}}
        with patch("socket.socket.connect",side_effect=deny),patch("socket.create_connection",side_effect=deny),patch.object(aux,"missing_records",side_effect=RuntimeError("simulated planner error")),patch.object(aux,"plan_profile_reserve",return_value={}),patch("diagnostics.kyoto_g06_all12_capture.run_twelve",return_value={"verified_dual_market_races":0}) as capture,patch("diagnostics.kyoto_g04_all_horse_profiles.capture",return_value={"profile_verified_count":0,"profiles_reused_count":0}):
            result=aux.repair(raw,day=DAY,prior=prior,transport=transport,clock=lambda:now)
        assert result["market_target_races"]==eligible and result["market_planning_error_class"]=="RuntimeError",result
        assert capture.call_count==1
        assert sorted(n for n,x in capture.call_args.kwargs["records"].items() if x)==eligible
        assert result["extra_http_requests"]==0
    return {"candidate_run_id":candidate_run,"candidate_tests":39,"source_archive":aid,"eligible_races_preserved":eligible,"planner_failure_simulated":True,"actual_http_requests":0,"cushion_replay_unit_proved":True,"new_live_coverage_credit":0}

def reuse_e64():
    rid=46347480544;aid=15344732055
    expected="c93eaa582411173e155362dd3a168d6a6bbc65ce0c650be1fb1611fa9d39cae1"
    head="fe28deba2556dded837929058950a833dd7c033c"
    run=json.loads(gh(f"actions/runs/{rid}"))
    assert run["head_sha"]==head and run["status"]=="completed" and run["conclusion"]=="success"
    meta=json.loads(gh(f"actions/artifacts/{aid}"));blob=gh(f"actions/artifacts/{aid}/zip")
    assert meta["workflow_run"]["id"]==rid and meta["digest"]=="sha256:"+expected and sha(blob)==expected
    with zipfile.ZipFile(io.BytesIO(blob)) as z:prior=json.loads(z.read("summary.json"))
    assert prior["reused_proof"]["valid_prices"]==785
    assert prior["incremental"]["eligible_races_preserved"]==list(range(1,13))
    return {"run_id":rid,"artifact_id":aid,"archive_sha256":expected,"approved_head":head,"recovered_sp_markets":13,"valid_prices":785}

def navigation_continuity():
    import ast,base64
    from urllib.parse import urlsplit
    from diagnostics import jra_one_shot_market_capture as capture
    from diagnostics import jra_official_market_navigation as navigation
    from diagnostics.kyoto_nov15_encrypted_evidence import decrypt_evidence
    from diagnostics.kyoto_weekend_postflight import check_originals
    run=json.loads(gh("actions/runs/46348047331"))
    assert run["head_sha"]==PIN and run["status"]=="completed" and run["conclusion"]=="success"
    oldpin="e853e176ff9538e26649fc4134ae19bb842e7573"
    def previous(module,name):
        p="diagnostics/"+module.__name__.split(".")[-1]+".py"
        raw=base64.b64decode(json.loads(gh(f"contents/{p}?ref={oldpin}"))["content"])
        tree=ast.parse(raw)
        nodes=[node for node in tree.body if isinstance(node,ast.FunctionDef) and node.name==name]
        assert len(nodes)==1
        scope=dict(vars(module))
        exec(compile(ast.Module(body=nodes,type_ignores=[]),p,"exec"),scope)
        return scope[name]
    before_action=previous(capture,"exact_odds_action")
    before_links=previous(navigation,"find_market_links")
    refs=[
        (46205662799,15288085488,"df34b15f1272f0b1ab5fd37daabab2c01fc73919fe4be87ec67d6912fc7ef3d7"),
        (46210472820,15290036042,"a146cf3faa6da8e19648f4cda974e464673c2aadf721362a27dbf25a7864576f"),
        (46214697481,15291820664,"557ab0d494da8d3a88a8ee804cd804b4294f81483d59cfed8bf6845ff1a26763")]
    def assess(fn,*a,**kw):
        try:return fn(*a,**kw),None
        except (ValueError,KeyError,TypeError) as e:return None,str(e)[:100]
    rows=[]
    with tempfile.TemporaryDirectory() as td:
        root=Path(td)
        for rid,aid,d in refs:
            cipher=root/f"{rid}-cipher";cipher.mkdir()
            original_archive(cipher,rid,aid,d,"sp")
            raw=root/str(rid)
            decrypt_evidence(cipher,raw,key_hex=KEY,repo=REPO,run_id=str(rid),day=DAY)
            checked=check_originals(raw,day=DAY,channel="SP")
            for item in checked["source_rows"]:
                name=item["filename"]
                if not name.startswith("r") or not name[1:3].isdigit():continue
                n=int(name[1:3]);b=(raw/name).read_bytes()
                assert sha(b)==item["sha256"]
                rec=json.loads((raw/f"r{n:02d}_sp_receipt.json").read_text())
                row={"run_id":rid,"race":n,"file":name,"sha256":item["sha256"],"recorded_market_state":rec.get("sp_market_state")}
                with patch("socket.socket.connect",side_effect=deny),patch("socket.create_connection",side_effect=deny):
                    if name.endswith("_racecard.html"):
                        kw={"race_day":DAY,"race_number":n}
                        old,e=assess(before_action,b,"SP",**kw)
                        new,f=assess(capture.exact_odds_action,b,"SP",**kw)
                        if old is not None:assert new==old
                        row.update(kind="race_action",before=bool(old),after=bool(new),before_error=e,after_error=f)
                    elif "_odds_menu.html" in name or "_odds_navigation_" in name:
                        host=urlsplit(rec.get("observed_sp_source_url","")).hostname
                        if host not in ("sp.jra.jp","app.jra.jp"):continue
                        kw={"expected_race_day":DAY,"expected_race_number":n,"expected_host":host,"allow_partial":True}
                        old,e=assess(before_links,b,**kw);new,f=assess(navigation.find_market_links,b,**kw)
                        oldm=(old or {}).get("markets",{});newm=(new or {}).get("markets",{})
                        assert all(newm.get(k)==v for k,v in oldm.items())
                        row.update(kind="market_links",before=sorted(oldm),after=sorted(newm),before_error=e,after_error=f)
                    else:continue
                rows.append(row)
    assert rows and any(x["kind"]=="race_action" for x in rows)
    out=ROOT/"common-runtime-proof";out.mkdir(exist_ok=True)
    (out/"morning_navigation_replay.json").write_text(json.dumps(rows,sort_keys=True)+"\n")
    print("E65_MORNING_NAVIGATION",json.dumps(rows,sort_keys=True))
    return {"candidate_run_id":46348047331,"candidate_tests":131,"original_archives":[x[1] for x in refs],
        "racecards_checked":sum(x["kind"]=="race_action" for x in rows),
        "menu_originals_checked":sum(x["kind"]=="market_links" for x in rows),
        "additional_race_actions":sum(x["kind"]=="race_action" and not x["before"] and x["after"] for x in rows),
        "additional_market_links":sum(len(x["after"])-len(x["before"]) for x in rows if x["kind"]=="market_links"),
        "source_network_requests":0,"new_live_coverage_credit":0}

def reuse_exact_proof(rid,aid,expected,head):
    run=json.loads(gh(f"actions/runs/{rid}"))
    assert run["head_sha"]==head and run["status"]=="completed" and run["conclusion"]=="success"
    meta=json.loads(gh(f"actions/artifacts/{aid}"));blob=gh(f"actions/artifacts/{aid}/zip")
    assert meta["workflow_run"]["id"]==rid and meta["expired"] is False and meta["digest"]=="sha256:"+expected and sha(blob)==expected
    with zipfile.ZipFile(io.BytesIO(blob)) as z:return json.loads(z.read("summary.json"))

def main():
    assert subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip()==PIN
    workflows()
    prior=reuse_exact_proof(46365021671,15351578585,"4b3e3bbb3ed332e0b377123ba97204d90b46ad2a08629e4d2fa0807f6043d07d","aed3ed5605a1b1cb263a30f066d141b54d090b75")
    assert prior["collector"]=="0680524b2ab6f19eccd8043d927574aa35e0e22a" and prior["incremental"]["early_0830_fixture_verified"] is True
    assert prior["source_network_requests"]==0
    run=json.loads(gh("actions/runs/46365447182"))
    assert run["head_sha"]==PIN and run["status"]=="completed" and run["conclusion"]=="success"
    from diagnostics.kyoto_meeting_handoff import write_stage_checkpoint
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        p=write_stage_checkpoint(Path(d),"daytime_condition",{"day":"20261129","source_only":True})
        checkpoint=json.loads(p.read_text())
        assert checkpoint["complete_handoff"] is False and checkpoint["adaptation_policy_signed"] is False
        assert checkpoint["full_acquisition_certified"] is False
    result={"collector":PIN,"reused_e72":{"run_id":46365021671,"artifact_id":15351578585},"incremental":{"candidate_tests":10,"stage_checkpoint_verified":True,"partial_policy_signed":False},"candidate_run_id":46365447182,"source_network_requests":0,"full_data_acquisition_certified":False}
    out=ROOT/"common-runtime-proof";out.mkdir(exist_ok=True)
    (out/"summary.json").write_text(json.dumps(result,sort_keys=True)+"\n")
    print("E73_INTEGRATED_PROOF",json.dumps(result,sort_keys=True))
if __name__=="__main__":main()
