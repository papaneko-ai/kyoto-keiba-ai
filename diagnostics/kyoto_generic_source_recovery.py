"""Exact completed generic source recovery. Reuse the trusted original readers.
No JRA requests, no new acquisition dispatch, no signing adaptation policies.
A source-run view is not a complete day view; preserve partial evidence."""
import argparse,hashlib,io,json,os,re,socket,subprocess,sys,tempfile,time,zipfile
from datetime import datetime
from pathlib import Path
REPO="papaneko-ai/kyoto-keiba-ai"
READER="2ea08cd5e60fac718390b3c3228ec2b5f297ab6c"
SOURCE="kyoto-meeting-source.yml"
CONDITION="kyoto-meeting-condition-source.yml"
PHASES={"daytime":("pc","sp"),"PC":("pc",),"SP":("sp",),"auxiliary":("auxiliary",)}
def identity(run,rid):
    if (type(rid) is not int or rid<=0 or run.get("id")!=rid
        or run.get("head_repository",{}).get("full_name")!=REPO or run.get("head_branch")!="main"
        or run.get("event")!="workflow_dispatch" or run.get("status")!="completed"
        or not re.fullmatch(r"[0-9a-f]{40}",run.get("head_sha",""))):
        raise ValueError("untrusted_source_run")
    path=run.get("path","").split("@",1)[0]
    title=run.get("display_title") or run.get("name","")
    if path==".github/workflows/"+SOURCE:
        m=re.fullmatch(r"kyoto-meeting:([0-9]{8}):(daytime|PC|SP|auxiliary)(?::[A-Za-z0-9_-]{1,64})?",title)
        if not m:raise ValueError("unsupported_source_phase")
        day=m[1];lanes=PHASES[m[2]]
    elif path==".github/workflows/"+CONDITION:
        m=re.fullmatch(r"kyoto-condition:([0-9]{8})(?::[A-Za-z0-9_-]{1,64})?",title)
        if not m:raise ValueError("condition_title")
        day=m[1];lanes=("moisture","cushion")
    else:raise ValueError("untrusted_source_workflow")
    datetime.strptime(day,"%Y%m%d")
    return day,lanes
def exact_inventory(doc,rid,day,lanes):
    rows=doc["artifacts"]
    if not isinstance(rows,list) or type(doc.get("total_count")) is not int or doc["total_count"]!=len(rows):
        raise ValueError("incomplete_artifact_index")
    found={};errors={}
    for lane in lanes:
        name=f"kyoto-{lane}-{rid}-{day}"
        matches=[a for a in rows if isinstance(a,dict) and a.get("name")==name]
        if len(matches)!=1:
            errors[lane]="ARTIFACT_ABSENT" if not matches else "ARTIFACT_AMBIGUOUS"
            continue
        a=matches[0]
        if (type(a.get("id")) is not int or a["id"]<=0 or a.get("expired") is not False
            or type(a.get("size_in_bytes")) is not int or a["size_in_bytes"]<=0
            or not re.fullmatch(r"sha256:[0-9a-f]{64}",a.get("digest") or "")
            or (a.get("workflow_run") is not None and a["workflow_run"].get("id")!=rid)):
            errors[lane]="ARTIFACT_IDENTITY_UNESTABLISHED";continue
        found[lane]={**a,"workflow_run":{"id":rid}}
    return found,errors
def source_inventory(api,rid,day,lanes):
    """Incomplete repository responses cannot erase a known, exactly
    enumerated sibling. Exact-name queries never imply full-run inventory."""
    path=f"repos/{REPO}/actions/runs/{rid}/artifacts?per_page=100"
    try:
        all_rows=api(path)
        exact_inventory(all_rows,rid,day,lanes)
        return all_rows,True,{}
    except Exception:
        rows=[];errors={}
        from urllib.parse import quote
        for lane in lanes:
            name=f"kyoto-{lane}-{rid}-{day}"
            try:
                part=api(path+"&name="+quote(name,safe=""))
                if any(a.get("name")!=name for a in part["artifacts"]):
                    raise ValueError("exact_name_response_mismatch")
                exact_inventory(part,rid,day,(lane,))
                rows.extend(part["artifacts"])
            except Exception:
                errors[lane]="ARTIFACT_INDEX_UNAVAILABLE"
        return {"total_count":len(rows),"artifacts":rows},False,errors

def recover(rid,run,inventory,*,gather,key,api,fetch_zip,deadline,inventory_complete=True,inventory_errors=None):
    day,lanes=identity(run,rid)
    found,errors=exact_inventory(inventory,rid,day,lanes)
    if inventory_errors:
        if not set(inventory_errors)<=set(lanes):raise ValueError("invalid_inventory_error_scope")
        for lane,reason in inventory_errors.items():
            found.pop(lane,None);errors[lane]=reason
    by_name={a["name"]:a for a in found.values()}
    # Every lane has a single exact archive identity. Cache only verified
    # encrypted ZIP bytes; never repeat a successful download.
    cache={}
    failed={}
    def checked_zip(a):
        aid=a["id"]
        if aid in failed:raise ValueError(failed[aid])
        if aid not in cache:
            try:
                blob=fetch_zip(aid)
                if len(blob)!=a["size_in_bytes"] or hashlib.sha256(blob).hexdigest()!=a["digest"][7:]:
                    raise ValueError("artifact_zip_digest")
                cache[aid]=blob
            except Exception as exc:
                failed[aid]="artifact_zip_digest" if str(exc)=="artifact_zip_digest" else "artifact_zip_unavailable"
                raise ValueError(failed[aid]) from None
        return cache[aid]
    def scoped(path):
        if path==f"repos/{REPO}/actions/artifacts?per_page=100&page=1":
            return {"total_count":len(found),"artifacts":list(found.values())}
        if path==f"repos/{REPO}/actions/runs/{rid}":return run
        raise ValueError("outside_exact_source_scope")
    def download(run_id,name,folder):
        if run_id!=rid or name not in by_name:raise ValueError("outside_exact_artifact_scope")
        a=by_name[name];blob=checked_zip(a)
        with zipfile.ZipFile(io.BytesIO(blob)) as z:
            files=[v for v in z.infolist() if not v.is_dir()]
            if (len(files)!=2 or {Path(v.filename).name for v in files}!={"manifest.json","originals.tar.gz.aesgcm"}
                or any(".." in Path(v.filename).parts or v.file_size<=0 or v.file_size>len(blob)*5+1000000 for v in files)):
                raise ValueError("archive_member_identity")
            for v in files:(Path(folder)/Path(v.filename).name).write_bytes(z.read(v))
    def read_archive(target_day,run_id,lane,aid,folder,key):
        if target_day!=day or str(run_id)!=str(rid) or lane not in found or found[lane]["id"]!=aid:
            raise ValueError("outside_exact_archive_scope")
        from diagnostics.kyoto_nov15_encrypted_evidence import decrypt_evidence
        folder=Path(folder);cipher=folder/"cipher";cipher.mkdir();raw=folder/"raw"
        download(rid,found[lane]["name"],cipher)
        decrypt_evidence(cipher,raw,key_hex=key,repo=REPO,run_id=str(rid),day=day)
        return raw,found[lane]["digest"][7:]
    result=gather(day,repo=REPO,key=key,api=scoped,download=download,deadline=deadline,
                  prefer_producer_indexes=False,read_archive=read_archive)
    replayed={v["lane"] for v in result.get("archive_receipts",[]) if v.get("authenticated_originals") is True}
    status={}
    for lane in lanes:
        if lane in errors:state=errors[lane]
        elif lane not in replayed:state="ORIGINAL_REPLAY_UNESTABLISHED"
        else:state="AUTHENTICATED_ORIGINAL_REPLAYED"
        status[lane]={"state":state,"artifact_id":found.get(lane,{}).get("id")}
        if lane in found and found[lane]["id"] in cache:
            status[lane]["verified_archive_sha256"]=found[lane]["digest"][7:]
    # The reader was deliberately scoped to a single completed run. Never
    # report completeness of the whole meeting or automatic code promotion.
    result.update(github_run_listing_complete=False,all_run_metadata_screened=False,
                  full_data_acquisition_certified=False)
    return {"schema":"kyoto_generic_source_recovery.v1","day":day,"source_run_id":rid,
            "source_head_sha":run["head_sha"],"source_conclusion":run.get("conclusion"),
            "lane_status":status,"exact_run_inventory_complete":inventory_complete is True,
            "source_network_requests":0,"automatic_code_promotion":False,"replay":result}
def gh(path,binary=False):
    v=subprocess.check_output(["gh","api",path],stderr=subprocess.DEVNULL,timeout=35)
    return v if binary else json.loads(v)
def denied(*a,**k):raise RuntimeError("source_network_forbidden")
def main():
    p=argparse.ArgumentParser();p.add_argument("--run-id",type=int,required=True);p.add_argument("--reader",type=Path,required=True);p.add_argument("--out",type=Path,required=True);a=p.parse_args()
    assert os.environ["GITHUB_REPOSITORY"]==REPO
    reader=a.reader.resolve()
    assert subprocess.check_output(["git","rev-parse","HEAD"],cwd=reader,text=True,timeout=5).strip()==READER
    # Script execution puts trusted-reader first, not the candidate checkout.
    sys.path.insert(0,str(reader))
    from diagnostics.kyoto_meeting_handoff import gather
    socket.socket.connect=denied;socket.create_connection=denied
    a.out.mkdir(exist_ok=True)
    run=gh(f"repos/{REPO}/actions/runs/{a.run_id}")
    day,lanes=identity(run,a.run_id)
    try:
        listing,complete,errors=source_inventory(gh,a.run_id,day,lanes)
        result=recover(a.run_id,run,listing,gather=gather,key=os.environ["ARCHIVE_KEY"],api=gh,
                       fetch_zip=lambda aid:gh(f"repos/{REPO}/actions/artifacts/{aid}/zip",True),deadline=time.monotonic()+170,
                       inventory_complete=complete,inventory_errors=errors)
    except Exception as exc:
        result={"schema":"kyoto_generic_source_recovery.v1","day":day,"source_run_id":a.run_id,
                "source_head_sha":run["head_sha"],"state":"RECOVERY_UNESTABLISHED","error_class":type(exc).__name__,
                "lane_status":{lane:{"state":"RECOVERY_UNESTABLISHED"} for lane in lanes},
                "exact_run_inventory_complete":False,"source_network_requests":0,"automatic_code_promotion":False}
    (a.out/"report.json").write_text(json.dumps(result,sort_keys=True,ensure_ascii=False)+"\n",encoding="utf8")
    print("GENERIC_SOURCE_RECOVERY "+json.dumps({k:v for k,v in result.items() if k!="replay"},sort_keys=True))
    if result.get("state")=="RECOVERY_UNESTABLISHED":raise SystemExit(1)
if __name__=="__main__":main()
