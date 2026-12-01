"""Independent day-close evidence review, without source HTTP or code promotion.

Use existing authenticated source replays. Detect missing executions as well as
data gaps. Never convert a workflow success or receipt flag into data credit.
"""
import argparse,copy,hashlib,json,os,re,subprocess,tempfile,sys,time
from datetime import datetime,timezone,timedelta
from pathlib import Path
if __package__:
    from .kyoto_repair_control import recover_collection
    from .kyoto_fixed_risk_worklist import worklist, continuity_worklist, continuity_summary
    from .kyoto_job_artifact_state import classify_artifact, SKIPPED
    from .kyoto_day_supplemental_replay import review_sp, review_cushion, download_closure_archive
    from .kyoto_day_item_repair_worklist import build as item_repair_worklist
    from .kyoto_postrace_observation_ledger import build as postrace_observation_ledger
    from .kyoto_market_applicability import replay_reports,apply as apply_market_applicability
    from .kyoto_sp_weight_union import apply_sp_weights
    from .kyoto_meeting_track_union import apply as apply_meeting_track
    from .kyoto_semantic_data import apply_first_starts, summarize as semantic_summary
    from .kyoto_semantic_weight_replay import review as review_weight_meaning
    from .kyoto_moisture_day_union import review as review_moisture, apply as apply_moisture
else:
    from kyoto_repair_control import recover_collection
    from kyoto_fixed_risk_worklist import worklist, continuity_worklist, continuity_summary
    from kyoto_job_artifact_state import classify_artifact, SKIPPED
    from kyoto_day_supplemental_replay import review_sp, review_cushion, download_closure_archive
    from kyoto_day_item_repair_worklist import build as item_repair_worklist
    from kyoto_postrace_observation_ledger import build as postrace_observation_ledger
    from kyoto_market_applicability import replay_reports,apply as apply_market_applicability
    from kyoto_sp_weight_union import apply_sp_weights
    from kyoto_meeting_track_union import apply as apply_meeting_track
    from kyoto_semantic_data import apply_first_starts, summarize as semantic_summary
    from kyoto_semantic_weight_replay import review as review_weight_meaning
    from kyoto_moisture_day_union import review as review_moisture, apply as apply_moisture

REPO="papaneko-ai/kyoto-keiba-ai"
DAYS=("20261128","20261129")
PREFIX=".github/workflows/kyoto-20261128-29-"
SCHEDULE={
 "two-source-production-observer.yml":lambda d:("15 0","15 1","5 2","50 2") if d=="20261128" else ("15 0","15 1","10 2","55 2"),
 "auxiliary-refresh.yml":lambda d:("30 3","30 4","30 5","30 6"),
 "postrace-evidence.yml":lambda d:("0 10","0 13"),
 "result-handoff.yml":lambda d:("0 12",),
 "workout-source.yml":lambda d:("30 11","30 22")}
# Diagnostic thresholds only: the existing serial job hard limits plus a
# five-minute allowance. Never cancel, retry or change the capture windows.
DISPATCH_JOB_BUDGET_MINUTES={"two-source-production-observer.yml":35,
 "auxiliary-refresh.yml":8,"postrace-evidence.yml":16,
 "result-handoff.yml":19,"workout-source.yml":10}
LANES={"two-source-production-observer.yml":("pc","sp"),"auxiliary-refresh.yml":("auxiliary",),
 "postrace-evidence.yml":("postrace",),"result-handoff.yml":("handoff","cushion-day"),
 "workout-source.yml":("workout",),"cushion-source.yml":("cushion",)}
FAMILIES=("racecard","profile","prior_form","body_weight_kg","body_weight_change_kg","workout",
 "weather","turf_going","dirt_going","quinella","bracket_quinella","paired_market_same_slot","official_result","official_payout")
HORSE=FAMILIES[1:6]
TRACK=FAMILIES[6:9]
MARKETS=FAMILIES[9:11]
EXTRA=("turf_moisture_finish_pct","turf_moisture_turn4_pct","dirt_moisture_finish_pct","dirt_moisture_turn4_pct")
FAMILIES=FAMILIES+EXTRA
RACES=tuple(str(n) for n in range(1,13))
def canon(obj):return json.dumps(obj,sort_keys=True,ensure_ascii=True,separators=(",",":"),allow_nan=False).encode()
def digest(raw):return hashlib.sha256(raw).hexdigest()
def stamp(x):
    t=datetime.fromisoformat(x.replace("Z","+00:00"))
    if t.utcoffset()!=timedelta(0):raise ValueError("not_utc")
    return t
def is_sha(v):return isinstance(v,str) and re.fullmatch(r"[a-f0-9]{64}",v) is not None
def gh(path,trace=None):
    field="workflow_runs" if "/runs?created=" in path else "artifacts" if "/artifacts?" in path else "jobs" if "/jobs?" in path else None
    if field is None:raise ValueError("unsupported_metadata_scope")
    return recover_collection(path,field,trace=trace)
def index(day,filename,doc):
    if filename not in LANES or (day not in DAYS and not (filename=="workout-source.yml" and day=="20261127")):raise ValueError("invalid_index_scope")
    rows=doc["workflow_runs"]
    if type(doc["total_count"]) is not int or doc["total_count"]!=len(rows) or len(rows)>400:raise ValueError("incomplete_run_index")
    date=f"{day[:4]}-{day[4:6]}-{day[6:]}"
    seen=set();out=[]
    for r in rows:
        rid=r.get("id")
        if type(rid) is not int or rid<=0 or rid in seen or r.get("head_repository",{}).get("full_name")!=REPO or r.get("head_branch")!="main" or str(r.get("path","")).split("@",1)[0]!=PREFIX+filename or not re.fullmatch(r"[a-f0-9]{40}",r.get("head_sha","")):raise ValueError("run_identity_mismatch")
        seen.add(rid)
        if not str(r.get("created_at","")).startswith(date):raise ValueError("run_day_mismatch")
        if r.get("event") not in ("schedule","workflow_dispatch","workflow_run"):raise ValueError("run_event_mismatch")
        title=r.get("name","")
        created=stamp(r["created_at"])
        # GitHub's run-start timestamp is not evidence of a particular runner
        # or source HTTP step. Missing or invalid optional timing is explicit.
        started=None
        try:
            v=stamp(r["run_started_at"])
            if v>=created:started=v.isoformat()
        except (ValueError,TypeError,KeyError,AttributeError):pass
        out.append({"id":rid,"event":r["event"],"native_title":title if re.fullmatch(r"kyoto-native:[0-9 ]+11 \*",title) else None,
            "head_sha":r["head_sha"],"created_at":created.isoformat(),"run_started_at":started,
            "status":r.get("status","unknown"),"conclusion":r.get("conclusion")})
    return sorted(out,key=lambda r:r["id"])
def slots(day,filename,runs,now):
    if filename not in SCHEDULE:return []
    out=[]
    for cron in SCHEDULE[filename](day):
        minute,hour=map(int,cron.split())
        due=datetime(int(day[:4]),int(day[4:6]),int(day[6:]),hour,minute,tzinfo=timezone.utc)
        if filename=="workout-source.yml":due-=timedelta(days=1)
        title=f"kyoto-native:{cron} {due.day} 11 *"
        exact=[r for r in runs if r["event"]=="schedule" and r["native_title"]==title]
        # Dispatches cannot be guessed to correspond to an exact slot.
        state="NOT_DUE" if now<due else ("NATIVE_SLOT_GRACE" if now<due+timedelta(minutes=25) else "NATIVE_SLOT_NOT_OBSERVED") if not exact else "NATIVE_SLOT_AMBIGUOUS" if len(exact)!=1 else "NATIVE_RUN_UNFINISHED" if exact[0]["status"]!="completed" else "NATIVE_RUN_COMPLETED" if exact[0]["conclusion"]=="success" else "NATIVE_RUN_UNSUCCESSFUL"
        out.append({"cron":title[13:],"due_utc":due.isoformat(),"state":state,"run_ids":[r["id"] for r in exact],
                    "late_seconds":max(0,int((stamp(exact[0]["created_at"])-due).total_seconds())) if len(exact)==1 else None})
    return out
def external_slots(day,filename,runs,now):
    """Observe dispatches near the fixed plan; no provider or data credit."""
    out=[]
    for native in slots(day,filename,runs,now):
        due=stamp(native["due_utc"])+timedelta(minutes=2)
        exact=[r for r in runs if r["event"]=="workflow_dispatch" and due<=stamp(r["created_at"])<due+timedelta(minutes=5)]
        state=("NOT_DUE" if now<due else "DISPATCH_GRACE" if now<due+timedelta(minutes=5) else "DISPATCH_NOT_OBSERVED") if not exact else "DISPATCH_AMBIGUOUS" if len(exact)!=1 else "DISPATCH_UNFINISHED" if exact[0]["status"]!="completed" else "DISPATCH_COMPLETED" if exact[0]["conclusion"]=="success" else "DISPATCH_UNSUCCESSFUL"
        timing=None
        if len(exact)==1:
            run=exact[0];created=stamp(run["created_at"])
            age=int((now-created).total_seconds())
            # Restrict claims to observed queue/running status. A future,
            # unknown or contradictory snapshot cannot establish a stall.
            if state=="DISPATCH_UNFINISHED" and run.get("conclusion") is None and age>=0:
                status=run.get("status")
                bound=DISPATCH_JOB_BUDGET_MINUTES[filename]+5
                if status in ("queued","requested","pending","waiting") and age>=300:
                    state="DISPATCH_QUEUE_STATUS_OVERDUE"
                elif status=="in_progress" and age>=60*bound:
                    state="DISPATCH_UNFINISHED_OVERDUE"
                if state in ("DISPATCH_QUEUE_STATUS_OVERDUE","DISPATCH_UNFINISHED_OVERDUE"):
                    timing={"registered_utc":created.isoformat(),"run_started_at":run.get("run_started_at"),
                            "observed_utc":now.isoformat(),"observed_status":status,
                            "age_seconds":age,"diagnostic_threshold_seconds":300 if state=="DISPATCH_QUEUE_STATUS_OVERDUE" else 60*bound,
                            "source_head_sha":run["head_sha"],"provider_cause_proved":False,
                            "producer_job_started_proved":False}
        out.append({"due_utc":due.isoformat(),"state":state,"run_ids":[r["id"] for r in exact],"provider_proved":False,"source_success_certified":False,
                    **({"timing_evidence":timing} if timing is not None else {})})
    return out
def proof_ok(value,cutoff,day,allowed,after=False):
    try:
        utc=stamp(value["utc"])
        return (after or value.get("state")=="SOURCE_VERIFIED") and is_sha(value["sha256"]) and is_sha(value["value_digest"]) and str(value.get("run_id")) in allowed and utc.strftime("%Y%m%d")==day and (utc>cutoff if after else utc<cutoff)
    except (TypeError,KeyError,ValueError,AttributeError):return False
WORKOUT_READER_SHA="bd800bc30db60919e274eadac419016c963e77de"
def workout_proof_ok(v,cutoff,allowed):
    try:
        if v["state"]!="INDEPENDENT_WORKOUT_SOURCE_REPLAYED" or not is_sha(v["value_digest"]) or type(v["record_count"]) is not int or v["record_count"]<1:return False
        proofs=v["source_proofs"]
        if not isinstance(proofs,list) or not proofs or len(proofs)>300:return False
        providers=set()
        for p in proofs:
            t=stamp(p["utc"])
            if str(p["run_id"]) not in allowed or not is_sha(p["sha256"]) or not cutoff-timedelta(days=31)<=t<cutoff:return False
            if p["provider"] not in ("white-green.jp","umasiru.com","talmudic.net"):return False
            providers.add(p["provider"])
        return (v["mode"]=="PRIMARY" and providers=={"white-green.jp"}) or (v["mode"]=="SECONDARY_CORROBORATED" and len(providers)>=2 and providers<={"umasiru.com","talmudic.net"})
    except (ValueError,KeyError,TypeError,AttributeError):return False

def named_roster_digest(named):
    # Use the exact UTF-8/non-ASCII canonicalization of the source roster
    # reader, not the ASCII-only canonical format for public review reports.
    return digest(json.dumps(named,ensure_ascii=False,sort_keys=True,separators=(",",":"),allow_nan=False).encode("utf8"))

def read_sp_named_archive(day,rid,key,targets,timeout):
    """Reopen only selected authenticated SP card origins, once per run.
    Names stay in memory and are never included in a public report.
    """
    from diagnostics.kyoto_nov15_encrypted_evidence import decrypt_evidence
    from diagnostics.kyoto_weekend_postflight import check_originals
    from diagnostics.kyoto_impl31_sp_saved_roster_audit import assess_checked,inspect_heading
    from diagnostics.kyoto_impl39_sp_market_union import standalone_roster
    out={}
    with tempfile.TemporaryDirectory(prefix="kyoto_sp_named_") as td:
        root=Path(td);cipher=root/"cipher";cipher.mkdir();raw=root/"raw"
        subprocess.run(["gh","run","download",str(rid),"--repo",REPO,"--name",f"kyoto-sp-{rid}-{day}","--dir",str(cipher)],
            stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,check=True,timeout=timeout)
        decrypt_evidence(cipher,raw,key_hex=key,repo=REPO,run_id=str(rid))
        post=check_originals(raw,day=day,channel="SP")
        if post!=json.loads((raw/"source_verification.json").read_text(encoding="utf8")):raise ValueError("sp_postflight_mismatch")
        audit=assess_checked(raw,day,post)
        for n in targets:
            try:
                rec=audit["races"][str(n)]
                if rec["state"]!="SP_STRUCTURAL_ROSTER_OBSERVED":continue
                p=raw/f"r{n:02d}_official_sp_racecard.html"
                if p.is_symlink() or not p.is_file() or not 0<p.stat().st_size<=1500000:continue
                card=p.read_bytes()
                if digest(card)!=rec["source_sha256"]:continue
                standalone=standalone_roster(card,day,n,stamp(rec["captured_at_utc"]),rec["source_sha256"])
                named=inspect_heading(card,day,n)
                if named_roster_digest(named)!=standalone["named_roster_digest"]:continue
                out[n]={"named":named,"proof":standalone}
            except (KeyError,ValueError,TypeError,OSError,AttributeError,IndexError):continue
    return out

def bridge_sp_named_rosters(day,coverage,sp_slots,roster,starts,key,conflicts=(),*,read=None,clock=time.monotonic):
    """Fill the in-memory named-roster dependency of the independent workout
    and postrace readers from exactly the SP card already selected by combine.
    Do not alter source coverage, overwrite PC/aux names, or grant finality.
    """
    r=copy.deepcopy(roster);st=copy.deepcopy(starts)
    status={"state":"NOT_APPLICABLE","verified_races":[],"rejected_races":[],"archive_attempts":[],
            "source_http_requests":0,"raw_names_published":False}
    if day!="20261129":return r,st,status
    grouped={};blocked=set(conflicts)
    status["state"]="SP_NAMED_ROSTER_BRIDGE"
    def rejected(n,why):status["rejected_races"].append({"race":n,"reason":why})
    for n in range(1,13):
        row=coverage["races"][str(n)]
        if row.get("roster_source_channel")!="SP" or row.get("state")!="ROSTER_VERIFIED":continue
        if n in blocked or r.get(n) or st.get(n):
            rejected(n,"EXISTING_OR_CONFLICTING_ROSTER_NOT_OVERWRITTEN");continue
        try:
            card=row["racecard"];rid=int(card["run_id"])
            if str(rid)!=card["run_id"] or rid<=0:raise ValueError("run")
            matching=[slot["races"][str(n)] for slot in sp_slots if slot.get("day")==day and slot.get("run_id")==str(rid) and str(n) in slot.get("races",{})]
            if len(matching)!=1:raise ValueError("slot")
            p=matching[0]
            exact={"state":"SOURCE_VERIFIED","run_id":str(rid),**p["racecard"]}
            if (exact!=card or card.get("channel")!="SP" or card.get("source_kind")!="INDEPENDENT_SP_PRESTART_ROSTER"
                or not proof_ok(card,stamp(row["start_utc"]),day,{str(rid)})
                or any(row[k]!=p[k] for k in ("roster_digest","named_roster_digest","start_utc"))
                or set(row["horses"])!=set(p["horses"]) or any(p["horses"].values())):raise ValueError("card_binding")
            grouped.setdefault(rid,{})[n]=p
        except (ValueError,KeyError,TypeError,AttributeError):rejected(n,"SELECTED_SP_CARD_NOT_BOUND")
    if read is None:read=read_sp_named_archive
    end=clock()+35
    for rid,targets in sorted(grouped.items(),reverse=True):
        rec={"run_id":rid,"requested_races":sorted(targets),"verified_races":[]}
        status["archive_attempts"].append(rec)
        try:
            left=end-clock()
            if left<=0:raise TimeoutError("sp_named_budget")
            reopened=read(day,rid,key,sorted(targets),min(15,left))
            if not isinstance(reopened,dict) or set(reopened)-set(targets):raise ValueError("sp_named_inventory")
        except Exception as exc:
            rec["error_class"]=type(exc).__name__
            for n in targets:rejected(n,"SP_NAMED_ARCHIVE_REOPEN_FAILED")
            continue
        for n,p in targets.items():
            try:
                x=reopened[n];named=x["named"];proof=x["proof"]
                if (not isinstance(named,(tuple,list)) or not 2<=len(named)<=18
                    or any(not isinstance(z,(tuple,list)) or len(z)!=3 or type(z[0]) is not int or type(z[1]) is not int or not 1<=z[1]<=8 or not isinstance(z[2],str) or not z[2].strip() for z in named)
                    or [z[0] for z in named]!=list(range(1,len(named)+1)) or len({z[2] for z in named})!=len(named)
                    or named_roster_digest(named)!=p["named_roster_digest"]
                    or any(proof[k]!=p[k] for k in ("roster_digest","named_roster_digest","start_utc","racecard","horses","numbers"))
                    or set(p["horses"])!={str(z[0]) for z in named}):raise ValueError("sp_named_binding")
                r[n]=tuple(tuple(z) for z in named);st[n]=p["start_utc"]
                rec["verified_races"].append(n);status["verified_races"].append(n)
            except (ValueError,KeyError,TypeError,AttributeError):rejected(n,"SP_NAMED_ORIGINAL_NOT_MATCHED")
    status["verified_races"].sort()
    status["rejected_races"].sort(key=lambda x:x["race"])
    return r,st,status

def review_workouts(day,metadata,coverage,roster,starts,key,reader):
    # Bind the same independently replayed official names/frame/numbers used
    # for the day coverage. Never count a producer's normalized receipt alone.
    from diagnostics.kyoto_impl30_day_coverage import digest as roster_digest
    bound={}
    for n in range(1,13):
        row=coverage["races"][str(n)]
        named=roster.get(n)
        if row.get("state")!="ROSTER_VERIFIED" or not named or not starts.get(n):continue
        if row.get("named_roster_digest")!=roster_digest(named) or stamp(row["start_utc"])!=stamp(starts[n]):continue
        names={str(h):name for h,frame,name in named}
        if set(names)!=set(row["horses"]):continue
        bound[str(n)]={"roster":names,"start":row["start_utc"],"named_roster_digest":row["named_roster_digest"]}
    w=metadata["workout-source.yml"]
    candidates=[r for r in w["runs"] if r.get("artifacts",{}).get("workout",{}).get("state")=="PRESENT"]
    candidates=sorted(candidates,key=lambda x:x["id"],reverse=True)
    errors=[];archives=[];transports=[];end=time.monotonic()+120
    if not w["index_complete"]:errors.append({"error_class":"WORKOUT_RUN_INDEX_INCOMPLETE"})
    if len(candidates)>16:errors.append({"error_class":"WORKOUT_ARCHIVE_BOUND"})
    reader=Path(reader).resolve()
    if subprocess.check_output(["git","rev-parse","HEAD"],cwd=reader,text=True,stderr=subprocess.DEVNULL,timeout=5).strip()!=WORKOUT_READER_SHA:
        raise ValueError("workout_reader_revision")
    with tempfile.TemporaryDirectory(prefix="kyoto_day_workout_") as tmp:
        root=Path(tmp)
        for r in candidates[:16]:
            rid=r["id"]
            try:
                left=end-time.monotonic()
                if left<=0:raise TimeoutError()
                target=root/str(rid);target.mkdir()
                cipher,transport=download_closure_archive(r,day,"workout",target,deadline=end,primary_cap=25)
                transports.append({"run_id":rid,**transport})
                archives.append([rid,str(cipher)])
            except Exception as exc:errors.append({"run_id":str(rid),"error_class":type(exc).__name__})
        p=root/"config.json";p.write_text(json.dumps({"day":day,"rosters":bound,"archives":archives},ensure_ascii=False),encoding="utf8")
        script=Path(__file__).with_name("kyoto_day_workout_replay.py").resolve()
        env={"PATH":os.environ.get("PATH",""),"PYTHONPATH":str(reader),"PYTHONUTF8":"1","ARCHIVE_KEY":key}
        raw=subprocess.check_output([sys.executable,str(script),str(p)],cwd=reader,env=env,stderr=subprocess.DEVNULL,timeout=120)
        if len(raw)>5_000_000:raise ValueError("workout_replay_size")
        doc=json.loads(raw)
    if doc["day"]!=day or doc["schema"]!="kyoto_independent_workout_day_replay.v1" or doc["source_http_requests"]!=0 or doc["production_coverage_authorized"] is not False:raise ValueError("workout_replay_identity")
    doc["errors"]+=errors
    doc["reader_sha"]=WORKOUT_READER_SHA
    doc["archive_transport"]=transports
    doc["examined_archive_run_ids"]=[str(rid) for rid,p in archives]
    doc["archive_index_complete"]=not doc["errors"] and len(archives)==len(candidates) and w["index_complete"]
    return doc

WEIGHT_FIELDS=("body_weight_kg","body_weight_change_kg")
def cancellation_set(day,row,evidence,allowed):
    """Exempt only the two weight fields of a positively verified cancellation.
    A missing value, receipt total, result row or mismatched card is not proof.
    """
    try:
        card=row["racecard"];cutoff=stamp(row["start_utc"])
        if not proof_ok(card,cutoff,day,allowed):return None
        if evidence["state"]!="CANCELLATION_STATUS_FROM_REPLAYED_CARD" or evidence["day"]!=day:return None
        if any(evidence[k]!=card[k] for k in ("run_id","sha256","utc")):return None
        if evidence["named_roster_digest"]!=row["named_roster_digest"] or evidence["roster_digest"]!=row["roster_digest"]:return None
        if evidence["start_utc"]!=row["start_utc"] or evidence["registered_horse_count"]!=len(row["horses"]):return None
        ns=evidence["cancelled_horses"]
        if not isinstance(ns,list) or any(type(n) is not int or str(n) not in row["horses"] for n in ns) or len(set(ns))!=len(ns) or len(ns)==len(row["horses"]):return None
        return set(map(str,ns))
    except (TypeError,KeyError,ValueError,AttributeError):return None

def replay_cancelled_card(raw,day,race,row,run_id):
    # These are the existing exact G03 and adapter readers, not a second parser.
    from diagnostics.kyoto_g03_independent_partial import verify_partial
    from diagnostics.kyoto_g03_to_g06_input_adapter import records_from_g03
    from diagnostics.kyoto_impl30_day_coverage import digest as source_digest
    root=Path(raw)
    if race not in verify_partial(root,expected_day=day)["verified_race_numbers"]:raise ValueError("race_not_verified")
    rec=records_from_g03(root,day=day,skip_invalid_races=True)[race]
    if rec is None:raise ValueError("adapter_unverified")
    item=json.loads((root/"g03_receipt.json").read_text(encoding="utf8"))["races"][str(race)]
    horses=item["runners"]
    ident=source_digest([(h["number"],h["frame"],h["name"],h["profile_navigation"]) for h in horses])
    named=source_digest(rec["expected_named_runners"])
    e={"state":"CANCELLATION_STATUS_FROM_REPLAYED_CARD","day":day,"run_id":str(run_id),
       "sha256":item["original_sha256"],"utc":stamp(item["captured_at_utc"]).isoformat(),
       "roster_digest":ident,"named_roster_digest":named,"start_utc":rec["verified_start_utc"],
       "registered_horse_count":len(horses),"cancelled_horses":sorted(h["number"] for h in horses if h.get("cancelled") is True)}
    if cancellation_set(day,row,e,{str(run_id)}) is None:raise ValueError("cancellation_card_binding")
    return e

def review_cancellations(day,metadata,coverage,key):
    from diagnostics.kyoto_nov15_encrypted_evidence import decrypt_evidence
    lane_by_run={}
    for filename,lane in (("two-source-production-observer.yml","pc"),("auxiliary-refresh.yml","auxiliary")):
        for r in metadata[filename]["runs"]:
            if r.get("artifacts",{}).get(lane,{}).get("state")=="PRESENT":
                lane_by_run.setdefault(str(r["id"]),[]).append(lane)
    by={}
    for n,row in coverage["races"].items():
        if row.get("state")!="ROSTER_VERIFIED":continue
        card=row.get("racecard",{});rid=str(card.get("run_id"))
        if card.get("state")=="SOURCE_VERIFIED":by.setdefault(rid,[]).append((int(n),row))
    result={};errors=[];end=time.monotonic()+120
    for rid,rows in sorted(by.items(),key=lambda x:x[0]):
        try:
            lanes=lane_by_run.get(rid,[])
            if len(lanes)!=1:raise ValueError("missing_or_ambiguous_archive_lane")
            left=end-time.monotonic()
            if left<=0:raise TimeoutError("cancellation_replay_budget")
            with tempfile.TemporaryDirectory(prefix="kyoto_cancel_review_") as td:
                root=Path(td);cipher=root/"cipher";cipher.mkdir()
                subprocess.run(["gh","run","download",rid,"--repo",REPO,"--name",f"kyoto-{lanes[0]}-{rid}-{day}","--dir",str(cipher)],check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=min(25,left))
                raw=root/"raw";decrypt_evidence(cipher,raw,key_hex=key,repo=REPO,run_id=rid)
                for n,row in rows:
                    try:result[str(n)]=replay_cancelled_card(raw,day,n,row,rid)
                    except Exception as exc:errors.append({"run_id":rid,"race":n,"error_class":type(exc).__name__})
        except Exception as exc:errors.append({"run_id":rid,"error_class":type(exc).__name__})
    return {"schema":"kyoto_independent_cancellation_review.v1","day":day,"races":result,"errors":errors,"source_http_requests":0}

def coverage_gaps(day,coverage,allowed_run_ids,workout_review=None,allowed_workout_run_ids=(),cancellation_review=None,allowed_sp_market_run_ids=(),verified_sp_roster_slots=()):
    # Only the exact, independently reopened SP card may establish its own
    # denominator. An SP market-run ID alone is not permission for any roster.
    def mapping(v):return v if isinstance(v,dict) else {}
    sp_cards={}
    sp_rows={}
    if day=="20261129":
        for slot in verified_sp_roster_slots:
            if not isinstance(slot,dict):continue
            if slot.get("day")!=day or str(slot.get("run_id")) not in set(map(str,allowed_sp_market_run_ids)):continue
            for n,p in mapping(slot.get("races")).items():
                if not isinstance(p,dict):continue
                sp_rows.setdefault(n,[]).append((str(slot["run_id"]),p))
                card=mapping(p.get("racecard"))
                if card.get("channel")=="SP" and card.get("source_kind")=="INDEPENDENT_SP_PRESTART_ROSTER":
                    sp_cards.setdefault(n,[]).append((str(slot["run_id"]),p))
    """Compute missing cells from independently replayed aggregate, not totals."""
    if coverage.get("day")!=day or coverage.get("schema")!="kyoto_impl30_day_source_coverage.v1" or coverage.get("race_denominator")!=12 or not isinstance(coverage.get("races"),dict):raise ValueError("coverage_identity_incomplete")
    allowed=set(map(str,allowed_run_ids))
    allowed_workout=set(map(str,allowed_workout_run_ids))
    allowed_sp=set(map(str,allowed_sp_market_run_ids))
    allowed_markets=allowed|allowed_sp
    def track_proof_ok(race,row,field,v,cutoff):
        # SP permission is cell-specific, not a blanket run-ID allowance.
        if not isinstance(v,dict):return False
        if v.get("channel")!="SP":
            return proof_ok(v,cutoff,day,allowed)
        if field not in TRACK or v.get("source_kind")!="INDEPENDENT_SP_PRESTART_CARD" or not proof_ok(v,cutoff,day,allowed_sp):
            return False
        for rid,p in sp_rows.get(race,[]):
            try:
                if (rid!=str(v["run_id"]) or p["named_roster_digest"]!=row["named_roster_digest"]
                    or stamp(p["start_utc"])!=stamp(row["start_utc"])):continue
                if p["roster_digest"]!=row["roster_digest"] and (p.get("racecard",{}).get("source_kind")!="INDEPENDENT_SP_PRESTART_ROSTER"
                    or set(p["horses"])!=set(row["horses"])):continue
                q=p["track"][field]
                if v=={**q,"state":"SOURCE_VERIFIED","run_id":rid}:return True
            except (ValueError,KeyError,TypeError,AttributeError):continue
        return False
    def conflict_sources(race,row):
        # Preserve hash-only, source-specific evidence; no incompatible horse
        # denominators or market observations are certified together.
        records=[];source_rows=row.get("retained_conflict_sources",[])
        if not isinstance(source_rows,list):return [],None,[]
        for x in source_rows:
            try:
                rid=str(x["run_id"]);origin=x["origin"];cut=stamp(x["start_utc"])
                card={**x["racecard"],"state":"SOURCE_VERIFIED","run_id":rid}
                if (origin not in ("PC_OR_AUX","SP_INDEPENDENT") or cut.strftime("%Y%m%d")!=day
                    or not is_sha(x["roster_digest"]) or not is_sha(x["named_roster_digest"])
                    or not proof_ok(card,cut,day,allowed if origin=="PC_OR_AUX" else allowed_sp)):continue
                if origin=="SP_INDEPENDENT":
                    if not any(rid==srid and all(x[k]==p[k] for k in ("roster_digest","named_roster_digest"))
                        and cut==stamp(p["start_utc"]) and x["racecard"]==p["racecard"]
                        for srid,p in sp_cards.get(race,[])):continue
                cells=[]
                def retain(f,v,h=None):
                    p={**v,"state":"SOURCE_VERIFIED","run_id":rid}
                    if proof_ok(p,cut,day,{rid}):
                        cells.append({"family":f,**({"horse":h} if h else {}),
                            **{k:p[k] for k in ("sha256","utc","value_digest")}})
                retain("racecard",x["racecard"])
                for h,fields in sorted(x.get("horses",{}).items()):
                    if h in tuple(str(n) for n in range(1,19)):
                        for f in HORSE:
                            if isinstance(fields.get(f),dict):retain(f,fields[f],h)
                for section,families in (("track",TRACK),("markets",MARKETS)):
                    for f in families:
                        if isinstance(x.get(section,{}).get(f),dict):retain(f,x[section][f])
                records.append((x,cut,{"run_id":rid,"origin":origin,"roster_digest":x["roster_digest"],
                    "named_roster_digest":x["named_roster_digest"],"start_utc":cut.isoformat(),
                    "source_bound_cells":cells,"merged_certified":False}))
            except (ValueError,KeyError,TypeError,AttributeError):continue
        records.sort(key=lambda z:(z[2]["origin"],z[2]["run_id"],z[2]["roster_digest"],digest(canon(z[2]))))
        earliest=None
        if len(records)==len(source_rows) and len(records)>=2:
            try:
                proposed=min(z[1] for z in records)
                if proposed==stamp(row["independent_track_cutoff_utc"]):earliest=proposed
            except (ValueError,KeyError,TypeError,AttributeError):pass
        return [z[2] for z in records],earliest,[z[0] for z in records]
    workout_review=workout_review or {}
    workout_rows=workout_review.get("races",{}) if workout_review.get("day")==day and workout_review.get("schema")=="kyoto_independent_workout_day_replay.v1" else {}
    cancellation_review=cancellation_review or {}
    cancel_rows=cancellation_review.get("races",{}) if cancellation_review.get("day")==day and cancellation_review.get("schema")=="kyoto_independent_cancellation_review.v1" else {}
    totals={f:{"expected":0,"verified":0,"unknown_denominator_races":0} for f in FAMILIES}
    exemptions={f:0 for f in WEIGHT_FIELDS}
    detail=[];inventory_errors=[]
    for key in sorted(set(coverage["races"])-set(RACES),key=str):inventory_errors.append({"state":"UNEXPECTED_RACE_IDENTITY","race":str(key)})
    for race in RACES:
        raw_row=coverage["races"].get(race)
        if not isinstance(raw_row,dict):inventory_errors.append({"race":int(race),"state":"RACE_ROW_UNAVAILABLE"})
        row=mapping(raw_row);missing=[];bound=[]
        def check(f,good,horse=None,proof=None):
            t=totals[f];t["expected"]+=1;t["verified"]+=int(bool(good))
            if not good:missing.append({"family":f,**({"horse":horse} if horse else {})})
            elif proof is not None:bound.append({"family":f,**({"horse":horse} if horse else {}),**{k:proof[k] for k in ("run_id","utc","sha256")}})
        try:
            cutoff=stamp(row["start_utc"])
            horses=row["horses"]
            roster=(row.get("state")=="ROSTER_VERIFIED" and is_sha(row["roster_digest"]) and is_sha(row["named_roster_digest"]) and cutoff.strftime("%Y%m%d")==day and isinstance(horses,dict) and 2<=len(horses)<=18 and set(horses)=={str(n) for n in range(1,len(horses)+1)})
        except (ValueError,KeyError,TypeError,AttributeError):roster=False
        standalone=row.get("roster_source_channel")=="SP" or mapping(row.get("racecard")).get("channel")=="SP"
        if roster and standalone:
            card=mapping(row.get("racecard"))
            verified=False
            for rid,p in sp_cards.get(race,[]):
                try:
                    exact_card={"state":"SOURCE_VERIFIED","run_id":rid,**p["racecard"]}
                    if (row.get("roster_source_channel")=="SP" and card==exact_card
                        and proof_ok(card,cutoff,day,{rid})
                        and all(row[k]==p[k] for k in ("roster_digest","named_roster_digest","start_utc"))
                        and set(horses)==set(p["horses"])
                        and not any(p["horses"].values())):
                        verified=True
                except (KeyError,TypeError,ValueError,AttributeError):continue
            roster=verified
        if not roster:
            retained,earliest,sources=conflict_sources(race,row) if row.get("state")=="ROSTER_OR_START_CONFLICT" else ([],None,[])
            for f in FAMILIES:
                if f in HORSE:
                    totals[f]["unknown_denominator_races"]+=1
                    continue
                good=False;v={}
                if earliest is not None and f in TRACK+EXTRA:
                    v=mapping(mapping(row.get("track" if f in TRACK else "supplementary_track_observations")).get(f))
                    if v.get("source_kind")=="OFFICIAL_INDEPENDENT_TRACK_PAGE" and v.get("channel")!="SP":
                        good=proof_ok(v,earliest,day,allowed)
                    elif f in TRACK:
                        for x in sources:
                            try:
                                q=x["track"][f];c=x["racecard"];rid=str(x["run_id"])
                                if (v=={**q,"state":"SOURCE_VERIFIED","run_id":rid}
                                    and q["sha256"]==c["sha256"] and stamp(q["utc"])==stamp(c["utc"])
                                    and track_proof_ok(race,x,f,v,earliest)):
                                    good=True;break
                            except (ValueError,KeyError,TypeError,AttributeError):continue
                check(f,good,proof=v if good else None)
            detail.append({"race":int(race),"state":"ROSTER_OR_START_UNPROVED","missing":missing,
                "unknown_horse_families":list(HORSE),"bound_evidence":bound,
                "retained_conflict_sources":retained,"merged_conflict_certified":False})
            continue
        card=mapping(row.get("racecard"))
        check("racecard",proof_ok(card,cutoff,day,{str(card.get("run_id"))} if standalone else allowed),proof=card)
        cancelled_weights=None if standalone else cancellation_set(day,row,cancel_rows.get(race,{}),allowed)
        not_applicable=[]
        for h in sorted(horses,key=int):
            for f in HORSE:
                if f in WEIGHT_FIELDS and cancelled_weights is not None and h in cancelled_weights:
                    exemptions[f]+=1
                    not_applicable.append({"family":f,"horse":h,"reason":"OFFICIAL_PRESTART_CANCELLATION",
                                           "evidence":copy.deepcopy(cancel_rows[race])})
                    continue
                if f=="workout":
                    wr=mapping(mapping(workout_rows).get(race))
                    v=mapping(mapping(wr.get("horses")).get(h)) if wr.get("named_roster_digest")==row["named_roster_digest"] and wr.get("start")==row["start_utc"] else {}
                    ok=workout_proof_ok(v,cutoff,allowed_workout)
                    check(f,ok,h)
                    if ok:bound.append({"family":f,"horse":h,"record_count":v["record_count"],"value_digest":v["value_digest"],"source_proofs":v["source_proofs"]})
                else:
                    v=mapping(horses[h]).get(f,{})
                    check(f,not standalone and proof_ok(v,cutoff,day,allowed),h,v)
        for section,keys in (("track",TRACK),("supplementary_track_observations",EXTRA)):
            for f in keys:
                v=mapping(row.get(section)).get(f,{})
                check(f,track_proof_ok(race,row,f,v,cutoff),proof=v)
        a,b=(mapping(mapping(row.get("markets")).get(f)) for f in MARKETS)
        for f,v in zip(MARKETS,(a,b)):check(f,proof_ok(v,cutoff,day,allowed_markets),proof=v)
        cancelled=a.get("cancelled_horses")
        valid_cancel=isinstance(cancelled,list) and all(type(n) is int and str(n) in horses for n in cancelled) and len(set(cancelled))==len(cancelled)
        check("paired_market_same_slot",row.get("paired_same_slot") is True and proof_ok(a,cutoff,day,allowed_markets) and proof_ok(b,cutoff,day,allowed_markets) and a.get("run_id")==b.get("run_id") and valid_cancel and cancelled==b.get("cancelled_horses"))
        p=mapping(row.get("postrace"))
        for f,k in (("official_result","result"),("official_payout","payout")):
            v=p.get(k,{})
            v={**v,"run_id":p.get("run_id")} if isinstance(v,dict) else {}
            check(f,p.get("state")=="DUAL_PAGE_FINAL_SOURCE_RECONCILED" and coverage.get("postrace_history_index_complete") is True and proof_ok(v,cutoff,day,allowed,True),proof=v)
        detail.append({"race":int(race),"state":"GAPS" if missing else "ALL_REVIEWED_CELLS_PRESENT","registered_horses":len(horses),"missing":missing,"bound_evidence":bound,"weight_not_applicable":not_applicable,"cancellation_status_verified":cancelled_weights is not None,"postrace_publication_only":p.get("state")=="DUAL_PAGE_OFFICIAL_PUBLISHED_PAYOUT"})
    return {"counts":totals,"races":detail,"weight_not_applicable_counts":exemptions,"inventory_errors":inventory_errors,"all_reviewed_cells_present":not inventory_errors and all(t["expected"]==t["verified"] and not t["unknown_denominator_races"] for t in totals.values()),"full_acquisition_certified":False}
def exact_trigger_run(rid):
    return json.loads(subprocess.check_output(["gh","api",f"repos/{REPO}/actions/runs/{rid}"],stderr=subprocess.DEVNULL,timeout=15))

def attach_cushion_trigger(state,r,job_doc,artifact_doc):
    # A separate trigger receipt explains a skipped producer without
    # conferring source-data credit or erasing the continuity obligation.
    if state.get("state")!="JOB_SKIPPED_NO_ARTIFACT" or job_doc is None:return
    if not any(a.get("name")==f"kyoto-cushion-trigger-{r['id']}" for a in artifact_doc["artifacts"]):return
    try:
        if __package__:
            from .kyoto_cushion_trigger_evidence import read_and_verify
        else:
            from kyoto_cushion_trigger_evidence import read_and_verify
        exact=exact_trigger_run(r["id"])
        if exact["id"]!=r["id"] or exact["head_sha"]!=r["head_sha"]:raise ValueError("trigger_run_identity")
        def read_parent(path):
            if not re.fullmatch(rf"repos/{re.escape(REPO)}/actions/runs/[0-9]+",path):raise ValueError("trigger_parent_path")
            return exact_trigger_run(int(path.rsplit("/",1)[1]))
        proof=read_and_verify(exact,job_doc,artifact_doc,read_parent)
        if proof is not None and proof.get("producer_job_id")==state.get("job_id"):
            state["trigger_evidence"]=proof
    except Exception as exc:
        state["trigger_evidence_error"]=type(exc).__name__

def collect_metadata(day,now):
    date=f"{day[:4]}-{day[4:6]}-{day[6:]}"
    reports={};errors=[]
    for filename,lanes in LANES.items():
        recovery_trace=[]
        try:
            days=(str(int(day)-1),day) if filename=="workout-source.yml" else (day,)
            runs=[]
            for index_day in days:
                iso=f"{index_day[:4]}-{index_day[4:6]}-{index_day[6:]}"
                attempt=[]
                try:runs.extend(index(index_day,filename,gh(f"actions/workflows/kyoto-20261128-29-{filename}/runs?created={iso}&per_page=100",attempt)))
                finally:recovery_trace.append({"scope":"run_index","date":iso,"attempts":attempt})
            if len({r["id"] for r in runs})!=len(runs):raise ValueError("duplicate_run_id")
            for r in runs:
                if r["status"]!="completed":continue
                try:
                    attempt=[]
                    try:d=gh(f"actions/runs/{r['id']}/artifacts?per_page=100",attempt)
                    finally:recovery_trace.append({"scope":"artifact_index","run_id":r["id"],"attempts":attempt})
                    if d["total_count"]!=len(d["artifacts"]):raise ValueError("artifact_index_incomplete")
                    # Preview and next-day workout artifacts must not be
                    # mistaken for the requested meeting or missing originals.
                    if filename=="workout-source.yml":
                        other=[x for x in d["artifacts"] if re.fullmatch(r"kyoto-workout-"+str(r["id"])+r"-20[0-9]{6}",x.get("name","")) and x["name"]!=f"kyoto-workout-{r['id']}-{day}"]
                        if other and not any(x.get("name")==f"kyoto-workout-{r['id']}-{day}" for x in d["artifacts"]):
                            r["other_target_day_artifact_ids"]=[x["id"] for x in other];continue
                    # Include exact artifact IDs even for expired or missing originals.
                    r["artifacts"]={}
                    matches={lane:[x for x in d["artifacts"] if x.get("name")==f"kyoto-{lane}-{r['id']}-{day}"] for lane in lanes}
                    jobs=None
                    if any(not a for a in matches.values()):
                        attempt=[]
                        try:jobs=gh(f"actions/runs/{r['id']}/jobs?per_page=100",attempt)
                        except Exception as exc:r["job_index_error"]=type(exc).__name__
                        finally:recovery_trace.append({"scope":"job_index","run_id":r["id"],"attempts":attempt})
                    for lane,a in matches.items():
                        state=classify_artifact(filename,lane,r["id"],a,jobs)
                        if state["state"]=="PRESENT" and lane in ("workout","cushion","postrace"):
                            state["archive_identity"]={k:a[0].get(k) for k in ("id","name","expired","size_in_bytes","digest")}
                        if filename=="cushion-source.yml" and lane=="cushion":
                            attach_cushion_trigger(state,r,jobs,d)
                        r["artifacts"][lane]=state
                except Exception as exc:r["artifact_index_error"]=type(exc).__name__
            reports[filename]={"index_complete":True,"runs":runs,"native_slots":slots(day,filename,runs,now),"external_dispatch_slots":external_slots(day,filename,runs,now),"metadata_recovery":recovery_trace}
        except Exception as exc:
            unknown=external_slots(day,filename,[],now)
            for s in unknown:
                if s["state"]!="NOT_DUE":s["state"]="DISPATCH_INDEX_UNAVAILABLE"
            reports[filename]={"index_complete":False,"error_class":type(exc).__name__,"runs":[],"native_slots":[],"external_dispatch_slots":unknown,"metadata_recovery":recovery_trace}
            errors.append(filename)
    return reports,errors
def write_checkpoint(day,now,out):
    metadata,errors=collect_metadata(day,now)
    out=Path(out);out.mkdir(parents=True,exist_ok=True)
    doc={"schema":"kyoto_closure_metadata_checkpoint.v1","day":day,"observed_utc":now.isoformat(),
         "review_run_id":os.environ.get("GITHUB_RUN_ID"),"workflows":metadata,"errors":errors}
    raw=canon(doc)
    (out/"metadata_checkpoint.json").write_bytes(raw+b"\n")
    (out/"metadata_checkpoint.sha256").write_text(digest(raw)+"\n",encoding="ascii")
    obligations=continuity_worklist(day,metadata)
    (out/"continuity_worklist.json").write_bytes(canon(obligations)+b"\n")
    return doc

def load_checkpoint(day,out):
    out=Path(out);raw=(out/"metadata_checkpoint.json").read_bytes().rstrip(b"\n")
    doc=json.loads(raw)
    if (canon(doc)!=raw or digest(raw)!=(out/"metadata_checkpoint.sha256").read_text().strip()
        or doc.get("schema")!="kyoto_closure_metadata_checkpoint.v1" or doc.get("day")!=day
        or not os.environ.get("GITHUB_RUN_ID") or doc.get("review_run_id")!=os.environ["GITHUB_RUN_ID"]
        or set(doc.get("workflows",{}))!=set(LANES)):
        raise ValueError("closure_metadata_checkpoint_identity")
    stamp(doc["observed_utc"])
    obligations=continuity_worklist(day,doc["workflows"])
    if (out/"continuity_worklist.json").read_bytes()!=canon(obligations)+b"\n":
        raise ValueError("closure_continuity_checkpoint_identity")
    return doc

def replay_postrace_isolated(day,metadata,coverage,roster,starts,key,*,download=None,decrypt=None,replay=None,include=None,clock=time.monotonic):
    """Recover an older authenticated original when the newest is unreadable.
    Never let a result/payout replay failure erase verified daytime evidence.
    The existing full-history and finality gates still govern result credit.
    """
    baseline=copy.deepcopy(coverage)
    baseline["postrace_history_index_complete"]=False
    for row in baseline["races"].values():row["postrace"]={"state":"MISSING_OR_UNVERIFIED"}
    for f in ("official_result","official_payout","dual_page_published_source","official_published_payout"):
        if f in baseline.get("totals",{}):baseline["totals"][f]=0
    status={"state":"NO_PRESENT_POSTRACE_ORIGINAL","attempts":[],"history_index_complete":False,
            "daytime_evidence_preserved":True,"new_source_http_requests":0}
    runs=metadata["runs"]
    ids=[r["id"] for r in runs]
    if any(type(n) is not int or n<=0 for n in ids) or len(ids)!=len(set(ids)):
        return baseline,{**status,"state":"POSTRACE_RUN_INDEX_REJECTED"}
    candidates=sorted((r for r in runs if r.get("status")=="completed" and r.get("event") in ("schedule","workflow_dispatch")
        and r.get("artifacts",{}).get("postrace",{}).get("state")=="PRESENT"),key=lambda r:r["id"],reverse=True)
    if not candidates:return baseline,status
    end=clock()+45
    if download is None:
        def download(rid,name,target,repo,timeout):
            subprocess.run(["gh","run","download",str(rid),"--repo",repo,"--name",name,"--dir",str(target)],
                stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,check=True,timeout=timeout)
    if decrypt is None:
        from diagnostics.kyoto_nov15_encrypted_evidence import decrypt_evidence as decrypt
    if replay is None:
        from diagnostics.kyoto_impl30_postrace_replay import replay_history as replay
    if include is None:
        from diagnostics.kyoto_impl30_day_coverage import include_postrace as include
    with tempfile.TemporaryDirectory(prefix="kyoto_postrace_isolated_") as td:
        root=Path(td)
        for r in candidates[:4]:
            rid=r["id"]
            row={"run_id":rid,"artifact_ids":r["artifacts"]["postrace"].get("ids",[]),"head_sha":r.get("head_sha")}
            status["attempts"].append(row)
            try:
                if (len(row["artifact_ids"])!=1 or type(row["artifact_ids"][0]) is not int or row["artifact_ids"][0]<=0):raise ValueError("postrace_artifact_identity")
                left=end-clock()
                if left<=0:raise TimeoutError("postrace_archive_budget")
                base=root/str(rid);base.mkdir();raw=base/"raw"
                cipher,row["archive_transport"]=download_closure_archive(r,day,"postrace",base,
                    deadline=end,primary_cap=25,download=download,clock=clock)
                decrypt(cipher,raw,key_hex=key,repo=REPO,run_id=str(rid))
                row["state"]="ORIGINAL_AUTHENTICATED"
            except Exception as exc:
                row.update(state="ORIGINAL_REOPEN_FAILED",error_class=type(exc).__name__)
                continue
            # Exactly one full-history replay. It independently reopens the
            # other runs, including a newer original if the first error was
            # transient. Never suppress the earlier failure record.
            try:
                history=replay(raw,day=day,repo=REPO,key=key,current_run=str(rid),roster=roster,starts=starts)
                if history.get("schema")!="kyoto_impl30_postrace_replay.v1" or history.get("day")!=day:raise ValueError("postrace_replay_identity")
                evidence=history.get("run_evidence",[])
                if not isinstance(evidence,list):raise ValueError("postrace_evidence_inventory")
                verified={str(x["run_id"]) for x in evidence if isinstance(x,dict) and "run_id" in x
                    and type(x.get("recomputed_races")) is int and 0<=x["recomputed_races"]<=12 and not x.get("error_class")}
                if str(rid) not in verified:raise ValueError("postrace_current_replay_unverified")
                failures={str(x["run_id"]) for x in status["attempts"] if x["state"] in ("ORIGINAL_REOPEN_FAILED","AUTHENTICATED_REPLAY_FAILED")}
                complete=history.get("prior_artifact_index_complete") is True and failures<=verified
                # An earlier candidate cannot hide a missing latest revision.
                history={**history,"prior_artifact_index_complete":complete}
                combined=include(copy.deepcopy(baseline),history,roster=roster,starts=starts)
                if combined.get("day")!=day or combined.get("schema")!=baseline.get("schema") or set(combined.get("races",{}))!=set(RACES):
                    raise ValueError("postrace_combined_identity")
                status.update(state="HISTORY_REPLAYED" if complete else "HISTORY_REPLAYED_INCOMPLETE",
                    current_archive_run_id=rid,history_index_complete=complete,
                    recovered_prior_failed_runs=sorted(int(n) for n in failures&verified),
                    history_evidence=[{"run_id":x.get("run_id"),"recomputed_races":x.get("recomputed_races"),
                        "explicit_final_matches":x.get("explicit_final_matches"),"error_class":x.get("error_class")} for x in evidence if isinstance(x,dict)])
                # The new reader returns independently rechecked result and
                # individual payout observations even without a full-market chain.
                items=history.get("item_chains")
                if isinstance(items,dict) and items.get("schema")=="kyoto_postrace_item_chains.v1" and items.get("day")==day and set(items.get("races",{}))==set(RACES) and items.get("settlement_authorized") is False:
                    status["item_chains"]=items
                if not complete:
                    # Preserve observed revision status from the pinned
                    # reader, but the existing final-history condition must
                    # remain false in the coverage object as well.
                    combined["postrace_history_index_complete"]=False
                return combined,status
            except Exception as exc:
                row.update(state="AUTHENTICATED_REPLAY_FAILED",error_class=type(exc).__name__)
                status.update(state="POSTRACE_REPLAY_FAILED_DAYTIME_RETAINED",current_archive_run_id=rid,error_class=type(exc).__name__)
                # A bad authenticated candidate must not veto an older one.
                continue
    if not any(x.get("state")=="AUTHENTICATED_REPLAY_FAILED" for x in status["attempts"]):
        status["state"]="ALL_POSTRACE_ORIGINAL_REOPENS_FAILED_DAYTIME_RETAINED"
    return baseline,status

def write_daytime_checkpoint(day,out,coverage,allowed,sp_allowed,sp_roster_slots):
    # Public output contains only independently counted cells and hashes,
    # never decrypted names, odds or other source values.
    observed=coverage_gaps(day,coverage,allowed,allowed_sp_market_run_ids=sp_allowed,verified_sp_roster_slots=sp_roster_slots)
    doc={"schema":"kyoto_daytime_coverage_checkpoint.v1","day":day,
         "review_run_id":os.environ.get("GITHUB_RUN_ID"),"coverage":observed,
         "postrace_evaluated":False,"full_acquisition_certified":False}
    raw=canon(doc)
    (out/"daytime_coverage_checkpoint.json").write_bytes(raw+b"\n")
    (out/"daytime_coverage_checkpoint.sha256").write_text(digest(raw)+"\n",encoding="ascii")
    return observed

def review(day,now,out,*,use_checkpoint=False):
    doc=load_checkpoint(day,out) if use_checkpoint else write_checkpoint(day,now,out)
    metadata,errors=doc["workflows"],doc["errors"]
    now=stamp(doc["observed_utc"])
    out=Path(out)
    report={"schema":"kyoto_weekend_closure_review.v1","day":day,"observed_utc":now.isoformat(),"workflow_index_errors":errors,"workflows":metadata,
       "new_source_http_requests":0,"full_acquisition_certified":False,"all_risks_closed":False}
    report["continuity_obligations"]=continuity_worklist(day,metadata)
    sp_attempted=False
    sp_allowed=[]
    sp_roster_slots=[]
    daytime_checkpoint=None
    # Reuse production's authenticated PC/auxiliary/market/result replay, not
    # unverified handoff totals. Same-day correction chain is reopened.
    try:
        from diagnostics.kyoto_impl30_postrace_runtime import recover_inputs
        key=os.environ["ARCHIVE_KEY"]
        roster,starts,_,proof=recover_inputs(day,REPO,key,include_coverage=True,allow_missing_seed=True,return_coverage_slots=True)
        report["roster_verified_races"]=[n for n in range(1,13) if roster.get(n) and starts.get(n)]
        report["input_replay_errors"]={k:proof[k] for k in ("rejected_runs","conflicting_races","day_source_coverage_error") if k in proof}
        coverage=proof["day_source_coverage"]
        if day=="20261129":
            # Reopen each SP archive once with exact authenticated PC context.
            # Failure of supplemental replay must not erase existing PC/aux data.
            try:
                from diagnostics.kyoto_impl39_sp_market_union import context
                from diagnostics.kyoto_impl30_day_coverage import combine
                verified_slots=proof["authenticated_coverage_slots"]
                sp_attempted=True
                sp=review_sp(day,metadata["two-source-production-observer.yml"],sp_context=context(verified_slots,day))
                report["independent_sp_source_coverage"]=sp
                market_slots=sp["verified_market_slots"]
                merged=combine(day,verified_slots,sp_slots=market_slots)
                for k in ("authenticated_pc_slots","authenticated_auxiliary_slots","auxiliary_errors","slot_errors"):
                    merged[k]=coverage[k]
                coverage=merged
                sp_allowed=[int(s["run_id"]) for s in market_slots]
                sp_roster_slots=market_slots
                report["sp_market_replay"]={"authenticated_run_ids":sp_allowed,"source_http_requests":0}
                report["independent_sp_only_roster_races"]=[int(n) for n,r in coverage["races"].items() if r.get("roster_source_channel")=="SP"]
            except Exception as exc:report["independent_sp_market_replay_error"]=type(exc).__name__
        if day=="20261129" and sp_roster_slots:
            try:
                conflicts=set(proof.get("conflicting_races",[]))|set(proof.get("auxiliary_fallback",{}).get("conflicting_races",[]))
                roster,starts,bridge=bridge_sp_named_rosters(day,coverage,sp_roster_slots,roster,starts,key,conflicts)
                report["sp_named_roster_bridge"]=bridge
                report["roster_verified_races"]=[n for n in range(1,13) if roster.get(n) and starts.get(n)]
            except Exception as exc:report["sp_named_roster_bridge_error"]=type(exc).__name__
        allowed={r["id"] for filename,lane in (("two-source-production-observer.yml","pc"),("auxiliary-refresh.yml","auxiliary"),("postrace-evidence.yml","postrace")) for r in metadata[filename]["runs"] if r.get("artifacts",{}).get(lane,{}).get("state")=="PRESENT"}
        # Save verified daytime cells before opening the independent evening
        # chain. The always-upload step preserves this even on process error.
        try:
            daytime=copy.deepcopy(coverage)
            daytime["postrace_history_index_complete"]=False
            daytime_checkpoint=write_daytime_checkpoint(day,out,daytime,allowed,sp_allowed,sp_roster_slots)
        except Exception as exc:report["daytime_coverage_checkpoint_error"]=type(exc).__name__
        try:
            coverage,postrace_status=replay_postrace_isolated(day,metadata["postrace-evidence.yml"],coverage,roster,starts,key)
            report["postrace_isolated_replay"]=postrace_status
            report["postrace_history_index_complete"]=postrace_status["history_index_complete"]
        except Exception as exc:
            # A failure even before the isolated replayer runs must not
            # clear unrelated verified daytime rows or grant stale finality.
            coverage["postrace_history_index_complete"]=False
            report["postrace_isolated_replay"]={"state":"POSTRACE_REPLAY_UNAVAILABLE_DAYTIME_RETAINED","error_class":type(exc).__name__,"history_index_complete":False,"daytime_evidence_preserved":True,"new_source_http_requests":0}
        # Workout replay is independently authenticated, linked to the same
        # roster, and never allowed to erase other source evidence on failure.
        wr=None;workout_allowed=[]
        try:
            workout_allowed=[r["id"] for r in metadata["workout-source.yml"]["runs"] if r.get("artifacts",{}).get("workout",{}).get("state")=="PRESENT"]
            wr=review_workouts(day,metadata,coverage,roster,starts,key,os.environ["KYOTO_WORKOUT_READER"])
            report["workout_day_replay"]=wr
        except Exception as exc:report["workout_day_replay_error"]=type(exc).__name__
        cr=None
        try:
            cr=review_cancellations(day,metadata,coverage,key)
            report["cancellation_review"]=cr
        except Exception as exc:report["cancellation_review_error"]=type(exc).__name__
        report["coverage"]=coverage_gaps(day,coverage,allowed,wr,workout_allowed,cr,allowed_sp_market_run_ids=sp_allowed,verified_sp_roster_slots=sp_roster_slots)
        if day in DAYS:
            try:
                merged,track_ledger=apply_meeting_track(day,report["coverage"],coverage,proof["authenticated_coverage_slots"],sp_roster_slots,allowed=allowed,allowed_sp=sp_allowed)
                report["coverage"]=merged
                report["meeting_track_union"]=track_ledger
                (out/"meeting_track_ledger.json").write_bytes(canon(track_ledger)+b"\n")
            except Exception as exc:report["meeting_track_union_error"]=type(exc).__name__
        if day=="20261129":
            try:
                merged,weight_ledger=apply_sp_weights(report["coverage"],coverage,sp_roster_slots,sp_allowed,day)
                report["coverage"]=merged
                report["sp_weight_union"]=weight_ledger
            except Exception as exc:report["sp_weight_union_error"]=type(exc).__name__
        try:
            sale_replay=replay_reports(day,now,key)
            report["official_market_sale_replay"]=sale_replay
            adjusted,applicability=apply_market_applicability(report["coverage"],coverage,sale_replay,day,
                postrace_items=report.get("postrace_isolated_replay",{}).get("item_chains"))
            report["coverage"]=adjusted
            report["market_applicability"]=applicability
        except Exception as exc:report["market_applicability_error"]=type(exc).__name__
        try:
            report["independent_cushion_day_replay"]=review_cushion(day,metadata["cushion-source.yml"],coverage,key,os.environ["KYOTO_CUSHION_READER"])
        except Exception as exc:report["independent_cushion_day_replay_error"]=type(exc).__name__
        if day=="20261129":
            try:
                moisture=review_moisture(day,coverage,key,os.environ["KYOTO_MOISTURE_READER"])
                merged,added=apply_moisture(report["coverage"],moisture)
                moisture["added_prestart_by_field"]=added
                report["independent_moisture_day_replay"]=moisture
                report["coverage"]=merged
                (out/"moisture_day_ledger.json").write_bytes(canon(moisture)+b"\n")
            except Exception as exc:report["independent_moisture_day_replay_error"]=type(exc).__name__
        # Domain semantics are an independent overlay, never an acquisition gate.
        try:
            observed=review_weight_meaning(day,metadata,report["coverage"],coverage,roster,key)
            conflicts={(x["race"],str(x["horse"])) for x in report.get("sp_weight_union",{}).get("conflicts",[]) if x["family"]=="body_weight_change_kg"}
            revised,ledger=apply_first_starts(report["coverage"],observed["proofs"],day,allowed|set(sp_allowed),coverage,conflicts)
            ledger["replay_errors"]=observed["errors"]
            report["coverage"]=revised
            report["semantic_weight_replay"]=ledger
        except Exception as exc:report["semantic_weight_replay_error"]=type(exc).__name__
    except Exception as exc:
        report["coverage_replay_error"]=type(exc).__name__
        if daytime_checkpoint is not None:
            report["coverage"]=daytime_checkpoint
            report["coverage_state"]="DAYTIME_CHECKPOINT_RECOVERED_NOT_COMPLETE"
        else:
            report["coverage"]={"counts":{},"races":[{"race":n,"state":"NOT_EVALUATED","missing":[{"family":"day_coverage_unavailable"}],"unknown_horse_families":list(HORSE)} for n in range(1,13)],"all_reviewed_cells_present":False,"full_acquisition_certified":False}
    if not sp_attempted:
        try:report["independent_sp_source_coverage"]=review_sp(day,metadata["two-source-production-observer.yml"])
        except Exception as exc:report["independent_sp_source_coverage_error"]=type(exc).__name__
    try:
        register=Path(os.environ.get("KYOTO_FIXED_RISK_REGISTER","docs/diagnostics/KYOTO_REVERSE_FMEA_GAP_REGISTER_20261116.json"))
        report["fixed_risks"]=worklist(report,register.read_bytes())
        (out/"fixed_risk_worklist.json").write_bytes(canon(report["fixed_risks"])+b"\n")
    except Exception as exc:report["fixed_risk_worklist_error"]=type(exc).__name__
    try:
        semantics=semantic_summary(report["coverage"])
        report["semantic_data"]=semantics
        (out/"semantic_data_ledger.json").write_bytes(canon({"summary":semantics,"weight_replay":report.get("semantic_weight_replay",{})})+b"\n")
    except Exception as exc:report["semantic_data_error"]=type(exc).__name__
    # Preserve original observations independently of strict finality.
    try:
        observed=postrace_observation_ledger(report)
        report["postrace_observation_ledger"]=observed
        (out/"postrace_observation_ledger.json").write_bytes(canon(observed)+b"\n")
    except Exception as exc:report["postrace_observation_ledger_error"]=type(exc).__name__
    # Generate only from the independently evaluated day union, not receipt
    # flags or the number of completed diagnostic jobs.
    try:
        items=item_repair_worklist(report)
        (out/"day_item_repair_worklist.json").write_bytes(canon(items)+b"\n")
        report["day_item_repair_worklist"]={"sha256":digest(canon(items)),"repair_rows":len(items["repair_rows"]),
            "unknown_denominator_rows":len(items["unknown_denominator_rows"]),"not_due_rows":len(items["not_due_rows"]),
            "verified_bound_cells":len(items["verified_bound_cells"]),"root_causes_closed":0,
            "isolated_cell_conflicts":len(items["cell_conflicts"]),"invalid_cell_claims":len(items["invalid_cell_claims"]),
            "invalid_race_rows":len(items["invalid_race_rows"])}
    except Exception as exc:report["day_item_repair_worklist_error"]=type(exc).__name__
    report["release_state"]="REPAIR_REQUIRED_OR_INDEPENDENT_CERTIFICATION_PENDING"
    out=Path(out);out.mkdir(parents=True,exist_ok=True)
    raw=canon(report);(out/"review.json").write_bytes(raw+b"\n")
    summary=[f"<!-- kyoto-day-review:{day}:{digest(raw)} -->",f"## {day} 全工程・実データ独立点検",f"Evidence SHA256: {digest(raw)}","取得成否と原因閉鎖を区別。元の取得器には変更を加えない。"]
    for name,v in metadata.items():
        missing=[s for s in v["native_slots"] if s["state"] not in ("NOT_DUE","NATIVE_RUN_COMPLETED")]
        gaps=[(r["id"],k,a["state"]) for r in v["runs"] for k,a in r.get("artifacts",{}).items() if a["state"] not in ("PRESENT",SKIPPED)]
        skips=[(r["id"],k,a["job_id"]) for r in v["runs"] for k,a in r.get("artifacts",{}).items() if a["state"]==SKIPPED]
        summary.append(f"- {name}: index={v['index_complete']}, runs={len(v['runs'])}, historical native gaps (not external launch credit)={[(s['cron'],s['state']) for s in missing]}, external dispatch observations={[(s['due_utc'],s['state'],s['run_ids']) for s in v.get('external_dispatch_slots',[])]}, artifact gaps={gaps}, skipped producer jobs (reason unverified)={skips}")
    summary.extend(continuity_summary(report["continuity_obligations"]))
    if "sp_market_replay" in report:summary.append("- SP市場原本の独立照合: "+str(report["sp_market_replay"]))
    if "sp_named_roster_bridge" in report:summary.append("- SP原本から調教・結果再解析へ名簿接続: "+str(report["sp_named_roster_bridge"]))
    if "sp_named_roster_bridge_error" in report:summary.append("- SP名簿接続未完: "+report["sp_named_roster_bridge_error"])
    if "independent_sp_market_replay_error" in report:summary.append("- SP市場照合未完: "+report["independent_sp_market_replay_error"])
    if "postrace_isolated_replay" in report:
        p=report["postrace_isolated_replay"]
        items=p.get("item_chains")
        if items is not None:
            summary.append("- 夜間項目別原本照合（確定認定とは別）: "+str({f:{state:sum(r.get(f,{}).get("state")==state for r in items["races"].values()) for state in ("VERIFIED_OBSERVATION_CHAIN","LATER_EVIDENCE_UNRESOLVED","CONFLICT","UNESTABLISHED")} for f in ("official_result","quinella_payout","bracket_quinella_payout")}))
        summary.append(f"- 結果・払戻の独立復旧: {p['state']} / 履歴完全性={p['history_index_complete']} / archive試行={p.get('attempts',[])} / 昼間証拠を維持")
    if "postrace_observation_ledger" in report:
        summary.append("- 夜間観測取得（厳格な確定認定と別）: "+str(report["postrace_observation_ledger"]["counts"])+" / postrace_observation_ledger.json")
    elif "postrace_observation_ledger_error" in report:
        summary.append("- 夜間観測台帳未完: "+report["postrace_observation_ledger_error"])
    if daytime_checkpoint is not None:summary.append("- 昼間の独立取得証拠をdaytime_coverage_checkpoint.jsonとSHA256へ保存済み。夜間完全取得の認定ではない。")
    if "coverage_replay_error" in report:summary.append("- 原本再検証未完: "+report["coverage_replay_error"])
    if "workout_day_replay" in report:
        w=report["workout_day_replay"]
        summary.append(f"- 調教原本独立再解析: archives={len(w['examined_archive_run_ids'])}, authenticated_snapshots={w['authenticated_snapshots']}, records={sum(x['canonical_records'] for x in w['races'].values())}, index_complete={w['archive_index_complete']}; source evidence only, no model promotion.")
    elif "workout_day_replay_error" in report:summary.append("- 調教原本独立再解析未完: "+report["workout_day_replay_error"])
    if "independent_sp_source_coverage" in report:
        s=report["independent_sp_source_coverage"]
        summary.append(f"- SP独立構造証拠: audited_runs={s['audited_sp_runs']}, native={s['scheduled']['structural_roster_races']}/12, dispatch={s['manual']['structural_roster_races']}/12; separate ledger, no PC/prestart/market credit.")
    elif "independent_sp_source_coverage_error" in report:summary.append("- SP独立証拠未完: "+report["independent_sp_source_coverage_error"])
    if "independent_cushion_day_replay" in report:
        c=report["independent_cushion_day_replay"]
        summary.append(f"- クッション値独立原本: authenticated={len(c['authenticated_observations'])}, prestart={c['prestart_verified_races']}/12, replay_errors={len(c['replay_errors'])}; separate ledger, no full acquisition credit.")
    elif "independent_cushion_day_replay_error" in report:summary.append("- クッション値独立照合未完: "+report["independent_cushion_day_replay_error"])
    if "independent_moisture_day_replay" in report:
        m=report["independent_moisture_day_replay"]
        summary.append(f"- 含水率独立原本: historical_fields={m['historical_field_count']}/4 / 発走前追加={m['added_prestart_by_field']} / 原本={len(m['authenticated_sources'])} / errors={len(m['replay_errors'])+len(m['source_errors'])}。測定と取得時点を区別。")
    elif "independent_moisture_day_replay_error" in report:summary.append("- 含水率独立照合未完: "+report["independent_moisture_day_replay_error"])
    if "cancellation_review" in report:
        c=report["cancellation_review"]
        summary.append(f"- 取消馬独立照合: races={len(c['races'])}, replay_errors={len(c['errors'])}; 馬体重・増減のみ対象外（登録馬・他項目の分母は維持）。")
    if "coverage" in report:
        if report["coverage"].get("weight_not_applicable_counts"):summary.append("- 取消馬の対象外項目: "+str(report["coverage"]["weight_not_applicable_counts"]))
        for f,t in report["coverage"]["counts"].items():summary.append(f"- {f}: {t['verified']}/{t['expected']} (unknown denominator races={t['unknown_denominator_races']})")
        for r in report["coverage"]["races"]:
            families=sorted({m["family"] for m in r["missing"]})
            if families or r.get("unknown_horse_families"):summary.append(f"- R{r['race']:02d}: {r['state']}: {', '.join(families)}")
    else:summary.append("- 原本再検証未完: "+report.get("coverage_replay_error","UNKNOWN"))
    if "semantic_data" in report:
        summary.append("- 意味別充足（固定観測分母・実値・根拠付き非適用・未解決を分離）: "+str(report["semantic_data"]["families"].get("body_weight_change_kg",{})))
        summary.append("- 意味状態の共通台帳: semantic_data_ledger.json。数値認定は増やさない。")
    if "semantic_weight_replay_error" in report:summary.append("- 意味状態照合未完: "+report["semantic_weight_replay_error"])
    if "sp_weight_union" in report:
        v=report["sp_weight_union"]
        summary.append(f"- SP当日馬体重の項目別補完: {v['added_by_field']} / 矛盾={len(v['conflicts'])} / 新規通信0")
    elif "sp_weight_union_error" in report:summary.append("- SP重量照合未完: "+report["sp_weight_union_error"])
    if "market_applicability" in report:
        a=report["market_applicability"]
        summary.append(f"- 公式成績表の非発売証拠: {report['official_market_sale_replay']['state']} / 対象外R={a['non_sale_races']} / 矛盾R={a['conflict_races']} / 発走前オッズ追加認定0")
    elif "market_applicability_error" in report:summary.append("- 公式非発売照合未完: "+report["market_applicability_error"])
    if "fixed_risks" in report:
        summary.append(f"- 固定25リスク（当該履歴レビューの証拠範囲）: 根拠・実行ID・必要証拠をfixed_risk_worklist.jsonへ収録。独立解消認定{report['fixed_risks']['independently_closed']}/25。現在の取得器改修進捗は別途fixed_progress.json参照。")
    else:summary.append("- 固定リスク照合失敗: "+report.get("fixed_risk_worklist_error","UNKNOWN"))
    for name,v in metadata.items():
        for a in v.get("metadata_recovery",[]):
            if any(x["state"]!="COMPLETE" for x in a["attempts"]):summary.append(f"- 自動メタデータ復旧: {name} {a}")
    if "day_item_repair_worklist" in report:
        summary.append("- 日次統合後の項目別修復候補: "+str(report["day_item_repair_worklist"])+" / day_item_repair_worklist.json（未立証、分母不明、未到来を分離）")
    elif "day_item_repair_worklist_error" in report:
        summary.append("- 項目別修復候補台帳の生成未完: "+report["day_item_repair_worklist_error"])
    summary.append("次回前に欠落原本・実行IDから原因再現、同根探索、隔離修正、反例試験、本番SHA照合を行う。独立証明のない欠落を完了扱いしない。")
    (out/"summary.md").write_text("\n".join(summary)+"\n",encoding="utf8")
    print("CLOSURE_REVIEW",json.dumps({"day":day,"index_errors":errors,"source_runs":sum(len(x["runs"]) for x in metadata.values()),"native_slots":sum(len(x["native_slots"]) for x in metadata.values()),"coverage_counts":report.get("coverage",{}).get("counts",{}),"coverage_replay_error":report.get("coverage_replay_error"),"fixed_risk_rows":len(report.get("fixed_risks",{}).get("rows",[])),"fixed_risk_worklist_error":report.get("fixed_risk_worklist_error"),"full_acquisition_certified":False},sort_keys=True))
def main():
    p=argparse.ArgumentParser();p.add_argument("--day",choices=DAYS,required=True);p.add_argument("--out",required=True)
    mode=p.add_mutually_exclusive_group();mode.add_argument("--metadata-only",action="store_true");mode.add_argument("--use-checkpoint",action="store_true");a=p.parse_args()
    if os.environ.get("GITHUB_REPOSITORY")!=REPO:raise ValueError("repo_identity")
    if a.metadata_only:write_checkpoint(a.day,datetime.now(timezone.utc),a.out)
    else:review(a.day,datetime.now(timezone.utc),a.out,use_checkpoint=a.use_checkpoint)
if __name__=="__main__":main()
