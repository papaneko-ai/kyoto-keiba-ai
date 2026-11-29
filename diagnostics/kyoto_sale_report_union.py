"""Reopen official next-day report originals, retain explicit non-offer separately.
No source HTTP; never infer non-offer from absent odds, payouts or field count.
"""
import hashlib,io,json,re,tempfile,zipfile
from pathlib import Path
from datetime import datetime,timedelta
from diagnostics.kyoto_official_market_sale_report import review,day_date,JST

REPO="papaneko-ai/kyoto-keiba-ai"
WORKFLOW="kyoto-official-market-sale-report.yml"
MAX_ZIP=26_000_000
def sha(raw):return hashlib.sha256(raw).hexdigest()
def utc(s):
    x=datetime.fromisoformat(s.replace("Z","+00:00"))
    if x.tzinfo is None or x.utcoffset()!=timedelta(0):raise ValueError("utc")
    return x

def identity(run,day,repo):
    rid=run.get("id");head=run.get("head_repository")
    if (repo!=REPO or type(rid) is not int or rid<=0 or run.get("head_branch")!="main"
        or not isinstance(head,dict) or head.get("full_name")!=repo or run.get("status")!="completed"
        or str(run.get("path","")).split("@",1)[0]!=".github/workflows/"+WORKFLOW
        or not re.fullmatch(r"[a-f0-9]{40}",run.get("head_sha",""))):
        return False
    title=run.get("display_title") or run.get("name","")
    try:
        created=utc(run["created_at"]).astimezone(JST).date()
        if created<=day_date(day):return False
    except (ValueError,KeyError,TypeError,AttributeError):return False
    if run.get("event")=="workflow_dispatch":return title=="kyoto-market-sale-report:"+day
    # Historical scheduled collection was specifically for the previous day.
    return run.get("event")=="schedule" and day=="20261129" and created==day_date(day)+timedelta(days=1)

def discover_batches(day,repo,get,errors):
    seen=set();page=1
    while True:
        try:
            d=get(f"actions/workflows/{WORKFLOW}/runs?branch=main&per_page=100"+(f"&page={page}" if page>1 else ""))
            rows=d["workflow_runs"];total=d["total_count"]
            if not isinstance(rows,list) or type(total) is not int or total<0:raise ValueError("report_index")
            new=set();batch=[]
            for run in rows:
                if not isinstance(run,dict) or type(run.get("id")) is not int:continue
                rid=run["id"]
                if rid in seen or rid in new:continue
                new.add(rid)
                try:
                    if identity(run,day,repo):batch.append(run)
                except (TypeError,ValueError,KeyError,AttributeError):
                    errors.append({"stage":"REPORT_RUN_IDENTITY","run_id":rid})
            seen.update(new)
            if batch:yield sorted(batch,key=lambda r:(r["created_at"],r["id"]),reverse=True)
            if page*100>=total:break
            if len(rows)<100 or not new:raise ValueError("report_index_incomplete")
            page+=1
        except Exception as exc:
            errors.append({"stage":"REPORT_RUN_INDEX","page":page,"error_class":type(exc).__name__});break
def discover_runs(day,repo,get,errors):
    return sorted((r for batch in discover_batches(day,repo,get,errors) for r in batch),
                  key=lambda r:(r["created_at"],r["id"]),reverse=True)

def open_one(run,day,key,get,fetch_zip):
    rid=run["id"]
    d=get(f"actions/runs/{rid}/artifacts?per_page=100")
    a=d["artifacts"]
    if not isinstance(a,list) or d["total_count"]!=len(a) or len(a)>100:raise ValueError("artifact_index")
    matches=[x for x in a if x.get("name")==f"kyoto-official-market-sale-report-{rid}"]
    if len(matches)!=1:raise ValueError("artifact_name")
    a=matches[0];aid=a["id"];size=a["size_in_bytes"];digest=a.get("digest","");wr=a.get("workflow_run")
    if (type(aid) is not int or aid<=0 or a.get("expired") is not False or type(size) is not int or not 0<size<=MAX_ZIP
        or not re.fullmatch(r"sha256:[a-f0-9]{64}",digest)
        or (wr is not None and (wr.get("id")!=rid or wr.get("head_sha")!=run["head_sha"]))):raise ValueError("artifact_identity")
    raw=fetch_zip(aid)
    if len(raw)!=size or sha(raw)!=digest[7:]:raise ValueError("artifact_sha")
    with tempfile.TemporaryDirectory(prefix="kyoto_sale_report_") as t:
        root=Path(t)
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            members=[i for i in z.infolist() if not i.is_dir()]
            names=[Path(i.filename).name for i in members]
            if len(set(names))!=len(names) or not {"manifest.json","originals.aesgcm"}<=set(names) or set(names)-{"manifest.json","originals.aesgcm","sale-report.json"}:raise ValueError("archive_members")
            for i in members:
                if Path(i.filename).is_absolute() or ".." in Path(i.filename).parts or not 0<i.file_size<=MAX_ZIP:raise ValueError("archive_member")
                if Path(i.filename).name!="sale-report.json":(root/Path(i.filename).name).write_bytes(z.read(i))
        # Never read or trust the supplied summary. Recompute from AES bytes.
        result=review(root,key,rid,day)
    if result["capture_state"]=="ORIGINAL_CAPTURED" and "races" in result:
        if utc(result["pdf_utc"]).astimezone(JST).date()<=day_date(day):raise ValueError("report_capture_time")
        if not re.fullmatch(r"[a-f0-9]{64}",result["original_sha256"].get("report.pdf","")):raise ValueError("pdf_sha")
    return {"run_id":rid,"artifact_id":aid,"archive_sha256":digest[7:],"replay":result}

def build(day,*,repo,key,get,fetch_zip):
    errors=[];sources=[]
    if repo!=REPO:raise ValueError("report_repo")
    for run in (r for batch in discover_batches(day,repo,get,errors) for r in batch):
        try:sources.append(open_one(run,day,key,get,fetch_zip))
        except Exception as exc:errors.append({"run_id":run["id"],"stage":"REPORT_REPLAY","error_class":type(exc).__name__})
    races={}
    for n in map(str,range(1,13)):
        proofs=[]
        for s in sources:
            p=s["replay"];row=p.get("races",{}).get(n,{})
            state=row.get("state","NOT_ESTABLISHED")
            if state=="NOT_ESTABLISHED":continue
            proofs.append({"state":state,"run_id":s["run_id"],"artifact_id":s["artifact_id"],"archive_sha256":s["archive_sha256"],"pdf_sha256":p["original_sha256"]["report.pdf"],"pdf_utc":p["pdf_utc"],"page":row.get("page"),"panel":row.get("panel"),"turnover_row_sha256":row.get("turnover_row_sha256"),"payout_row_sha256":row.get("payout_row_sha256")})
        states={p["state"] for p in proofs}
        if any(x.startswith("CONFLICT") for x in states) or len(states)>1:state="CONFLICT"
        elif states=={"NOT_OFFERED_EXPLICIT_BOTH_SECTIONS"}:state="OFFICIAL_NOT_OFFERED"
        elif states=={"OFFERED_POSITIVE_TURNOVER"}:state="OFFICIAL_OFFERED"
        else:state="NOT_ESTABLISHED"
        races[n]={"bracket_quinella":{"state":state,"proofs":proofs}}
    return {"schema":"kyoto_sale_report_union.v1","day":day,"sources":sources,"errors":errors,"races":races,
        "report_index_complete":not errors,"prestart_odds_credit":False,"denominator_changed":False,"settlement_authorized":False,"full_data_acquisition_certified":False}

def attach(coverage,united,report):
    """Applicability is a separate observation; retain original denominators.
    A contradictory positive market or payout remains a conflict.
    """
    if coverage.get("day")!=report.get("day"):raise ValueError("report_day")
    result={}
    for n,row in report["races"].items():
        evidence=row["bracket_quinella"];state=evidence["state"]
        if state=="OFFICIAL_NOT_OFFERED":
            race=coverage.get("races",{}).get(n,{})
            live=race.get("markets",{}).get("bracket_quinella",{})
            final=united.get("final_markets",{}).get(n,{}).get("bracket_quinella")
            payouts=united.get("item_chains",{}).get("races",{}).get(n,{}).get("bracket_quinella_payout",{}).get("observations",[])
            if live.get("state")=="SOURCE_VERIFIED" or final is not None or any(x.get("state")!="MISSING_OR_REJECTED" for x in payouts):
                state="CONFLICT_WITH_POSITIVE_MARKET_OR_PAYOUT"
        result[n]={"bracket_quinella":{**evidence,"state":state}}
    return {"schema":"kyoto_market_applicability_observation.v1","day":report["day"],"races":result,
        "not_offered_races":sorted(int(n) for n,r in result.items() if r["bracket_quinella"]["state"]=="OFFICIAL_NOT_OFFERED"),
        "denominator_changed":False,"prestart_odds_credit":False,"settlement_authorized":False}
