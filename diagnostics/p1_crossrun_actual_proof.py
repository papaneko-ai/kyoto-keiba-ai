"""Recheck affected actual bytes, then inject complementary missing families in copies."""
import base64,hashlib,io,json,os,shutil,subprocess,tempfile,types,zipfile
from pathlib import Path
from datetime import datetime,timezone
from zoneinfo import ZoneInfo
from unittest.mock import patch
from diagnostics.kyoto_nov15_encrypted_evidence import decrypt_evidence
from diagnostics.kyoto_g03_independent_partial import verify_partial
from diagnostics.kyoto_impl30_postrace_replay import replay_history
REPO="papaneko-ai/kyoto-keiba-ai";DAY="20261129";OLD="015ab702b6e142bd14f95c31d4c9f79b7c128710"
PC=(46205662799,15288175085,"43b70abc77543b28eeecfb67758b314db92dd123930e744783647afb6997954f","pc")
POST=(46250366576,15306080815,"647accb928afa18890b86cf1933b73cf4d337f589a12dc80aab5691163fbe247","postrace")
def sha(b):return hashlib.sha256(b).hexdigest()
def gh(p):return subprocess.check_output(["gh","api",f"repos/{REPO}/{p}"],timeout=45,stderr=subprocess.DEVNULL)
def deny(*a,**k):raise RuntimeError("source_http_forbidden")
def opened(root,ref):
    rid,aid,expected,lane=ref
    meta=json.loads(gh(f"actions/artifacts/{aid}"));blob=gh(f"actions/artifacts/{aid}/zip")
    assert meta["workflow_run"]["id"]==rid and meta["name"]==f"kyoto-{lane}-{rid}-{DAY}" and not meta["expired"]
    assert meta["digest"]=="sha256:"+expected and sha(blob)==expected and len(blob)==meta["size_in_bytes"]
    cipher=root/(lane+"_cipher");cipher.mkdir()
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        for name in ("manifest.json","originals.tar.gz.aesgcm"):
            matches=[n for n in z.namelist() if Path(n).name==name];assert len(matches)==1
            (cipher/name).write_bytes(z.read(matches[0]))
    out=root/lane;decrypt_evidence(cipher,out,key_hex=os.environ["ARCHIVE_KEY"],repo=REPO,run_id=str(rid),day=DAY)
    return out
def strip(root,role):
    p=root/"receipt.json";r=json.loads(p.read_text())
    remove={role+"_menu.html",role+"_meeting.html","postrace_"+role+"_seed.html"}
    if role=="results":remove|={f"r{n:02d}_result.html" for n in range(1,13)}
    for name in remove:(root/name).unlink(missing_ok=True)
    r["requests"]=[v for v in r["requests"] if v["file"] not in remove]
    r.get("family_seeds",{}).pop(role,None)
    p.write_text(json.dumps(r))
def inventory(root):return {p.name:sha(p.read_bytes()) for p in root.iterdir()}
def main():
    assert os.environ["GITHUB_REPOSITORY"]==REPO
    old=types.ModuleType("old_postrace")
    code=base64.b64decode(json.loads(gh(f"contents/diagnostics/kyoto_impl30_postrace_replay.py?ref={OLD}"))["content"])
    exec(compile(code,"old_postrace","exec"),old.__dict__)
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp);pc=opened(root,PC);post=opened(root,POST)
        cards=verify_partial(pc,expected_day=DAY,include_records=True)
        assert cards["verified_race_numbers"]==list(range(1,13))
        roster={};starts={}
        for n in range(1,13):
            row=cards["observed_records"][str(n)]
            roster[n]=tuple((x["number"],x["frame"],x["name"]) for x in row["runners"])
            starts[n]=datetime.fromisoformat("2026-11-29T"+row["start_time_jst"]+":00").replace(tzinfo=ZoneInfo("Asia/Tokyo")).astimezone(timezone.utc).isoformat()
        original=inventory(post)
        kw=dict(day=DAY,repo=REPO,key=os.environ["ARCHIVE_KEY"],current_run=None,roster=roster,starts=starts)
        with patch("socket.socket.connect",side_effect=deny),patch("socket.create_connection",side_effect=deny):
            before=old.replay_history(None,archive_entries=[(POST[0],post,None)],**kw)
            after=replay_history(None,archive_entries=[(POST[0],post,None)],**kw)
            assert before=={k:v for k,v in after.items() if k!="cross_run_source_support"}
            expected={f:sum(any(v.get("state")!="MISSING_OR_REJECTED" for v in row[f]["observations"]) for row in before["item_chains"]["races"].values()) for f in ("official_result","quinella_payout","bracket_quinella_payout")}
            assert expected["official_result"]==12 and expected["quinella_payout"]>0 and expected["bracket_quinella_payout"]>0
            first=root/"partial_result";second=root/"partial_payout"
            shutil.copytree(post,first);shutil.copytree(post,second)
            strip(first,"payout");strip(second,"results")
            simulated=[(101,first,None),(102,second,None)]
            new=replay_history(None,archive_entries=simulated,**kw)
            support=new["cross_run_source_support"]
            counts={f:sum(row["fields"].get(f,{}).get("state")=="CROSS_RUN_CONTENT_MATCH" for row in support["races"].values()) for f in ("quinella_payout","bracket_quinella_payout")}
            assert counts=={f:expected[f] for f in counts},(counts,expected)
            assert all(row["strict_finality_credit"] is False and row["settlement_authorized"] is False for row in support["races"].values())
            assert all(row["state"]=="NO_EXPLICIT_FINAL_OBSERVATION" for row in new["races"].values())
            assert support==replay_history(None,archive_entries=list(reversed(simulated)),**kw)["cross_run_source_support"]
        assert inventory(post)==original
    result={"day":DAY,"actual_archive_refs":[PC[:3],POST[:3]],"same_run_historical_unchanged":True,"actual_same_run_fields":expected,
        "injected_complementary_missing_families":True,"recovered_content_fields_from_actual_bytes":counts,"synthetic_run_ids":True,"new_historical_credit":0,"strict_finality_credit":0,"source_http_requests":0}
    out=Path("p1-crossrun-actual-proof");out.mkdir(exist_ok=False);(out/"summary.json").write_text(json.dumps(result,sort_keys=True)+"\n")
    print("P1_CROSSRUN_ACTUAL_BYTES",json.dumps(result,sort_keys=True))
if __name__=="__main__":main()
