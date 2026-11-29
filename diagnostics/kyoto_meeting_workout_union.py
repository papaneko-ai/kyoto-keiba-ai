"""Generic, read-only workout archive union using the existing original reader."""
import hashlib,io,json,re,tempfile,zipfile
from pathlib import Path
from diagnostics.kyoto_impl33_workout_runtime import eligible_runs,WORKFLOW,GENERIC_WORKOUT,REPO
from diagnostics.kyoto_day_workout_replay import replay
from diagnostics.kyoto_meeting_postrace_union import match_rosters

class Index:
    def __init__(self,get):self.get=get
    def api(self,path):return self.get(path.removeprefix("repos/"+REPO+"/"))

def build(day,coverage,candidates,*,repo,key,get,fetch_zip):
    if repo!=REPO:raise ValueError("workout_repo_identity")
    roster,starts=match_rosters(coverage,candidates)
    bound={}
    for n in starts:
        row=coverage["races"][str(n)]
        names={str(h):name for h,_,name in roster[n]}
        if set(names)!=set(row["horses"]):continue
        bound[str(n)]={"roster":names,"start":row["start_utc"],"named_roster_digest":row["named_roster_digest"]}
    errors=[];receipts=[];archives=[]
    with tempfile.TemporaryDirectory(prefix="kyoto_generic_workout_union_") as tmp:
        runs=eligible_runs(Index(get),day,WORKFLOW,issues=errors)
        for run in runs:
            rid=run["id"]
            try:
                name=f"kyoto-workout-{rid}-{day}"
                rows=get(f"actions/runs/{rid}/artifacts?per_page=100")
                if rows.get("total_count")!=len(rows["artifacts"]):raise ValueError("workout_archive_index")
                matches=[a for a in rows["artifacts"] if a.get("name")==name]
                if len(matches)!=1:raise ValueError("workout_artifact_identity")
                a=matches[0];aid=a["id"];digest=a["digest"]
                if type(aid) is not int or aid<=0 or a.get("expired") is not False or not re.fullmatch(r"sha256:[0-9a-f]{64}",digest):raise ValueError("workout_artifact_metadata")
                wr=a.get("workflow_run")
                if wr is not None and (wr.get("id")!=rid or wr.get("head_sha")!=run.get("head_sha")):raise ValueError("workout_artifact_binding")
                blob=fetch_zip(aid)
                if len(blob)!=a["size_in_bytes"] or hashlib.sha256(blob).hexdigest()!=digest[7:]:raise ValueError("workout_zip_digest")
                target=Path(tmp)/str(rid);target.mkdir()
                with zipfile.ZipFile(io.BytesIO(blob)) as z:
                    seen=set()
                    for f in z.infolist():
                        if f.is_dir():continue
                        p=Path(f.filename);member=p.name
                        if p.is_absolute() or ".." in p.parts or member in seen:raise ValueError("workout_zip_path")
                        seen.add(member)
                        if member=="receipt.json" or re.fullmatch(r"source_[0-9]{3,}\.aesgcm",member):
                            if f.file_size>4_000_032:raise ValueError("workout_member_size")
                            (target/member).write_bytes(z.read(f))
                    if "receipt.json" not in seen:raise ValueError("workout_receipt_missing")
                archives.append((rid,target))
                receipts.append({"run_id":rid,"artifact_id":aid,"archive_sha256":digest[7:]})
            except Exception as exc:errors.append({"run_id":rid,"error_class":type(exc).__name__})
        out=replay(day,bound,archives,bytes.fromhex(key))
    out["errors"]+=errors
    out["archive_receipts"]=receipts
    out["archive_index_complete"]=not out["errors"]
    out["roster_races"]=len(bound)
    out["registered_horses_known"]=sum(len(v["roster"]) for v in bound.values())
    out["covered_horses"]=sum(len(v["horses"]) for v in out["races"].values())
    out["full_data_acquisition_certified"]=False
    return out
