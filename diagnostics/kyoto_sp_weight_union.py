"""Apply exact authenticated SP current-card weight proofs per horse and field.

The caller supplies only independently reopened SP slots, never a live receipt.
Preserve both source observations and original PC evidence. No source HTTP.
"""
import copy,re
from datetime import datetime,timedelta
if __package__:
    from .kyoto_semantic_data import commit_verified_cell
else:
    from kyoto_semantic_data import commit_verified_cell
FIELDS=("body_weight_kg","body_weight_change_kg")
def sha(s):return isinstance(s,str) and re.fullmatch("[a-f0-9]{64}",s) is not None
def stamp(v):
    t=datetime.fromisoformat(v.replace("Z","+00:00"))
    if t.utcoffset()!=timedelta(0):raise ValueError("utc")
    return t
def valid(v,day,cutoff):
    try:return sha(v["sha256"]) and sha(v["value_digest"]) and (stamp(v["utc"])+timedelta(hours=9)).strftime("%Y%m%d")==day and stamp(v["utc"])<cutoff
    except (KeyError,TypeError,ValueError,AttributeError):return False
def apply_sp_weights(checked,source,slots,allowed,day):
    out=copy.deepcopy(checked);allowed=set(map(str,allowed))
    ledger={"schema":"kyoto_sp_weight_union.v1","day":day,"added_by_field":{f:0 for f in FIELDS},
        "observations":[],"conflicts":[],"cell_errors":[],"source_http_requests":0,"full_acquisition_certified":False}
    for row in out.get("races",[]):
        k=str(row["race"]);base=source.get("races",{}).get(k,{})
        if base.get("state")!="ROSTER_VERIFIED":continue
        try:
            cutoff=stamp(base["start_utc"]);numbers=sorted(int(n) for n in base["horses"])
            if (cutoff+timedelta(hours=9)).strftime("%Y%m%d")!=day or not sha(base["named_roster_digest"]) or numbers!=list(range(1,len(numbers)+1)) or not 2<=len(numbers)<=18:continue
        except (KeyError,TypeError,ValueError,AttributeError):continue
        candidates={}
        for slot in slots:
            rid=str(slot.get("run_id",""))
            if slot.get("day")!=day or rid not in allowed:continue
            p=slot.get("sp_card_weight_observations",{}).get(k)
            if not isinstance(p,dict):continue
            try:
                if p["named_roster_digest"]!=base["named_roster_digest"] or p["numbers"]!=numbers or stamp(p["start_utc"])!=cutoff:continue
                cardtime=stamp(p["card_utc"])
                if not sha(p["card_sha256"]) or (cardtime+timedelta(hours=9)).strftime("%Y%m%d")!=day or cardtime>=cutoff:continue
                if p["roster_digest"]!=base["roster_digest"]:
                    independent=slot.get("races",{}).get(k,{})
                    card=independent.get("racecard",{})
                    if (independent.get("roster_digest")!=p["roster_digest"] or independent.get("named_roster_digest")!=p["named_roster_digest"] or stamp(independent["start_utc"])!=cutoff
                        or independent.get("numbers")!=numbers or card.get("source_kind")!="INDEPENDENT_SP_PRESTART_ROSTER" or card.get("channel")!="SP"
                        or card.get("sha256")!=p["card_sha256"] or stamp(card["utc"])!=cardtime):continue
                for h,fields in p["fields"].items():
                    if h not in base["horses"] or not isinstance(fields,dict):continue
                    for f in FIELDS:
                        v=fields.get(f,{})
                        if not valid(v,day,cutoff) or v.get("channel")!="SP" or v.get("source_kind")!="INDEPENDENT_SP_PRESTART_WEIGHT" or v["sha256"]!=p["card_sha256"] or stamp(v["utc"])!=cardtime:continue
                        candidates.setdefault((h,f),[]).append({"run_id":rid,**v})
            except (ValueError,KeyError,TypeError,AttributeError):continue
        for (h,f),proofs in sorted(candidates.items(),key=lambda item:(int(item[0][0]),item[0][1])):
            if any(x.get("family")==f and x.get("horse")==h for x in row.get("weight_not_applicable",[])):continue
            proofs=sorted(proofs,key=lambda p:(stamp(p["utc"]),int(p["run_id"]),p["sha256"]))
            ledger["observations"].append({"race":int(k),"horse":h,"family":f,"sp_proofs":proofs})
            latest=stamp(proofs[-1]["utc"]);same=[p for p in proofs if stamp(p["utc"])==latest]
            prev=base["horses"][h].get(f,{})
            pc_bound=[b for b in row.get("bound_evidence",[]) if b.get("family")==f and b.get("horse")==h]
            conflict=len({p["value_digest"] for p in same})!=1
            if pc_bound and valid(prev,day,cutoff):
                # Preserve actual PC proof; a truly simultaneous contradictory
                # observation must be resolved, not silently certified.
                if any(stamp(p["utc"])==stamp(prev["utc"]) and p["value_digest"]!=prev["value_digest"] for p in proofs):conflict=True
            if conflict:
                ledger["conflicts"].append({"race":int(k),"horse":h,"family":f,"sp_proofs":proofs,"pc_proof":prev})
                if len(pc_bound)==1:
                    row["bound_evidence"].remove(pc_bound[0]);out["counts"][f]["verified"]-=1
                    row["missing"].append({"family":f,"horse":h});row["state"]="GAPS"
                continue
            if pc_bound:continue
            missing=[m for m in row.get("missing",[]) if m.get("family")==f and m.get("horse")==h]
            if not missing:continue
            selected=same[-1]
            outcome=commit_verified_cell(out,row,f,{"family":f,"horse":h,**selected},horse=h)
            if outcome=="ADDED":ledger["added_by_field"][f]+=1
            elif outcome!="ALREADY_PRESENT":ledger["cell_errors"].append({"race":int(k),"horse":h,"family":f,"reason":outcome})
        if row.get("state")=="GAPS" and not row["missing"]:row["state"]="ALL_REVIEWED_CELLS_PRESENT"
    out["all_reviewed_cells_present"]=bool(out.get("counts")) and not ledger["conflicts"] and all(t["expected"]==t["verified"] and not t["unknown_denominator_races"] for t in out["counts"].values())
    return out,ledger
