"""Reopen a known historical original, inject producer interruption and an
unexpected member, and prove actual byte+UTC continuity using the older
independent production reader. No new source request, no live-run claim."""
import copy,hashlib,io,json,os,socket,subprocess,sys,tempfile,zipfile
from pathlib import Path
from diagnostics.kyoto_weekend_capture import seal
from diagnostics.kyoto_nov15_encrypted_evidence import decrypt_evidence
from diagnostics.kyoto_g03_all_races import write_checkpoint
REPO="papaneko-ai/kyoto-keiba-ai";DAY="20261129";RUN=46233921159;ART=15299436164
ARCHIVE="fd18ed9b3a9acbd37d5bff60336f484158b59b67d3664878eb870acacc742652"
SOURCE_HEAD="3cd78e1ae2cc43869c78a59186c4f41541c3828f"
OLD="162377d6be654569fbbf05c6669a1d5b4d549852"
def gh(path,binary=False):
    b=subprocess.check_output(["gh","api",f"repos/{REPO}/{path}"],stderr=subprocess.DEVNULL,timeout=35)
    return b if binary else json.loads(b)
def sha(b):return hashlib.sha256(b).hexdigest()
def deny(*a,**kw):raise RuntimeError("source_network_forbidden")
def read_independent(reader,encrypted,out,run_id):
    env={**os.environ,"PYTHONPATH":str(reader),"KYOTO_TARGET_DAY":DAY}
    for k in ("GH_TOKEN","GITHUB_TOKEN","ARCHIVE_KEY"):env.pop(k,None)
    code=r'''
import json,socket,sys
from pathlib import Path
from diagnostics.kyoto_nov15_encrypted_evidence import decrypt_evidence
from diagnostics.kyoto_g03_independent_partial import verify_partial
from diagnostics.kyoto_impl30_day_coverage import extract_slot
def deny(*a,**kw):raise RuntimeError("network disabled")
socket.socket.connect=deny;socket.create_connection=deny
encrypted,out,rid=sys.argv[1:]
decrypt_evidence(encrypted,out,key_hex="ab"*32,repo="papaneko-ai/kyoto-keiba-ai",run_id=rid,day="20261129")
v=verify_partial(out,expected_day="20261129")
slot=extract_slot(out,"20261129",rid,market_planning_only=True)
r=json.loads((Path(out)/"g03_receipt.json").read_text())
print(json.dumps({"verified_races":v["verified_race_numbers"],"full_12":v["all_12_races_verified"],"receipt_complete":r["complete"],
    "racecards":{n:{"sha256":row["racecard"]["sha256"],"utc":row["racecard"]["utc"]} for n,row in slot["races"].items()},
    "canonical_races":{n:{"state":v["state"],"captured_at_utc":v.get("captured_at_utc")} for n,v in r["races"].items()}}))
'''
    return json.loads(subprocess.check_output([sys.executable,"-c",code,str(encrypted),str(out),str(run_id)],cwd=reader,env=env,text=True,timeout=30))
def main():
    assert os.environ["GITHUB_REPOSITORY"]==REPO
    socket.socket.connect=deny;socket.create_connection=deny
    reader=(Path.cwd()/"existing-reader").resolve()
    assert subprocess.check_output(["git","rev-parse","HEAD"],cwd=reader,text=True).strip()==OLD
    run=gh(f"actions/runs/{RUN}")
    assert run["head_sha"]==SOURCE_HEAD and run["head_branch"]=="main" and run["conclusion"]=="success"
    m=gh(f"actions/artifacts/{ART}")
    assert m["id"]==ART and m["workflow_run"]["id"]==RUN and m["expired"] is False and m["digest"]=="sha256:"+ARCHIVE
    blob=gh(f"actions/artifacts/{ART}/zip",True);assert len(blob)==m["size_in_bytes"] and sha(blob)==ARCHIVE
    with tempfile.TemporaryDirectory() as td:
        p=Path(td);cipher=p/"original";cipher.mkdir();raw=p/"actual"
        with zipfile.ZipFile(io.BytesIO(blob)) as z:
            for n in ("manifest.json","originals.tar.gz.aesgcm"):
                matches=[v for v in z.namelist() if Path(v).name==n];assert len(matches)==1
                (cipher/n).write_bytes(z.read(matches[0]))
        decrypt_evidence(cipher,raw,key_hex=os.environ["ARCHIVE_KEY"],repo=REPO,run_id=str(RUN),day=DAY)
        from diagnostics.kyoto_g03_independent_partial import verify_partial
        valid=verify_partial(raw,expected_day=DAY)["verified_race_numbers"]
        assert 12 in valid,valid
        original=json.loads((raw/"g03_receipt.json").read_text());card=original["races"]["12"]
        name="official_racecard_12.html";b=(raw/("g03_"+name)).read_bytes()
        assert sha(b)==card["original_sha256"]
        meeting=(raw/"official_meeting.html").read_bytes();assert sha(meeting)==original["meeting_sha256"]
        cases=[]
        for index,mode in enumerate(("interrupted_before_parse","unexpected_member_and_missing_mirror"),1):
            source=p/f"source{index}";pc=source/"pc_originals";stage=pc/"g03_tmp";stage.mkdir(parents=True)
            (pc/"official_meeting.html").write_bytes(meeting);(stage/"official_meeting.html").write_bytes(meeting)
            (stage/name).write_bytes(b)
            partial={**original,"complete":False,"prediction_ready":False,"races":{str(n):{"state":"NOT_YET_ATTEMPTED"} for n in range(1,13)}}
            partial["races"]["12"]={"state":"ORIGINAL_SAVED_PENDING_PARSE","original_file":name,"source_url":card["source_url"],
                "original_sha256":sha(b),"original_bytes":len(b),"captured_at_utc":card["captured_at_utc"]}
            write_checkpoint(stage/"g03_receipt.json",partial)
            if index==1:write_checkpoint(pc/"g03_receipt.json",partial)
            else:(source/"unknown_member.txt").write_bytes(b"fixture non-source")
            stage_digest=sha((stage/"g03_receipt.json").read_bytes())
            encrypted=p/f"encrypted{index}";restored=p/f"restored{index}";rid=str(9000+index)
            result=seal(DAY,str(source),str(encrypted),key="ab"*32,repo=REPO,run_id=rid)
            reopened=read_independent(reader,encrypted,restored,rid)
            assert reopened["verified_races"]==[12] and reopened["full_12"] is False and reopened["receipt_complete"] is False,reopened
            assert reopened["racecards"]["12"]["sha256"]==sha(b)
            assert reopened["canonical_races"]["12"]["captured_at_utc"]==card["captured_at_utc"]
            assert reopened["canonical_races"]["12"]["state"]=="ROSTER_AND_START_VERIFIED_OFFLINE"
            assert (restored/("g03_"+name)).read_bytes()==b and sha((restored/"g03_g03_receipt.json").read_bytes())==stage_digest
            assert not (restored/"unknown_member.txt").exists()
            receipt=json.loads((restored/"receipt.json").read_text());assert receipt.get("prediction_ready") is False
            if index==2:
                assert result["roundtrip_verified"] is True and receipt["original_tree_deleted"] is False
                assert len(receipt["rejected_members"])==1
            cases.append({"mode":mode,"independent_old_reader_verified_races":reopened["verified_races"],"raw_sha256":sha(b),
                "original_utc":card["captured_at_utc"],"original_checkpoint_sha256":stage_digest,
                "full_acquisition_certified":False,"unknown_member_excluded":index==2})
        report={"schema":"kyoto_e85_actual_interrupted_original_proof.v1","source_run":RUN,"source_artifact":ART,"archive_sha256":ARCHIVE,
            "source_head":SOURCE_HEAD,"original_day":DAY,"old_reader":OLD,"cases":cases,
            "source_http_requests":0,"new_live_coverage_credit":0,"physical_runner_loss_proved":False}
        out=Path("e85-original-proof");out.mkdir(exist_ok=True)
        (out/"report.json").write_text(json.dumps(report,sort_keys=True)+"\n")
        print("E85_ACTUAL_ORIGINAL "+json.dumps(report,sort_keys=True))
if __name__=="__main__":main()
