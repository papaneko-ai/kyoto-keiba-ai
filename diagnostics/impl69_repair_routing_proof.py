"""Targeted repair routing replay of the immutable fixed 89-row review."""
import json,hashlib,io,zipfile,subprocess,os,collections
from pathlib import Path
from diagnostics.kyoto_day_item_repair_worklist import build,moisture_recovery
REPO=os.environ["GITHUB_REPOSITORY"]
rid=46361650514;aid=15351240883
def gh(path):return subprocess.check_output(["gh","api",f"repos/{REPO}/{path}"],timeout=45,stderr=subprocess.DEVNULL)
meta=json.loads(gh(f"actions/artifacts/{aid}"));raw=gh(f"actions/artifacts/{aid}/zip")
expected="b166c84681b5258a9cfdce2d17e1cb52bb8a5b54ac8a15a24cbb3c3f10d67969"
assert meta["workflow_run"]["id"]==rid and meta["digest"]=="sha256:"+expected and hashlib.sha256(raw).hexdigest()==expected
with zipfile.ZipFile(io.BytesIO(raw)) as z:
    review=json.loads(z.read("review.json"));old=json.loads(z.read("day_item_repair_worklist.json"))
new=build(review);assert new==build(review)
assert len(old["repair_rows"])==len(new["repair_rows"])==89
assert {x["cell_id"] for x in old["repair_rows"]}=={x["cell_id"] for x in new["repair_rows"]}
for k in ("verified_bound_cells","applicability_rows","coverage_counts","root_causes_closed","full_acquisition_certified"):
    assert new[k]==old[k],k
actions=collections.Counter(x["next_action"] for x in new["repair_rows"])
assert actions["VERIFY_EXISTING_INDEPENDENT_CONDITION_CAPTURE_AT_NEXT_MEETING"]==48
assert actions["ACQUIRE_OFFICIAL_SALE_REPORT_AND_RECONCILE_EXISTING_PAYOUT"]==1
assert actions["RECONCILE_EXISTING_OBSERVATIONS_FINALITY_AND_CORRECTIONS"]==23
assert actions["REPLAY_OBSERVED_MARKET_MENU_AND_INDIVIDUAL_MATRIX"]==17
assert all(not x["root_cause_proved"] for x in new["repair_rows"])
import copy
bad=copy.deepcopy(review);bad["independent_moisture_day_replay"]["source_index_complete"]=False
assert moisture_recovery(bad,1,"turf_moisture_finish_pct")=={}
bad=copy.deepcopy(review);bad["independent_moisture_day_replay"]["authenticated_sources"]=[]
assert moisture_recovery(bad,1,"turf_moisture_finish_pct")=={}
out=Path("repair-routing-proof");out.mkdir(exist_ok=True)
summary={"fixed_rows":89,"unchanged_cell_ids":89,"verified_bound_cells":len(new["verified_bound_cells"]),"actions":dict(actions),"root_causes_closed":0,"new_source_http_requests":0}
(out/"summary.json").write_text(json.dumps(summary,sort_keys=True)+"\n")
(out/"worklist.json").write_text(json.dumps(new,sort_keys=True)+"\n")
print("E69_REPAIR_ROUTING",json.dumps(summary,sort_keys=True))
