"""Independent official result roster/order and cancellation/refund evidence.

Result table ordering is NOT an explicit numeric rank or correction history.
Reuse the exact E79 production proof and prior authenticated coverage.
No new JRA HTTP, no prestart odds or strict finality credit.
"""
import io,json,os,re,socket,tempfile,zipfile
from itertools import combinations
from pathlib import Path
from diagnostics.impl78_fixed_evidence_integration import archive,member
from diagnostics.impl77_official_report_recovery import DAY,RUN,ARTIFACT,ARCHIVE,PDF,REPO,get,digest,denied
from diagnostics.kyoto_official_market_sale_report import reopen,pdf_xml,panels,inspect_panel,compact
from diagnostics.kyoto_postrace_observation_ledger import digest as value_digest
from diagnostics.impl79_winning_payout_recovery import PROD_RUN,PROD_ARTIFACT,PROD_DIGEST
E79_RUN=46548491114
E79_ARTIFACT=15439467567
E79_DIGEST="217be7444964f891b82741d507516556c18d17059bfb93408ca0b2b61f7a220c"
E79_HEAD="8ca3e5c39a8d198f0bb21a87049ed093b7de718a"

def ordered_roster(words,heading,turnover,registered):
    """Use native word coordinates rather than splitting arbitrary compact text.
    The table's frame/horse columns may be merged by the PDF text engine.
    Require the complete registered inventory and unique row identities."""
    x=heading[0];top=heading[3];bottom=turnover[1]
    if type(registered) is not int or not 1<=registered<=18:return None
    usable=[(float(a),float(b),float(c),float(d),compact(v)) for a,b,c,d,v,*_ in words
            if top<(b+d)/2<bottom and x<=a<x+110]
    rows=[]
    def cy(w):return (w[1]+w[3])/2
    for w in usable:
        a,b,c,d,v=w
        if abs(a-(x+2.24))>1.3 or not re.fullmatch(r"[1-8][0-9]{0,2}",v):continue
        if len(v)>1:
            frame,horse=int(v[0]),int(v[1:])
        else:
            partners=[q for q in usable if abs(q[0]-(x+10.73))<=1.6 and abs(cy(q)-cy(w))<=2.1
                      and re.fullmatch(r"[0-9]{1,2}",q[4])]
            if len(partners)!=1:continue
            frame,horse=int(v),int(partners[0][4])
        if not 1<=horse<=18:continue
        body=[q for q in usable if abs(q[0]-(x+30.74))<=2.0 and abs(cy(q)-cy(w))<=4.0
              and re.search(r"[ァ-ヿ一-龯]",q[4])]
        if not body:continue
        rows.append({"frame":frame,"horse":horse,"y":round(cy(w),2)})
    rows.sort(key=lambda v:v["y"])
    if len(rows)!=registered or {v["horse"] for v in rows}!=set(range(1,registered+1)):return None
    if any(b["y"]<=a["y"] for a,b in zip(rows,rows[1:])):return None
    return rows

def exact_cancel_card(cov,day):
    if cov.get("cancellation_status_verified") is not True:return None
    cards=[v for v in cov.get("bound_evidence",[]) if v.get("family")=="racecard"]
    if len(cards)!=1:return None
    c=cards[0];proofs=[]
    for x in cov.get("weight_not_applicable",[]):
        if x.get("reason")!="OFFICIAL_PRESTART_CANCELLATION":continue
        e=x.get("evidence",{})
        if e.get("state")!="CANCELLATION_STATUS_FROM_REPLAYED_CARD" or e.get("day")!=day:continue
        if any(e.get(k)!=c.get(k) or not c.get(k) for k in ("run_id","sha256","utc")):continue
        if e.get("registered_horse_count")!=cov.get("registered_horses"):continue
        if str(x.get("horse")) not in {str(n) for n in e.get("cancelled_horses",[])}:continue
        proofs.append(e)
    if not proofs:return None
    if any(p!=proofs[0] for p in proofs):return None
    cancelled=proofs[0].get("cancelled_horses")
    if not isinstance(cancelled,list) or not cancelled or len(set(cancelled))!=len(cancelled):return None
    if any(type(n) is not int or not 1<=n<=cov["registered_horses"] for n in cancelled):return None
    return proofs[0]

def reconcile_refunds(rows,roster,cov,observed,winning):
    """Confirm cancellation-derived pair scope; never certify ticket-by-ticket money."""
    if not roster:return {"state":"ROSTER_UNESTABLISHED"}
    card=exact_cancel_card(cov,DAY)
    if card is None:return {"state":"NO_INDEPENDENT_CANCELLATION_PROOF"}
    cancel=set(card["cancelled_horses"]);official={};notes={}
    for row in rows:
        text=row["text"]
        m=re.fullmatch(r"([1-8])([0-9]{1,2})(.+?)(?:牡|牝|せん|セン|騸)[0-9].*\((出走取消|競走除外)\)",text)
        if m:
            n=int(m[2]);f=int(m[1])
            if n in official:return {"state":"DUPLICATE_CANCEL_ROW"}
            official[n]={"frame":f,"name":m[3],"row_sha256":digest(text.encode()),"bbox":row["bbox"]}
        m=re.fullmatch(r"〔(出走取消|競走除外)〕(.+?)号は、.+?(?:出走取消|競走除外)。?",text)
        if m:notes[m[2]]=digest(text.encode())
    if set(official)!=cancel or any(v["name"] not in notes for v in official.values()):
        return {"state":"CANCELLATION_PDF_CARD_MISMATCH"}
    if any(not any(x["horse"]==n and x["frame"]==v["frame"] for x in roster) for n,v in official.items()):
        return {"state":"CANCELLATION_ROSTER_MISMATCH"}
    counts=[int(m[1]) for row in rows if (m:=re.fullmatch(r"\(([0-9]{1,2})頭\)",row["text"]))]
    if counts!=[len(roster)-len(cancel)]:return {"state":"STARTER_COUNT_MISMATCH"}
    ticket=[]
    for row in rows:
        m=re.fullmatch(r"馬連票数差引計[0-9,]+\(返還計([0-9,]+)\)的中.+",row["text"])
        if m:ticket.append((int(m[1].replace(",","")),digest(row["text"].encode())))
    if len(ticket)!=1 or ticket[0][0]<=0:return {"state":"REFUND_TICKET_TOTAL_UNESTABLISHED"}
    required=sorted([a,b] for a,b in combinations(sorted(x["horse"] for x in roster),2) if {a,b}&cancel)
    valid=[o["value"] for o in observed if isinstance(o.get("value"),dict) and o.get("value_digest")==value_digest(o["value"])]
    # Any actual conflicting nonmissing observation blocks only this refund proof.
    nonmissing=[o for o in observed if o.get("state")!="MISSING_OR_REJECTED"]
    if not valid or len(valid)!=len(nonmissing):return {"state":"OBSERVATION_UNESTABLISHED"}
    if any(v.get("refunded_pairs")!=required or v.get("payout_per_100")!=winning for v in valid):
        return {"state":"REFUND_OR_PAYOUT_CONFLICT"}
    if any("-".join(map(str,p)) in winning for p in required):return {"state":"WINNING_REFUND_CONFLICT"}
    return {"state":"OFFICIAL_CANCELLATION_REFUND_SCOPE_MATCH","refunded_pairs":required,"registered_horses":len(roster),
        "official_starter_count":counts[0],"cancelled":official,"cancel_notes_sha256":notes,"racecard_proof":card,
        "aggregate_refund_ticket_count":ticket[0][0],"refund_ticket_row_sha256":ticket[0][1],
        "individual_refund_amounts_certified":False,"strict_finality_credit":False}

def order_support(rows,roster,cov,observed):
    if not roster:return {"state":"PDF_ORDER_UNESTABLISHED"}
    card=exact_cancel_card(cov,DAY)
    cancel=set(card["cancelled_horses"]) if card else set()
    if any("同着" in r["text"] or "失格" in r["text"] or "競走中止" in r["text"] or "降着" in r["text"] for r in rows):
        return {"state":"SPECIAL_PLACING_REQUIRES_EXPLICIT_REVIEW","roster":roster}
    # Compare an order-derived hypothesis with the already authenticated HTML
    # value digest. This is corroboration, not a newly certified numeric rank.
    finish=[r for r in roster if r["horse"] not in cancel]
    entries=[(r["horse"],r["frame"],str(i)) for i,r in enumerate(finish,1)]
    cancelled=[r for r in roster if r["horse"] in cancel]
    if cancelled and not all(any(re.match(rf"{r['frame']}{r['horse']}[^0-9]",v["text"]) and "(出走取消)" in v["text"] for v in rows) for r in cancelled):
        return {"state":"PDF_CANCEL_STATUS_UNESTABLISHED","roster":roster}
    alternatives={value_digest(sorted(entries+[(r["horse"],r["frame"],status) for r in cancelled])) for status in ("取消","出走取消")}
    values=[o.get("value_digest") for o in observed if o.get("state")!="MISSING_OR_REJECTED"]
    return {"state":"ORDER_CONSISTENT_WITH_OBSERVED_RANKS" if values and len(set(values))==1 and set(values)<=alternatives else "ORDER_OR_RANK_UNRECONCILED",
        "roster":roster,"observed_rank_digests":values,"order_hypothesis_digests":sorted(alternatives),
        "explicit_pdf_rank_certified":False,"correction_history_certified":False}

def main():
    import pymupdf as fitz
    assert os.environ["GITHUB_REPOSITORY"]==REPO
    socket.socket.connect=denied;socket.create_connection=denied
    run=get(f"actions/runs/{E79_RUN}")
    assert run["head_sha"]==E79_HEAD and run["head_branch"]=="main" and run["conclusion"]=="success"
    previous=member(archive(E79_ARTIFACT,E79_RUN,E79_DIGEST),"recovery.json")
    assert previous["winning_payout_matches"]==12 and previous["pdf_sha256"]==PDF
    baseline=member(archive(PROD_ARTIFACT,PROD_RUN,PROD_DIGEST),"review.json")
    assert baseline["day"]==DAY and baseline["fixed_emergency_evidence"]["closed"]==1
    raw=archive(ARTIFACT,RUN,ARCHIVE)
    with tempfile.TemporaryDirectory() as d,zipfile.ZipFile(io.BytesIO(raw)) as z:
        for n in ("manifest.json","originals.aesgcm"):
            names=[x for x in z.namelist() if Path(x).name==n];assert len(names)==1
            (Path(d)/n).write_bytes(z.read(names[0]))
        originals,meta=reopen(Path(d),os.environ["ARCHIVE_KEY"],RUN,DAY)
    pdf=originals["report.pdf"];assert digest(pdf)==PDF
    chains=baseline["postrace_isolated_replay"]["item_chains"]["races"];out_rows={};duplicate=set()
    with fitz.open(stream=pdf,filetype="pdf") as doc:
        for page,side,rows in panels(pdf_xml(pdf)):
            p=inspect_panel(rows,DAY,meta["meeting"],meta["meeting_day"])
            if p is None:continue
            n,anchor=p
            if n in out_rows:duplicate.add(n)
            cov=next(r for r in baseline["coverage"]["races"] if r["race"]==n)
            roster=ordered_roster(doc[page-1].get_text("words",sort=False),anchor.get("heading_bbox",[]),anchor.get("turnover_bbox",[]),cov.get("registered_horses")) if anchor.get("heading_bbox") and anchor.get("turnover_bbox") else None
            try:order=order_support(rows,roster,cov,chains[str(n)]["official_result"]["observations"])
            except Exception as exc:order={"state":"ORDER_REVIEW_ERROR","error_class":type(exc).__name__}
            try:refund=reconcile_refunds(rows,roster,cov,chains[str(n)]["quinella_payout"]["observations"],previous["races"][str(n)]["payout_per_100"])
            except Exception as exc:refund={"state":"REFUND_REVIEW_ERROR","error_class":type(exc).__name__}
            out_rows[n]={"page":page,"panel":side,"order":order,"refund":refund}
    for n in duplicate:out_rows.pop(n,None)
    report={"schema":"kyoto_official_result_refund_support.v1","day":DAY,"pdf_sha256":PDF,"winning_proof_run":E79_RUN,
        "races":out_rows,"order_matches":sum(r["order"]["state"]=="ORDER_CONSISTENT_WITH_OBSERVED_RANKS" for r in out_rows.values()),
        "refund_scope_matches":sum(r["refund"]["state"]=="OFFICIAL_CANCELLATION_REFUND_SCOPE_MATCH" for r in out_rows.values()),
        "strict_finality_credit":0,"correction_history_certified":False,"new_source_http_requests":0}
    out=Path("official-result-refund-support");out.mkdir(exist_ok=True)
    (out/"report.json").write_text(json.dumps(report,sort_keys=True,ensure_ascii=False)+"\n",encoding="utf8")
    print("RESULT_REFUND_SUPPORT "+json.dumps({k:v for k,v in report.items() if k!="races"},sort_keys=True))
    print("RESULT_REFUND_STATES "+json.dumps({n:{"order":v["order"]["state"],"refund":v["refund"]["state"]} for n,v in out_rows.items()},sort_keys=True))
    print("R12_REFUND "+json.dumps(out_rows.get(12,{}).get("refund"),sort_keys=True,ensure_ascii=False))
    assert report["refund_scope_matches"]==1 and out_rows[12]["refund"]["state"]=="OFFICIAL_CANCELLATION_REFUND_SCOPE_MATCH"
    assert len(out_rows[12]["refund"]["refunded_pairs"])==17
if __name__=="__main__":main()
