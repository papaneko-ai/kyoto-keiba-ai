"""Retain authenticated postrace observations separately from finality.
No inferred source data, prestart credit, or settlement permission.
"""
from datetime import datetime,timedelta
from hashlib import sha256
import json,re
SCHEMA="kyoto_postrace_observation_ledger.v1"
FIELDS=("official_result","quinella_payout","bracket_quinella_payout")
def digest(x):
    return sha256(json.dumps(x,sort_keys=True,ensure_ascii=False,separators=(",",":"),allow_nan=False).encode()).hexdigest()
def is_sha(x):
    return isinstance(x,str) and re.fullmatch(r"[a-f0-9]{64}",x) is not None
def utc(s,day,*,later=False):
    t=datetime.fromisoformat(s.replace("Z","+00:00"))
    actual=t.strftime("%Y%m%d")
    if t.utcoffset()!=timedelta(0) or (actual<day if later else actual!=day):raise ValueError("timestamp")
    return t.isoformat()
def build(report,*,authenticated_refs=None):
    day=report["day"]
    if not isinstance(day,str) or not re.fullmatch(r"20[0-9]{6}",day):raise ValueError("day")
    status=report.get("postrace_isolated_replay",{})
    items=status.get("item_chains",{})
    if not isinstance(items,dict) or items.get("schema")!="kyoto_postrace_item_chains.v1" or items.get("day")!=day or items.get("settlement_authorized") is not False:items={}
    verified={str(e["run_id"]) for e in status.get("history_evidence",[]) if isinstance(e,dict) and "run_id" in e and type(e.get("recomputed_races")) is int and 0<=e["recomputed_races"]<=12 and not e.get("error_class")}
    refs={};duplicates=set()
    for r in report.get("workflows",{}).get("postrace-evidence.yml",{}).get("runs",[]):
        try:
            rid=r["id"];head=r["head_sha"];a=r["artifacts"]["postrace"];ids=a["ids"]
            if type(rid) is not int or rid<=0 or str(rid) not in verified or r["status"]!="completed" or a["state"]!="PRESENT" or len(ids)!=1 or type(ids[0]) is not int or ids[0]<=0 or not re.fullmatch(r"[a-f0-9]{40}",head):continue
            k=str(rid)
            if k in refs:duplicates.add(k)
            refs[k]={"run_id":rid,"artifact_id":ids[0],"source_workflow_head":head}
        except (KeyError,ValueError,TypeError,AttributeError):continue
    # The generic archive reader has already verified run, ZIP digest,
    # exact AES day/run and source workflow head. Reuse those proof records
    # instead of constructing a second postrace interpretation engine.
    if authenticated_refs is not None:
        refs={};duplicates=set()
        for p in authenticated_refs:
            try:
                rid=p["run_id"];aid=p["artifact_id"];head=p["workflow_head_sha"];archive=p["archive_sha256"]
                if type(rid) is not int or rid<=0 or str(rid) not in verified or type(aid) is not int or aid<=0 or not re.fullmatch(r"[a-f0-9]{40}",head) or not is_sha(archive):continue
                k=str(rid);value={"run_id":rid,"artifact_id":aid,"source_workflow_head":head,"archive_sha256":archive}
                if k in refs and refs[k]!=value:duplicates.add(k)
                refs[k]=value
            except (TypeError,ValueError,KeyError,AttributeError):continue
    for k in duplicates:refs.pop(k,None)
    rows={};counts={f:{"observed":0,"published_or_explicit_chain":0,"unresolved":0,"conflict_or_multiple_versions":0} for f in FIELDS}
    for n in range(1,13):
        by=items.get("races",{}).get(str(n),{});row={};rows[str(n)]=row
        for family in FIELDS:
            chain=by.get(family,{})
            if not isinstance(chain,dict):chain={}
            seen={};rejected=[];missing=[]
            source=chain.get("observations",[])
            if not isinstance(source,list):source=[];rejected.append("invalid_observation_inventory")
            for x in source:
                try:
                    rid=str(x["run_id"])
                    if rid not in refs:raise ValueError("run_not_independently_replayed")
                    state=x["state"]
                    if state=="MISSING_OR_REJECTED":missing.append(refs[rid]["run_id"]);continue
                    if state not in ("OBSERVED_NOT_EXPLICIT_FINAL","OFFICIAL_PUBLISHED","EXPLICIT_FINAL"):raise ValueError("source_phase")
                    if not is_sha(x["sha256"]) or not is_sha(x["value_digest"]) or type(x.get("correction")) is not bool:raise ValueError("source_binding")
                    p={**refs[rid],"sha256":x["sha256"],"utc":utc(x["utc"],day,later=authenticated_refs is not None),"value_digest":x["value_digest"],"source_phase":state,"correction":x["correction"]}
                    if family!="official_result":
                        if not is_sha(x["result_sha256"]) or x["result_sha256"]==x["sha256"]:raise ValueError("result_binding")
                        p.update(result_sha256=x["result_sha256"],result_utc=utc(x["result_utc"],day,later=authenticated_refs is not None))
                        if digest(x["value"])!=p["value_digest"]:raise ValueError("payout_value_digest")
                    seen[digest(p)]=p
                except (ValueError,KeyError,TypeError,AttributeError) as exc:rejected.append(type(exc).__name__)
            observations=sorted(seen.values(),key=lambda x:(x["utc"],x["run_id"],x["sha256"],x["value_digest"]))
            versions={x["value_digest"] for x in observations};same_time={}
            for x in observations:same_time.setdefault(x["utc"],set()).add(x["value_digest"])
            conflict=chain.get("state")=="CONFLICT" or any(len(v)>1 for v in same_time.values())
            existing=chain.get("state","UNESTABLISHED");latest=chain.get("latest")
            certified=existing=="VERIFIED_OBSERVATION_CHAIN" and isinstance(latest,dict) and any(str(o["run_id"])==str(latest.get("run_id")) and o["sha256"]==latest.get("sha256") and o["value_digest"]==latest.get("value_digest") and o["source_phase"] in ("OFFICIAL_PUBLISHED","EXPLICIT_FINAL") for o in observations)
            observed=bool(observations)
            interpretation=("CONFLICT" if conflict else "MULTIPLE_VERSIONS_RETAINED" if len(versions)>1 else "OBSERVED_WITH_UNRESOLVED_EVIDENCE" if observed and (missing or rejected or existing=="LATER_EVIDENCE_UNRESOLVED") else "SOURCE_OBSERVED" if observed else "UNESTABLISHED")
            row[family]={"acquisition":"AUTHENTICATED_OBSERVATION_PRESENT" if observed else "NOT_ESTABLISHED","interpretation":interpretation,"observations":observations,"missing":sorted(set(missing)),"rejected":sorted(rejected),"existing_publication_or_finality_chain":existing,"published_or_explicit_chain_verified":bool(certified and not conflict and not rejected and status.get("history_index_complete") is True),"settlement_authorized":False}
            counts[family]["observed"]+=int(observed)
            counts[family]["unresolved"]+=int(not observed)
            counts[family]["published_or_explicit_chain"]+=int(row[family]["published_or_explicit_chain_verified"])
            counts[family]["conflict_or_multiple_versions"]+=int(conflict or len(versions)>1)
    return {"schema":SCHEMA,"day":day,"history_index_complete":status.get("history_index_complete") is True,"races":rows,"counts":counts,"strict_finality_counts_unchanged":True,"new_source_http_requests":0,"settlement_authorized":False,"full_acquisition_certified":False}
def recovery_route(ledger,race,family,day):
    if not isinstance(ledger,dict) or ledger.get("schema")!=SCHEMA or ledger.get("day")!=day or family not in ("official_result","official_payout"):return {}
    fields=("official_result",) if family=="official_result" else FIELDS[1:]
    by=ledger.get("races",{}).get(str(race),{})
    acquired=[f for f in fields if by.get(f,{}).get("acquisition")=="AUTHENTICATED_OBSERVATION_PRESENT"]
    if not acquired:return {}
    remaining=[f for f in fields if f not in acquired]
    return {"observed_families":acquired,"unestablished_families":remaining,"acquisition_state":"OBSERVED_PARTIAL" if remaining else "OBSERVED_ALL_REQUESTED_FIELDS","next_action":"RECONCILE_OBSERVED_FIELDS_AND_RECOVER_ONLY_MISSING_ORIGINALS" if remaining else "RECONCILE_EXISTING_OBSERVATIONS_FINALITY_AND_CORRECTIONS","finality_certified":False}
