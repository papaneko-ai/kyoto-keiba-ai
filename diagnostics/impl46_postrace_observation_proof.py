"""Post-merge actual #218 read path and new observation separation proof."""
import hashlib,io,json,os,subprocess,tempfile,zipfile
from pathlib import Path
from unittest.mock import patch
from diagnostics.kyoto_final_odds_runtime import open_archive,parent_results,previous_markets,PARENT
from diagnostics.kyoto_impl30_postrace_replay import reopen_navigation
from diagnostics.parse_jra_result_roster import extract_result_roster
from kyoto_postrace_observation_ledger import build,digest,FIELDS
from kyoto_day_item_repair_worklist import build as worklist
DAY="20261129";REPO=os.environ["GITHUB_REPOSITORY"];KEY=os.environ["ARCHIVE_KEY"]
ROOT=Path(os.environ["GITHUB_WORKSPACE"])
def sha(b):return hashlib.sha256(b).hexdigest()
def gh(p):return subprocess.check_output(["gh","api",f"repos/{REPO}/{p}"],timeout=45,stderr=subprocess.DEVNULL)
def deny(*a,**k):raise RuntimeError("source_network_forbidden")
def archive_report():
    aid=15305807281;expected="432450dfa0a6be479a4670679ba108570a8456d98dac4ac6edee93a93cb42a05"
    m=json.loads(gh(f"actions/artifacts/{aid}"));r=json.loads(gh("actions/runs/46250736710"));raw=gh(f"actions/artifacts/{aid}/zip")
    assert m["id"]==aid and m["workflow_run"]["id"]==r["id"]==46250736710 and m["expired"] is False
    assert r["head_sha"]=="0a3641d3b1cb33bf54c883314a307dbf51b05272" and r["conclusion"]=="success"
    assert m["size_in_bytes"]==len(raw) and m["digest"]=="sha256:"+expected and sha(raw)==expected
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        names=[n for n in z.namelist() if Path(n).name=="review.json"]
        assert len(names)==1
        d=json.loads(z.read(names[0]))
    assert d["schema"]=="kyoto_weekend_closure_review.v1" and d["day"]==DAY
    assert d["postrace_isolated_replay"]["history_index_complete"] is True
    return d
def main():
    assert os.environ["KYOTO_TARGET_DAY"]==DAY
    deployed=subprocess.check_output(["git","-C",str(ROOT/"deployed-main"),"rev-parse","HEAD"],text=True).strip()
    reader=subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip()
    assert deployed=="c0ff23c23fdfa6be6844caa0fbf22893fa08ae40" and reader=="f4de53c54bfb2fe58dc66a094e6c444e7eb1a09d"
    wf=(ROOT/"deployed-main/.github/workflows/kyoto-final-odds-independent-review.yml").read_text()
    assert wf.count(reader)==3
    report=archive_report();old=worklist(report);ledger=build(report);report["postrace_observation_ledger"]=ledger
    new=worklist(report)
    assert old["coverage_counts"]==new["coverage_counts"] and old["verified_bound_cells"]==new["verified_bound_cells"]
    assert len(old["repair_rows"])==len(new["repair_rows"]) and new["root_causes_closed"]==0
    for key in ("unknown_denominator_rows","not_due_rows","applicability_rows","cell_conflicts"):
        assert old[key]==new[key]
    for a,b in zip(old["repair_rows"],new["repair_rows"]):
        if a["family"] not in ("official_result","official_payout"):assert a==b
    print("E46_OBSERVATION_LEDGER_COUNTS",json.dumps(ledger["counts"],sort_keys=True))
    with tempfile.TemporaryDirectory() as t,patch("socket.socket.connect",side_effect=deny),patch("socket.create_connection",side_effect=deny):
        root=Path(t);path,p=open_archive(root/"postrace",DAY,46250366576,PARENT,KEY)
        assert p["artifact_id"]==15306080815
        pages,_,missing=reopen_navigation(path,DAY)
        pay,pm=pages["payout_meeting.html"];result_count=0;payout_counts={f:0 for f in FIELDS[1:]}
        for n in range(1,13):
            raw,meta=pages[f"r{n:02d}_result.html"]
            row=ledger["races"][str(n)]
            records=extract_result_roster(raw,meta["source_url"])
            assert records["race_count"]==1 and not records["parse_errors"]
            value=sorted((r["horse_number"],r["frame_number"],r["placing"]) for r in records["races"][0]["rows"])
            obs=row["official_result"]["observations"]
            assert len(obs)==1 and obs[0]["run_id"]==46250366576,(n,len(obs))
            assert obs[0]["sha256"]==sha(raw)==meta["sha256"] and obs[0]["value_digest"]==digest(value)
            assert row["official_result"]["published_or_explicit_chain_verified"] is False
            result_count+=1
            for f in FIELDS[1:]:
                for o in row[f]["observations"]:
                    assert o["run_id"]==46250366576 and o["sha256"]==sha(pay)==pm["sha256"] and o["result_sha256"]==sha(raw)
                    payout_counts[f]+=1
        assert result_count==12 and payout_counts=={"quinella_payout":12,"bracket_quinella_payout":11}
        other=root/"market_history";other.mkdir()
        selected,seeds,errors=parent_results(other,DAY,46250366576,KEY)
        found,more=previous_markets(other,DAY,"0",KEY,selected,seeds)
        assert not errors and not more,(errors,more)
        counts={m:sum((n,m) in found for n in range(1,13)) for m in ("quinella","bracket_quinella")}
        assert counts=={"quinella":12,"bracket_quinella":11}
    changed=[b for a,b in zip(old["repair_rows"],new["repair_rows"]) if a!=b]
    assert len(changed)==24
    assert ledger["counts"]["official_result"]["observed"]==12
    assert ledger["counts"]["official_result"]["published_or_explicit_chain"]==0
    summary={"deployed_main":deployed,"deployed_reader":reader,"final_market_verified":counts,"result_observations":result_count,"payout_observations":payout_counts,"repair_routes_changed":len(changed),"strict_counts_unchanged":True,"new_source_http_requests":0,"settlement_authorized":False,"full_acquisition_certified":False}
    out=ROOT/"postrace-observation-proof";out.mkdir(exist_ok=True)
    (out/"summary.json").write_text(json.dumps(summary,sort_keys=True)+"\n")
    (out/"ledger.json").write_text(json.dumps(ledger,sort_keys=True)+"\n")
    print("E46_POSTRACE_OBSERVATION_PROOF",json.dumps(summary,sort_keys=True))
if __name__=="__main__":main()
