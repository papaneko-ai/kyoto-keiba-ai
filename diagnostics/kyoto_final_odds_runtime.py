"""Bounded, independent historical final-market lane.

Only authenticated same-day postrace result originals can supply a route.
Earlier successful final markets are independently reopened before reuse;
missing or invalid evidence never vetoes another race or market. No prestart
credit, settlement, model promotion or changes to the result/payout collector.
"""
import argparse,copy,hashlib,io,json,os,re,subprocess,tempfile,time,zipfile
from datetime import datetime,timezone
from http.cookiejar import CookieJar
from pathlib import Path
from urllib.request import build_opener,HTTPCookieProcessor
from urllib.parse import urlsplit
from diagnostics.kyoto_final_odds_route import MARKETS,collect_one,seed_from_result,local_failure,FinalOddsRejected
from diagnostics.kyoto_impl30_postrace_replay import reopen_navigation
from diagnostics.kyoto_nov15_encrypted_evidence import encrypt_evidence,decrypt_evidence
from diagnostics.jra_one_shot_market_capture import RequestPacer,NoRedirect,http_fetch
from diagnostics.jra_market_integrity_gate import utc

REPO="papaneko-ai/kyoto-keiba-ai"
PARENT="kyoto-20261128-29-postrace-evidence.yml"
WORKFLOW="kyoto-final-odds-evidence.yml"
SCHEMA="kyoto_final_odds_day.v1"
FINAL="FINAL_MARKET_OBSERVED"
LIVE_DAYS=("20261129",)
RACES=tuple(range(1,13))
MEMBERS=("result_seed.html","odds_menu.html","odds_navigation_1.html","odds_navigation_2.html","quinella.html","bracket_quinella.html","receipt.json")
RESPONSES=set(MEMBERS)-{"result_seed.html","receipt.json"}
MAX_ZIP=80_000_000
MAX_REQUESTS=60 # 12 races, at most menu + 2 observed navigation + 2 markets
MAX_CAPTURE_SECONDS=660

def canon(x):return json.dumps(x,ensure_ascii=False,sort_keys=True,separators=(",",":"),allow_nan=False).encode()
def sha(x):return hashlib.sha256(x).hexdigest()
def valid_sha(x):return isinstance(x,str) and re.fullmatch(r"[a-f0-9]{64}",x) is not None
def date(day):return f"{day[:4]}-{day[4:6]}-{day[6:]}"
def api(path):return json.loads(subprocess.check_output(["gh","api",f"repos/{REPO}/{path}"],timeout=15,stderr=subprocess.DEVNULL))
def download(aid):return subprocess.check_output(["gh","api",f"repos/{REPO}/actions/artifacts/{aid}/zip"],timeout=25,stderr=subprocess.DEVNULL)
def run_identity(r,rid,day,workflow):
    if (type(rid) is not int or rid<=0 or r.get("id")!=rid or r.get("head_branch")!="main" or
        r.get("head_repository",{}).get("full_name")!=REPO or r.get("path","").split("@",1)[0]!=".github/workflows/"+workflow or
        not re.fullmatch(r"[a-f0-9]{40}",r.get("head_sha","")) or not r.get("created_at","").startswith(date(day)+"T") or
        r.get("status")!="completed" or r.get("event") not in (("workflow_dispatch","schedule") if workflow==PARENT else ("workflow_dispatch","workflow_run"))):
        raise FinalOddsRejected("archive_run_identity")
    return r
def exact_runs(day,workflow,*,get=api):
    doc=get(f"actions/workflows/{workflow}/runs?created={date(day)}&per_page=100")
    rows=doc["workflow_runs"]
    if type(doc.get("total_count")) is not int or len(rows)!=doc["total_count"] or len(rows)>100 or len({r["id"] for r in rows})!=len(rows):
        raise FinalOddsRejected("archive_index_incomplete")
    out=[]
    for r in rows:
        if r.get("status")!="completed" or r.get("head_branch")!="main":continue
        try:out.append(run_identity(r,r["id"],day,workflow))
        except (ValueError,KeyError,TypeError,AttributeError):continue
    return sorted(out,key=lambda r:(r["created_at"],r["id"]),reverse=True)
def open_archive(root,day,rid,workflow,key,*,get=api,fetch_zip=download):
    run=run_identity(get(f"actions/runs/{rid}"),rid,day,workflow)
    name=f"kyoto-{'postrace' if workflow==PARENT else 'final-odds'}-{rid}-{day}"
    doc=get(f"actions/runs/{rid}/artifacts?per_page=100")
    if type(doc.get("total_count")) is not int or doc["total_count"]!=len(doc["artifacts"]) or len(doc["artifacts"])>100:
        raise FinalOddsRejected("archive_index_incomplete")
    matches=[a for a in doc["artifacts"] if a.get("name")==name]
    if len(matches)!=1:raise FinalOddsRejected("archive_identity")
    a=matches[0];aid=a["id"];d=a.get("digest","");size=a.get("size_in_bytes")
    if (type(aid) is not int or aid<=0 or a.get("expired") is not False or type(size) is not int or not 0<size<=MAX_ZIP or
        not isinstance(d,str) or not d.startswith("sha256:") or not valid_sha(d[7:])):raise FinalOddsRejected("archive_metadata")
    wr=a.get("workflow_run")
    if wr is not None and (wr.get("id")!=rid or wr.get("head_sha")!=run["head_sha"]):raise FinalOddsRejected("archive_run_binding")
    raw=fetch_zip(aid)
    if len(raw)!=size or sha(raw)!=d[7:]:raise FinalOddsRejected("archive_zip_digest")
    root=Path(root);root.mkdir();cipher=root/"cipher";cipher.mkdir()
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        fs=[i for i in z.infolist() if not i.is_dir()]
        if len(fs)!=2 or {Path(i.filename).name for i in fs}!={"manifest.json","originals.tar.gz.aesgcm"}:raise FinalOddsRejected("archive_members")
        for i in fs:
            if ".." in Path(i.filename).parts or not 0<i.file_size<=MAX_ZIP:raise FinalOddsRejected("archive_member")
            (cipher/Path(i.filename).name).write_bytes(z.read(i))
    plain=root/"raw"
    decrypt_evidence(cipher,plain,key_hex=key,repo=REPO,run_id=rid)
    return plain,{"run_id":rid,"artifact_id":aid,"archive_sha256":d[7:],"workflow_head_sha":run["head_sha"]}
def parent_results(root,day,rid,key,*,get=api,fetch_zip=download,clock=time.monotonic,budget=120):
    # Authenticate the triggering run itself before any fallback. An eligible
    # failed/partial trigger may still be supplemented by earlier archives.
    trigger=run_identity(get(f"actions/runs/{rid}"),rid,day,PARENT)
    errors=[];runs=[trigger]
    try:runs+= [r for r in exact_runs(day,PARENT,get=get) if r["id"]!=rid]
    except Exception as e:errors.append({"scope":"parent_index","error_class":type(e).__name__})
    selected={};all_seeds={};end=clock()+budget
    for run in sorted(runs,key=lambda x:(x["created_at"],x["id"]),reverse=True):
        pid=run["id"]
        if clock()>=end:
            errors.append({"run_id":pid,"state":"PARENT_REPLAY_BUDGET"});continue
        try:
            path,proof=open_archive(Path(root)/f"parent_{pid}",day,pid,PARENT,key,get=get,fetch_zip=fetch_zip)
            pages,_,missing=reopen_navigation(path,day,only_results=True)
            for race in RACES:
                item=pages.get(f"r{race:02d}_result.html")
                if not isinstance(item,tuple) or len(item)!=2:continue
                try:
                    raw,meta=item
                    seed=seed_from_result(raw,meta,day,race)
                    record={"raw":raw,"meta":meta,"source":proof,"seed":seed}
                    all_seeds[(pid,race)]=record
                    if race not in selected or utc(meta["captured_at_utc"])>utc(selected[race]["meta"]["captured_at_utc"]):
                        selected[race]=record
                except Exception as e:errors.append({"run_id":pid,"race":race,"error_class":type(e).__name__})
        except Exception as e:errors.append({"run_id":pid,"error_class":type(e).__name__})
    return selected,all_seeds,errors
def flat(race,name):return f"r{race:02d}_final_{name}"
def read_member(path,race,name):
    if name not in MEMBERS:raise FinalOddsRejected("final_member_name")
    p=Path(path)/flat(race,name)
    if p.is_symlink() or not p.is_file() or not 0<p.stat().st_size<=1_500_000:raise FinalOddsRejected("final_member")
    return p.read_bytes()
def replay_race(path,day,race,seed,*,out):
    # Receipts select originals but never certify the market. Re-run the
    # observed route against the exact archived response bytes, with no HTTP.
    saved=json.loads(read_member(path,race,"receipt.json"))
    if (saved.get("schema")!="kyoto_final_odds_historical_capture.v1" or saved.get("day")!=day or saved.get("race")!=race or
        read_member(path,race,"result_seed.html")!=seed["raw"]):raise FinalOddsRejected("final_seed_binding")
    rows=saved["requests"]
    if not isinstance(rows,list) or len(rows)>5 or len({x["file"] for x in rows})!=len(rows) or any(x["file"] not in RESPONSES for x in rows):
        raise FinalOddsRejected("final_request_inventory")
    available={};last=utc(seed["meta"]["captured_at_utc"])
    for x in rows:
        body=read_member(path,race,x["file"]);t=utc(x["captured_at_utc"])
        k=(x["requested_url"],x["observed_action_token"])
        if t<last or k in available or x["sha256"]!=sha(body) or x["bytes"]!=len(body):raise FinalOddsRejected("final_request_binding")
        last=t;available[k]={**x,"raw":body}
    if {name for name in RESPONSES if (Path(path)/flat(race,name)).exists()}!={x["file"] for x in rows}:
        raise FinalOddsRejected("final_original_inventory")
    seen=[]
    def fetch(channel,url,*,cname,referer):
        k=(url,cname)
        if channel!="PC" or k in seen:raise FinalOddsRejected("final_replay_action")
        if k not in available:raise TimeoutError("unobserved_response")
        seen.append(k)
        return {k:v for k,v in available[k].items() if k!="file"}
    got=collect_one(out,result_raw=seed["raw"],result_meta=seed["meta"],day=day,race=race,fetch=fetch,
                    requested_markets=saved["requested_markets"])
    if set(seen)!=set(available):raise FinalOddsRejected("final_unbound_original")
    for x,y in zip(got["requests"],rows):
        if x["file"]!=y["file"] or x["observed_action_token"]!=y["observed_action_token"]:
            raise FinalOddsRejected("final_replay_order")
    return {m:{"source_sha256":v["source_sha256"],"captured_at_utc":v["captured_at_utc"],"pair_count":v["pair_count"],
               "matrix_sha256":sha(canon(v["pairs"]))} for m,v in got["markets"].items() if v["state"]==FINAL}
def previous_markets(root,day,current_run,key,selected,all_seeds,*,get=api,fetch_zip=download,clock=time.monotonic,budget=100):
    found={};conflicts=set();errors=[];end=clock()+budget
    try:runs=exact_runs(day,WORKFLOW,get=get)
    except Exception as e:return {},[{"scope":"final_archive_index","error_class":type(e).__name__}]
    for run in runs:
        rid=run["id"]
        if str(rid)==str(current_run):continue
        if clock()>=end:
            errors.append({"run_id":rid,"state":"FINAL_REPLAY_BUDGET"});continue
        try:
            path,proof=open_archive(Path(root)/f"final_{rid}",day,rid,WORKFLOW,key,get=get,fetch_zip=fetch_zip)
            report=json.loads((path/"receipt.json").read_bytes())
            if report.get("schema")!=SCHEMA or report.get("day")!=day or set(report.get("races",{}))!={str(n) for n in RACES}:
                raise FinalOddsRejected("final_day_receipt")
            for race,current in selected.items():
                row=report["races"][str(race)]
                if not (path/flat(race,"receipt.json")).is_file():continue
                try:
                    source=row["parent"];prior=all_seeds[(source["run_id"],race)]
                    if prior["source"]!=source or prior["seed"]["seed_sha256"]!=current["seed"]["seed_sha256"]:
                        continue # changed or unavailable seed: re-collect, not stale credit
                    with tempfile.TemporaryDirectory(prefix="kyoto_final_replay_") as tmp:
                        observations=replay_race(path,day,race,prior,out=Path(tmp)/"replayed")
                    for m,v in observations.items():
                        k=(race,m)
                        if k in found and found[k]["matrix_sha256"]!=v["matrix_sha256"]:conflicts.add(k)
                        else:found.setdefault(k,{**v,**proof})
                except Exception as e:errors.append({"run_id":rid,"race":race,"error_class":type(e).__name__})
        except Exception as e:errors.append({"run_id":rid,"error_class":type(e).__name__})
    for k in conflicts:found.pop(k,None);errors.append({"race":k[0],"market":k[1],"state":"PRIOR_MATRIX_CONFLICT_RECOLLECT"})
    return found,errors

class BoundedTransport:
    def __init__(self,day,*,clock=None,monotonic=time.monotonic,opener=None,pacer=None,request=http_fetch,cap=MAX_REQUESTS,seconds=MAX_CAPTURE_SECONDS):
        self.day=day;self.clock=clock or (lambda:datetime.now(timezone.utc));self.monotonic=monotonic
        self.deadline=monotonic()+seconds;self.opener=opener or build_opener(NoRedirect(),HTTPCookieProcessor(CookieJar()))
        self.pacer=pacer or RequestPacer();self.request=request;self.cap=min(cap,MAX_REQUESTS);self.count=0;self.blocked=False
    def __call__(self,channel,url,*,cname,referer):
        if self.blocked:raise FinalOddsRejected("shared_source_stop")
        try:
            u=urlsplit(url);ref=urlsplit(referer)
            if (channel!="PC" or u.scheme!="https" or u.netloc not in ("jra.jp","www.jra.go.jp") or u.path!="/JRADB/accessO.html" or u.query or u.fragment or
                ref.scheme!=u.scheme or ref.netloc!=u.netloc or ref.path not in ("/JRADB/accessS.html","/JRADB/accessO.html") or
                not isinstance(cname,str) or not re.fullmatch(r"pw[A-Za-z0-9]+/[A-Za-z0-9]+",cname)):
                raise FinalOddsRejected("transport_target")
            if self.count>=self.cap or self.monotonic()>=self.deadline:raise FinalOddsRejected("shared_source_budget")
            self.pacer.before_request()
            t=utc(self.clock().isoformat())
            if t.strftime("%Y%m%d")!=self.day or not 10<=t.hour<15 or self.monotonic()>=self.deadline:
                raise FinalOddsRejected("shared_source_window")
            self.count+=1
            return self.request(self.opener,channel,url,cname=cname,referer=referer,pacer=None)
        except Exception as e:
            if not local_failure(e):self.blocked=True
            raise

def capture_day(root,day,selected,prior,fetch,*,parent_run,errors=()):
    root=Path(root);root.mkdir()
    out={"schema":SCHEMA,"day":day,"trigger_run_id":parent_run,"source_only":True,"prestart_credit":0,
         "prediction_ready":False,"settlement_authorized":False,"errors":list(errors),"races":{},"global_stop":False}
    for race in RACES:
        row={"state":"NO_AUTHENTICATED_RESULT_SEED","prior_markets":{},"current_markets":{}}
        try:
            if race not in selected:continue
            item=selected[race];row["parent"]=item["source"]
            row["seed_sha256"]=item["seed"]["seed_sha256"]
            row["prior_markets"]={m:prior[(race,m)] for m in MARKETS if (race,m) in prior}
            needed=tuple(m for m in MARKETS if m not in row["prior_markets"])
            if not needed:row["state"]="PRIOR_MARKETS_INDEPENDENTLY_REPLAYED";continue
            if out["global_stop"] or getattr(fetch,"blocked",False):
                row["state"]="SHARED_SOURCE_STOP_RETAIN_PRIOR";continue
            with tempfile.TemporaryDirectory(prefix="kyoto_final_race_") as tmp:
                p=Path(tmp)/"race"
                try:
                    got=collect_one(p,result_raw=item["raw"],result_meta=item["meta"],day=day,race=race,fetch=fetch,requested_markets=needed)
                    row["state"]="CAPTURE_ATTEMPTED"
                    row["current_markets"]={m:{k:v[k] for k in ("state","source_sha256","captured_at_utc","pair_count","validation_error_class","validation_reason","error_class") if k in v} for m,v in got["markets"].items()}
                    if got["global_stop"]:out["global_stop"]=True
                finally:
                    if p.is_dir():
                        for name in MEMBERS:
                            q=p/name
                            if q.is_file() and not q.is_symlink():(root/flat(race,name)).write_bytes(q.read_bytes())
        except Exception as e:
            row["state"]="RACE_LOCAL_FAILURE";row["error_class"]=type(e).__name__
        finally:
            out["races"][str(race)]=row
            if getattr(fetch,"blocked",False):out["global_stop"]=True
    out["source_http_requests"]=getattr(fetch,"count",None)
    out["current_observed_markets"]=sum(v.get("state")==FINAL for r in out["races"].values() for v in r["current_markets"].values())
    out["reused_markets"]=sum(len(r["prior_markets"]) for r in out["races"].values())
    (root/"receipt.json").write_bytes(canon(out)+b"\n")
    return out

def main():
    p=argparse.ArgumentParser();p.add_argument("--day",required=True,choices=LIVE_DAYS);p.add_argument("--parent-run",required=True,type=int);p.add_argument("--out",required=True,type=Path)
    a=p.parse_args();day=a.day;repo=os.environ.get("GITHUB_REPOSITORY");rid=os.environ.get("GITHUB_RUN_ID","");key=os.environ.get("ARCHIVE_KEY","")
    if (repo!=REPO or not rid.isdigit() or os.environ.get("GITHUB_REF")!="refs/heads/main" or os.environ.get("GITHUB_EVENT_NAME") not in ("workflow_run","workflow_dispatch") or
        os.environ.get("KYOTO_TARGET_DAY")!=day or os.environ.get("KYOTO_FINAL_ODDS_HTTP_APPROVED")!="YES" or not re.fullmatch(r"[a-fA-F0-9]{64}",key)):
        raise FinalOddsRejected("live_final_odds_not_authorized")
    now=datetime.now(timezone.utc)
    if now.strftime("%Y%m%d")!=day or not 10<=now.hour<15:raise FinalOddsRejected("final_odds_window")
    a.out.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="kyoto_final_day_") as tmp:
        base=Path(tmp);sources=base/"sources";sources.mkdir();raw=base/"capture"
        selected={};all_seeds={};prior={};errors=[]
        try:
            selected,all_seeds,errors=parent_results(sources,day,a.parent_run,key)
            prior,extra=previous_markets(sources,day,rid,key,selected,all_seeds)
            errors+=extra
        except Exception as e:
            errors.append({"scope":"trigger_or_parent","error_class":type(e).__name__})
        transport=BoundedTransport(day)
        report=capture_day(raw,day,selected,prior,transport,parent_run=a.parent_run,errors=errors)
        encrypt_evidence(raw,a.out,key_hex=key,repo=repo,run_id=rid)
        # No tokens, keys, original contents or market values in public logs.
        print("FINAL_ODDS_HISTORICAL_CAPTURE",json.dumps({k:report[k] for k in ("day","current_observed_markets","reused_markets","source_http_requests","global_stop","prestart_credit")},sort_keys=True))
if __name__=="__main__":main()
