"""Reproduce mixed-lane handoff with exact historical source originals.
The encrypted mixed fixture is simulated, not a newly captured original.
No actual source HTTP or newly certified historical cells.
"""
import hashlib,io,json,os,re,shutil,socket,subprocess,tempfile,zipfile
from pathlib import Path
from diagnostics.kyoto_meeting_handoff import gather
from diagnostics.kyoto_nov15_encrypted_evidence import decrypt_evidence,encrypt_evidence
from diagnostics.kyoto_weekend_postflight import check_originals
from diagnostics.kyoto_impl31_sp_saved_roster_audit import assess_checked
from diagnostics.kyoto_impl39_sp_market_union import context,assess
from diagnostics.kyoto_impl30_day_coverage import extract_slot,combine
REPO="papaneko-ai/kyoto-keiba-ai";DAY="20261129";RID=46218138450
HEAD="0f2f5d38ca020f7a2b7942abb2860515ce9f08a0"
ARTS={"pc":(15293191028,"43639b09126e5b41dbd5dc570960d549719bc71c7324a48b87808e6fae0691b6"),"sp":(15292758159,"49de026887b88b582665f80f8b2c3c0729a7a343ace78c8a8831d4d1471dac0b")}
KEY="ab"*32
def sha(b):return hashlib.sha256(b).hexdigest()
def gh(path,binary=False):
    raw=subprocess.check_output(["gh","api",f"repos/{REPO}/{path}"],stderr=subprocess.DEVNULL,timeout=40)
    return raw if binary else json.loads(raw)
def deny(*a,**kw):raise RuntimeError("source_network_forbidden")
def open_exact(root,lane):
    aid,digest=ARTS[lane]
    m=gh(f"actions/artifacts/{aid}")
    assert m["id"]==aid and m["workflow_run"]["id"]==RID and m["expired"] is False and m["digest"]=="sha256:"+digest
    blob=gh(f"actions/artifacts/{aid}/zip",True)
    assert sha(blob)==digest and len(blob)==m["size_in_bytes"]
    cipher=root/(lane+"-cipher");cipher.mkdir()
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        for n in ("manifest.json","originals.tar.gz.aesgcm"):
            names=[v for v in z.namelist() if Path(v).name==n];assert len(names)==1
            (cipher/n).write_bytes(z.read(names[0]))
    out=root/lane
    decrypt_evidence(cipher,out,key_hex=os.environ["ARCHIVE_KEY"],repo=REPO,run_id=str(RID),day=DAY)
    return out
def sp_name(n):
    return n=="sp_discovery_receipt.json" or n=="sp_all12_receipt.json" or re.fullmatch(r"official_sp_discovery_[1-6]\.html",n) or re.fullmatch(r"r(?:0[1-9]|1[0-2])_(?:official_sp_.*\.html|sp_receipt\.json)",n)
def simulated_gather(root,enc_by_lane):
    # Re-encrypted fixture; this metadata is deliberately isolated from GitHub.
    # Original run/UTC stay bound, but no new real artifact ID is claimed.
    inv=[{"id":9000+i,"name":f"kyoto-{lane}-{RID}-{DAY}","expired":False,"workflow_run":{"id":RID}}
         for i,lane in enumerate(enc_by_lane,1)]
    names={a["name"]:lane for a,lane in zip(inv,enc_by_lane)}
    def api(path):
        if "/artifacts?" in path:return {"total_count":len(inv),"artifacts":inv}
        if path.endswith("/actions/runs/"+str(RID)):
            return {"id":RID,"head_repository":{"full_name":REPO},"head_branch":"main","event":"workflow_dispatch",
                    "status":"completed","conclusion":"failure","path":".github/workflows/kyoto-meeting-source.yml"}
        raise ValueError("isolated_fixture_api")
    def download(rid,name,target):
        assert rid==RID
        for f in enc_by_lane[names[name]].iterdir():shutil.copyfile(f,target/f.name)
    return gather(DAY,repo=REPO,key=KEY,api=api,download=download)
def main():
    assert os.environ["GITHUB_REPOSITORY"]==REPO
    socket.socket.connect=deny;socket.create_connection=deny
    run=gh(f"actions/runs/{RID}")
    assert run["head_sha"]==HEAD and run["head_branch"]=="main" and run["conclusion"]=="success"
    with tempfile.TemporaryDirectory() as td:
        p=Path(td);actual_pc=open_exact(p,"pc");sp=open_exact(p,"sp")
        # The affected boundary is roster/market handoff, not the previously
        # verified hundreds of horse profiles. Keep only the actual
        # source originals needed for this narrow comparison.
        pc=p/"pc-scope";pc.mkdir()
        for f in actual_pc.iterdir():
            if f.name in ("receipt.json","official_meeting.html","g03_receipt.json","g03_source_verification.json") or re.fullmatch(r"g03_official_racecard_[0-9]{2}\.html",f.name):
                shutil.copyfile(f,pc/f.name)
                assert sha(f.read_bytes())==sha((pc/f.name).read_bytes())
        assert (pc/"g03_receipt.json").is_file()
        baseline=extract_slot(pc,DAY,RID)
        print("E86_SCOPED_PC_ROSTER",len(baseline["races"]),flush=True)
        pc_context=context([baseline],DAY)
        post=check_originals(sp,day=DAY,channel="SP")
        assert post["state"]!="SP_PROVENANCE_REJECTED"
        sp_slot=assess(sp,DAY,RID,post,assess_checked(sp,DAY,post),pc_context)
        assert sp_slot.get("market_original_observations"),"historical SP market originals missing"
        pc_only=combine(DAY,[baseline])
        expected=combine(DAY,[baseline],sp_slots=[sp_slot])
        assert expected["totals"]["racecards"]>=pc_only["totals"]["racecards"]
        mixed=p/"mixed";mixed.mkdir()
        for f in pc.iterdir():
            if f.is_file() and not sp_name(f.name):shutil.copyfile(f,mixed/f.name)
        for f in sp.iterdir():
            if f.is_file() and sp_name(f.name):
                dst=mixed/f.name
                assert not dst.exists()
                shutil.copyfile(f,dst)
                assert sha(f.read_bytes())==sha(dst.read_bytes())
        mixed_enc=p/"mixed-encrypted"
        encrypt_evidence(mixed,mixed_enc,key_hex=KEY,repo=REPO,run_id=str(RID),day=DAY)
        report=simulated_gather(p,{"pc":mixed_enc})
        got=report["day_source_coverage"];receipts=report["archive_receipts"]
        assert len(receipts)==1 and receipts[0]["artifact_id"]==9001 and receipts[0]["lane"]=="pc",receipts
        assert receipts[0]["embedded_sp_market_originals"]==len(sp_slot["market_original_observations"])
        assert receipts[0]["embedded_sp_replayed_races"]==len(sp_slot["races"])
        for k in ("racecards","quinella","bracket_quinella","paired_same_slot_races"):
            assert got["totals"][k]==expected["totals"][k],(k,got["totals"],expected["totals"])
        # Corrupt one SP card inside the mixed fixture, leave all PC originals.
        chosen=next(x for x in post["source_rows"] if re.fullmatch(r"r[0-9]{2}_official_sp_racecard\.html",x["filename"]))
        damaged=mixed/chosen["filename"];damaged.write_bytes(damaged.read_bytes()+b"\ncorrupt")
        bad_enc=p/"damaged-encrypted"
        encrypt_evidence(mixed,bad_enc,key_hex=KEY,repo=REPO,run_id=str(RID),day=DAY)
        bad=simulated_gather(p,{"pc":bad_enc})
        assert bad["day_source_coverage"]["totals"]["racecards"]>=pc_only["totals"]["racecards"]
        assert not bad["full_data_acquisition_certified"] and not report["full_data_acquisition_certified"]
        # Never erase the valid PC path when SP receipt fails.
        assert all((mixed/f.name).read_bytes()==f.read_bytes() for f in pc.iterdir())
        result={"schema":"kyoto_e86_mixed_actual_original_proof.v1","source_run":RID,"source_head":HEAD,
            "source_archives":ARTS,"simulated_mixed_archive":True,"scope":"ACTUAL_PC_ROSTER_AND_SP_MARKET_ORIGINALS_ONLY","original_sp_market_observations":len(sp_slot["market_original_observations"]),
            "mixed_replayed_sp_market_observations":receipts[0]["embedded_sp_market_originals"],
            "pc_only":{k:pc_only["totals"][k] for k in ("racecards","quinella","bracket_quinella","paired_same_slot_races")},
            "mixed":{k:got["totals"][k] for k in ("racecards","quinella","bracket_quinella","paired_same_slot_races")},
            "separate_reader_totals_match":True,"pc_survives_sp_corruption":True,
            "corrupted_sp_original":chosen["filename"],"source_http_requests":0,"new_actual_coverage_credit":0,
            "live_sp_fallback_proved":False}
        out=Path("e86-actual-mixed");out.mkdir(exist_ok=True)
        (out/"report.json").write_text(json.dumps(result,sort_keys=True)+"\n")
        print("E86_ACTUAL_MIXED "+json.dumps(result,sort_keys=True))
if __name__=="__main__":main()
