"""Replay real archived failure inputs. Publish digests and diagnosis only.
Uses the existing AES archive reader and exact day review as immutable inputs.
Never emits source HTML, names, odds, navigation URLs/tokens or credentials.
"""
import collections,hashlib,io,json,os,re,subprocess,sys,tarfile,tempfile,zipfile
from datetime import datetime,timedelta,timezone
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

DAY=os.environ["KYOTO_TARGET_DAY"]
REPO=os.environ["GITHUB_REPOSITORY"]
ROOT=Path(os.environ["GITHUB_WORKSPACE"])
READER=ROOT/"trusted-reader"
CANDIDATE=ROOT/"candidate"
sys.path.insert(0,str(READER))
sys.path.insert(0,str(ROOT/"diagnostics"))
from kyoto_semantic_weight_replay import get_archive
from diagnostics.kyoto_g03_independent_partial import verify_partial
from diagnostics.kyoto_g03_to_g06_input_adapter import records_from_g03
from diagnostics.kyoto_g05_conditions import _race_fields
from diagnostics.kyoto_g06_nested_bundle import verify_bundle
from diagnostics.kyoto_g06_item_level_recovery import recover_saved_markets
from bs4 import BeautifulSoup

O="two-source-production-observer.yml";A="auxiliary-refresh.yml"
M=("quinella","bracket_quinella")
T=("weather","turf_going","dirt_going")
REVIEW={
 "20261128":(46227384437,15296129743,"7f285ce1557609d6248ae2bfb29b3fe3986f4cecded119cda563fba0256e5c1f"),
 "20261129":(46244066689,15303691088,"eb9d1adb0006315030bb3abffd84beffd87b9880ba47cec2747f5f89f79daa3d")}
def sha(raw):return hashlib.sha256(raw).hexdigest()
def canon(x):return json.dumps(x,sort_keys=True,ensure_ascii=False,separators=(",",":"),allow_nan=False).encode()
def gh(path):return subprocess.check_output(["gh","api",f"repos/{REPO}/{path}"],timeout=35,stderr=subprocess.DEVNULL)
def dt(t):
    x=datetime.fromisoformat(t.replace("Z","+00:00"))
    if x.utcoffset()!=timedelta(0):raise ValueError("utc")
    return x
def get_review():
    rid,aid,digest=REVIEW[DAY]
    meta=json.loads(gh(f"actions/artifacts/{aid}"))
    raw=gh(f"actions/artifacts/{aid}/zip")
    assert meta["id"]==aid and meta["workflow_run"]["id"]==rid and meta["expired"] is False
    assert meta["digest"]=="sha256:"+digest and meta["size_in_bytes"]==len(raw) and sha(raw)==digest
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        def load(name):
            files=[n for n in z.namelist() if Path(n).name==name]
            assert len(files)==1,(name,len(files))
            return json.loads(z.read(files[0]))
        return load("review.json"),load("day_item_repair_worklist.json")
def deny(*a,**kw):raise RuntimeError("original_replay_network_forbidden")
def load_json(p):
    if p.is_file() and not p.is_symlink():
        try:return json.loads(p.read_text(encoding="utf8"))
        except (OSError,ValueError,TypeError):return {}
    return {}
def select_bundle(raw,work):
    source=raw/"g06_source_bundle.tar.gz"
    if not source.is_file():return "ABSENT"
    try:
        verify_bundle(source)
        with tarfile.open(source,"r:gz") as z:
            for m in z.getmembers():
                if re.fullmatch(r"r(0[1-9]|1[0-2])/(pc|sp|pc_recovery|sp_recovery)/(receipt\.json|official_racecard\.html|official_odds_menu\.html|official_odds_navigation_[12]\.html|quinella_original\.html|bracket_quinella_original\.html)",m.name):
                    p=work/m.name;p.parent.mkdir(parents=True,exist_ok=True)
                    p.write_bytes(z.extractfile(m).read(1_500_001))
        return "VERIFIED"
    except Exception as e:return "REJECTED_"+type(e).__name__
def condition_structure(raw):
    # Only recognized short literal labels/condition strings and tag/class
    # ancestry. Never publish arbitrary source text or attributes/links.
    for enc in ("utf8","cp932"):
        try:text=raw.decode(enc,errors="strict");break
        except UnicodeError:continue
    else:return {"encoding":"UNKNOWN","nodes":[]}
    soup=BeautifulSoup(text,"html.parser")
    label=re.compile(r"(?:天候|芝|ダート|ダ|馬場状態|馬場|晴|曇|雨|小雨|雪|小雪|良|稍重|重|不良|天候\s*[:：]?\s*(?:晴|曇|雨|小雨|雪|小雪)|(?:芝|ダート|ダ)\s*[:：]?\s*(?:良|稍重|重|不良))\Z")
    found={}
    for node in soup.find_all(string=True):
        s=str(node).strip()
        if not label.fullmatch(s):continue
        parents=list(node.parents)[:7]
        if any(p.name in ("table","script","style") or "record_unit" in p.get("class",[]) for p in parents if p.name):continue
        chain=[{"tag":p.name,"class":[x for x in p.get("class",[]) if re.fullmatch("[A-Za-z0-9_-]{1,40}",x)]} for p in parents[:5] if p.name]
        item={"label":s,"parents":chain}
        found[canon(item)]=item
    return {"encoding":enc,"nodes":list(found.values())[:40]}
def receipt_info(receipt,folder,market):
    steps=receipt.get("request_receipts",[])
    rows=[p for p in steps if isinstance(p,dict) and p.get("step")==market] if isinstance(steps,list) else []
    path=folder/(market+"_original.html")
    present=path.is_file() and not path.is_symlink()
    bound=False
    if present and len(rows)==1:
        data=path.read_bytes();bound=rows[0].get("sha256")==sha(data) and rows[0].get("bytes")==len(data)
    state=receipt.get("state")
    if not isinstance(state,str) or not re.fullmatch("[A-Z0-9_]{1,120}",state):state="OTHER_OR_UNKNOWN"
    return {"state":state,"original_present":present,"original_receipt_bound":bound,
            "step_count":len(rows),"receipt_present":bool(receipt),
            "started_at_utc":receipt.get("started_at_utc") if isinstance(receipt.get("started_at_utc"),str) else None,
            "original_sha256":sha(path.read_bytes()) if present else None}
# Reuse the independently verified G03 adapter. Candidate recovery module is
# loaded against the same reader dependencies; they share the exact G03 and
# day coverage blobs. No collector network call is permitted.
import importlib.util
p=CANDIDATE/"diagnostics/kyoto_g06_item_level_recovery.py"
spec=importlib.util.spec_from_file_location("candidate_market_recovery",p)
candidate=importlib.util.module_from_spec(spec);spec.loader.exec_module(candidate)

def saved_selection(func,folder,item):
    try:
        got=func(folder,race_spec=item["race_spec"],active_runners=item["active_runners"],verified_start_utc=item["verified_start_utc"])
        out={}
        for m in M:
            v=got["markets"][m]["selected"]
            if v:out[m]={k:v[k] for k in ("sha256","captured_at_utc","channel","pair_count")}
        blocked=[]
        for v in got.get("blocked_evidence",[]):
            reason=v.get("reason","")
            # Do not emit arbitrary exception messages.
            if not isinstance(reason,str) or not re.fullmatch("[A-Za-z0-9_]{1,100}",reason):reason="OTHER_REPLAY_REJECTION"
            blocked.append({"market":v.get("market") if v.get("market") in M else None,
                            "channel":v.get("channel") if v.get("channel") in ("PC","SP") else None,"reason":reason})
        return out,blocked
    except Exception as e:return {},[{"reason":type(e).__name__}]

def extract(task):
    rid,lane,aid=task
    result={"day":DAY,"run_id":rid,"lane":lane,"artifact_id":aid,"cards":[],"markets":[]}
    try:
        with tempfile.TemporaryDirectory(prefix="actual_failure_") as d:
            base=Path(d);raw,digest=get_archive(DAY,rid,lane,aid,base,os.environ["ARCHIVE_KEY"],limit=35)
            result.update(archive_sha256=digest,authenticated=True)
            if lane=="sp":
                for n in range(1,13):
                    prefix=f"r{n:02d}_";p=raw/(prefix+"sp_receipt.json");rc=load_json(p)
                    card=raw/(prefix+"official_sp_racecard.html")
                    result["cards"].append({"race":n,"card_present":card.is_file(),"state":rc.get("state") if isinstance(rc.get("state"),str) else None})
                    for m,f in (("quinella","official_sp_quinella_odds.html"),("bracket_quinella","official_sp_bracket_quinella_odds.html")):
                        q=raw/(prefix+f)
                        result["markets"].append({"race":n,"family":m,"original_present":q.is_file(),"state":rc.get("sp_market_state") if isinstance(rc.get("sp_market_state"),str) else "UNKNOWN"})
                return result
            work=base/"g06";work.mkdir()
            result["bundle_state"]=select_bundle(raw,work)
            g03=load_json(raw/"g03_receipt.json")
            try:
                valid=set(verify_partial(raw,expected_day=DAY)["verified_race_numbers"])
                rejects={};records=records_from_g03(raw,day=DAY,skip_invalid_races=True,rejections=rejects)
                result["card_adapter_rejections"]={n:v.get("reason_code") for n,v in rejects.items()}
            except Exception as e:
                valid=set();records={};result["card_adapter_error_class"]=type(e).__name__
            for n in range(1,13):
                p=raw/f"g03_official_racecard_{n:02d}.html"
                item=records.get(n)
                row={"race":n,"card_present":p.is_file(),"roster_verified":n in valid and item is not None}
                if p.is_file():
                    data=p.read_bytes();row["card_sha256"]=sha(data)
                    try:
                        parsed=_race_fields(data);row["parsed_fields"]=[f for f in T if parsed.get(f) is not None]
                        if not row["parsed_fields"]:row["condition_structure"]=condition_structure(data)
                    except Exception as e:row["track_error_class"]=type(e).__name__
                result["cards"].append(row)
                folder=work/f"r{n:02d}"
                old,new,old_reject,new_reject={}, {}, [], []
                if item is not None and n in valid:
                    old,old_reject=saved_selection(recover_saved_markets,folder,item)
                    new,new_reject=saved_selection(candidate.recover_saved_markets,folder,item)
                for m in M:
                    observations=[]
                    for sub in ("pc","sp","pc_recovery","sp_recovery"):
                        lane_dir=folder/sub;rc=load_json(lane_dir/"receipt.json")
                        if not rc and not lane_dir.exists():continue
                        v=receipt_info(rc,lane_dir,m);v["channel"]=sub
                        if item is not None and v["started_at_utc"]:
                            try:
                                start=dt(item["verified_start_utc"]);now=dt(v["started_at_utc"])
                                v["seconds_to_verified_start"]=int((start-now).total_seconds())
                                # Counterfactual eligibility only: no fabricated response.
                                v["old_cutoff_blocks_new_cutoff_allows"]=(start-timedelta(minutes=10)<=now<start and v["state"]=="CUTOFF_PASSED_NO_HTTP")
                            except Exception:pass
                        observations.append(v)
                    result["markets"].append({"race":n,"family":m,"old_verified":m in old,"candidate_verified":m in new,
                         "old_proof":old.get(m),"candidate_proof":new.get(m),"observations":observations,
                         "old_rejections":[v for v in old_reject if v.get("market") in (None,m)],
                         "candidate_rejections":[v for v in new_reject if v.get("market") in (None,m)]})
            track=raw/"g05_official_kyoto_track.html";tr=load_json(raw/"g05_track_receipt.json")
            if track.is_file():
                result["course_page"]={"sha256":sha(track.read_bytes()),"receipt_present":bool(tr),"capture_utc":tr.get("captured_at_utc"),
                                     "observed_fields":[k for k in T if tr.get(k) is not None]}
    except Exception as e:result["error_class"]=type(e).__name__
    return result
def main():
    review,work=get_review()
    assert review["day"]==work["day"]==DAY
    tasks=[]
    for workflow,lanes in ((O,("pc","sp")),(A,("auxiliary",))):
        w=review["workflows"].get(workflow,{})
        for run in w.get("runs",[]):
            for lane in lanes:
                a=run.get("artifacts",{}).get(lane,{})
                if a.get("state")=="PRESENT" and len(a.get("ids",[]))==1:tasks.append((str(run["id"]),lane,a["ids"][0]))
    assert len(tasks)==len(set(tasks)) and 0<len(tasks)<=40
    # A single process-global socket guard covers all worker threads. GitHub
    # archive downloads use the explicit gh subprocess, never source HTTP.
    with patch("socket.socket.connect",side_effect=deny),patch("socket.create_connection",side_effect=deny),ThreadPoolExecutor(max_workers=4) as pool:
        sources=list(pool.map(extract,tasks))
    rows=[]
    for row in work["repair_rows"]:
        n=row["race"];f=row["family"];related=[]
        if f in M or f=="paired_market_same_slot":
            for src in sources:
                for v in src["markets"]:
                    if v["race"]==n and (v["family"]==f or f=="paired_market_same_slot"):
                        related.append({"run_id":src["run_id"],"lane":src["lane"],**v})
            if f=="paired_market_same_slot":
                grouped={}
                for x in related:
                    k=(x["run_id"],x["lane"]);grouped.setdefault(k,[]).append(x)
                replayed=any({x["family"] for x in group if x.get("candidate_verified")}==set(M) and {x["family"] for x in group if x.get("old_verified")}!=set(M) for group in grouped.values())
            else:replayed=any(x.get("candidate_verified") is True and x.get("old_verified") is False for x in related)
            late=any(o.get("old_cutoff_blocks_new_cutoff_allows") for x in related for o in x.get("observations",[]))
            state="NEW_ARCHIVED_MARKET_REPLAY" if replayed else "RECORDED_T_MINUS_10_STOP" if late else "ORIGINAL_OR_REPLAY_GAP"
        elif "moisture" in f:
            state="PRESTART_ORIGINAL_NOT_ESTABLISHED"
        else:
            state="OTHER_EXISTING_REPAIR_ROUTE"
        rows.append({"cell_id":row["cell_id"],"race":n,"family":f,**({"horse":row["horse"]} if "horse" in row else {}),"state":state,"source_attempts":related,"prior_repair_routes":row.get("routes",[])})
    counts=collections.Counter(x["state"] for x in rows)
    pc=[s for s in sources if s["lane"]!="sp"]
    original_card_count=sum(v["card_present"] for s in pc for v in s["cards"])
    parsed_card_count=sum(bool(v.get("parsed_fields")) for s in pc for v in s["cards"])
    recovered=[{"run_id":s["run_id"],"lane":s["lane"],"race":v["race"],"family":v["family"],"proof":v["candidate_proof"]}
               for s in sources for v in s["markets"] if v.get("candidate_verified") and not v.get("old_verified")]
    lost=[{"run_id":s["run_id"],"lane":s["lane"],"race":v["race"],"family":v["family"]} for s in sources for v in s["markets"] if v.get("old_verified") and not v.get("candidate_verified")]
    summary={"day":DAY,"baseline_review_artifact":REVIEW[DAY][1],"repair_rows":len(rows),
             "unknown_denominator_rows":len(work["unknown_denominator_rows"]),"not_due_rows":len(work["not_due_rows"]),
             "sources_targeted":len(tasks),"sources_authenticated":sum(s.get("authenticated") is True for s in sources),
             "pc_aux_cards_present":original_card_count,"pc_aux_cards_with_parsed_conditions":parsed_card_count,
             "classification":dict(sorted(counts.items())),"new_archive_observations":recovered,"lost_prior_observations":lost,
             "new_source_http_requests":0,"new_acquisition_certified":False,"full_acquisition_certified":False}
    out=ROOT/"failure-proof";out.mkdir(exist_ok=True)
    (out/"source_diagnosis.json").write_bytes(canon({"summary":summary,"sources":sources,"repair_rows":rows,"unknown_denominator_rows":work["unknown_denominator_rows"],"not_due_rows":work["not_due_rows"],"prior_route_evidence":work["route_evidence"]}))
    (out/"summary.json").write_bytes(canon(summary))
    print("ACTUAL_FAILURE_REPLAY",json.dumps(summary,sort_keys=True))
    # Provide bounded structure evidence to developer without any source values beyond
    # fixed weather/going labels. Deduplicate equivalent actual structures.
    structures={}
    for s in pc:
        for c in s["cards"]:
            v=c.get("condition_structure")
            if v:
                key=sha(canon(v));structures.setdefault(key,{"run_id":s["run_id"],"race":c["race"],"structure":v})
    for v in list(structures.values())[:8]:print("TRACK_DOM_STRUCTURE",json.dumps(v,ensure_ascii=False,sort_keys=True))
    if lost:raise AssertionError("candidate_lost_original_observation")
if __name__=="__main__":main()
