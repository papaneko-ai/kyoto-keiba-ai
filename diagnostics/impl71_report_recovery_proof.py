"""Verify the report fallback with actual GitHub archive metadata, no live dispatch."""
import json,os,subprocess
from pathlib import Path
from diagnostics.kyoto_meeting_reservation import historical_postrace_hint,route_opportunities,reservation,SALE_REPORT
repo=os.environ["GITHUB_REPOSITORY"]
def api(path):return json.loads(subprocess.check_output(["gh","api",path],stderr=subprocess.DEVNULL,timeout=30))
hint=historical_postrace_hint("20261129",repo,api)
assert hint and hint["run_id"] in (46250366576,46265393176)
assert hint["artifact_id"] in (15306080815,15312355523)
calls=[]
rows=route_opportunities(reservation("20261130","handoff","utc-1200"),repo=repo,calendar=lambda d:{"state":"OTHER_VENUE_ONLY" if d=="20261130" else "UNKNOWN_HTTP"},list_runs=lambda _:[],dispatch=lambda f,i:calls.append((f,i)),prior_meeting=lambda _:hint)
assert calls==[(SALE_REPORT,{"day":"20261129"})] and rows[1]["acquisition_proved"] is False
out=Path("report-recovery-proof");out.mkdir(exist_ok=True)
summary={"actual_archive_hint":hint,"simulated_dispatches":len(calls),"new_source_http_requests":0,"actual_dispatches":0,"new_acquisition_credit":0}
(out/"summary.json").write_text(json.dumps(summary,sort_keys=True)+"\n")
print("E71_REPORT_RECOVERY",json.dumps(summary,sort_keys=True))
