"""Scoped actual-original connection proof, no third-party or JRA source HTTP."""
import hashlib,io,json,os,subprocess,zipfile
from pathlib import Path
from unittest.mock import patch
from diagnostics.kyoto_meeting_handoff import gather
from diagnostics.kyoto_meeting_workout_union import build
from diagnostics.kyoto_impl33_workout_runtime import WORKFLOW,GENERIC_WORKOUT
REPO="papaneko-ai/kyoto-keiba-ai";DAY="20261129";KEY=os.environ["ARCHIVE_KEY"]
CORE=[(46205662799,15288175085,"pc"),(46220809699,15293907230,"auxiliary")]
WORKOUT=[(46220963297,15294125941),(46225386726,15296120945),(46229701730,15297627007),(46234055828,15298668643)]
def gh(path,binary=False):
    b=subprocess.check_output(["gh","api",f"repos/{REPO}/{path}"],timeout=40,stderr=subprocess.DEVNULL)
    return b if binary else json.loads(b)
def checked(aid,rid,name):
    a=gh(f"actions/artifacts/{aid}")
    assert a["id"]==aid and a["name"]==name and a["workflow_run"]["id"]==rid and a["expired"] is False
    b=gh(f"actions/artifacts/{aid}/zip",True)
    assert a["digest"]=="sha256:"+hashlib.sha256(b).hexdigest()
    return a,b
def deny(*a,**kw):raise RuntimeError("source_network_forbidden")
def main():
    items=[];originals={};workout_runs=[];workout_items={};workout_blobs={}
    for rid,aid,lane in CORE:
        a,b=checked(aid,rid,f"kyoto-{lane}-{rid}-{DAY}")
        items.append(a);originals[(rid,a["name"])]=b
    for rid,aid in WORKOUT:
        a,b=checked(aid,rid,f"kyoto-workout-{rid}-{DAY}")
        run=gh(f"actions/runs/{rid}")
        assert run["id"]==rid and run["head_branch"]=="main" and run["head_repository"]["full_name"]==REPO
        workout_runs.append(run);workout_items[rid]=a;workout_blobs[aid]=b
    def api(path):
        if "/actions/artifacts?" in path:return {"total_count":len(items)+1,"artifacts":items}
        return gh(path.removeprefix("repos/"+REPO+"/"))
    def download(rid,name,folder):
        with zipfile.ZipFile(io.BytesIO(originals[(rid,name)])) as z:
            for n in z.namelist():
                assert ".." not in Path(n).parts and not Path(n).is_absolute()
            z.extractall(folder)
    def loader(day,coverage,candidates):
        def get(path):
            if "/runs?" in path:
                rows=workout_runs if f"/{WORKFLOW}/runs?" in path else []
                return {"total_count":len(rows),"workflow_runs":rows}
            if "/artifacts?" in path:
                rid=int(path.split("/runs/")[1].split("/")[0])
                a=workout_items[rid]
                return {"total_count":1,"artifacts":[a]}
            raise ValueError(path)
        return build(day,coverage,candidates,repo=REPO,key=KEY,get=get,fetch_zip=lambda aid:workout_blobs[aid])
    with patch("socket.socket.connect",side_effect=deny),patch("socket.create_connection",side_effect=deny):
        report=gather(DAY,repo=REPO,key=KEY,api=api,download=download,workout_loader=loader)
    u=report["workout_union"]
    assert report["day_source_coverage"]["totals"]["racecards"]==12
    assert u["roster_races"]==12 and u["registered_horses_known"]>0,u
    assert u["authenticated_snapshots"]>0 and u["covered_horses"]>0,u.get("errors")
    assert len(u["archive_receipts"])==len(WORKOUT),u.get("errors")
    assert u["source_http_requests"]==0 and not u["full_data_acquisition_certified"]
    result={k:u[k] for k in ("roster_races","registered_horses_known","covered_horses","authenticated_snapshots","unique_eligible_snapshots","archive_receipts","errors","source_http_requests")}
    result.update(scope="four_actual_workout_archives_and_two_actual_official_archives_not_full_inventory",full_data_acquisition_certified=False)
    out=Path("generic-workout-proof");out.mkdir()
    (out/"summary.json").write_text(json.dumps(result,sort_keys=True)+"\n")
    print("E47_WORKOUT_ORIGINAL_PROOF",json.dumps(result,sort_keys=True))
if __name__=="__main__":main()
