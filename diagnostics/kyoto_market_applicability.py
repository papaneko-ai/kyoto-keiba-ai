"""Independently reopen official report artifacts and separate market applicability.
No source-site HTTP, no guessed non-sale, no prestart odds credit.
"""
import copy,hashlib,io,json,re,subprocess,tempfile,zipfile
if __package__:
    from .kyoto_semantic_data import commit_market_exemption
else:
    from kyoto_semantic_data import commit_market_exemption
from datetime import timedelta,timezone
from pathlib import Path
if __package__:
    from .kyoto_official_market_sale_report import review,day_date,SCHEMA
else:
    from kyoto_official_market_sale_report import review,day_date,SCHEMA

REPO="papaneko-ai/kyoto-keiba-ai"
WORKFLOW="kyoto-official-market-sale-report.yml"
MAX_ARCHIVE=25_000_000
MAX_RUNS=8
JST=timezone(timedelta(hours=9))
FIELDS=("bracket_quinella","paired_market_same_slot")
NEG="NOT_OFFERED_EXPLICIT_BOTH_SECTIONS"
POS="OFFERED_POSITIVE_TURNOVER"
def api(path):
    return json.loads(subprocess.check_output(["gh","api",f"repos/{REPO}/{path}"],timeout=20))
def zip_bytes(a):
    return subprocess.check_output(["gh","api",f"repos/{REPO}/actions/artifacts/{a}/zip"],timeout=30)
def sha(raw):return hashlib.sha256(raw).hexdigest()
def valid_sha(s):return isinstance(s,str) and re.fullmatch("[0-9a-f]{64}",s) is not None
def complete(d,k):
    if type(d.get("total_count")) is not int or d["total_count"]!=len(d[k]) or len(d[k])>100:raise ValueError("incomplete_index")
    return d[k]
def replay_reports(day,now,key,*,get=api,download=zip_bytes,read=review):
    d=day_date(day)
    out={"schema":"kyoto_market_applicability_replay.v1","day":day,"index_complete":False,
         "state":"NOT_DUE","reports":[],"errors":[],"new_source_http_requests":0}
    if now.astimezone(JST).date()<=d:return out
    out["state"]="INDEX_UNAVAILABLE"
    try:
        # The scheduled workflow is allowed to publish tomorrow. Manual
        # recovery may publish later; authenticate the target day, not run date.
        begin=d.isoformat()
        end=now.date().isoformat()
        seen=set();candidates=[];page=1
        # Do not let PR test runs (which never produce source originals)
        # invalidate the source inventory. Scope to main, and retain earlier
        # valid candidates when a later page or individual row is defective.
        while True:
            endpoint=f"actions/workflows/{WORKFLOW}/runs?branch=main&created={begin}..{end}&per_page=100"+(f"&page={page}" if page>1 else "")
            doc=get(endpoint);rows=doc["workflow_runs"];total=doc["total_count"]
            if not isinstance(rows,list) or type(total) is not int or total<0 or len(rows)>100:raise ValueError("report_index_schema")
            new=0
            for r in rows:
                if not isinstance(r,dict):
                    out["errors"].append({"stage":"RUN_IDENTITY","error_class":"ValueError"});continue
                if r.get("event")=="pull_request":continue
                if r.get("event") not in ("schedule","workflow_dispatch"):continue
                rid=r.get("id")
                if (type(rid) is not int or rid<=0 or
                    not isinstance(r.get("head_repository"),dict) or r["head_repository"].get("full_name")!=REPO or r.get("head_branch")!="main" or
                    str(r.get("path","")).split("@",1)[0]!=".github/workflows/"+WORKFLOW):
                    out["errors"].append({"stage":"RUN_IDENTITY","error_class":"ValueError"});continue
                if rid in seen:continue
                seen.add(rid);new+=1
                title=r.get("display_title") or r.get("name","")
                if r["event"]=="workflow_dispatch" and re.fullmatch(r"kyoto-market-sale-report:[0-9]{8}",title) and title!="kyoto-market-sale-report:"+day:continue
                if r.get("status")!="completed":
                    out["errors"].append({"run_id":rid,"state":"RUN_NOT_COMPLETE"});continue
                candidates.append(r)
            if page*100>=total:break
            if not rows or len(rows)<100:raise ValueError("report_index_incomplete")
            page+=1
        out["index_complete"]=not any(e.get("stage")=="RUN_IDENTITY" for e in out["errors"])
    except Exception as exc:
        out["errors"].append({"stage":"RUN_INDEX","error_class":type(exc).__name__,"detail":str(exc) if isinstance(exc,ValueError) else ""})
        # Still replay every independently identified earlier source.
        if not locals().get("candidates"):return out
    for r in sorted(candidates,key=lambda x:x["id"]):
        rid=r["id"]
        try:
            arts=complete(get(f"actions/runs/{rid}/artifacts?per_page=100"),"artifacts")
            matches=[a for a in arts if a["name"]==f"kyoto-official-market-sale-report-{rid}"]
            if len(matches)!=1:raise ValueError("report_artifact_inventory")
            a=matches[0];aid=a["id"];digest=a["digest"]
            if (type(aid) is not int or aid<=0 or a.get("expired") is not False or
                not isinstance(digest,str) or not digest.startswith("sha256:") or not valid_sha(digest[7:]) or
                type(a.get("size_in_bytes")) is not int or not 0<a["size_in_bytes"]<=MAX_ARCHIVE):raise ValueError("artifact_identity")
            raw=download(aid)
            if len(raw)!=a["size_in_bytes"] or sha(raw)!=digest[7:]:raise ValueError("zip_sha256")
            with tempfile.TemporaryDirectory(prefix="kyoto_sale_evidence_") as tmp,zipfile.ZipFile(io.BytesIO(raw)) as z:
                members=[i for i in z.infolist() if not i.is_dir()]
                by={i.filename:i for i in members}
                required={"sealed-report/manifest.json","sealed-report/originals.aesgcm"}
                if len(by)!=len(members) or not required<=set(by) or set(by)-required-{"sale-report.json"}:
                    raise ValueError("archive_members")
                m=by["sealed-report/manifest.json"];c=by["sealed-report/originals.aesgcm"]
                if not 0<m.file_size<=100000 or not 0<c.file_size<=MAX_ARCHIVE:raise ValueError("archive_member_size")
                meta=json.loads(z.read(m))
                if meta.get("schema")!=SCHEMA or meta.get("run_id")!=str(rid):raise ValueError("manifest_identity")
                # Reports for another completed meeting do not affect this day.
                target=meta["day"];day_date(target)
                root=Path(tmp)
                (root/"manifest.json").write_bytes(z.read(m));(root/"originals.aesgcm").write_bytes(z.read(c))
                v=read(root,key,rid,target)
                if v.get("schema")!=SCHEMA or v.get("day")!=target or v.get("run_id")!=str(rid) or v.get("prestart_odds_credit") is not False:
                    raise ValueError("replay_identity")
                if target!=day:continue
                if v.get("replay_error_class"):raise ValueError("source_parse_unavailable")
                out["reports"].append({"run_id":rid,"artifact_id":aid,"archive_sha256":digest[7:],"replayed":v})
        except Exception as exc:out["errors"].append({"run_id":rid,"error_class":type(exc).__name__})
    out["state"]="REPLAY_COMPLETE" if out["index_complete"] and not out["errors"] else "REPLAY_PARTIAL"
    return out

def apply(coverage,raw_coverage,replay,day,*,postrace_items=None):
    """Keep gross coverage untouched in the evidence ledger; only explicit
    authenticated non-sale can change the applicable denominator. Conflicts
    never gain credit. This function is called after independent source replay.
    """
    result=copy.deepcopy(coverage)
    ledger={"schema":"kyoto_market_applicability.v1","day":day,"non_sale_races":[],
            "conflict_races":[],"observations":{},"cell_errors":[],"denominator_changed":False,
            "prestart_odds_credit_added":0,"source_http_requests":0}
    if replay.get("day")!=day or replay.get("schema")!="kyoto_market_applicability_replay.v1":raise ValueError("day_identity")
    for row in result.get("races",[]):
        n=row["race"];k=str(n);states=[]
        for report in replay["reports"]:
            v=report["replayed"];p=v.get("races",{}).get(k,{})
            if v.get("capture_state")!="ORIGINAL_CAPTURED" or not valid_sha(v.get("original_sha256",{}).get("report.pdf")):continue
            state=p.get("state")
            if state in (NEG,POS,"CONFLICT","CONFLICT_DUPLICATE_RACE"):
                states.append({"state":state,"run_id":report["run_id"],"artifact_id":report["artifact_id"],
                    "archive_sha256":report["archive_sha256"],"pdf_sha256":v["original_sha256"]["report.pdf"],
                    "pdf_url":v["pdf_url"],"pdf_utc":v["pdf_utc"],**{x:p[x] for x in ("page","panel","heading_bbox","turnover_bbox","payout_bbox","turnover_row_sha256","payout_row_sha256") if x in p}})
        if not states:continue
        ledger["observations"][k]=states
        if not any(s["state"]==NEG for s in states):continue
        source=raw_coverage.get("races",{}).get(k,{})
        # The old postrace reader only reconciles nonempty payouts for BOTH
        # markets; an accepted dual-page payout is therefore contrary proof.
        positive=(any(x["family"]=="bracket_quinella" for x in row.get("bound_evidence",[])) or
            any(x.get("family")=="bracket_quinella" for s in row.get("retained_conflict_sources",[]) for x in s.get("source_bound_cells",[])) or
            source.get("markets",{}).get("bracket_quinella",{}).get("state")=="SOURCE_VERIFIED" or
            source.get("postrace",{}).get("state") in ("DUAL_PAGE_FINAL_SOURCE_RECONCILED","DUAL_PAGE_OFFICIAL_PUBLISHED_PAYOUT"))
        if isinstance(postrace_items,dict) and postrace_items.get("day")==day and postrace_items.get("schema")=="kyoto_postrace_item_chains.v1":
            chain=postrace_items.get("races",{}).get(k,{}).get("bracket_quinella_payout",{})
            if any(p.get("state") in ("EXPLICIT_FINAL","OFFICIAL_PUBLISHED") and p.get("value",{}).get("payout_per_100") for p in chain.get("observations",[])):
                positive=True
        if positive or any(s["state"]!=NEG for s in states):
            ledger["conflict_races"].append(n);continue
        if replay.get("index_complete") is not True or replay.get("errors"):continue
        changed=False
        for f in FIELDS:
            outcome=commit_market_exemption(result,row,f,"OFFICIAL_NONSALE_EXPLICIT_BOTH_SECTIONS",states)
            if outcome=="ADDED":changed=True
            elif outcome!="ALREADY_PRESENT":ledger["cell_errors"].append({"race":n,"family":f,"reason":outcome})
        if row.get("state")=="GAPS" and not row["missing"]:row["state"]="ALL_REVIEWED_CELLS_PRESENT"
        if changed:ledger["non_sale_races"].append(n)
    ledger["denominator_changed"]=bool(ledger["non_sale_races"])
    result.setdefault("gross_counts_before_market_applicability",copy.deepcopy(coverage.get("counts",{})))
    result["all_reviewed_cells_present"]=bool(result.get("counts")) and all(t["expected"]==t["verified"] and not t["unknown_denominator_races"] for t in result["counts"].values()) and not ledger["conflict_races"] and not ledger["cell_errors"]
    return result,ledger
