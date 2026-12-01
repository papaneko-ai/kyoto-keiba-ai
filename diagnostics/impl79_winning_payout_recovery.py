"""Recover winning quinella pairs from the archived official PDF.
Reuse the exact production E78 integration artifact. Winning payouts and
refund applicability are distinct; never infer correction chronology.
"""
import io,json,os,socket,tempfile,zipfile
from pathlib import Path
from diagnostics.impl78_fixed_evidence_integration import archive,member,parse_market_segment
from diagnostics.impl77_official_report_recovery import REPO,DAY,RUN,ARTIFACT,ARCHIVE,PDF,get,digest,denied
from diagnostics.kyoto_official_market_sale_report import reopen,pdf_xml,panels,inspect_panel
from diagnostics.kyoto_pdf_circled_runner import decode_pair
from diagnostics.kyoto_postrace_observation_ledger import digest as value_digest
PROD_RUN=46545045121
PROD_ARTIFACT=15439275094
PROD_DIGEST="d7dcc6c7fdc7ae52b2bafd34500fa455a682c6dfb1ef7bfacc81c3bd52e7905e"
PROD_HEAD="07a5fb7eaec0db97dd4d3b034a4503a43995223f"
def compare(value,observed):
    if not isinstance(value,dict) or not value:return {"state":"PAIR_UNESTABLISHED"}
    valid=[o["value"] for o in observed if isinstance(o.get("value"),dict) and o.get("value_digest")==value_digest(o["value"])]
    if not valid:return {"state":"NO_AUTHENTICATED_OBSERVATION"}
    if any(v.get("payout_per_100")!=value for v in valid):
        return {"state":"PUBLISHED_WINNING_PAYOUT_UNRECONCILED"}
    refund_versions={json.dumps(v.get("refunded_pairs",[]),sort_keys=True) for v in valid}
    refund_state="OBSERVED_NONE" if refund_versions=={"[]"} else "REFUND_OBSERVATIONS_RETAINED_NOT_INDEPENDENTLY_RECONCILED"
    return {"state":"NEXT_DAY_OFFICIAL_WINNING_PAYOUT_MATCH","refund_state":refund_state,
            "refund_observations":[json.loads(s) for s in sorted(refund_versions)],
            "strict_finality_credit":False}
def recover(pdf,meta,baseline):
    import pymupdf as fitz
    assert digest(pdf)==PDF
    chains=baseline["postrace_isolated_replay"]["item_chains"]["races"]
    rows={};duplicates=set()
    with fitz.open(stream=pdf,filetype="pdf") as doc:
        for page,side,lines in panels(pdf_xml(pdf)):
            panel=inspect_panel(lines,DAY,meta["meeting"],meta["meeting_day"])
            if panel is None:continue
            n,anchor=panel
            if n in rows:duplicates.add(n)
            parsed,error=parse_market_segment(lines,"馬連",anchor.get("payout_bbox"))
            out={"state":"PAIR_UNESTABLISHED","page":page,"panel":side,"error":error}
            if parsed:
                out["original_observation"]=parsed
                recovered=None
                if parsed["state"]=="PUBLISHED_PAYOUT":
                    recovered={"payout_per_100":parsed["payout_per_100"],"glyphs":[]}
                elif parsed["state"]=="PUBLISHED_AMOUNT_ONLY" and len(parsed["amounts"])==1:
                    candidates=[r for r in lines if digest(r["text"].encode())==parsed["row_sha256"]]
                    if len(candidates)==1:
                        try:recovered=decode_pair(doc,doc[page-1],candidates[0],parsed["amounts"][0])
                        except Exception as exc:out["glyph_error_class"]=type(exc).__name__
                if recovered:
                    out.update(recovered)
                    out.update(compare(recovered["payout_per_100"],chains[str(n)]["quinella_payout"]["observations"]))
            # Retain only bounded, relevant original text for the next phase,
            # not an inferred refund/finishing-order claim.
            if n==12:
                refund_rows=[x for x in lines if "返還" in x["text"] or "取消" in x["text"] or "除外" in x["text"]]
                out["refund_source_rows"]=refund_rows[:20]
                print("REFUND_LAYOUT "+json.dumps({"race":n,"rows":refund_rows[:20]},ensure_ascii=False))
            if n in (1,12):
                headers=[i for i,x in enumerate(lines) if "着順" in x["text"] and ("馬番" in x["text"] or "馬名" in x["text"])]
                print("RESULT_LAYOUT "+json.dumps({"race":n,"headers":[lines[i:i+4] for i in headers[:2]]},ensure_ascii=False))
            rows[n]=out
    for n in duplicates:rows.pop(n,None)
    return {"schema":"kyoto_official_winning_payout_reconciliation.v1","day":DAY,"pdf_sha256":PDF,"production_integration_run":PROD_RUN,
        "races":rows,"winning_payout_matches":sum(v["state"]=="NEXT_DAY_OFFICIAL_WINNING_PAYOUT_MATCH" for v in rows.values()),
        "refunds_independently_reconciled":False,"correction_history_certified":False,"strict_finality_credit":0,"new_source_http_requests":0}
def main():
    assert os.environ["GITHUB_REPOSITORY"]==REPO
    socket.socket.connect=denied;socket.create_connection=denied
    run=get(f"actions/runs/{PROD_RUN}")
    assert run["head_sha"]==PROD_HEAD and run["head_branch"]=="main" and run["conclusion"]=="success"
    old=archive(PROD_ARTIFACT,PROD_RUN,PROD_DIGEST)
    baseline=member(old,"review.json")
    prior=member(old,"payout_reconciliation.json")
    assert baseline["day"]==prior["day"]==DAY and baseline["fixed_emergency_evidence"]["closed"]==1
    assert prior["payout_matches"]==11 and prior["non_sale_matches"]==1
    raw=archive(ARTIFACT,RUN,ARCHIVE)
    with tempfile.TemporaryDirectory() as d,zipfile.ZipFile(io.BytesIO(raw)) as z:
        for n in ("manifest.json","originals.aesgcm"):
            names=[x for x in z.namelist() if Path(x).name==n];assert len(names)==1
            (Path(d)/n).write_bytes(z.read(names[0]))
        originals,meta=reopen(Path(d),os.environ["ARCHIVE_KEY"],RUN,DAY)
    result=recover(originals["report.pdf"],meta,baseline)
    # Preserve the old report, fixed ledger and all existing proof fields.
    out=Path("winning-payout-recovery");out.mkdir(exist_ok=True)
    (out/"recovery.json").write_text(json.dumps(result,sort_keys=True,ensure_ascii=False)+"\n",encoding="utf8")
    print("WINNING_PAYOUT_RECOVERY "+json.dumps({k:v for k,v in result.items() if k!="races"},sort_keys=True))
    print("WINNING_PAYOUT_STATES "+json.dumps({n:{"state":v["state"],"refund_state":v.get("refund_state"),"glyph_error_class":v.get("glyph_error_class")} for n,v in result["races"].items()},sort_keys=True))
    # No certification if any target failed; leave available evidence in artifact.
    assert result["winning_payout_matches"]==12,result["winning_payout_matches"]
    assert result["races"][12]["refund_state"]=="REFUND_OBSERVATIONS_RETAINED_NOT_INDEPENDENTLY_RECONCILED"
if __name__=="__main__":main()
