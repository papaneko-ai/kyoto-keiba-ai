"""Independent postrace fields from the same authenticated originals.
The legacy full reconciliation remains unchanged. No settlement, prediction
or prestart odds credit. Per-field receipts are source observations, not
permission to fill an unverified field.
"""
from hashlib import sha256
from itertools import combinations,product
import json,re
from diagnostics.kyoto_impl30_final_reconcile import (
    _text,_identity,_official_sections,_official_refunds,_refunds,_pairs,MARKETS,
    extract_result_roster,FinalEvidenceRejected,_utc)
FIELDS=("official_result","quinella_payout","bracket_quinella_payout")
FINAL=r"(?<![未不非])確定(?:結果|払戻|着順)|(?:結果|払戻金|着順)\s*確定"
PENDING=r"未確定|確定前|確定待ち|速報|審議中"
def canon(x):return json.dumps(x,sort_keys=True,ensure_ascii=False,separators=(",",":"),allow_nan=False).encode()
def digest(x):return sha256(canon(x)).hexdigest()
def stamp_ok(value,day,start):
    t=_utc(value)
    if t<=_utc(start):raise FinalEvidenceRejected("item_time")
    return t.isoformat()
def result_fields(raw,day,race,registered,url,utc,start):
    if type(race) is not int or not 1<=race<=12:raise FinalEvidenceRejected("race")
    when=stamp_ok(utc,day,start);text=_text(raw);_identity(text,day,race)
    roster=extract_result_roster(raw,url)
    if roster["parse_errors"] or roster["race_count"]!=1:raise FinalEvidenceRejected("result_roster_invalid")
    rows=roster["races"][0]["rows"]
    actual=sorted((r["horse_number"],r["frame_number"],r["horse_name"]) for r in rows)
    if actual!=sorted(tuple(x) for x in registered):raise FinalEvidenceRejected("registered_roster_mismatch")
    def rank(r):
        m=re.fullmatch(r"(\d{1,2})(?:\s*同着)?",r["placing"])
        return int(m[1]) if m else None
    accepted={"取消","除外","出走取消","競走除外","中止","競走中止","失格"}
    if any((rank(r) is None and r["placing"] not in accepted) or (rank(r) is not None and not 1<=rank(r)<=len(rows)) for r in rows):
        raise FinalEvidenceRejected("placing_field_unrecognized")
    a=[r for r in rows if rank(r)==1];b=[r for r in rows if rank(r)==2]
    if len(a)>=2 and not b:winning=list(combinations(a,2))
    elif len(a)==1 and b:winning=list(product(a,b))
    else:raise FinalEvidenceRejected("unresolved_placing")
    final=bool(re.search(FINAL,text) and not re.search(PENDING,text))
    value=sorted((r["horse_number"],r["frame_number"],r["placing"]) for r in rows)
    return text,rows,winning,{"state":"EXPLICIT_FINAL" if final else "OBSERVED_NOT_EXPLICIT_FINAL",
        "sha256":sha256(raw).hexdigest(),"utc":when,"value_digest":digest(value),"correction":"訂正" in text}
def inspect_items(*,result_raw,payout_raw,day,race,registered,result_url,result_utc,payout_utc,start_utc):
    out={"fields":{},"errors":{}}
    try:
        text,rows,winning,result=result_fields(result_raw,day,race,registered,result_url,result_utc,start_utc)
        out["fields"]["official_result"]=result
    except (ValueError,KeyError,TypeError,AttributeError,IndexError) as e:
        out["errors"]["official_result"]=str(e)[:120];return out
    if payout_raw is None:
        for f in FIELDS[1:]:out["errors"][f]="payout_original_missing"
        return out
    try:
        pt=stamp_ok(payout_utc,day,start_utc);b=_text(payout_raw);_identity(b,day)
        ps=sha256(payout_raw).hexdigest()
        if ps==result["sha256"]:raise FinalEvidenceRejected("not_independent_pages")
        official=_official_sections(result_raw,payout_raw,day,race,partial=True)
        if official:a,section=(x.get_text(" ",strip=True) for x in official)
        else:
            a=text;sections=list(re.finditer(r"(?<!\d)(1[0-2]|[1-9])\s*(?:R|レース)(?!\d)",b))
            selected=[i for i,m in enumerate(sections) if int(m[1])==race]
            if len(selected)!=1:raise FinalEvidenceRejected("payout_race_section_ambiguous")
            i=selected[0];section=b[sections[i].end():sections[i+1].start() if i+1<len(sections) else len(b)]
        pending=any(re.search(PENDING,s) for s in (a,section))
        final=not pending and all(re.search(FINAL,s) for s in (a,section))
        correction=any("訂正" in s for s in (a,section))
        if correction and not all("訂正" in s for s in (a,section)):raise FinalEvidenceRejected("correction_not_independently_confirmed")
    except (ValueError,KeyError,TypeError,AttributeError,IndexError) as e:
        for f in FIELDS[1:]:out["errors"][f]=str(e)[:120]
        return out
    cancelled={r["horse_number"] for r in rows if r["placing"] in ("取消","除外","出走取消","競走除外")}
    for market,field in (("quinella","horse_number"),("bracket_quinella","frame_number")):
        family=market+"_payout"
        try:
            ra,rb=(_official_refunds(x,rows,cancelled,only_market=market)[market] for x in official) if official else (_refunds(a)[market],_refunds(section)[market])
            if ra!=rb:raise FinalEvidenceRejected("independent_refunds_disagree")
            if market=="quinella":
                required={tuple(sorted((x["horse_number"],y["horse_number"]))) for x,y in combinations(rows,2) if {x["horse_number"],y["horse_number"]}&cancelled}
                if not required<=ra:raise FinalEvidenceRejected("cancelled_refunds_unproved")
            allowed={r[field] for r in rows}
            if any(not set(p)<=allowed for p in ra):raise FinalEvidenceRejected("refund_outside_roster")
            pa,pb=_pairs(a,market,official=bool(official)),_pairs(section,market,official=bool(official))
            expected={tuple(sorted((x[field],y[field]))) for x,y in winning}
            if pa!=pb or set(pa)!=expected or set(pa)&ra:raise FinalEvidenceRejected("payout_or_placing_conflict")
            value={"payout_per_100":{"-".join(map(str,p)):v for p,v in sorted(pa.items())},"refunded_pairs":[list(p) for p in sorted(ra)]}
            out["fields"][family]={"state":"EXPLICIT_FINAL" if final else "OFFICIAL_PUBLISHED" if official and not pending else "OBSERVED_NOT_EXPLICIT_FINAL",
              "sha256":ps,"utc":pt,"value_digest":digest(value),"result_sha256":result["sha256"],"result_utc":result["utc"],"correction":correction,"value":value}
        except (ValueError,KeyError,TypeError,AttributeError,IndexError) as e:out["errors"][family]=str(e)[:120]
    return out

def evidence_time(proof,family):
    t=_utc(proof["utc"])
    return t if family=="official_result" else max(t,_utc(proof["result_utc"]))

def chains(entries,day):
    """Keep every original observation; an unresolved later field must not
    be hidden by an earlier successful one. Distinguish publication/finality.
    """
    out={}
    for n in range(1,13):
        source=entries.get(n,[])
        out[str(n)]={}
        for f in FIELDS:
            records=[];conflicts=[];last=None;head="0"*64
            for row in sorted(source,key=lambda x:(int(x["run_id"]))):
                p=row["items"].get("fields",{}).get(f)
                if not p:
                    records.append({"run_id":str(row["run_id"]),"state":"MISSING_OR_REJECTED","reason":row["items"].get("errors",{}).get(f,"not_observed")})
                    continue
                records.append({"run_id":str(row["run_id"]),**p})
            # Chronological proof order, not workflow completion order.
            valid=sorted((p for p in records if p["state"]!="MISSING_OR_REJECTED"),key=lambda p:(evidence_time(p,f),int(p["run_id"])))
            versions=[]
            for p in valid:
                if p["state"] not in ("EXPLICIT_FINAL","OFFICIAL_PUBLISHED"):continue
                if last is not None and last["value_digest"]!=p["value_digest"]:
                    later=_utc(p["utc"])>_utc(last["utc"])
                    if f!="official_result":later=later and _utc(p["result_utc"])>_utc(last["result_utc"])
                    if not later or p.get("correction") is not True:
                        conflicts.append(p);continue
                body={"previous_sha256":head,"version":len(versions)+1,"proof":p}
                head=digest(body);versions.append({**body,"sha256":head});last=p
            unresolved=bool(last and any(evidence_time(p,f)>=evidence_time(last,f) for p in valid if p["state"]=="OBSERVED_NOT_EXPLICIT_FINAL"))
            # No observation timestamp exists for missing originals.
            untimed=sorted({p["run_id"] for p in records if p["state"]=="MISSING_OR_REJECTED"},key=int)
            out[str(n)][f]={"state":"CONFLICT" if conflicts else "LATER_EVIDENCE_UNRESOLVED" if unresolved else "TIMING_EVIDENCE_UNRESOLVED" if last and untimed else "VERIFIED_OBSERVATION_CHAIN" if versions else "UNESTABLISHED",
                "observations":records,"revisions":versions,"conflicts":conflicts,"latest":last,
                 **({"untimed_missing_run_ids":untimed} if last and untimed else {}),
                "settlement_authorized":False}
    return {"schema":"kyoto_postrace_item_chains.v1","day":day,"races":out,"settlement_authorized":False,"source_http_requests":0}
