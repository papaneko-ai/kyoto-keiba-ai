"""Actual E46 reader-to-day union proof using authenticated saved originals.

Reuse the prior parser proof to select only affected prestart archives and
compare source-bound cells. No source-site HTTP, DB writes or model promotion.
"""
import copy, hashlib, io, json, os, subprocess, tempfile, zipfile
from pathlib import Path
from unittest.mock import patch
from concurrent.futures import ThreadPoolExecutor
# The encrypted archive reader binds its day at module import.
# Validate the runner's exact intended day before importing it.
DAY=os.environ["TARGET_DAY"]
if DAY not in ("20261128","20261129") or os.environ.get("KYOTO_TARGET_DAY")!=DAY:
    raise ValueError("archive_replay_day_environment_mismatch")
from kyoto_semantic_weight_replay import get_archive
from kyoto_impl30_collector_selection import CURRENT_CONDITION_READER_RECEIPTS
from kyoto_weekend_closure_review import coverage_gaps
from kyoto_meeting_track_union import apply
from diagnostics.kyoto_impl30_day_coverage import extract_slot,combine
from diagnostics.kyoto_g05_conditions import _race_fields
ROOT=Path(os.environ["GITHUB_WORKSPACE"])
REPO=os.environ["GITHUB_REPOSITORY"]
RECEIPT=CURRENT_CONDITION_READER_RECEIPTS[DAY]
FIELDS=("weather","turf_going","dirt_going")
def sha(b):return hashlib.sha256(b).hexdigest()
def gh(path):return subprocess.check_output(["gh","api",f"repos/{REPO}/{path}"],timeout=40,stderr=subprocess.DEVNULL)
def deny(*a,**kw):raise RuntimeError("source_network_forbidden")
def git(*args):return subprocess.check_output(["git",*args],text=True).strip()
def previous():
    aid=RECEIPT["actual_parser_proof_artifact"]
    expected=RECEIPT["actual_parser_proof_sha256"]
    meta=json.loads(gh(f"actions/artifacts/{aid}"));raw=gh(f"actions/artifacts/{aid}/zip")
    assert meta["id"]==aid and meta["workflow_run"]["id"]==RECEIPT["actual_parser_proof_run"] and meta["expired"] is False
    assert meta["size_in_bytes"]==len(raw) and meta["digest"]=="sha256:"+expected and sha(raw)==expected
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        names=[n for n in z.namelist() if Path(n).name=="details.json"]
        assert len(names)==1
        return json.loads(z.read(names[0]))
def one(s):
    with tempfile.TemporaryDirectory(prefix="e46_reader_integration_") as t:
        root,dig=get_archive(DAY,str(s["run_id"]),s["lane"],s["artifact_id"],Path(t),os.environ["ARCHIVE_KEY"],limit=45)
        assert dig==s["archive_sha256"]
        slot=extract_slot(root,DAY,str(s["run_id"]))
        expected_cards=[c for c in s["cards"] if c["verified_prestart"]]
        verified=0
        for c in expected_cards:
            n=str(c["race"])
            r=slot["races"][n]
            raw=(root/f"g03_official_racecard_{int(n):02d}.html").read_bytes()
            assert sha(raw)==c["sha256"]==r["racecard"]["sha256"]
            assert not c["before_fields"]
            for f in c["independent_fields"]:
                assert r["track"][f]["sha256"]==c["sha256"]
                assert r["track"][f]["utc"]==r["racecard"]["utc"]
                assert r["track"][f]["value_digest"]==c["field_digests"][f]
                verified+=1
        # Every new track proof must be among previously independently
        # observed prestart fields, with its original digest/time.
        for n,r in slot["races"].items():
            match=[c for c in expected_cards if str(c["race"])==n]
            for f,p in r["track"].items():
                assert len(match)==1 and f in match[0]["after_fields"]
                assert p["value_digest"]==match[0]["field_digests"][f]
        return slot,verified
def nontrack_cells(checked):
    return {(r["race"],v["family"],str(v.get("horse",""))):v for r in checked["races"] for v in r.get("bound_evidence",[]) if v["family"] not in FIELDS}
def main():
    assert git("rev-parse","HEAD")==RECEIPT["reader"]
    assert git("rev-parse","HEAD^")==RECEIPT["previous_reader"]
    path="diagnostics/kyoto_g05_conditions.py"
    assert git("diff","--name-only","HEAD^","HEAD")==path
    assert git("hash-object",path)==RECEIPT["parser_blob"]
    old=git("show","HEAD^:"+path);new=Path(path).read_text()
    assert old[:old.index("def _race_fields")].rstrip()==new[:new.index("_CONDITION_LABELS=")].rstrip()
    assert old[old.index("def _body_weights"):].rstrip()==new[new.index("def _body_weights"):].rstrip()
    p=previous()
    assert p["summary"]["day"]==DAY and p["summary"]["independent_field_matches"] is True
    assert p["summary"]["prior_fields_retained"] is True
    targets=[s for s in p["sources"] if any(c["verified_prestart"] for c in s["cards"])]
    assert targets
    def guarded(source):
        try:
            return {"source_run":source["run_id"],"result":one(source)}
        except Exception as exc:
            return {"source_run":source["run_id"],"artifact_id":source["artifact_id"],"error_class":type(exc).__name__,"failure_line":__import__("traceback").extract_tb(exc.__traceback__)[-1].lineno}
    with patch("socket.socket.connect",side_effect=deny),patch("socket.create_connection",side_effect=deny),ThreadPoolExecutor(max_workers=4) as pool:
        attempts=list(pool.map(guarded,targets))
    errors=[x for x in attempts if "error_class" in x]
    out=ROOT/"impl46-reader-proof";out.mkdir(exist_ok=True)
    (out/"archive_attempts.json").write_text(json.dumps({"day":DAY,"attempted":len(attempts),"errors":errors},sort_keys=True)+"\n")
    print("E46_ARCHIVE_ATTEMPTS",json.dumps({"day":DAY,"attempted":len(attempts),"errors":errors},sort_keys=True))
    assert not errors,errors
    results=[x["result"] for x in attempts]
    slots=[s for s,_ in results]
    observations=sum(n for _,n in results)
    assert observations==RECEIPT["verified_prestart_observations"]
    baseline=copy.deepcopy(slots)
    for slot in baseline:
        for row in slot["races"].values():row["track"]={}
    allowed={str(s["run_id"]) for s in slots}
    before_raw=combine(DAY,baseline);after_raw=combine(DAY,slots)
    before=coverage_gaps(DAY,before_raw,allowed)
    after=coverage_gaps(DAY,after_raw,allowed)
    before_union,before_ledger=apply(DAY,before,before_raw,baseline,allowed=allowed)
    after_union,after_ledger=apply(DAY,after,after_raw,slots,allowed=allowed)
    assert nontrack_cells(before_union)==nontrack_cells(after_union)
    assert before_union["counts"].keys()==after_union["counts"].keys()
    assert all(before_union["counts"][f]==after_union["counts"][f] for f in before_union["counts"] if f not in FIELDS)
    result={"day":DAY,"reader":RECEIPT["reader"],"prior_proof_artifact":RECEIPT["actual_parser_proof_artifact"],
            "authenticated_affected_archives":len(slots),"verified_observations":observations,
            "nontrack_cells_preserved":len(nontrack_cells(after_union)),
            "before":{f:before_union["counts"][f] for f in FIELDS},
            "after":{f:after_union["counts"][f] for f in FIELDS},
            "peer_added_by_field":after_ledger["added_by_field"],"scope":"AFFECTED_AUTHENTICATED_PC_AUX_ARCHIVES_ONLY",
            "new_source_http_requests":0,"production_write":False,"full_day_certified":False}
    out=ROOT/"impl46-reader-proof";out.mkdir(exist_ok=True)
    (out/"summary.json").write_text(json.dumps(result,sort_keys=True)+"\n")
    print("E46_READER_TO_UNION",json.dumps(result,sort_keys=True))
if __name__=="__main__":main()
