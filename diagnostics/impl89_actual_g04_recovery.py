"""Reopen selected G04 originals for the new cutoff/partial-recovery proof.
Reuse the authenticated P2 dataset; do not re-run feature materialization.
The only raw replay here is the selected profile source and its history status.
"""
import json,os,io,socket,tempfile,zipfile,copy
from pathlib import Path
from datetime import date
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from diagnostics.impl89_actual_prestart_features import gh,sha,REFS,DAY,REPO,eligible,profile_values,PROFILE_FIELDS,CURRENT_FIELDS,open_source,deny
from diagnostics.kyoto_g03_independent_partial import verify_partial
from diagnostics.kyoto_impl30_profile_resume import candidates
from diagnostics.kyoto_g04_all_horse_profiles import _utc,_metadata
from diagnostics.jra_prior_form_offline import parse_horse_history
from diagnostics.kyoto_semantic_data import digest
RUN=46564463783;ART=15447118093
HEAD="a9db3a4575bb89ef888f070ba752a71dc9ec503e"
ZIP="025ef326c4b1f13f53bfef25e7b3a202d81e40e4a4f8c5a0b04fba5d584bf2b1"
DATA="0937b12ce16d5b1c6f1302f403ae5dadb0b6609101d3db5221660e97c736eee4"
def prior(key):
    r=gh(f"actions/runs/{RUN}");a=gh(f"actions/artifacts/{ART}")
    assert r["head_sha"]==HEAD and r["conclusion"]=="success" and r["status"]=="completed"
    assert a["workflow_run"]["id"]==RUN and a["digest"]=="sha256:"+ZIP and a["expired"] is False
    blob=gh(f"actions/artifacts/{ART}/zip",True)
    assert sha(blob)==ZIP and len(blob)==a["size_in_bytes"]
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        def read(name):
            names=[x for x in z.namelist() if Path(x).name==name];assert len(names)==1
            return z.read(names[0])
        m=json.loads(read("manifest.json"));cipher=read("feature_dataset.json.aesgcm")
        summary=json.loads(read("summary.json"))
    aad=f"{REPO}|P2_DERIVED|{DAY}|{RUN}".encode()
    assert m["aad"]==aad.decode() and m["dataset_sha256"]==DATA and sha(cipher)==m["ciphertext_sha256"]
    raw=AESGCM(bytes.fromhex(key)).decrypt(bytes.fromhex(m["nonce_hex"]),cipher,aad)
    assert sha(raw)==DATA and summary["dataset_sha256"]==DATA
    assert summary["runners"]==151 and summary["races"]==12 and summary["source_archive_count"]==4
    assert not summary["archive_errors"]
    return json.loads(raw)
def main():
    assert os.environ["GITHUB_REPOSITORY"]==REPO
    key=os.environ["ARCHIVE_KEY"];socket.socket.connect=deny;socket.create_connection=deny
    dataset=prior(key);rows=dataset["rows"];slots=dataset["source_observations"]
    assert len(rows)==151 and len(slots)==4 and not dataset["roster_conflicts"]
    chosen={};by_ref={r[0]:r for r in REFS}
    for row in rows:
        n,h=str(row["race"]),str(row["number"])
        versions=[s["races"][n] for s in slots if n in s["races"]]
        assert all(v["roster_digest"]==row["roster_digest"] and v["start_utc"]==row["start_utc"] for v in versions)
        options=[v["horses"][h] for v in versions if "profile_source" in v["horses"][h] and eligible(v["horses"][h]["profile_source"],DAY,row["start_utc"])]
        assert options
        select=max(options,key=lambda x:(_utc(x["profile_source"]["captured_at_utc"]),x["profile_source"]["run_id"]))
        assert select["profile_state"]==row["profile_state"]
        chosen.setdefault(select["profile_source"]["run_id"],[]).append((row,select))
    proofs=[];negative=None;source_count=0
    with tempfile.TemporaryDirectory() as d:
        root=Path(d)
        for rid,items in sorted(chosen.items()):
            ref=by_ref[rid];raw=open_source(root,ref,DAY,key);source_count+=1
            reopened=candidates(raw,DAY,rid,include_partial=True)
            records=verify_partial(raw,expected_day=DAY,include_records=True)["observed_records"]
            for row,select in items:
                n,h=row["race"],row["number"];p=reopened[(n,h)]
                source=select["profile_source"]
                assert source["artifact_id"]==ref[1] and source["archive_sha256"]==ref[4] and source["source_head"]==ref[3]
                assert p["sha256"]==source["source_sha256"]==sha(p["raw"])
                assert _utc(p["captured_at_utc"])==_utc(source["captured_at_utc"])<_utc(row["start_utc"])
                assert eligible(source,DAY,row["start_utc"])
                roster=records[str(n)]["runners"]
                assert digest(tuple((x["number"],x["frame"],x["name"],x["profile_navigation"]) for x in roster))==row["roster_digest"]
                horse=next(x for x in roster if x["number"]==h)
                assert (horse["name"],horse["frame"])==(row["horse_name"],row["frame"]) and p["name"]==horse["name"]
                meta=_metadata(p["raw"],horse["name"])
                assert meta["jra_horse_id_verified"] is False and horse["permanent_id"] is None
                for k in CURRENT_FIELDS[2:]:
                    if meta[k] is not None:assert select["fields"][k]["value"]==meta[k]
                hist=parse_horse_history(p["raw"],source_url=p["url"],fetched_at_utc=_utc(p["captured_at_utc"]),prediction_cutoff_utc=_utc(row["start_utc"]),
                    target_date=date(2026,11,29),expected_horse_name=horse["name"],allow_verified_no_history=True)
                assert not hist["invalid_rows"] and hist["profile_captured_before_cutoff"] is True
                values=profile_values(hist,DAY)
                assert set(values)==(set(PROFILE_FIELDS) if hist["prior_rows"] else set())
                for k,val in values.items():assert select["fields"][k]["value"]==val
                assert hist["history_status"]==select["history_status"]
                assert all(x["date"]<"2026-11-29" for x in hist["prior_rows"]+hist["nonfinish_rows"]+hist["administrative_events"])
                assert all(x["included_in_finish_metrics"] is False for x in hist["nonfinish_rows"]+hist["administrative_events"])
                proofs.append({"race":n,"horse":h,"run_id":rid,"artifact_id":ref[1],"archive_sha256":ref[4],
                    "source_sha256":p["sha256"],"source_utc":_utc(p["captured_at_utc"]).isoformat(),"cutoff_utc":row["start_utc"],
                    "roster_digest":row["roster_digest"],"history_status":hist["history_status"],"prior_finishes":len(hist["prior_rows"]),
                    "nonfinish_rows":len(hist["nonfinish_rows"]),"administrative_events":len(hist["administrative_events"]),
                    "same_day_or_future_excluded":sum(x["reason"]=="same_day_or_future_event" for x in hist["excluded_rows"]),
                    "current_jockey_from_card_present":row["fields"]["current_jockey"]["value"] is not None,
                    "permanent_id_verified":False})
            if negative is None:
                # Only a local, ephemeral copy is edited. Simulate a receipt
                # saved before parsing, then a corrupt original / false cutoff.
                row,_=items[0];n,h=row["race"],row["number"]
                original=raw/f"g04_profile_r{n:02d}_h{h:02d}.html"
                receipt=raw/"g04_receipt.json";card_receipt=raw/"g03_receipt.json"
                before=original.read_bytes();rec_bytes=receipt.read_bytes();card_bytes=card_receipt.read_bytes()
                rec=json.loads(rec_bytes);card=json.loads(card_bytes)
                item=next(x for x in rec["profiles"] if x["race"]==n and x["horse_number"]==h)
                item.update(state="ORIGINAL_SAVED_PENDING_PARSE",profile_verified=False)
                rec.update(capture_complete=False,all_profiles_parsed=False)
                card_row=card["races"][str(n)]
                card_row.update(state="ORIGINAL_SAVED_PENDING_PARSE",original_bytes=(raw/f"g03_official_racecard_{n:02d}.html").stat().st_size)
                for k in ("runners","runner_count","start_time_jst","local_race_key"):card_row.pop(k,None)
                receipt.write_text(json.dumps(rec));card_receipt.write_text(json.dumps(card))
                recovered=candidates(raw,DAY,rid,include_partial=True)
                assert set(recovered)==set(reopened) and recovered[(n,h)]["sha256"]==reopened[(n,h)]["sha256"]
                original.write_bytes(before+b"bad")
                bad=candidates(raw,DAY,rid,include_partial=True)
                assert set(bad)==set(recovered)-{(n,h)}
                original.write_bytes(before)
                item["race_cutoff_utc"]="2026-11-29T23:59:00Z"
                receipt.write_text(json.dumps(rec))
                wrong=candidates(raw,DAY,rid,include_partial=True)
                assert set(wrong)==set(recovered)-{(n,h)}
                receipt.write_bytes(rec_bytes);card_receipt.write_bytes(card_bytes)
                negative={"race":n,"horse":h,"pending_g03_and_g04_recovered":True,"corrupt_profile_only_rejected":True,
                    "false_cutoff_only_rejected":True,"unaffected_peer_count":len(recovered)-1,"original_restored":sha(original.read_bytes())==sha(before)}
        proofs.sort(key=lambda p:(p["race"],p["horse"]))
        assert len(proofs)==151 and len({(p["race"],p["horse"]) for p in proofs})==151
        assert sum(p["prior_finishes"]>0 for p in proofs)==124 and sum(p["prior_finishes"]==0 for p in proofs)==27
        assert sum(p["current_jockey_from_card_present"] for p in proofs)==150 and negative
        report={"schema":"kyoto_e89_actual_g04_cutoff_continuity.v1","day":DAY,"p2_run":RUN,"p2_artifact":ART,"p2_dataset_sha256":DATA,
            "races":12,"registered_horses":151,"profile_originals_reopened":151,"prior_finish_horses":124,"no_valid_finish_horses":27,
            "nonfinish_rows":sum(p["nonfinish_rows"] for p in proofs),"administrative_events":sum(p["administrative_events"] for p in proofs),
            "same_day_or_future_excluded":sum(p["same_day_or_future_excluded"] for p in proofs),
            "current_jockey_present":150,"permanent_ids_verified":0,"selected_source_archives":source_count,
            "profile_proofs":proofs,"independent_negative":negative,"new_source_http_requests":0,"new_historical_credit":0}
        out=Path("e89-g04-proof");out.mkdir(exist_ok=True)
        (out/"report.json").write_text(json.dumps(report,sort_keys=True)+"\n")
        print("E89_G04_ACTUAL "+json.dumps({k:v for k,v in report.items() if k!="profile_proofs"},sort_keys=True),flush=True)
if __name__=="__main__":main()
