"""Schema adapter only: reuse production semantic/weight authority, not a second rule engine."""
import copy
from diagnostics.kyoto_semantic_data import apply_first_starts,summarize
from diagnostics.kyoto_semantic_weight_replay import review
from diagnostics.kyoto_sp_weight_union import apply_sp_weights,FIELDS

def checked_weights(source):
    counts={f:{"expected":0,"verified":0,"unknown_denominator_races":0} for f in FIELDS}
    rows=[]
    for n,base in source["races"].items():
        row={"race":int(n),"state":"GAPS","missing":[],"bound_evidence":[]}
        rows.append(row)
        if base["state"]!="ROSTER_VERIFIED":
            row["state"]="ROSTER_OR_START_UNPROVED"
            for f in FIELDS:counts[f]["unknown_denominator_races"]+=1
            continue
        for h,fields in base["horses"].items():
            for f in FIELDS:
                p=fields[f];counts[f]["expected"]+=1
                if p["state"]=="SOURCE_VERIFIED":
                    row["bound_evidence"].append({**p,"family":f,"horse":h})
                    counts[f]["verified"]+=1
                elif p["state"]=="MISSING":row["missing"].append({"family":f,"horse":h})
        if not row["missing"]:row["state"]="ALL_REVIEWED_CELLS_PRESENT"
    return {"counts":counts,"races":rows,"all_reviewed_cells_present":False,"full_acquisition_certified":False}

def apply_numeric(source,checked,ledger):
    result=copy.deepcopy(source)
    conflicts={(str(x["race"]),str(x["horse"]),x["family"]) for x in ledger["conflicts"]}
    for row in checked["races"]:
        n=str(row["race"]);base=result["races"][n]
        if base["state"]!="ROSTER_VERIFIED":continue
        bound={(x["horse"],x["family"]):x for x in row["bound_evidence"]}
        for h,horse in base["horses"].items():
            for f in FIELDS:
                prior=horse[f]
                if (n,h,f) in conflicts:
                    if prior["state"]!="SAME_TIMESTAMP_CONFLICT":
                        result["totals"][f]-=int(prior["state"]=="SOURCE_VERIFIED")
                        if prior["state"]=="MISSING":base["missing"].remove(f"horse_{h}:{f}:MISSING")
                        horse[f]={"state":"SAME_TIMESTAMP_CONFLICT"}
                        base["missing"].append(f"horse_{h}:{f}:SAME_TIMESTAMP_CONFLICT")
                elif prior["state"]=="MISSING" and (h,f) in bound:
                    p=bound[h,f]
                    horse[f]={k:v for k,v in p.items() if k not in ("horse","family")}
                    horse[f]["state"]="SOURCE_VERIFIED"
                    result["totals"][f]+=1;base["missing"].remove(f"horse_{h}:{f}:MISSING")
    return result

def overlay(day,source,sp_slots,archive_records,named_candidates,key):
    """Consume already opened original archives; canonical review never downloads again.
    A missing archive digest cannot establish applicability, but does not veto
    numeric source evidence or any other family.
    """
    allowed={str(x["run_id"]) for x in sp_slots}
    numeric,ledger=apply_sp_weights(checked_weights(source),source,sp_slots,allowed,day)
    out=apply_numeric(source,numeric,ledger)
    checked=checked_weights(out)
    by={};meta={"two-source-production-observer.yml":{"runs":[]},"auxiliary-refresh.yml":{"runs":[]}}
    for (rid,lane),(raw,info) in archive_records.items():
        if not info.get("archive_sha256"):continue
        aid=info["artifact_id"];by[str(rid),lane,aid]=(raw,info["archive_sha256"])
        workflow="auxiliary-refresh.yml" if lane=="auxiliary" else "two-source-production-observer.yml"
        meta[workflow]["runs"].append({"id":rid,"artifacts":{lane:{"state":"PRESENT","ids":[aid]}}})
    # Use the same named roster that the generic union selected, not an
    # unrelated source's structural observation.
    from diagnostics.kyoto_semantic_data import digest
    roster={}
    for n,choices in named_candidates.items():
        selected=out["races"].get(str(n),{})
        for names in choices:
            if digest(names)==selected.get("named_roster_digest"):roster[n]=names;break
    def cached_read(day,rid,lane,aid,root,key,*,limit):
        return by[str(rid),lane,aid]
    replay=review(day,meta,checked,out,roster,key,read=cached_read)
    conflicts={(x["race"],str(x["horse"])) for x in ledger["conflicts"] if x["family"]=="body_weight_change_kg"}
    revised,meaning=apply_first_starts(checked,replay["proofs"],day,{k[0] for k in by},out,conflicts)
    for row in revised["races"]:
        base=out["races"][str(row["race"])]
        for claim in row.get("semantic_not_applicable",[]):
            h=claim["horse"];f=claim["family"]
            if base["horses"][h][f]["state"]!="MISSING":continue
            base["horses"][h][f]={**claim,"state":claim["interpretation"]}
            base["missing"].remove(f"horse_{h}:{f}:MISSING")
    return out,{"schema":"kyoto_meeting_weight_semantic_adapter.v1","sp_weight_union":ledger,
        "semantic_weight_replay":{**meaning,"replay_errors":replay["errors"]},
        "semantic_data":summarize(revised),"source_http_requests":0,"full_acquisition_certified":False}
