"""Compare the exact previous and candidate generic handoff adapters on one
actual authenticated cancelled-runner card. No live source requests."""
import copy,json,os,socket,subprocess,sys,tempfile
from pathlib import Path
from diagnostics.impl89_actual_prestart_features import REFS,open_source
from diagnostics.impl90_actual_p3_replay import load_features,canonical,sha,require
from diagnostics.kyoto_impl30_day_coverage import extract_slot,combine
from diagnostics.kyoto_meeting_weight_adapter import overlay,FIELDS
DAY="20261129";REPO="papaneko-ai/kyoto-keiba-ai";NEW="aead605246ef5df22754cb9d2a198a97e8fae0e9";OLD="e3a71dbee061fab57ec489aeaddddf7ea81bd410"
def denied(*a,**k):raise RuntimeError("source network forbidden")
def child():
    # Same real input bytes/coverage; old checkout uses its own exact adapter.
    cfg=json.loads(Path(sys.argv[2]).read_text());ref=cfg["ref"];root=Path(cfg["root"])
    from diagnostics.kyoto_meeting_weight_adapter import overlay as old_overlay
    socket.socket.connect=denied;socket.create_connection=denied
    out,report=old_overlay(DAY,cfg["base"],[],{(ref[0],ref[2]):(root,{"artifact_id":ref[1],"archive_sha256":ref[4]})},{int(n):[v] for n,v in cfg["named"].items()},os.environ["ARCHIVE_KEY"])
    Path(sys.argv[3]).write_bytes(canonical({"out":out,"report":report}))
def main():
    from diagnostics.kyoto_meeting_weight_adapter import apply_cancellations
    require(os.environ["GITHUB_REPOSITORY"]==REPO,"repo")
    require(subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip()==NEW,"candidate pin")
    old=Path(os.environ["OLD_COLLECTOR"]).resolve()
    require(subprocess.check_output(["git","rev-parse","HEAD"],cwd=old,text=True).strip()==OLD,"baseline pin")
    socket.socket.connect=denied;socket.create_connection=denied
    key=os.environ["ARCHIVE_KEY"];data=load_features(key)
    cancel=[r for r in data["rows"] if r["cancelled_at_selected_card"]];require(len(cancel)==1,"actual cancelled runner")
    target=cancel[0];n=target["race"];horse=str(target["number"]);rid=target["racecard"]["run_id"]
    ref=next(r for r in REFS if r[0]==rid)
    with tempfile.TemporaryDirectory() as d:
        folder=Path(d);root=open_source(folder,ref,DAY,key)
        slot=extract_slot(root,DAY,rid)
        base=combine(DAY,[slot])
        row=base["races"][str(n)]
        require(row["state"]=="ROSTER_VERIFIED" and row["racecard"]["sha256"]==target["racecard"]["source_sha256"],"actual card")
        named={}
        for sn,r in slot["races"].items():
            xs=[v for v in data["rows"] if v["race"]==int(sn)]
            names=sorted((v["number"],v["frame"],v["horse_name"]) for v in xs)
            if sha(canonical(names))==r["named_roster_digest"]:named[sn]=names
        cfg={"root":str(root),"ref":list(ref),"base":base,"named":named}
        cp=folder/"config.json";cp.write_bytes(canonical(cfg));outp=folder/"old.json"
        env={"PATH":os.environ["PATH"],"PYTHONPATH":str(old),"PYTHONUTF8":"1","ARCHIVE_KEY":key}
        subprocess.run([sys.executable,str(old/"diagnostics/impl96_actual_generic_cancellation_proof.py"),"--old",str(cp),str(outp)],cwd=old,env=env,check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=90)
        before=json.loads(outp.read_text())["out"]
        records={(rid,ref[2]):(root,{"artifact_id":ref[1],"archive_sha256":ref[4]})}
        after,report=overlay(DAY,base,[],records,{int(k):[v] for k,v in named.items()},key)
        require(before["totals"]==after["totals"],"numeric totals changed")
        require(all(before["races"][str(n)]["horses"][horse][f]["state"]=="MISSING" and after["races"][str(n)]["horses"][horse][f]["state"]=="VERIFIED_NOT_APPLICABLE" for f in FIELDS),"actual applicability repair")
        proofs=report["cancellation_replay"]["proofs"];require(proofs[str(n)]["cancelled_horses"]==[int(horse)],"actual cancelled identity")
        require(len(report["cancellation_replay"]["applied"])==2,"two cells only")
        # Remove only the two corrected entries and compare all other bytes.
        restored=copy.deepcopy(after)
        for f in FIELDS:
            restored["races"][str(n)]["horses"][horse][f]=before["races"][str(n)]["horses"][horse][f]
        restored["races"][str(n)]["missing"]=before["races"][str(n)]["missing"]
        require(restored==before,"unrelated coverage changed")
        invalid=copy.deepcopy(proofs);invalid[str(n)]["sha256"]="0"*64
        require(apply_cancellations(DAY,base,invalid)==(base,[]),"tampered source proof")
        require(apply_cancellations(DAY,after,proofs)==(after,[]),"idempotence")
        out={"schema":"kyoto_e96_actual_generic_cancellation.v1","day":DAY,"race":n,"horse":int(horse),"prior_collector":OLD,"candidate":NEW,
            "source_run":rid,"source_artifact":ref[1],"source_archive_sha256":ref[4],"card_sha256":target["racecard"]["source_sha256"],
            "prior_missing_cells":2,"new_not_applicable_cells":2,"numeric_totals_unchanged":True,"unrelated_coverage_unchanged":True,"tampered_proof_rejected":True,"idempotent":True,"source_http_requests":0,"new_fixed_item_credit":0}
    root=Path(os.environ["GITHUB_WORKSPACE"])/"e96-cancellation";root.mkdir(exist_ok=False)
    (root/"summary.json").write_bytes(canonical(out)+b"\n")
    print("E96_ACTUAL_CANCELLATION "+json.dumps(out,sort_keys=True),flush=True)
if __name__=="__main__":
    if len(sys.argv)>1 and sys.argv[1]=="--old":child()
    else:main()
