"""Reconcile a durable independent day worklist with its observation ledgers.

This is an evidence routing overlay, not a claim that every gap is a missing
original. Preserve each old cell, never use final odds as prestart evidence,
never treat a source observation as a settlement or root-cause certificate.
"""
import hashlib,json,re
from collections import Counter
from datetime import datetime

MARKETS={"quinella","bracket_quinella","paired_market_same_slot"}
MOISTURE={"turf_moisture_finish_pct","turf_moisture_turn4_pct","dirt_moisture_finish_pct","dirt_moisture_turn4_pct"}
POST={"official_result":("official_result",),"official_payout":("quinella_payout","bracket_quinella_payout")}
def canon(x):
    return json.dumps(x,sort_keys=True,ensure_ascii=True,separators=(",",":"),allow_nan=False).encode()
def digest(x):return hashlib.sha256(canon(x)).hexdigest()
def is_sha(x):return isinstance(x,str) and re.fullmatch(r"[a-f0-9]{64}",x) is not None

def route(report,worklist):
    day=report["day"]
    if not isinstance(day,str) or datetime.strptime(day,"%Y%m%d").strftime("%Y%m%d")!=day:
        raise ValueError("day")
    if report.get("schema")!="kyoto_weekend_closure_review.v1" or worklist.get("schema")!="kyoto_day_item_repair_worklist.v1" or worklist.get("day")!=day:
        raise ValueError("report_identity")
    meta=report["day_item_repair_worklist"]
    if meta["sha256"]!=digest(worklist) or meta["repair_rows"]!=len(worklist["repair_rows"]):
        raise ValueError("worklist_binding")
    if meta["verified_bound_cells"]!=len(worklist["verified_bound_cells"]):
        raise ValueError("verified_inventory_binding")
    ledger=report.get("postrace_observation_ledger",{})
    if ledger.get("schema")!="kyoto_postrace_observation_ledger.v1" or ledger.get("day")!=day:ledger={}
    moisture=report.get("independent_moisture_day_replay",{})
    if moisture.get("schema")!="kyoto_moisture_day_union.v1" or moisture.get("day")!=day:moisture={}
    historical={}
    for h in moisture.get("historical_measurements",[]):
        if h.get("family") not in MOISTURE or h.get("state")!="OBSERVED":continue
        proofs=[p for p in h.get("proofs",[]) if is_sha(p.get("sha256")) and p.get("run_id") and p.get("artifact_id") and p.get("utc")]
        if proofs:historical.setdefault(h["family"],[]).extend(proofs)
    rows=[];seen=set()
    for cell in worklist["repair_rows"]:
        cid=cell["cell_id"];n=cell["race"];f=cell["family"]
        if cid in seen or cell.get("day")!=day or type(n) is not int or not 1<=n<=12:raise ValueError("cell_identity")
        seen.add(cid)
        row={"cell_id":cid,"race":n,"family":f,"legacy_state":cell["state"],"original_next_action":cell["next_action"],"legacy_cell_digest":digest(cell),"cause_closed":False,"new_coverage_credit":False}
        if "horse" in cell:row["horse"]=cell["horse"]
        if f in MARKETS:
            row.update(group="PRESTART_MARKET",state="SAME_SLOT_PAIR_UNESTABLISHED" if f=="paired_market_same_slot" else "PRESTART_MARKET_UNESTABLISHED",
                next_action="REPLAY_PC_SP_AUX_MARKET_RECEIPTS_AND_ORIGINALS; KEEP_FINAL_ODDS_SEPARATE")
        elif f in POST:
            by=ledger.get("races",{}).get(str(n),{})
            acquired=[];proofs={}
            for field in POST[f]:
                entry=by.get(field,{})
                refs=[p for p in entry.get("observations",[]) if is_sha(p.get("sha256")) and p.get("run_id") and p.get("artifact_id") and p.get("utc")]
                if entry.get("acquisition")=="AUTHENTICATED_OBSERVATION_PRESENT" and refs:
                    acquired.append(field);proofs[field]=refs
            missing=[x for x in POST[f] if x not in acquired]
            row.update(group="POSTRACE_FINALITY_OR_APPLICABILITY",
                state="OBSERVED_RECONCILE_FINALITY" if not missing else "PARTIAL_OBSERVATION_RECOVER_MISSING_ONLY" if acquired else "ORIGINAL_UNESTABLISHED",
                observed_families=acquired,unestablished_families=missing,observation_proofs=proofs,
                next_action="RECONCILE_PUBLICATION_FINALITY_CORRECTIONS; RECOVER_MISSING_FIELD_OR_PROVE_NONAPPLICABILITY" if missing else "RECONCILE_EXISTING_PUBLICATION_FINALITY_CORRECTIONS")
        elif f in MOISTURE:
            pre=moisture.get("races",{}).get(str(n),{}).get("fields",{}).get(f,{})
            if pre.get("state")=="SOURCE_VERIFIED_PRESTART" and is_sha(pre.get("proof",{}).get("sha256")):
                state="RECONCILE_EXISTING_PRESTART_PROOF";proofs=[pre["proof"]]
            elif historical.get(f):
                state="HISTORICAL_ORIGINAL_PRESENT_PRESTART_UNESTABLISHED";proofs=historical[f]
            else:state="ORIGINAL_UNESTABLISHED";proofs=[]
            row.update(group="MOISTURE_TIMING",state=state,observation_proofs=proofs,
                next_action="RETAIN_HISTORICAL_MEASUREMENT; ACQUIRE_AND_BIND_NEW_PRESTART_OBSERVATIONS")
        else:
            row.update(group="OTHER",state="RETAIN_EXISTING_REPAIR_OBLIGATION",next_action=cell["next_action"])
        rows.append(row)
    rows.sort(key=lambda x:(x["group"],x["family"],x["race"],x.get("horse",""),x["cell_id"]))
    return {"schema":"kyoto_repair_evidence_router.v1","day":day,"source_report_sha256":digest(report),
            "source_worklist_sha256":digest(worklist),"verified_bound_cells_unchanged":len(worklist["verified_bound_cells"]),
            "repair_rows_preserved":len(rows),"groups":dict(sorted(Counter(r["group"] for r in rows).items())),
            "states":dict(sorted(Counter(r["state"] for r in rows).items())),"rows":rows,
            "root_causes_closed":0,"new_coverage_credit":0,"source_network_requests":0,"full_data_acquisition_certified":False}
