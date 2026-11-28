"""Reuse the pinned independent SP and cushion replayers for day closure.
No source HTTP, no model/market/roster credit, no production writes.
"""
import json, os, subprocess, sys, tempfile, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

REPO="papaneko-ai/kyoto-keiba-ai"
DAYS=("20261128","20261129")
CUSHION_READER_SHA="301916719e5bc0e3a8e392368434f952c16c05db"
MAX_ARCHIVES=16

def download_closure_archive(run,day,lane,root,*,deadline,primary_cap,download=None,read_zip=None,clock=time.monotonic):
    """Reuse the incident exact-ID transport under the caller's existing shared
    deadline. Download recovery alone grants no original-authentication credit.
    Legacy metadata with IDs alone retains its name-only read, never guessing a digest.
    """
    rid=run["id"];row=run["artifacts"][lane]
    if (day not in DAYS or lane not in ("workout","cushion","postrace")
        or type(rid) is not int or rid<=0 or row.get("state")!="PRESENT"
        or not isinstance(row.get("ids"),list) or len(row["ids"])!=1
        or type(row["ids"][0]) is not int or row["ids"][0]<=0
        or type(primary_cap) not in (int,float) or not 0<primary_cap<=25):
        raise ValueError("closure_archive_identity")
    name=f"kyoto-{lane}-{rid}-{day}"
    if download is None:
        def download(rid,name,target,repo,timeout):
            subprocess.run(["gh","run","download",str(rid),"--repo",repo,"--name",name,"--dir",str(target)],
                stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=timeout,check=True)
    left=deadline-clock()
    if left<=0:raise TimeoutError("closure_archive_budget")
    identity=row.get("archive_identity")
    if identity is None:
        cipher=Path(root)/"cipher";cipher.mkdir()
        download(rid,name,cipher,REPO,min(primary_cap,left))
        return cipher,{"state":"LEGACY_NAME_ONLY","artifact_id":row["ids"][0],"source_http_requests":0}
    if (not isinstance(identity,dict) or identity.get("id")!=row["ids"][0]
        or identity.get("name")!=name or identity.get("expired") is not False):
        raise ValueError("closure_archive_metadata_binding")
    if __package__:
        from .kyoto_forensic_continuity import recover_archive_download
    else:
        from kyoto_forensic_continuity import recover_archive_download
    members=("receipt.json",) if lane=="workout" else ("manifest.json","originals.tar.gz.aesgcm")
    return recover_archive_download(rid,identity,root,
        primary=lambda r,n,p,t:download(r,n,p,REPO,t),read_zip=read_zip,clock=clock,
        required_members=members,budget_seconds=min(90,left),primary_limit=primary_cap)

def inventory(metadata,lane):
    rows=metadata["runs"]
    ids=[r["id"] for r in rows]
    if any(type(i) is not int or i<=0 for i in ids) or len(set(ids))!=len(ids):
        raise ValueError("supplemental_run_identity")
    return [{"run_id":r["id"],"event":r["event"],"status":r["status"],
             "artifact_state":r.get("artifacts",{}).get(lane,{}).get("state","ARTIFACT_NOT_INDEXED")}
            for r in sorted(rows,key=lambda r:r["id"])]

def review_sp(day,metadata,*,invoke=None,aggregate=None,clock=time.monotonic,sp_context=None):
    if day not in DAYS:raise ValueError("supplemental_day")
    if invoke is None:
        from diagnostics.kyoto_impl31_handoff_budget import _invoke as invoke
    if aggregate is None:
        from diagnostics.kyoto_impl32_sp_handoff import aggregate
    inv=inventory(metadata,"sp")
    candidates=[r for r in inv if r["status"]=="completed" and r["artifact_state"]=="PRESENT" and r["event"] in ("schedule","workflow_dispatch")]
    end=clock()+90
    def one(r):
        task=("lane",day,REPO,r["run_id"],"SP")
        if day=="20261129" and sp_context is not None:task+=(sp_context,)
        try:return invoke(task,end)
        except Exception as e:return {"error_class":type(e).__name__}
    with ThreadPoolExecutor(max_workers=6) as pool:
        results=list(pool.map(one,candidates[:MAX_ARCHIVES]))
    by={r["run_id"]:v for r,v in zip(candidates,results)}
    entries=[{"run":{"id":r["run_id"],"event":r["event"],"status":r["status"]},
              "source_assessment":{"SP":by.get(r["run_id"],{})}} for r in inv]
    result=aggregate(day,entries)
    if (result.get("schema")!="kyoto_impl32_sp_handoff.v1" or result.get("day")!=day or
        result.get("race_denominator")!=12 or any(result.get(k) is not False for k in
            ("pc_denominator_modified","prestart_certified","market_verified","live_acquisition_certified"))):
        raise ValueError("sp_ledger_identity")
    result.update(source_run_index_complete=metadata["index_complete"] is True,
                  source_inventory=inv,source_http_requests=0,
                  archive_bound_exceeded=len(candidates)>MAX_ARCHIVES,
                  replay_errors=[{"run_id":r["run_id"],"error_class":str(v.get("error_class","SP_ORIGINAL_NOT_VERIFIED"))}
                    for r,v in zip(candidates,results) if v.get("source_original_sha_utc_checked") is not True])
    if day=="20261129" and sp_context is not None:
        result["verified_market_slots"]=[]
        for r,v in zip(candidates,results):
            s=v.get("sp_market_slot")
            if (v.get("ciphertext_authenticated") is True and v.get("source_original_sha_utc_checked") is True and isinstance(s,dict) and s.get("day")==day and s.get("run_id")==str(r["run_id"]) and isinstance(s.get("races"),dict)):
                result["verified_market_slots"].append(s)
    return result

def replay_cushions(day,coverage,archives,read,combine):
    """Only use independently authenticated originals; reuse exact combine."""
    if day not in DAYS:raise ValueError("supplemental_day")
    ids=[rid for rid,_ in archives]
    if any(type(i) is not int or i<=0 for i in ids) or len(ids)!=len(set(ids)) or len(ids)>MAX_ARCHIVES:
        raise ValueError("cushion_archive_identity")
    observations=[];errors=[]
    for rid,path in archives:
        try:
            v=read(rid,Path(path))
            if not isinstance(v,dict) or v.get("day")!=day:
                raise ValueError("cushion_original_not_verified")
            observations.append((rid,v))
        except Exception as e:errors.append({"run_id":rid,"error_class":type(e).__name__})
    result=combine(day,coverage,observations)
    if (result.get("schema")!="kyoto_impl36_cushion_day.v1" or result.get("day")!=day or
        result.get("race_denominator")!=12 or set(result.get("races",{}))!={str(n) for n in range(1,13)} or
        result.get("prediction_ready") is not False or result.get("full_data_acquisition_certified") is not False):
        raise ValueError("cushion_ledger_identity")
    result.update(source_http_requests=0,authenticated_observations=[{"run_id":str(rid),"observation":v} for rid,v in observations],replay_errors=errors)
    return result

def review_cushion(day,metadata,coverage,key,reader):
    inv=inventory(metadata,"cushion")
    candidates=[r for r in inv if r["status"]=="completed" and r["artifact_state"]=="PRESENT"]
    reader=Path(reader).resolve()
    if subprocess.check_output(["git","rev-parse","HEAD"],cwd=reader,text=True,stderr=subprocess.DEVNULL,timeout=5).strip()!=CUSHION_READER_SHA:
        raise ValueError("cushion_reader_revision")
    errors=[];archives=[];transports=[];end=time.monotonic()+75
    by_id={r["id"]:r for r in metadata["runs"]}
    with tempfile.TemporaryDirectory(prefix="kyoto_closure_cushion_") as tmp:
        root=Path(tmp)
        for r in candidates[:MAX_ARCHIVES]:
            rid=r["run_id"]
            try:
                left=end-time.monotonic()
                if left<=0:raise TimeoutError()
                target=root/str(rid);target.mkdir()
                cipher,transport=download_closure_archive(by_id[rid],day,"cushion",target,deadline=end,primary_cap=20)
                transports.append({"run_id":rid,**transport})
                archives.append([rid,str(cipher)])
            except Exception as e:errors.append({"run_id":rid,"error_class":type(e).__name__})
        config=root/"config.json";config.write_text(json.dumps({"day":day,"coverage":coverage,"archives":archives}),encoding="utf8")
        env={"PATH":os.environ.get("PATH",""),"PYTHONPATH":str(reader),"PYTHONUTF8":"1","ARCHIVE_KEY":key,"KYOTO_TARGET_DAY":day}
        raw=subprocess.check_output([sys.executable,str(Path(__file__).resolve()),str(config)],cwd=reader,env=env,stderr=subprocess.DEVNULL,timeout=75)
        if len(raw)>5_000_000:raise ValueError("cushion_replay_size")
        result=json.loads(raw)
    if (result.get("day")!=day or result.get("schema")!="kyoto_impl36_cushion_day.v1" or
        result.get("source_http_requests")!=0 or result.get("prediction_ready") is not False or
        result.get("full_data_acquisition_certified") is not False):
        raise ValueError("cushion_replay_identity")
    result["replay_errors"]+=errors
    result.update(reader_sha=CUSHION_READER_SHA,source_inventory=inv,source_run_index_complete=metadata["index_complete"] is True,
                  archive_transport=transports,
                  archive_bound_exceeded=len(candidates)>MAX_ARCHIVES,
                  all_present_archives_replayed=not result["replay_errors"] and len(candidates)==len(archives))
    return result

def main():
    from diagnostics.kyoto_nov15_encrypted_evidence import decrypt_evidence
    from diagnostics.kyoto_impl36_cushion_capture import replay
    from diagnostics.kyoto_impl36_cushion_day import combine
    c=json.loads(Path(sys.argv[1]).read_text(encoding="utf8"))
    day=c["day"];key=os.environ["ARCHIVE_KEY"]
    if os.environ.get("KYOTO_TARGET_DAY")!=day:raise ValueError("cushion_target_day")
    def read(rid,cipher):
        with tempfile.TemporaryDirectory(prefix="kyoto_closure_cushion_raw_") as d:
            raw=Path(d)/"raw"
            decrypt_evidence(cipher,raw,key_hex=key,repo=REPO,run_id=str(rid))
            return replay(raw,day)
    print(json.dumps(replay_cushions(day,c["coverage"],c["archives"],read,combine),sort_keys=True,allow_nan=False))
if __name__=="__main__":main()
