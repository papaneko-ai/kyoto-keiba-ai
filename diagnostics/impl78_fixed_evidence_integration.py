"""Incremental integration of the exact already verified E77 evidence.
Reuse the independent original proof and day union, not the original capture
summary. Payout comparisons are a separate next-day official observation;
they cannot establish an unobserved correction chronology.
"""
import copy,io,json,os,re,socket,tempfile,zipfile
from pathlib import Path
from diagnostics.impl77_official_report_recovery import (
    REPO,DAY,RUN,ARTIFACT,ARCHIVE,PDF,PRIOR_RUN,PRIOR_ARTIFACT,PRIOR_DIGEST,
    get,download,digest,denied)
from diagnostics.kyoto_semantic_data import commit_market_exemption
from diagnostics.kyoto_day_item_repair_worklist import build
from diagnostics.kyoto_official_market_sale_report import reopen,pdf_xml,panels,inspect_panel
from diagnostics.kyoto_postrace_observation_ledger import digest as value_digest
PROOF_RUN=46543568761
PROOF_ARTIFACT=15438420419
PROOF_DIGEST="062321895185b10a8f18c4aac6fb9a0dfbeea261526e268e2936f7249cf3fd0d"
PROOF_HEAD="7b41fd85032c4f31a2e35ccc06a0ad5a3e802631"
FIELDS=("bracket_quinella","paired_market_same_slot")
NEG="NOT_OFFERED_EXPLICIT_BOTH_SECTIONS"
def archive(aid,rid,expected):
    # Reuse the exact verified artifacts, not a new search or a new acquisition.
    m=get(f"actions/artifacts/{aid}")
    assert m["id"]==aid and m["workflow_run"]["id"]==rid and m["expired"] is False
    assert m["digest"]=="sha256:"+expected
    raw=download(aid)
    assert len(raw)==m["size_in_bytes"] and digest(raw)==expected
    return raw
def member(raw,name):
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        names=[n for n in z.namelist() if Path(n).name==name and not n.endswith("/")]
        assert len(names)==1
        return json.loads(z.read(names[0]))
def integrate(baseline,proof):
    assert baseline["day"]==proof["day"]==DAY
    assert proof["schema"]=="kyoto_fixed_official_evidence_closure.v1"
    assert proof["state"]=="OFFICIAL_EVIDENCE_INDEPENDENTLY_REOPENED"
    assert proof["obligation"]=="R9_BRACKET_QUINELLA_OFFICIAL_NONSALE_EVIDENCE"
    assert (proof["race"],proof["source_run"],proof["artifact_id"],proof["archive_sha256"],proof["pdf_sha256"])==(9,RUN,ARTIFACT,ARCHIVE,PDF)
    assert (proof["baseline_run"],proof["baseline_artifact"],proof["baseline_digest"])==(PRIOR_RUN,PRIOR_ARTIFACT,PRIOR_DIGEST)
    assert proof["proof"]["state"]==NEG and proof["closed_evidence_obligations"]==1 and proof["fixed_denominator"]==89
    assert proof["prestart_odds_credit"] is False and proof["source_http_requests"]==0
    result=copy.deepcopy(baseline)
    cov=result["coverage"];row=next(r for r in cov["races"] if r["race"]==9)
    old=copy.deepcopy(cov)
    assert not any(x.get("family")=="bracket_quinella" for s in row.get("retained_conflict_sources",[]) for x in s.get("source_bound_cells",[]))
    chain=result.get("postrace_isolated_replay",{}).get("item_chains",{}).get("races",{}).get("9",{}).get("bracket_quinella_payout",{})
    assert not any(p.get("state") in ("EXPLICIT_FINAL","OFFICIAL_PUBLISHED") and p.get("value",{}).get("payout_per_100") for p in chain.get("observations",[]))
    evidence=[{**proof["proof"],"run_id":RUN,"artifact_id":ARTIFACT,"archive_sha256":ARCHIVE,"pdf_sha256":PDF,
               "independent_proof_run":PROOF_RUN,"independent_proof_artifact":PROOF_ARTIFACT}]
    applied={}
    for f in FIELDS:
        applied[f]=commit_market_exemption(cov,row,f,"OFFICIAL_NONSALE_EXPLICIT_BOTH_SECTIONS",evidence)
        assert applied[f]=="ADDED",applied
    cov.setdefault("gross_counts_before_market_applicability",copy.deepcopy(old["counts"]))
    assert cov["gross_counts_before_market_applicability"]==old["counts"]
    assert all(cov["counts"][f]["verified"]==v["verified"] for f,v in old["counts"].items())
    assert all(cov["counts"][f]["expected"]==v["expected"]-int(f in FIELDS) for f,v in old["counts"].items())
    assert all(a==b for a,b in zip(old["races"],cov["races"]) if a["race"]!=9)
    assert row["bound_evidence"]==next(r for r in old["races"] if r["race"]==9)["bound_evidence"]
    result["market_applicability"]={"schema":"kyoto_market_applicability.v1","day":DAY,"non_sale_races":[9],"conflict_races":[],
        "observations":{"9":evidence},"cell_errors":[],"denominator_changed":True,"prestart_odds_credit_added":0,
        "source_http_requests":0,"incremental_proof_run":PROOF_RUN}
    result["fixed_emergency_evidence"]={"fixed_items":89,"closed":1,"remaining":88,"proof_run":PROOF_RUN,
        "proof_artifact":PROOF_ARTIFACT,"fixed_denominator_changed":False,"full_acquisition_certified":False}
    work=build(result)
    assert all(any(x["race"]==9 and x["family"]==f for x in work["market_not_applicable_rows"]) for f in FIELDS)
    assert not any(x["race"]==9 and x["family"] in FIELDS for x in work["repair_rows"])
    return result,work,applied
def parse_market_segment(rows,label,anchor):
    # A complete labeled segment only. No substring match of expected money,
    # no guesses for clipped columns, refunds or multi-line formatting.
    labels=r"(?:単勝|複勝|枠連|馬連|ワイド|馬単|3連複|3連単|三連複|三連単)"
    hits=[]
    # The same labels recur in the later ticket-count table. Bind bracket
    # payout to the exact verified payout row; for quinella use the first
    # following labeled payout row, not the separate ticket-count section.
    if not isinstance(anchor,list) or len(anchor)!=4:return None,"PAYOUT_ANCHOR_UNAVAILABLE"
    anchored=[i for i,row in enumerate(rows) if row["bbox"]==anchor]
    if len(anchored)!=1:return None,"PAYOUT_ANCHOR_AMBIGUOUS"
    i=anchored[0]
    candidates=[rows[i]] if label=="枠連" else []
    if label=="馬連":
        for row in rows[i+1:]:
            if "票数" in row["text"] or "売得金" in row["text"]:break
            if row["text"].startswith("馬連") and "馬単" in row["text"]:
                candidates.append(row)
    for row in candidates:
        s=row["text"]
        if "枠連:" in s or "馬連:" in s:continue
        for m in re.finditer(label,s):
            tail=s[m.end():]
            end=re.search(labels,tail)
            part=tail[:end.start()] if end else tail
            hits.append((part,row))
    if len(hits)!=1:return None,"AMBIGUOUS_LABEL"
    part,row=hits[0]
    if part=="発売なし":return {"state":"NOT_OFFERED","row_sha256":digest(row["text"].encode())},None
    pattern=re.compile(r"(?:\(([0-9]{1,2})[-－ー−]([0-9]{1,2})\)|([0-9]{1,2})[-－ー−]([0-9]{1,2}))([0-9][0-9,]*)円")
    pos=0;values={}
    for m in pattern.finditer(part):
        if m.start()!=pos:return None,"UNPARSED_SEGMENT"
        a,b=map(int,(m[1] or m[3],m[2] or m[4]));lim=8 if label=="枠連" else 18
        if not 1<=a<=b<=lim or (label=="馬連" and a==b):return None,"PAIR_RANGE"
        k=f"{a}-{b}";v=int(m[5].replace(",",""))
        if k in values or v<=0:return None,"PAIR_OR_AMOUNT"
        values[k]=v;pos=m.end()
    if not values or pos!=len(part):
        # The native extractor can omit circled horse-number glyphs.
        # Keep the complete visible amount-only segment separate from pair
        # confirmation. Never reconstruct a pair from price or prior data.
        if label=="馬連" and re.fullmatch(r"(?:[0-9][0-9,]*円)+",part):
            return {"state":"PUBLISHED_AMOUNT_ONLY","amounts":sorted(int(v.replace(",","")) for v in re.findall(r"([0-9][0-9,]*)円",part)),"row_sha256":digest(row["text"].encode())},None
        return None,"UNPARSED_SEGMENT"
    return {"state":"PUBLISHED_PAYOUT","payout_per_100":values,"row_sha256":digest(row["text"].encode())},None
def reconcile_payouts(baseline,raw,meta):
    assert digest(raw)==PDF
    chains=baseline["postrace_isolated_replay"]["item_chains"]["races"]
    rows={};dupes=set()
    for page,side,lines in panels(pdf_xml(raw)):
        panel=inspect_panel(lines,DAY,meta["meeting"],meta["meeting_day"])
        if panel is None:continue
        n,market_anchor=panel
        if n in rows:dupes.add(n)
        fields={}
        for label,f in (("馬連","quinella_payout"),("枠連","bracket_quinella_payout")):
            parsed,error=parse_market_segment(lines,label,market_anchor.get("payout_bbox"))
            out={"page":page,"panel":side,"state":"PDF_SEGMENT_UNRESOLVED","reason":error}
            if parsed is not None:
                out.update(parsed)
                observed=chains.get(str(n),{}).get(f,{}).get("observations",[])
                values=[o["value"] for o in observed if isinstance(o.get("value"),dict) and o.get("value_digest")==value_digest(o["value"])]
                if parsed["state"]=="PUBLISHED_PAYOUT":
                    matched=[v for v in values if v.get("payout_per_100")==parsed["payout_per_100"] and not v.get("refunded_pairs")]
                    out["state"]="NEXT_DAY_OFFICIAL_PAYOUT_MATCH" if matched and len(matched)==len(values) else "PUBLISHED_PAYOUT_UNRECONCILED"
                elif parsed["state"]=="PUBLISHED_AMOUNT_ONLY":
                    matches=[v for v in values if isinstance(v.get("payout_per_100"),dict)
                             and sorted(v["payout_per_100"].values())==parsed["amounts"] and not v.get("refunded_pairs")]
                    out["state"]="NEXT_DAY_OFFICIAL_AMOUNT_MATCH_PAIR_UNVERIFIED" if matches and len(matches)==len(values) else "PUBLISHED_AMOUNT_UNRECONCILED"
                elif n==9 and f=="bracket_quinella_payout" and not any(v.get("payout_per_100") for v in values):
                    out["state"]="NEXT_DAY_OFFICIAL_NONSALE_MATCH"
            fields[f]=out
        rows[n]=fields
    for n in dupes:rows.pop(n,None)
    return {"day":DAY,"source_pdf_sha256":PDF,"races":rows,"payout_matches":sum(v["state"]=="NEXT_DAY_OFFICIAL_PAYOUT_MATCH" for r in rows.values() for v in r.values()),
            "amount_only_matches":sum(v["state"]=="NEXT_DAY_OFFICIAL_AMOUNT_MATCH_PAIR_UNVERIFIED" for r in rows.values() for v in r.values()),
            "non_sale_matches":sum(v["state"]=="NEXT_DAY_OFFICIAL_NONSALE_MATCH" for r in rows.values() for v in r.values()),
            "strict_finality_credit":0,"correction_history_certified":False,"new_source_http_requests":0}
def main():
    assert os.environ["GITHUB_REPOSITORY"]==REPO
    socket.socket.connect=denied;socket.create_connection=denied
    run=get(f"actions/runs/{PROOF_RUN}")
    assert run["head_sha"]==PROOF_HEAD and run["conclusion"]=="success" and run["head_repository"]["full_name"]==REPO
    proof=member(archive(PROOF_ARTIFACT,PROOF_RUN,PROOF_DIGEST),"receipt.json")
    baseline=member(archive(PRIOR_ARTIFACT,PRIOR_RUN,PRIOR_DIGEST),"review.json")
    result,work,applied=integrate(baseline,proof)
    assert integrate(baseline,proof)==(result,work,applied)
    ledger=json.loads(Path("audit/kyoto_fixed_emergency_progress.json").read_text())
    assert ledger["fixed"]=={"stages":6,"items":89,"risks":25}
    assert sum(ledger["groups"].values())==89 and len(ledger["closed"])==1
    e=ledger["closed"][0]
    assert (e["id"],e["proof_run"],e["proof_artifact"],e["proof_archive_sha256"])==(proof["obligation"],PROOF_RUN,PROOF_ARTIFACT,PROOF_DIGEST)
    out=Path("fixed-evidence-integration");out.mkdir(exist_ok=True)
    def save(name,obj):
        (out/name).write_text(json.dumps(obj,sort_keys=True,ensure_ascii=False)+"\n",encoding="utf8")
    save("review.json",result);save("day_item_repair_worklist.json",work);save("fixed_progress.json",ledger)
    print("FIXED_EVIDENCE_INTEGRATED "+json.dumps({"fixed_items":89,"closed":1,"remaining":88,"applied":applied,
        "existing_verified_cells_unchanged":True,"source_http_requests":0},sort_keys=True))
    # Separate lane: original PDF now serves a new research purpose.
    try:
        blob=archive(ARTIFACT,RUN,ARCHIVE)
        with tempfile.TemporaryDirectory() as d,zipfile.ZipFile(io.BytesIO(blob)) as z:
            root=Path(d)
            for name in ("manifest.json","originals.aesgcm"):
                candidates=[n for n in z.namelist() if Path(n).name==name]
                assert len(candidates)==1
                (root/name).write_bytes(z.read(candidates[0]))
            raws,meta=reopen(root,os.environ["ARCHIVE_KEY"],RUN,DAY)
        payout=reconcile_payouts(baseline,raws["report.pdf"],meta)
    except Exception as exc:
        payout={"day":DAY,"state":"PAYOUT_RECONCILIATION_UNAVAILABLE","error_class":type(exc).__name__,"strict_finality_credit":0,"new_source_http_requests":0}
    save("payout_reconciliation.json",payout)
    print("PAYOUT_RECONCILIATION "+json.dumps({k:v for k,v in payout.items() if k!="races"},sort_keys=True))
    if "races" in payout:
        print("PAYOUT_STATES "+json.dumps({n:{f:v["state"] for f,v in row.items()} for n,row in payout["races"].items()},sort_keys=True))
if __name__=="__main__":main()
