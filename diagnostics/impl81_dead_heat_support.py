"""Resolve an explicitly published dead heat without assuming ordinal ranks.

Reuse production E80's authenticated roster/order and E79 payout/refund proof.
A next-day report corroborates published values, not an unobserved historical
correction timeline. Never change the fixed historical denominator or strict
finality count from this supplementary evidence.
"""
import io,json,os,re,socket,tempfile,zipfile
from pathlib import Path
from diagnostics.impl78_fixed_evidence_integration import archive,member
from diagnostics.impl77_official_report_recovery import REPO,DAY,RUN,ARTIFACT,ARCHIVE,PDF,get,digest,denied
from diagnostics.kyoto_official_market_sale_report import reopen,pdf_xml,panels,inspect_panel
from diagnostics.impl79_winning_payout_recovery import PROD_RUN,PROD_ARTIFACT,PROD_DIGEST
from diagnostics.kyoto_postrace_observation_ledger import digest as value_digest
E80_RUN=46551553147
E80_ARTIFACT=15440849200
E80_DIGEST="40f2943c42769aba13c8b7786065e0fabfa3a28ac5d452a42ba68fbc021a390a"
E80_HEAD="db27d3671d3eb911d63af486ed8fd520d50d216b"

def resolve_dead_heat(rows,roster,observed):
    # Scope a tie to the exact runner row and its preceding row.
    # Preserve all unrecognized special states rather than claiming sequential ranks.
    if not isinstance(roster,list) or len(roster)<2:return {"state":"ROSTER_UNESTABLISHED"}
    if any(any(k in row["text"] for k in ("失格","競走中止","降着","出走取消","競走除外")) for row in rows):
        return {"state":"OTHER_SPECIAL_PLACING_UNESTABLISHED"}
    if len({r["horse"] for r in roster})!=len(roster) or any(a["y"]>=b["y"] for a,b in zip(roster,roster[1:])):
        return {"state":"INVALID_ROSTER_ORDER"}
    markers={};unbound=[]
    for row in rows:
        s=row["text"]
        if "同着" not in s:continue
        # An explicitly repeated finishing time followed by the margin
        # 'dead heat' is the relationship with the preceding runner.
        m=re.fullmatch(r"([1-8])([0-9]{1,2})[^0-9].*〃同着[0-9]+(?:\.[0-9]+)?",s)
        if not m:
            unbound.append(digest(s.encode()));continue
        f,h=int(m[1]),int(m[2]);y=(row["bbox"][1]+row["bbox"][3])/2
        match=[i for i,r in enumerate(roster) if r["frame"]==f and r["horse"]==h and abs(r["y"]-y)<=3]
        if len(match)!=1 or match[0]==0 or match[0] in markers:
            unbound.append(digest(s.encode()));continue
        markers[match[0]]={"horse":h,"frame":f,"row_sha256":digest(s.encode()),"bbox":row["bbox"]}
    if not markers or unbound:return {"state":"DEAD_HEAT_RELATION_UNESTABLISHED","unbound_markers":unbound}
    entries=[];groups=[];rank=0
    for i,r in enumerate(roster):
        if i in markers:
            if not groups:return {"state":"DEAD_HEAT_WITHOUT_PREDECESSOR"}
            groups[-1]["horses"].append(r["horse"])
        else:
            rank=i+1
            groups.append({"rank":rank,"horses":[r["horse"]]})
        entries.append((r["horse"],r["frame"],rank))
    # Numeric values are derived from the explicit relationship, never
    # from matching prices or searching possible finishing permutations.
    tied={h for g in groups if len(g["horses"])>1 for h in g["horses"]}
    # The HTML parser preserves rank text. Enumerate only equivalent
    # spelling conventions for a known rank, not different rank values.
    variants={}
    for mode in ("numeric","both_compact","both_space","following_compact","following_space"):
        v=sorted((h,f,str(n)+((" 同着" if mode.endswith("space") else "同着") if
            ((mode.startswith("both") and h in tied) or (mode.startswith("following") and h in {m["horse"] for m in markers.values()})) else "")) for h,f,n in entries)
        variants[value_digest(v)]=mode
    valid=[o.get("value_digest") for o in observed if o.get("state")!="MISSING_OR_REJECTED"]
    matched=bool(valid and len(set(valid))==1 and valid[0] in variants)
    return {"state":"DEAD_HEAT_ORDER_CONSISTENT_WITH_OBSERVED_RANKS" if matched else "DEAD_HEAT_ORDER_UNRECONCILED",
        "rank_groups":groups,"markers":list(markers.values()),"matched_rank_spelling":variants.get(valid[0]) if matched else None,
        "observed_rank_digests":valid,"explicit_pdf_rank_certified":False,"correction_history_certified":False,
        "strict_finality_credit":False}

def main():
    assert os.environ["GITHUB_REPOSITORY"]==REPO
    socket.socket.connect=denied;socket.create_connection=denied
    run=get(f"actions/runs/{E80_RUN}")
    assert run["head_sha"]==E80_HEAD and run["head_branch"]=="main" and run["conclusion"]=="success"
    old=member(archive(E80_ARTIFACT,E80_RUN,E80_DIGEST),"report.json")
    assert old["day"]==DAY and old["pdf_sha256"]==PDF and old["order_matches"]==11 and old["refund_scope_matches"]==1
    baseline=member(archive(PROD_ARTIFACT,PROD_RUN,PROD_DIGEST),"review.json")
    assert baseline["day"]==DAY and baseline["fixed_emergency_evidence"]["closed"]==1
    target=old["races"]["11"]["order"]
    assert target["state"]=="SPECIAL_PLACING_REQUIRES_EXPLICIT_REVIEW"
    raw=archive(ARTIFACT,RUN,ARCHIVE)
    with tempfile.TemporaryDirectory() as d,zipfile.ZipFile(io.BytesIO(raw)) as z:
        for n in ("manifest.json","originals.aesgcm"):
            names=[x for x in z.namelist() if Path(x).name==n];assert len(names)==1
            (Path(d)/n).write_bytes(z.read(names[0]))
        originals,meta=reopen(Path(d),os.environ["ARCHIVE_KEY"],RUN,DAY)
    pdf=originals["report.pdf"];assert digest(pdf)==PDF
    matches=[]
    for page,side,rows in panels(pdf_xml(pdf)):
        p=inspect_panel(rows,DAY,meta["meeting"],meta["meeting_day"])
        if p is not None and p[0]==11:matches.append((page,side,rows))
    assert len(matches)==1
    page,side,rows=matches[0]
    assert page==old["races"]["11"]["page"] and side==old["races"]["11"]["panel"]
    chain=baseline["postrace_isolated_replay"]["item_chains"]["races"]["11"]["official_result"]
    proof=resolve_dead_heat(rows,target["roster"],chain["observations"])
    result={"schema":"kyoto_official_dead_heat_support.v1","day":DAY,"pdf_sha256":PDF,
        "previous_production_run":E80_RUN,"race":11,"proof":proof,"unchanged_ordinary_order_matches":11,
        "combined_order_matches":11+int(proof["state"]=="DEAD_HEAT_ORDER_CONSISTENT_WITH_OBSERVED_RANKS"),
        "refund_scope_matches":old["refund_scope_matches"],"strict_finality_credit":0,
        "correction_history_certified":False,"new_source_http_requests":0}
    out=Path("official-dead-heat-support");out.mkdir(exist_ok=True)
    (out/"report.json").write_text(json.dumps(result,sort_keys=True,ensure_ascii=False)+"\n",encoding="utf8")
    print("DEAD_HEAT_SUPPORT "+json.dumps(result,sort_keys=True,ensure_ascii=False))
    assert result["combined_order_matches"]==12,result["proof"]["state"]
if __name__=="__main__":main()
