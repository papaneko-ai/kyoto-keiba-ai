import json,hashlib,io,zipfile,subprocess,os
from pathlib import Path
from diagnostics.kyoto_impl43_postrace_items import chains,FIELDS
def gh(path):return subprocess.check_output(["gh","api",f"repos/{os.environ['GITHUB_REPOSITORY']}/{path}"],stderr=subprocess.DEVNULL,timeout=45)
aid=15351240883;raw=gh(f"actions/artifacts/{aid}/zip");meta=json.loads(gh(f"actions/artifacts/{aid}"))
expected="b166c84681b5258a9cfdce2d17e1cb52bb8a5b54ac8a15a24cbb3c3f10d67969"
assert meta["workflow_run"]["id"]==46361650514 and meta["digest"]=="sha256:"+expected and hashlib.sha256(raw).hexdigest()==expected
with zipfile.ZipFile(io.BytesIO(raw)) as z:old=json.loads(z.read("review.json"))["postrace_isolated_replay"]["item_chains"]
entries={}
for n,rows in old["races"].items():
    runs={}
    for f in FIELDS:
        for v in rows[f]["observations"]:
            rid=v["run_id"];r=runs.setdefault(rid,{"run_id":rid,"items":{"fields":{},"errors":{}}})
            if v["state"]=="MISSING_OR_REJECTED":r["items"]["errors"][f]=v["reason"]
            else:r["items"]["fields"][f]={k:x for k,x in v.items() if k!="run_id"}
    entries[int(n)]=list(runs.values())
new=chains(entries,old["day"])
assert new==chains({n:rows[::-1] for n,rows in entries.items()},old["day"])
preserved=0;changed=[]
for n,rows in old["races"].items():
    for f in FIELDS:
        prior=rows[f];now=new["races"][n][f]
        assert prior["observations"]==now["observations"] and prior["revisions"]==now["revisions"]
        assert prior["settlement_authorized"] is now["settlement_authorized"] is False
        if prior["state"]!=now["state"]:changed.append({"race":n,"field":f,"before":prior["state"],"after":now["state"]})
        preserved+=1
assert preserved==36
out=Path("chronology-proof");out.mkdir(exist_ok=True)
summary={"actual_chains_preserved":preserved,"actual_state_changes":changed,"new_source_http_requests":0,"new_finality_credit":0,"settlement_authorized":False}
(out/"summary.json").write_text(json.dumps(summary,sort_keys=True)+"\n")
print("E70_CHRONOLOGY",json.dumps(summary,sort_keys=True))
