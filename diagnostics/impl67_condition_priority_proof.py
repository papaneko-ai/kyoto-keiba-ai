"""Read only established original archives through the priority index."""
import json,os,subprocess,tempfile
from pathlib import Path
from diagnostics.kyoto_meeting_source_index import preferred_artifact_pages,MOISTURE_RESEARCH_ARTIFACT
from diagnostics.kyoto_meeting_handoff import gather
REPO=os.environ["GITHUB_REPOSITORY"];DAY="20261129"
def api(path):return json.loads(subprocess.check_output(["gh","api",path],stderr=subprocess.DEVNULL,timeout=30))
errors=[];rows=[]
for page in preferred_artifact_pages(DAY,REPO,api,errors):
    rows.extend(x for x in page if "-cushion-" in x["name"] or "-moisture-" in x["name"])
research=[x for x in rows if x["id"]==MOISTURE_RESEARCH_ARTIFACT]
assert len(research)==1
# Reuse the exact authenticated original rather than fetch source-site data.
def subset(path):
    if "/actions/artifacts?" in path:return {"total_count":len(rows),"artifacts":rows}
    return api(path)
def download(rid,name,target):
    subprocess.run(["gh","run","download",str(rid),"--repo",REPO,"--name",name,"--dir",str(target)],check=True,timeout=30,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
report=gather(DAY,repo=REPO,key=os.environ["ARCHIVE_KEY"],api=subset,download=download)
u=report["condition_union"]
hist=[s for s in report["condition_sources"] if s["source_kind"]=="HISTORICAL_RESEARCH"]
assert len(hist)==1 and hist[0]["artifact_id"]==MOISTURE_RESEARCH_ARTIFACT
assert len({f for x in hist[0]["observation"]["observations"] for f in x["fields"]})==4
assert all(u["prestart_counts"][f]==0 for f in u["prestart_counts"] if "moisture" in f)
out={"priority_condition_archives":len(rows),"historical_moisture_fields":4,"prestart_moisture_credit":0,"source_network_requests":0,"priority_errors":errors,"replay_errors":report["archive_errors"]}
Path("condition-priority-proof").mkdir(exist_ok=True)
Path("condition-priority-proof/summary.json").write_text(json.dumps(out,sort_keys=True)+"\n")
print("E67_CONDITION_PRIORITY",json.dumps(out,sort_keys=True))
