"""Read-only incident evidence and reproducible repair worklist, not a success tally.

Trusted checkout only. Source archives are authenticated by the existing reader.
No original plaintext, credentials, URL, token or arbitrary exception text is
published. Receipt observations do not certify JRA provenance or model readiness.
"""
import argparse, hashlib, importlib.util, json, os, re, subprocess, tempfile, sys
from pathlib import Path
from datetime import datetime, timezone, timedelta
from html.parser import HTMLParser
from urllib.parse import urljoin,urlsplit
from diagnostics.kyoto_job_artifact_state import classify_artifact, exact_job, SKIPPED

REPO="papaneko-ai/kyoto-keiba-ai"
DAYS=("20261128","20261129")
PATH_PREFIX=".github/workflows/kyoto-20261128-29-"
KINDS={"two-source-production-observer.yml":("pc","sp"),
       "auxiliary-refresh.yml":("auxiliary",),"postrace-evidence.yml":("postrace",),
       "workout-source.yml":("workout",),"cushion-source.yml":("cushion",)}
READER_SHA="c289c5ec4e6ad322a7e08acf173da3352ed23dba"
CUSHION_SHA="47cd7f9e881aa989b9f932373cfaf5278dea223a"
ITEM_READER_SHA="40b2b89db9cb86b2ca940d45a4542ca6cc1eeeb5"
SAFE_KEYS={"state","status","error","error_class","error_code","failure_class","failure_reason","reason","message",
           "sp_market_state","transport_stop_reason","racecard_error_class","track_error_class","http_status","observed_field_values",
           "results_meeting_state","payout_meeting_state","candidate_count","racecard_fetched",
           "network_requests_started","http_requests_started","verified_races","expected_horses",
           "profile_verified_count","g03_verified_races","g04_verified_profiles","g05_bound_races",
           "g06_paired_market_races_locally_verified","official_horses","covered_horses","records",
           "source_requests","request_count","race","horse_number","profile_verified","complete",
           "all_profiles_parsed","request_method"}
REPAIR={
 "PC_ENTRY":("REPLAY_SAVED_SELECTION_OR_HTTP_BOUNDARY","FIX_OBSERVED_PUBLIC_NAVIGATION","TEST_ACTUAL_FORM_AND_REFUSAL_BOUNDARY"),
 "PC_MEETING":("REPLAY_EXACT_SELECTION_HTML","FIX_OBSERVED_MEETING_ACTION","TEST_DAY_AND_MEETING_IDENTITY"),
 "G03":("REPLAY_SAME_RACE_SAVED_HTML_AND_ROSTER","FIX_LINK_OR_ROSTER_PARSER","TEST_12_RACES_AND_CANCELLED_RUNNERS"),
 "G04":("REPLAY_EXACT_PROFILE_LINK_AND_SAVED_PROFILE","FIX_NAVIGATION_OR_PRIOR_FORM_PARSE","TEST_PER_HORSE_ID_TIME_AND_MISSING"),
 "G05":("REPLAY_CARD_AND_TRACK_MEASUREMENT","FIX_FIELD_IDENTITY_OR_PUBLICATION_TIME","TEST_SAME_DAY_TRACK_AND_UNKNOWN_FIELDS"),
 "G06":("REPLAY_EACH_MARKET_RAW_AND_REGISTERED_ROSTER","FIX_MARKET_NAVIGATION_OR_MATRIX_PARSE","TEST_BOTH_MARKETS_PRESTART_CANCELLATION"),
 "SP_DISCOVERY":("REPLAY_SAVED_SP_NAVIGATION_AND_FORMS","FIX_INDEPENDENT_OBSERVED_ACTION","TEST_ALL_12_LINKS_WITHOUT_PC_TOKEN"),
 "SP_CAPTURE":("REPLAY_PER_RACE_SP_RECEIPT_AND_ORIGINALS","FIX_RACE_OR_MARKET_CAPTURE","TEST_INDEPENDENT_ROSTER_AND_BOTH_MARKETS"),
 "AUXILIARY":("REPLAY_AUXILIARY_RECEIPT_AND_ORIGINALS","FIX_OBSERVED_NAVIGATION_OR_FIELD_PARSE","TEST_TRACK_RESERVE_AND_PARTIAL_SUCCESS"),
 "POSTRACE":("REPLAY_RESULT_PAYOUT_ORIGINALS_AND_MENU","FIX_OBSERVED_POSTRACE_CHAIN_OR_RECONCILIATION","TEST_12_RACES_REFUNDS_TIES_CORRECTIONS"),
 "WORKOUT":("REPLAY_AUTHENTICATED_WORKOUT_AND_ROSTER_JOIN","FIX_MISSING_SOURCE_OR_IDENTITY_MATCH","TEST_PER_HORSE_COVERAGE_AND_CLOCK"),
 "CUSHION":("REPLAY_SAVED_CUSHION_ORIGINAL_AND_HEADING","FIX_DATE_MEASUREMENT_OR_PUBLICATION_PARSE","TEST_SAME_DAY_VALUES_AND_STALE_REJECTION"),
 "ARCHIVE":("CHECK_EXACT_JOB_STEP_AND_ARTIFACT_ID","FIX_SEAL_OR_UPLOAD_OR_RUNNER_FAILURE","TEST_INTERRUPTED_CAPTURE_RECOVERY"),
}
def canonical(x):
    return json.dumps(x,ensure_ascii=True,sort_keys=True,separators=(",",":"),allow_nan=False).encode()
def digest(x):return hashlib.sha256(x).hexdigest()
def label(x):
    if not isinstance(x,str):return "UNKNOWN"
    # Preserve only exact locally defined postrace exception signatures.
    known={"PostraceRejected:missing_or_ambiguous_observed_navigation":"POSTRACE_OBSERVED_NAVIGATION_REJECTED","PostraceRejected:result_meeting_not_available":"POSTRACE_RESULT_MEETING_MISSING","PostraceRejected:independent_registered_roster_missing":"POSTRACE_PRERACE_ROSTER_MISSING"}
    if x in known:return known[x]
    if x=="G05TrackRejected":return x  # exact known local parser class, not arbitrary text
    if re.fullmatch(r"(?:[A-Z][A-Z0-9]*(?:_[A-Z0-9]+)+|[a-z][a-z0-9]*(?:_[a-z0-9]+)+|[A-Za-z]{1,60}(?:Error|Rejected|Exception)|GET|POST|FAILED|STARTED|DEADLINE)",x) and len(x)<=120:
        return x
    m=re.fullmatch(r"HTTP Error ([1-5][0-9]{2})(?::[^\r\n]*)?",x)
    return "HTTP_STATUS_"+m.group(1) if m else "UNCLASSIFIED_TEXT_SHA256_"+digest(x.encode())[:16]
def small(x):
    if type(x) is bool:return x
    if type(x) is int and 0<=x<=1000000:return x
    if isinstance(x,str):return label(x)
    if isinstance(x,list) and len(x)<=12 and all(type(n) is int and 1<=n<=12 for n in x):return x
    return None
def fields(row):
    return {k:small(v) for k,v in sorted(row.items()) if k in SAFE_KEYS and small(v) is not None} if isinstance(row,dict) else {}
def stamp(x):
    try:
        t=datetime.fromisoformat(x.replace("Z","+00:00"))
        if t.utcoffset()==timezone.utc.utcoffset(None):return t.isoformat()
    except (AttributeError,ValueError,TypeError):pass
    return None
def load(root,name):
    p=root/name
    if not p.is_file() or p.is_symlink() or not 0<p.stat().st_size<=1_500_000:return {}
    try:
        d=json.loads(p.read_bytes())
        return d if isinstance(d,dict) else {}
    except (ValueError,OSError):return {}
def inventory(root):
    rows={}
    for p in sorted(root.iterdir()):
        if p.is_file() and not p.is_symlink() and re.fullmatch(r"[A-Za-z0-9_.-]{1,110}",p.name) and p.stat().st_size<=75_000_000:
            rows[p.name]={"sha256":digest(p.read_bytes()),"bytes":p.stat().st_size}
    post=load(root,"source_verification.json")
    for row in post.get("source_rows",[]):
        if isinstance(row,dict) and row.get("filename") in rows and rows[row["filename"]]["sha256"]==row.get("sha256"):
            utc=stamp(row.get("captured_at_utc"))
            if utc:rows[row["filename"]]["receipt_utc"]=utc
    return rows
G05_COURSE_FIELDS=("weather","turf_going","dirt_going","turf_moisture_finish_pct","turf_moisture_turn4_pct","dirt_moisture_finish_pct","dirt_moisture_turn4_pct")
def review_g05_originals(root,day,reader):
    # Exact reader is checked out by the existing production workflow. Keep
    # secret/env data out of the helper and never expose its stdout on errors.
    try:
        reader=Path(reader).resolve()
        actual=subprocess.check_output(["git","rev-parse","HEAD"],cwd=reader,text=True,stderr=subprocess.DEVNULL,timeout=5).strip()
        if actual!=READER_SHA:raise ValueError("reader_revision_mismatch")
        script=Path(__file__).with_name("kyoto_incident_g05_replay.py").resolve()
        env={"PATH":os.environ.get("PATH",""),"PYTHONPATH":str(reader),"PYTHONUTF8":"1","KYOTO_TARGET_DAY":day}
        raw=subprocess.check_output([sys.executable,str(script),str(Path(root).resolve()),day],cwd=reader,env=env,stderr=subprocess.DEVNULL,timeout=30)
        if len(raw)>100000:raise ValueError("replay_output_too_large")
        data=json.loads(raw)
        if data.get("replay_complete") is not True:raise ValueError("replay_incomplete")
        return data
    except Exception:
        return {"replay_complete":False,"error_code":"G05_INDEPENDENT_REPLAY_UNAVAILABLE"}

def review_item_originals(root,day,rid,reader):
    # Separate reader: preserve the original decryption/G05/adaptive evidence
    # path; failures in this new replay cannot invalidate authenticated originals.
    try:
        reader=Path(reader).resolve()
        actual=subprocess.check_output(["git","rev-parse","HEAD"],cwd=reader,text=True,stderr=subprocess.DEVNULL,timeout=5).strip()
        if actual!=ITEM_READER_SHA:raise ValueError("item_reader_revision_mismatch")
        script=Path(__file__).with_name("kyoto_incident_item_replay.py").resolve()
        env={"PATH":os.environ.get("PATH",""),"PYTHONPATH":str(reader),"PYTHONUTF8":"1","KYOTO_TARGET_DAY":day,
             "KYOTO_WEEKEND_HTTP_APPROVED":"NO","KYOTO_POSTRACE_HTTP_APPROVED":"NO"}
        raw=subprocess.check_output([sys.executable,str(script),str(Path(root).resolve()),day,str(rid)],cwd=reader,env=env,stderr=subprocess.DEVNULL,timeout=75)
        if len(raw)>600000:raise ValueError("item_replay_output_too_large")
        data=json.loads(raw)
        if (data.get("schema")!="kyoto_incident_item_replay.v1" or data.get("day")!=day or data.get("run_id")!=rid or data.get("scope")!="ONE_AUTHENTICATED_PC_ARCHIVE_ONLY" or data.get("new_source_http_requests")!=0 or data.get("full_acquisition_certified") is not False or data.get("automatic_code_promotion") is not False):raise ValueError("item_replay_identity")
        return {**data,"reader_sha":actual,"state":"INDEPENDENT_ITEM_REPLAY_COMPLETED"}
    except Exception as exc:
        return {"state":"INDEPENDENT_ITEM_REPLAY_UNAVAILABLE","reader_sha":ITEM_READER_SHA,"error_class":type(exc).__name__,"next_action":"REOPEN_EXACT_AUTHENTICATED_PC_ARCHIVE","full_acquisition_certified":False}

def item_repair_worklist(report):
    # Do not close legacy stage obligations on replay, or mistake one slot
    # for the daily union. Link each unresolved cell to exact source evidence.
    rows=[]
    for lane,meta in sorted(report["lanes"].items()):
        replay=meta.get("independent_item_replay")
        if not replay:continue
        origin={"run_id":report["source_run_id"],"source_head_sha":report["workflow_head_sha"],"lane":lane,"artifact_id":meta.get("artifact_id"),"day":meta.get("target_day"),"reader_sha":replay["reader_sha"]}
        if replay.get("state")!="INDEPENDENT_ITEM_REPLAY_COMPLETED":
            rows.append({**origin,"state":"REPLAY_UNAVAILABLE","next_action":"REOPEN_EXACT_AUTHENTICATED_PC_ARCHIVE","root_cause_proved":False})
            continue
        for c in replay["cells"]:
            if c["state"]=="REPLAY_VERIFIED":continue
            stage=c["stage"];action=REPAIR[stage]
            identity={**origin,"race":c["race"],"family":c["family"],**({"horse":c["horse"]} if "horse" in c else {})}
            rows.append({**identity,"item_id":"ITEM-"+digest(canonical(identity))[:24],"state":"SLOT_CELL_UNESTABLISHED_DAILY_UNION_REQUIRED","root_cause_proved":False,
                         "diagnostic_action":action[0],"repair_direction":action[1],"required_regression":action[2],
                         "next_action":"COMPARE_AUTHENTICATED_DAILY_UNION_THEN_REPLAY_MISSING_CELL",
                         "closure_requires":["DAILY_UNION_GAP_CONFIRMED","EXACT_CAUSE_REPRODUCED","ISOLATED_FIX","NEGATIVE_CASE","DEPLOYMENT_CHECK","NEXT_ACTUAL_CAPTURE"]})
    return rows

def g05_gap_details(lane,receipt,review):
    targets=list(range(1,13)) if lane=="pc" else receipt.get("target_races")
    target_ok=isinstance(targets,list) and all(type(n) is int and 1<=n<=12 for n in targets) and len(targets)==len(set(targets))
    targets=sorted(targets) if target_ok else []
    review=review if isinstance(review,dict) else {}
    replay_ok=review.get("replay_complete") is True
    verified=review.get("verified_races",[])
    rows=review.get("race_rows",{})
    if not isinstance(verified,list) or not isinstance(rows,dict):replay_ok=False;verified=[];rows={}
    verified=sorted({n for n in verified if type(n) is int and 1<=n<=12 and str(n) in rows})
    missing_targets=[n for n in targets if n not in verified]
    course=review.get("course_observed",[])
    if not isinstance(course,list):replay_ok=False;course=[]
    course=[k for k in G05_COURSE_FIELDS if k in course]
    course_missing=[k for k in G05_COURSE_FIELDS if k not in course]
    race_gaps={}
    for n in targets:
        if n not in verified:continue
        row=rows[str(n)]
        if not isinstance(row,dict):race_gaps[str(n)]={"state":"FIELD_REPLAY_UNAVAILABLE"};continue
        active=row.get("active_horses")
        keys=("missing_body_weight_kg","missing_body_weight_change_kg","missing_race_conditions")
        if type(active) is not int or not 1<=active<=18 or any(not isinstance(row.get(k),list) for k in keys):
            race_gaps[str(n)]={"state":"FIELD_REPLAY_UNAVAILABLE"};continue
        if any(row[k] for k in keys):
            race_gaps[str(n)]={k:row[k] for k in keys if row[k]}
    # No unverified/empty target list can silently turn partial acquisition
    # into success. This is a gap diagnostic, not a claim of provider failure.
    complete=bool(replay_ok and target_ok and targets and not missing_targets and not course_missing and not race_gaps)
    return complete,{"replay_complete":replay_ok,"target_inventory_known":bool(target_ok and targets),
                    "target_races":targets,"independently_verified_races":verified,"missing_target_races":missing_targets,
                    "course_observed_fields":course,"course_missing_fields":course_missing,
                    "race_field_gaps":race_gaps,"missingness_is_not_root_cause_proof":True}

# Receipt signatures are evidence of the producer's direct failure only.
# They never substitute for original reparse, repair, or deployment proof.
POSTRACE_GAP_ACTIONS={
    "POSTRACE_PRERACE_ROSTER_MISSING":("REOPEN_AUTHENTICATED_PRERACE_PC_AUX_SP_ROSTERS","RECOVER_MISSING_INDEPENDENT_PRERACE_ROSTER","TEST_PRESTART_ROSTER_AND_NO_POSTSTART_PROMOTION"),
    "POSTRACE_REFUND_LAYOUT_UNVERIFIED":("REPLAY_EXACT_RESULT_AND_PAYOUT_REFUND_FIELDS","FIX_OBSERVED_REFUND_LAYOUT_WITH_PAIR_CONSTRAINTS","TEST_REFUND_LAYOUT_AND_WRONG_PAIRS"),
    "POSTRACE_EXPLICIT_FINALITY_UNPROVEN":("REOPEN_TWO_OFFICIAL_PAGES_FOR_FINALITY","PRESERVE_PUBLICATION_SEPARATE_FROM_EXPLICIT_FINALITY","TEST_PUBLICATION_FINALITY_AND_SETTLEMENT_SEPARATION"),
}
def postrace_reconciliation_groups(receipt):
    """Group every non-final race by exact local producer signature.
    Caller must first establish all result and payout originals are present.
    No arbitrary receipt string is treated as a verified cause.
    """
    groups={}
    races=receipt.get("races")
    if not isinstance(races,dict):return {"UNKNOWN":list(range(1,13))}
    for n in range(1,13):
        row=races.get(str(n))
        row=row if isinstance(row,dict) else {}
        rec=row.get("independent_reconciliation")
        rec=rec if isinstance(rec,dict) else {}
        if rec.get("state")=="DUAL_PAGE_EXPLICIT_FINAL":continue
        code="UNKNOWN"
        if (row.get("state")=="RESULT_SOURCE_OR_PARSE_FAILED"
            and row.get("reason")=="PostraceRejected:independent_registered_roster_missing" and not rec):
            code="POSTRACE_PRERACE_ROSTER_MISSING"
        elif rec.get("state")=="RECONCILIATION_PENDING" and rec.get("reason")=="official_refund_layout_unverified":
            code="POSTRACE_REFUND_LAYOUT_UNVERIFIED"
        elif rec.get("state")=="DUAL_PAGE_MATCH_FINALITY_UNPROVEN":
            code="POSTRACE_EXPLICIT_FINALITY_UNPROVEN"
        groups.setdefault(code,[]).append(n)
    return dict(sorted(groups.items()))

def inspect_source(root,day,lane,field_review=None):
    root=Path(root);files=inventory(root);receipt=load(root,"receipt.json")
    if receipt.get("day")!=day:raise ValueError("receipt_day_mismatch")
    stages=[];incidents=[]
    def stage(name,observed,detail=None,code=None,blocked=None,evidence=()):
        detail=detail or {};ev=[n for n in evidence if n in files]
        state="OBSERVED_NOT_CERTIFIED" if observed else "BLOCKED_BY_UPSTREAM" if blocked else "GAP_REQUIRES_DIAGNOSIS"
        row={"stage":name,"state":state,"observations":detail,"evidence_files":ev}
        stages.append(row)
        if not observed:
            signature={"stage":name,"code":code or "UNKNOWN","blocked_by":blocked}
            checks=REPAIR[name]
            incidents.append({**signature,"signature_sha256":digest(canonical(signature)),
                "cause_status":"DIRECT_FAILURE_SIGNATURE_OBSERVED" if code and code!="UNKNOWN" and not code.startswith("UNCLASSIFIED_TEXT_SHA256_") else "ROOT_CAUSE_NOT_YET_PROVED",
                "root_cause_closed":False,"diagnostic_action":checks[0],"repair_direction":checks[1],
                "required_regression":checks[2],"evidence_files":ev,
                "closure_requires":["REPRODUCE_FROM_EXACT_EVIDENCE","ISOLATED_PATCH","REGRESSION_PASS","INDEPENDENT_DEPLOYMENT_RECHECK"],
                "blocked_by":blocked})
    def rows(doc):
        rr=doc.get("races",{})
        if isinstance(rr,dict):return {str(n):fields(rr.get(str(n),{})) for n in range(1,13)}
        if isinstance(rr,list):return {str(r["race"]):fields(r) for r in rr if isinstance(r,dict) and type(r.get("race")) is int and 1<=r["race"]<=12}
        return {}
    def code(d):
        for k in ("error_code","error_class","failure_reason","reason","error"):
            if isinstance(d.get(k),str):return label(d[k])
        return None
    if receipt.get("schema")=="kyoto_archive_salvage.v1":
        saved=receipt.get("saved_originals")
        rejected=receipt.get("rejected_members")
        valid=isinstance(saved,dict) and bool(saved) and set(saved)==set(files)-{"receipt.json"} and all(isinstance(v,dict) and files[n].get("sha256")==v.get("sha256") and files[n].get("bytes")==v.get("bytes") for n,v in saved.items())
        valid=valid and isinstance(rejected,list) and len(rejected)<=900 and all(isinstance(v,dict) and re.fullmatch(r"[0-9a-f]{64}",v.get("path_sha256","")) and v.get("reason") in {"NONREGULAR","UNRECOGNIZED","SYMLINK","UNSAFE_G06_MEMBER","UNKNOWN_STAGE","UNRECOGNIZED_DISCOVERY","COLLISION","UNREADABLE_OR_OVERSIZE","INVALID_G06_BUNDLE","G06_DUPLICATE_STAGE","UNREADABLE_G06_MEMBER","G06_BUNDLE_UNVERIFIED"} for v in rejected)
        stage("ARCHIVE",False,{"roundtrip_receipt_matches_originals":bool(valid),"saved_member_count":len(saved) if isinstance(saved,dict) else None,"rejected_members":rejected if valid else [],"source_credit":False},code="STRICT_ARCHIVE_REJECTED_PARTIAL_RECOVERY" if valid else "SALVAGE_RECEIPT_MISMATCH",evidence=tuple(files))
    if lane=="pc":
        selection="official_selection.html" in files
        meeting="official_meeting.html" in files
        stage("PC_ENTRY",selection,fields(receipt),code(receipt) if not selection else None,
              evidence=("receipt.json","observer_partial_receipt.json","official_pc_navigation_home.html","official_selection.html"))
        stage("PC_MEETING",meeting,fields(receipt),code(receipt) if selection and not meeting else None,
              blocked="PC_ENTRY" if not selection else None,evidence=("receipt.json","official_selection.html","official_meeting.html"))
        g03=load(root,"g03_receipt.json");r03=rows(g03)
        good03=[n for n,r in r03.items() if r.get("state") in ("ROSTER_AND_START_VERIFIED_OFFLINE","ROSTER_START_VERIFIED_OFFLINE") and f"g03_official_racecard_{int(n):02d}.html" in files]
        stage("G03",len(good03)==12,{"verified_claims":good03,"race_states":r03},blocked="PC_MEETING" if not meeting else None,evidence=("g03_receipt.json","g03_official_meeting.html"))
        g04=load(root,"g04_receipt.json");missing=[]
        for r in g04.get("profiles",[]):
            if isinstance(r,dict) and r.get("profile_verified") is not True:missing.append(fields(r))
        stage("G04",g04.get("all_profiles_parsed") is True and len(good03)==12 and not missing,{"counts":fields(g04),"missing_profiles":missing[:216]},blocked="G03" if not good03 else None,evidence=("g04_receipt.json",))
        g05=load(root,"g05_receipt.json");track=load(root,"g05_track_receipt.json")
        g05_ok,gaps=g05_gap_details("pc",receipt,field_review)
        stage("G05",g05_ok,{"conditions":fields(g05),"track":fields(track),"track_independent_of_g03":True,
              "track_original_bound_observation":bool(gaps["course_observed_fields"]),"field_review":gaps},
              code(track) or (None if g05_ok else "G05_SOURCE_FIELD_GAPS" if gaps["replay_complete"] else "G05_INDEPENDENT_REPLAY_UNAVAILABLE"),
              evidence=("g05_receipt.json","g05_track_receipt.json","g05_official_kyoto_track.html","g03_receipt.json"))
        c11=load(root,"c11_per_family_source_proof.json");market={}
        for n,v in c11.get("races",{}).items():
            if str(n) in {str(k) for k in range(1,13)} and isinstance(v,dict):market[str(n)]=fields(v.get("g06",{}))
        stage("G06",c11.get("g06_paired_market_races_locally_verified")==12 and "g06_source_bundle.tar.gz" in files,{"counts":fields(c11),"race_states":market},blocked="G03" if not good03 else None,evidence=("c11_per_family_source_proof.json","g06_source_bundle.tar.gz"))
    elif lane=="sp":
        d=load(root,"sp_discovery_receipt.json")
        candidates=d.get("per_race_observed_navigation_candidates",{})
        counts={str(n):small(candidates.get(str(n),{}).get("candidate_count")) for n in range(1,13)} if isinstance(candidates,dict) else {}
        attempts=[fields(x) for x in d.get("attempts",[]) if isinstance(x,dict)][:12]
        signature=None;post_entry=False
        if counts and all(v==0 for v in counts.values()):
            from bs4 import BeautifulSoup
            for n in files:
                if re.fullmatch(r"official_sp_discovery_[1-6]\.html",n):
                    soup=BeautifulSoup((root/n).read_bytes(),"html.parser")
                    for a in soup.select("a[onclick]"):
                        if re.fullmatch(r"\s*(?:return\s+)?doAction\(\s*['\"]/JRADB/accessD\.html['\"]\s*,\s*['\"]sw01dli00/[A-Za-z0-9]{2}['\"]\s*\)\s*;?\s*",a["onclick"]) and "出馬表" in a.get_text():
                            post_entry=True
            if post_entry and not any(a.get("request_method")=="POST" for a in attempts):
                signature="OBSERVED_POST_ENTRY_NO_POST_ATTEMPT"
        stage("SP_DISCOVERY",len(counts)==12 and all(v==1 for v in counts.values()),{"candidate_counts":counts,"attempts":attempts,"observed_post_entry":post_entry},signature or code(d),evidence=("sp_discovery_receipt.json",)+tuple(n for n in files if n.startswith("official_sp_discovery_")))
        m=load(root,"sp_all12_receipt.json");r=rows(m)
        both={str(n):all(f"r{n:02d}_{s}" in files for s in ("official_sp_racecard.html","official_sp_quinella_odds.html","official_sp_bracket_quinella_odds.html")) for n in range(1,13)}
        stage("SP_CAPTURE",all(both.values()),{"race_states":r,"all_three_originals_present":both},blocked="SP_DISCOVERY" if not any(v==1 for v in counts.values()) else None,evidence=("sp_all12_receipt.json",))
    elif lane=="auxiliary":
        track=load(root,"g05_track_receipt.json")
        ok,gaps=g05_gap_details("auxiliary",receipt,field_review)
        stage("AUXILIARY",ok,{"receipt":fields(receipt),"track":fields(track),
              "track_original_bound_observation":bool(gaps["course_observed_fields"]),"field_review":gaps},
              code(track) or code(receipt) or (None if ok else "AUXILIARY_SOURCE_FIELD_GAPS" if gaps["replay_complete"] else "G05_INDEPENDENT_REPLAY_UNAVAILABLE"),
              evidence=("receipt.json","g03_receipt.json","g05_receipt.json","g05_track_receipt.json","g05_official_kyoto_track.html"))
    elif lane=="postrace":
        r=rows(receipt)
        present={str(n):f"r{n:02d}_result.html" in files for n in range(1,13)}
        reconciliation={str(n):fields(receipt.get("races",{}).get(str(n),{}).get("independent_reconciliation",{})) for n in range(1,13)}
        rejected=[int(n) for n in r if r[n].get("reason")=="POSTRACE_OBSERVED_NAVIGATION_REJECTED" and not present[n]]
        payout_rejected=fields(receipt).get("payout_meeting_state")=="POSTRACE_OBSERVED_NAVIGATION_REJECTED" and "payout_meeting.html" not in files
        signature="POSTRACE_OBSERVED_NAVIGATION_REJECTED" if rejected or payout_rejected else code(receipt)
        originals_present=all(present.values()) and "payout_meeting.html" in files
        groups=postrace_reconciliation_groups(receipt) if originals_present and signature is None else {}
        stage("POSTRACE",originals_present and all(x.get("state")=="DUAL_PAGE_EXPLICIT_FINAL" for x in reconciliation.values()),{"receipt":fields(receipt),"raw_results_present":present,"race_states":r,"reconciliation":reconciliation,"navigation_rejected_races":rejected,"payout_navigation_rejected":payout_rejected,"reconciliation_receipt_groups":groups,"receipt_signatures_not_independent_cause_proof":True},signature,evidence=("receipt.json","postrace_seed.html","results_menu.html","results_meeting.html","payout_menu.html","payout_meeting.html","postrace_revision_history.json"))
        if groups:
            generic=incidents.pop()
            for k,affected in groups.items():
                checks=POSTRACE_GAP_ACTIONS.get(k,REPAIR["POSTRACE"])
                sig={"stage":"POSTRACE","code":k,"blocked_by":None}
                incidents.append({**generic,**sig,"signature_sha256":digest(canonical(sig)),
                    "cause_status":"DIRECT_FAILURE_SIGNATURE_OBSERVED" if k!="UNKNOWN" else "ROOT_CAUSE_NOT_YET_PROVED",
                    "affected_races":affected,"diagnostic_action":checks[0],"repair_direction":checks[1],
                    "required_regression":checks[2],
                    "evidence_files":generic["evidence_files"]+[f"r{n:02d}_result.html" for n in affected]})
    elif lane=="cushion":
        stage("CUSHION",receipt.get("state")=="OFFICIAL_ORIGINAL_PARSED" and "g05_official_cushion_fragment.html" in files,fields(receipt),code(receipt),evidence=("receipt.json","g05_official_cushion_fragment.html"))
    else:raise ValueError("unsupported_lane")
    from diagnostics.kyoto_forensic_continuity import receipt_refs
    return {"ciphertext_authenticated":True,"receipt_state":fields(receipt),"files":files,"stages":stages,"incidents":incidents,
            "receipt_failure_refs":receipt_refs(root,files),"source_claims_independently_certified":False}
def replay_adaptive(root,day,lane,repair):
    """Re-open original bytes, search candidates and compare any applied proof.
    
    No network; no claims of root-cause closure or future live success.
    Record even rejected searches so unknown structure does not disappear.
    """
    root=Path(root);receipt=load(root,"receipt.json");tasks=[]
    if lane in ("pc","auxiliary"):
        claims=receipt.get("adaptive_navigation_repairs",[])
        if not isinstance(claims,list):raise ValueError("repair_claims_invalid")
        if any(not isinstance(x,dict) or x.get("stage") not in ("entry","meeting") for x in claims) or len({x["stage"] for x in claims})!=len(claims):
            raise ValueError("repair_claims_ambiguous")
        for stage,name,next_name in (("entry","official_pc_navigation_home.html","official_selection.html"),("meeting","official_selection.html","official_meeting.html")):
            claim=next((x for x in claims if x["stage"]==stage),None)
            if claim is not None or (root/name).is_file() and not (root/next_name).is_file():tasks.append((stage,name,"PC",claim))
    elif lane=="sp":
        discovery=load(root,"sp_discovery_receipt.json")
        counts=discovery.get("per_race_observed_navigation_candidates",{})
        incomplete=not isinstance(counts,dict) or not all(isinstance(counts.get(str(n)),dict) and counts[str(n)].get("candidate_count")==1 for n in range(1,13))
        for row in discovery.get("attempts",[])[:6]:
            if not isinstance(row,dict):continue
            name=row.get("file","")
            if not re.fullmatch(r"official_sp_discovery_[1-6]\.html",name):continue
            claim=row.get("adaptive_navigation_repair")
            if claim is not None or incomplete:
                tasks.append(("entry" if row.get("url")=="https://sp.jra.jp/" else "meeting",name,"SP",claim))
    result=[]
    for stage,name,channel,claim in tasks:
        row={"stage":stage,"file":name,"channel":channel,"recorded_repair":claim is not None,"root_cause_closed":False}
        try:
            p=root/name
            if not p.is_file() or p.is_symlink() or not 0<p.stat().st_size<=1_500_000:raise ValueError("repair_original_missing")
            raw=p.read_bytes();row["source_sha256"]=digest(raw)
            _,_,_,proof=repair(raw,day,channel,stage)
            if proof.get("source_sha256")!=row["source_sha256"] or proof.get("stage")!=stage or proof.get("channel")!=channel or proof.get("day")!=day or proof.get("parser_agreement") is not True or proof.get("counterexamples_rejected") is not True:
                raise ValueError("repair_proof_identity_mismatch")
            if claim is not None and proof!=claim:
                row["state"]="RECORDED_REPAIR_MISMATCH"
            else:
                row.update(state="APPLIED_REPAIR_REPRODUCED" if claim is not None else "LOCAL_CANDIDATE_VERIFIED_NOT_APPLIED",rule_sha256=proof["rule_sha256"],action_sha256=proof["action_sha256"],rule=proof["rule"])
        except Exception as exc:
            row.update(state="REPAIR_SEARCH_UNRESOLVED",error_code=label(str(exc)),error_class=label(type(exc).__name__))
        result.append(row)
    return result

class WorkoutIndexAnchors(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True);self.links=[]
    def handle_starttag(self,tag,attrs):
        if tag.lower()=="a":
            self.links.extend(v for k,v in attrs if k.lower()=="href" and isinstance(v,str))

def workout_index_review(root,d,day,rid,key):
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    meta=d.get("primary_index")
    if not isinstance(meta,dict) or meta.get("state")!="INDEX_SEALED":
        return {"state":"PRIMARY_INDEX_NOT_PRESERVED","source_success_certified":False}
    try:
        p=Path(root)/"primary_index.aesgcm"
        aad=f"kyoto-workout-navigation-v1|{REPO}|{rid}|{day}|PRIMARY_INDEX".encode()
        if (meta.get("filename")!=p.name or meta.get("archive_aad")!=aad.decode() or p.is_symlink()
            or not 28<p.stat().st_size<=4_000_028 or stamp(meta.get("captured_utc")) is None):
            raise ValueError("index_identity")
        blob=p.read_bytes()
        if digest(blob)!=meta.get("ciphertext_sha256"):raise ValueError("index_ciphertext")
        raw=AESGCM(bytes.fromhex(key)).decrypt(blob[:12],blob[12:],aad)
        if not 0<len(raw)<=4_000_000 or digest(raw)!=meta.get("source_sha256") or len(raw)!=meta.get("bytes"):
            raise ValueError("index_plaintext")
        parser=WorkoutIndexAnchors();parser.feed(raw.decode("utf-8",errors="replace"));parser.close()
        exact=set();variants=set()
        for link in parser.links:
            try:
                u=urlsplit(urljoin("https://white-green.jp/keiba/",link))
                if u.scheme!="https" or u.netloc!="white-green.jp":continue
                m=re.fullmatch(r"/race/"+day+r"-kyoto-(0[1-9]|1[0-2])/?",u.path)
                if not m:continue
                n=int(m[1])
                if u.path.endswith("/") and not u.query and not u.fragment:exact.add(n)
                else:variants.add(n)
            except ValueError:continue
        declared=meta.get("discovered_races")
        valid=isinstance(declared,list) and all(type(n) is int and 1<=n<=12 for n in declared) and declared==sorted(set(declared))
        state=("PARSER_INVENTORY_DISAGREEMENT" if sorted(exact)!=declared else "OBSERVED_ALTERNATE_LINK_SHAPE" if variants-exact else "EXACT_INDEX_INVENTORY_AGREES") if meta.get("discovery_state")=="PARSER_RETURNED_RACES" and valid else "PARSER_INVENTORY_UNAVAILABLE"
        return {"state":state,"source_sha256":digest(raw),"captured_utc":stamp(meta["captured_utc"]),"independent_exact_races":sorted(exact),
                "alternate_shape_races":sorted(variants),"declared_races":declared if valid else [],"index_missing_exact_races":sorted(set(range(1,13))-exact),
                "source_success_certified":False}
    except Exception:
        return {"state":"PRIMARY_INDEX_AUTHENTICATION_OR_REPLAY_FAILED","source_success_certified":False}

def workout_incidents(day,created_at,rows,proof,bad,index_review):
    incidents=[]
    def add(code,action,repair,regression,needed,**extra):
        incidents.append({"stage":"WORKOUT","cause_status":"ROOT_CAUSE_NOT_YET_PROVED","code":code,"root_cause_closed":False,
            "diagnostic_action":action,"repair_direction":repair,"required_regression":regression,"missing_evidence":needed,**extra})
    race_ids=[r.get("race") for r in rows]
    valid_rows=all(type(n) is int for n in race_ids) and sorted(race_ids)==list(range(1,13))
    created=stamp(created_at)
    preday=False
    if created and day in DAYS:
        preday=(datetime.fromisoformat(created).astimezone(timezone(timedelta(hours=9))).date()==datetime.strptime(day,"%Y%m%d").date()-timedelta(days=1))
    pending=preday and valid_rows and all(r.get("status")=="OFFICIAL_ROSTER_NOT_AVAILABLE" for r in rows)
    if pending:
        add("WORKOUT_PREDAY_ROSTER_JOIN_PENDING","REPLAY_ON_SAME_DAY_WITH_AUTHENTICATED_OFFICIAL_ROSTER","REUSE_EXISTING_PREDAY_SNAPSHOTS","VERIFY_PER_HORSE_PRESTART_COVERAGE","same-day verified roster/start and per-horse join")
    elif not valid_rows or any(r.get("status")!="SOURCE_JOINED" or type(r.get("official_horses")) is not int or r["official_horses"]<=0 or r.get("covered_horses")!=r.get("official_horses") for r in rows):
        add("WORKOUT_COVERAGE_OR_AUTHENTICATION_GAP",*REPAIR["WORKOUT"],"authenticated same-race original, roster, clocks and missing horse records")
    if bad or not proof:
        add("WORKOUT_SNAPSHOT_AUTHENTICATION_GAP","REOPEN_EXACT_ENCRYPTED_SNAPSHOTS","RESTORE_ORIGINAL_AND_AUTHENTICATE","REJECT_TAMPERED_OR_MISSING_SNAPSHOT","original ciphertext, receipt digest, exact run and day")
    captured=sorted({p["race"] for p in proof if type(p.get("race")) is int and 1<=p["race"]<=12})
    missing=sorted(set(range(1,13))-set(captured))
    if missing:
        code=index_review.get("state","PRIMARY_INDEX_NOT_PRESERVED")
        actions={
            "PRIMARY_INDEX_NOT_PRESERVED":("PRESERVE_EXACT_NEXT_FETCHED_INDEX","saved source index and parser output"),
            "PRIMARY_INDEX_AUTHENTICATION_OR_REPLAY_FAILED":("RESTORE_AUTHENTICATED_INDEX","valid ciphertext and source digest"),
            "PARSER_INVENTORY_DISAGREEMENT":("REPLAY_OBSERVED_LINK_AND_PARSER","independent exact link and parser disagreement"),
            "OBSERVED_ALTERNATE_LINK_SHAPE":("REPLAY_OBSERVED_ALTERNATE_LINK_SHAPE","actual observed alternative link and verified current day/race"),
            "PARSER_INVENTORY_UNAVAILABLE":("REPLAY_SAVED_INDEX_WITH_EXACT_PARSER","complete parser output for saved index"),
            "EXACT_INDEX_INVENTORY_AGREES":("COMPARE_SAVED_INDEX_AND_PER_RACE_CAPTURE","missing link or capture proof and alternative observed source"),
        }
        action,needed=actions.get(code,("REOPEN_INDEX_AND_SOURCE_RECEIPT","exact index and race capture evidence"))
        add("WORKOUT_SOURCE_RACES_NOT_PRESERVED",action,"FIX_OBSERVED_LINK_OR_CAPTURE_BOUNDARY","TEST_PER_RACE_SOURCE_AND_ORIGIN",needed,missing_races=missing,index_state=code)
    elif index_review.get("state")!="EXACT_INDEX_INVENTORY_AGREES":
        add("WORKOUT_NAVIGATION_EVIDENCE_GAP","REOPEN_OR_PRESERVE_EXACT_INDEX","PRESERVE_SOURCE_DISCOVERY_EVIDENCE","VERIFY_EXACT_INDEX_AND_RACE_LINKS","authenticated index and independently matching discovery inventory")
    return incidents

def workout(root,day,rid,key,created_at=None):
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    root=Path(root);d=load(root,"receipt.json")
    if d.get("day")!=day or str(d.get("run_id"))!=str(rid):raise ValueError("workout_identity_mismatch")
    if not re.fullmatch(r"[a-fA-F0-9]{64}",key):raise ValueError("archive_key_invalid")
    aes=AESGCM(bytes.fromhex(key));proof=[];bad=[]
    for i,m in enumerate(d.get("snapshots",[])[:300]):
        try:
            p=root/f"source_{i:03d}.aesgcm"
            if p.is_symlink() or not 0<p.stat().st_size<=4_000_000:raise ValueError()
            blob=p.read_bytes();aad=f"kyoto-workout-runtime-v1|{REPO}|{rid}|{day}|{i}".encode()
            if m["archive_aad"].encode()!=aad or digest(blob)!=m["ciphertext_sha256"]:raise ValueError()
            raw=aes.decrypt(blob[:12],blob[12:],aad)
            if digest(raw)!=m["source_sha256"]:raise ValueError()
            proof.append({"index":i,"race":small(m.get("race")),"sha256":digest(raw),"utc":stamp(m.get("captured_utc"))})
        except Exception:bad.append(i)
    rows=[fields(r) for r in d.get("races",[])[:12] if isinstance(r,dict)]
    index_review=workout_index_review(root,d,day,rid,key)
    return {"ciphertext_authenticated":bool(proof) and not bad,"receipt_sha256":digest((root/"receipt.json").read_bytes()),
        "authenticated_snapshots":proof,"rejected_snapshot_indices":bad,"race_receipt_claims":rows,
        "primary_index_review":index_review,"incidents":workout_incidents(day,created_at,rows,proof,bad,index_review),
        "source_claims_independently_certified":False}
def gh(endpoint,trace=None):
    # Reuse the independently tested paginated recovery; do not keep a
    # second, weaker metadata transport in the incident diagnosis.
    m=re.fullmatch(r"repos/"+re.escape(REPO)+r"/(actions/runs/[1-9][0-9]*/(jobs|artifacts)\?per_page=100)",endpoint)
    if m:
        from diagnostics.kyoto_repair_control import recover_collection
        return recover_collection(m[1],m[2],trace=trace)
    return json.loads(subprocess.check_output(["gh","api",endpoint],text=True,stderr=subprocess.DEVNULL,timeout=25))

def incident_index(rid,field,trace):
    if field not in ("jobs","artifacts"):raise ValueError("incident_index_scope")
    doc=gh(f"repos/{REPO}/actions/runs/{rid}/{field}?per_page=100",trace=trace)
    rows=doc[field]
    if (not isinstance(rows,list) or type(doc.get("total_count")) is not int or doc["total_count"]!=len(rows)
        or len(rows)>100 or any(not isinstance(r,dict) or type(r.get("id")) is not int or r["id"]<=0 for r in rows)
        or len({r["id"] for r in rows})!=len(rows)):
        raise ValueError("incident_index_incomplete")
    if field=="jobs" and any(r.get("run_id")!=rid for r in rows):raise ValueError("incident_job_run_mismatch")
    return doc

def run_log_zip(rid):
    if type(rid) is not int or rid<=0:raise ValueError("run_log_identity")
    with tempfile.TemporaryFile() as f:
        subprocess.run(["gh","api",f"repos/{REPO}/actions/runs/{rid}/logs"],stdout=f,
                       stderr=subprocess.DEVNULL,timeout=12,check=True)
        if not 0<f.tell()<=8_000_000:raise ValueError("run_log_zip_size")
        f.seek(0);return f.read(8_000_001)
def run_identity(run,rid):
    p=run.get("path","").split("@",1)[0]
    if run.get("id")!=rid or run.get("head_branch")!="main" or run.get("head_repository",{}).get("full_name")!=REPO or run.get("status")!="completed" or run.get("event") not in ("schedule","workflow_dispatch","workflow_run") or not p.startswith(PATH_PREFIX) or p[len(PATH_PREFIX):] not in KINDS:
        raise ValueError("untrusted_run_identity")
    if not re.fullmatch(r"[a-f0-9]{40}",run.get("head_sha","")):raise ValueError("invalid_workflow_head")
    date=str(run.get("created_at",""))[:10].replace("-","")
    lanes=KINDS[p[len(PATH_PREFIX):]]
    if lanes==("workout",):
        allowed_days=tuple(d for d in DAYS if date in (d,str(int(d)-1)))
    else:allowed_days=(date,) if date in DAYS else ()
    if not allowed_days:raise ValueError("wrong_run_day")
    return p,lanes,allowed_days
def safe_jobs(doc):
    rows=doc["jobs"]
    if doc["total_count"]!=len(rows) or len(rows)>100:raise ValueError("job_index_incomplete")
    out=[]
    for j in rows:
        errors=[]
        steps=j.get("steps")
        if steps is not None and not isinstance(steps,list):raise ValueError("invalid_job_steps")
        for s in steps or []:
            if s.get("conclusion") in ("failure","cancelled","timed_out"):
                n=str(s.get("name","")).lower()
                phase="ARCHIVE" if any(k in n for k in ("seal","upload","encrypt")) else "PRE_HTTP" if any(k in n for k in ("verify","checkout","install","guard")) else "CAPTURE_OR_OTHER"
                errors.append({"number":small(s.get("number")),"phase":phase,"conclusion":s["conclusion"]})
        out.append({"job_id":j["id"],"conclusion":j.get("conclusion") if j.get("conclusion") in ("success","failure","cancelled","skipped","timed_out","neutral") else "UNKNOWN","steps_available":steps is not None,"failed_steps":errors})
    return out
# Exact pre-HTTP failure classification. Never publish raw job logs.
OBSERVER_GUARD="Race date, immutable commit, secret, first attempt and non-replay guard"
OBSERVER_CAPTURE={"pc":"Capture official PC observed originals (bounded no guessed URLs)",
                  "sp":"Independently verified SP link, otherwise record zero-request stop"}
CUSHION_CAPTURE="Independently capture exactly one official cushion fragment"
LOG_LIMIT=2_000_000
LOG_ERROR=re.compile(rb"(?m)^([0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]{1,9})?Z) (AssertionError: OUTSIDE_DAY_WINDOW_NO_HTTP|ValueError: cushion_live_guard_no_http)\r?$")

def job_log(job_id):
    if type(job_id) is not int or job_id<=0:raise ValueError("invalid_job_id")
    with tempfile.TemporaryFile() as f:
        subprocess.run(["gh","api",f"repos/{REPO}/actions/jobs/{job_id}/logs"],stdout=f,
                       stderr=subprocess.DEVNULL,timeout=12,check=True)
        if not 0<f.tell()<=LOG_LIMIT:raise ValueError("job_log_size")
        f.seek(0)
        return f.read(LOG_LIMIT+1)

def prehttp_evidence(run,path,lane,day,job_doc,*,read_log=None):
    # Full exact run/job identity, not an artifact-name or green-run guess.
    if read_log is None:read_log=job_log
    job=exact_job(path[len(PATH_PREFIX):],lane,run["id"],job_doc)
    if job is None or job["job_conclusion"]!="failure":return None
    row=next(j for j in job_doc["jobs"] if j["id"]==job["job_id"])
    steps=row.get("steps")
    if not isinstance(steps,list):return None
    def one(name,conclusion):
        found=[s for s in steps if s.get("name")==name]
        if (len(found)!=1 or found[0].get("status")!="completed"
            or found[0].get("conclusion")!=conclusion
            or type(found[0].get("number")) is not int):return None
        return found[0]["number"]
    if lane in OBSERVER_CAPTURE:
        guard=one(OBSERVER_GUARD,"failure")
        capture=one(OBSERVER_CAPTURE[lane],"skipped")
        if guard is None or capture is None or guard>=capture:return None
        marker=b"AssertionError: OUTSIDE_DAY_WINDOW_NO_HTTP"; cutoff=4
        result={"job_id":job["job_id"],"guard_step":guard,"capture_step":capture,
                "capture_step_skipped":True,"code":"PRE_HTTP_GUARD_FAILED_CAPTURE_SKIPPED",
                "guard_reason_verified":False,"source_success_certified":False}
    elif lane=="cushion":
        guard=one(CUSHION_CAPTURE,"failure")
        if guard is None:return None
        marker=b"ValueError: cushion_live_guard_no_http";cutoff=8
        result={"job_id":job["job_id"],"guard_step":guard,"capture_step_skipped":False,
                "guard_reason_verified":False,"source_success_certified":False}
    else:return None
    try:
        raw=read_log(job["job_id"])
        if type(raw) is not bytes or not 0<len(raw)<=LOG_LIMIT:raise ValueError("job_log_size")
        matches=[m for m in LOG_ERROR.finditer(raw) if m.group(2)==marker]
        if len(matches)!=1:raise ValueError("exact_guard_exception_unavailable")
        at=stamp(matches[0].group(1).decode("ascii"))
        created=stamp(run.get("created_at"))
        if not at or not created or at<created:raise ValueError("guard_timestamp_invalid")
        t=datetime.fromisoformat(at)
        if t.strftime("%Y%m%d")!=day or t.hour<cutoff:raise ValueError("outside_window_not_corrob")
        result.update(guard_reason_verified=True,guard_exception_utc=at,job_log_sha256=digest(raw),
                      code="OUTSIDE_DAY_WINDOW_NO_HTTP" if lane!="cushion" else "CUSHION_LIVE_GUARD_OUTSIDE_WINDOW_NO_HTTP",
                      outside_window_verified=True,upstream_scheduler_root_cause_proved=False)
        if lane in OBSERVER_CAPTURE and run["event"]=="schedule":
            name=run.get("name","")
            m=re.fullmatch(r"kyoto-native:(\d{1,2}) (\d{1,2}) (\d{1,2}) 11 \*",name)
            if m:
                minute,hour,dom=map(int,m.groups())
                if dom==int(day[-2:]) and 0<=minute<60 and 0<=hour<4:
                    nominal=t.replace(hour=hour,minute=minute,second=0,microsecond=0)
                    delay=int((datetime.fromisoformat(created)-nominal).total_seconds())
                    if delay>=0:result.update(nominal_utc=nominal.isoformat(),run_registration_delay_seconds=delay)
        return result
    except (OSError,ValueError,TypeError,AttributeError,subprocess.SubprocessError):
        # Without an exact log, a skipped acquisition is known only for PC/SP.
        return result if lane in OBSERVER_CAPTURE else None

def prehttp_incident(e):
    return {"stage":"PRE_HTTP","code":e["code"],"cause_status":"DIRECT_STOP_REASON_VERIFIED_UPSTREAM_CAUSE_OPEN" if e["guard_reason_verified"] else "ROOT_CAUSE_NOT_YET_PROVED",
            "root_cause_closed":False,"diagnostic_action":"CORRELATE_NOMINAL_RUN_REGISTRATION_AND_GUARD",
            "repair_direction":"PRESERVE_PRESTART_GUARD_RESTORE_TIMELY_EXTERNAL_DISPATCH",
            "required_regression":"TEST_LATE_NATIVE_AND_IN_WINDOW_EXTERNAL_TRIGGER_SEPARATELY"}

def read_aes(reader,cipher,raw,day,rid,key):
    os.environ["KYOTO_TARGET_DAY"]=day
    spec=importlib.util.spec_from_file_location("trusted_archive_reader",Path(reader)/"diagnostics/kyoto_nov15_encrypted_evidence.py")
    mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod)
    mod.decrypt_evidence(cipher,raw,key_hex=key,repo=REPO,run_id=str(rid))
def replay_postrace(root,day,reader):
    """Use the exact separately verified evening reader; publish proof fields only."""
    script="import json,sys; from diagnostics.kyoto_impl30_postrace_replay import saved_navigation_recovery; print(json.dumps(saved_navigation_recovery(sys.argv[1],sys.argv[2]),ensure_ascii=True))"
    cwd=Path(reader).resolve()
    env={**os.environ,"PYTHONPATH":str(cwd),"KYOTO_TARGET_DAY":day,"KYOTO_WEEKEND_HTTP_APPROVED":"NO","KYOTO_POSTRACE_HTTP_APPROVED":"NO"}
    # No archive credentials are required by this already-decrypted replay.
    for k in ("ARCHIVE_KEY","GH_TOKEN","GITHUB_TOKEN"):env.pop(k,None)
    value=json.loads(subprocess.check_output([sys.executable,"-c",script,str(Path(root).resolve()),day],cwd=cwd,env=env,stderr=subprocess.DEVNULL,timeout=25,text=True))
    if (value.get("schema")!="kyoto_postrace_navigation_recovery.v1" or value.get("day")!=day or value.get("new_source_http_requests")!=0 or value.get("automatic_code_promotion") is not False):raise ValueError("postrace_replay_identity")
    rows=value["recovery_candidates"]
    if not isinstance(rows,list) or len(rows)>14:raise ValueError("postrace_replay_count")
    accepted=[]
    for row in rows:
        if (row.get("stage") not in ("results_meeting","payout_meeting","result_race") or row.get("day")!=day or row.get("mode")!="01" or row.get("rule")!="OBSERVED_MODE_01_RECOVERY" or row.get("state")!="PRIOR_FAILURE_REPRODUCED_RECOVERY_CANDIDATE" or row.get("candidate_count")!=1 or row.get("legacy_candidate_count")!=0 or row.get("independent_field_agreement") is not True or not all(re.fullmatch(r"[0-9a-f]{64}",row.get(k,"")) for k in ("source_sha256","action_sha256"))):raise ValueError("postrace_replay_candidate")
        race=row.get("race")
        if (row["stage"]=="result_race" and (type(race) is not int or not 1<=race<=12)) or (row["stage"]!="result_race" and race is not None):raise ValueError("postrace_replay_race")
        accepted.append({k:row[k] for k in ("stage","race","day","rule","mode","state","source_sha256","action_sha256")})
    if len({(r["stage"],r["race"]) for r in accepted})!=len(accepted):raise ValueError("postrace_replay_duplicate")
    return accepted

def forensic_job_log(run_id,job_id,*,read_raw=None):
    """Fallback is explicitly rendered; never feed it to raw-byte guard proof."""
    if type(run_id) is not int or run_id<=0 or type(job_id) is not int or job_id<=0:
        raise ValueError("invalid_forensic_log_identity")
    try:return ( (read_raw or job_log)(job_id), "JOB_API_RAW")
    except (subprocess.SubprocessError,OSError,ValueError):
        with tempfile.TemporaryFile() as f:
            subprocess.run(["gh","run","view",str(run_id),"--repo",REPO,"--job",str(job_id),"--log"],
                           stdout=f,stderr=subprocess.DEVNULL,timeout=12,check=True)
            if not 0<f.tell()<=LOG_LIMIT:raise ValueError("rendered_job_log_size")
            f.seek(0);return (f.read(LOG_LIMIT+1),"GH_RUN_VIEW_RENDERED")

def diagnose_run(rid,reader,cushion_reader,postrace_reader=None,*,evidence_out=None,item_reader=None):
    run=gh(f"repos/{REPO}/actions/runs/{rid}")
    path,lanes,days=run_identity(run,rid)
    metadata={}
    job_doc=None;arts=None;jobs=[]
    for field in ("jobs","artifacts"):
        attempts=[]
        try:
            doc=incident_index(rid,field,attempts)
            if field=="jobs":jobs=safe_jobs(doc);job_doc=doc
            else:arts=doc
            metadata[field]={"complete":True,"attempts":attempts}
        except Exception as exc:
            metadata[field]={"complete":False,"attempts":attempts,"error_class":type(exc).__name__}
    result={"schema":"kyoto_incident_recovery.v1","repo":REPO,"source_run_id":rid,"workflow_path":path,"workflow_head_sha":run["head_sha"],"event":run["event"],"created_at":stamp(run.get("created_at")),"jobs":jobs,"lanes":{},"metadata_recovery":metadata,"new_source_http_requests":0,"automatic_code_promotion":False}
    cached_logs=None
    if evidence_out is not None:
        from diagnostics.kyoto_forensic_continuity import capture
        try:
            if job_doc is None or arts is None:raise ValueError("incomplete_forensic_indexes")
            forensic,cached_logs=capture(run,job_doc,arts,evidence_out,os.environ.get("ARCHIVE_KEY",""),lambda jid:forensic_job_log(rid,jid))
            result["forensic_evidence"]=forensic
        except Exception as exc:
            result["forensic_evidence"]={"state":"FORENSIC_CAPSULE_UNAVAILABLE","error_class":type(exc).__name__,"next_action":"RECOVER_EXACT_SOURCE_RUN_AND_JOB_LOGS"}
        # The run-level archive is a third independent recovery channel.
        # Do not infer job identity from ZIP member names, or use it as the
        # job API raw-log proof. Only invoke after other evidence is incomplete.
        if result["forensic_evidence"]["state"] in ("FORENSIC_CAPSULE_UNAVAILABLE","SEALED_WITH_EVIDENCE_GAPS","SEALED_WITH_RENDERED_LOGS"):
            from diagnostics.kyoto_forensic_continuity import preserve_run_zip
            try:result["run_log_zip_recovery"]=preserve_run_zip(run,evidence_out,os.environ.get("ARCHIVE_KEY",""),run_log_zip)
            except Exception as exc:result["run_log_zip_recovery"]={"state":"RUN_LOG_ZIP_UNAVAILABLE","error_class":type(exc).__name__,"job_attribution_verified":False}
    def cached_log(jid):
        if jid not in cached_logs:raise ValueError("forensic_log_unavailable")
        return cached_logs[jid]
    for lane in lanes:
        if arts is None:
            result["lanes"][lane]={"artifact_authenticated":False,"artifact_evidence":{"state":"ARTIFACT_INDEX_UNAVAILABLE","ids":[]},"source_acquisition_state":"ARTIFACT_INDEX_UNAVAILABLE_NO_ABSENCE_CLAIM","incidents":[{"stage":"ARCHIVE","code":"ARTIFACT_INDEX_UNAVAILABLE","cause_status":"ROOT_CAUSE_NOT_YET_PROVED","root_cause_closed":False,"diagnostic_action":"RETRY_EXACT_ARTIFACT_INDEX","repair_direction":"RECOVER_AUTHENTICATED_ARTIFACT_INDEX","required_regression":"TEST_UNAVAILABLE_INDEX_NOT_MISSING_ORIGINAL"}]}
            continue
        matches=[(a,d) for d in days for a in arts["artifacts"] if a.get("name")==f"kyoto-{lane}-{rid}-{d}"]
        found=[(a,d) for a,d in matches if a.get("expired") is False]
        evidence=classify_artifact(path[len(PATH_PREFIX):],lane,rid,[a for a,d in matches],job_doc)
        meta={"artifact_authenticated":False,"artifact_evidence":evidence}
        if evidence["state"]==SKIPPED:
            meta.update(source_acquisition_state="PRODUCER_NOT_EXECUTED_SKIP_REASON_UNVERIFIED",incidents=[])
            if lane=="cushion" and run["event"]=="workflow_run":
                from diagnostics.kyoto_cushion_trigger_evidence import read_and_verify
                try:
                    proof=read_and_verify(run,job_doc,arts,gh)
                    if proof:
                        meta["trigger_evidence"]=proof
                        if proof["state"]=="DIRECT_SKIP_CONDITION_VERIFIED":
                            meta["source_acquisition_state"]="PRODUCER_SKIP_CONDITION_VERIFIED"
                        else:
                            meta["incidents"].append({"stage":"PRODUCER_SKIP","code":"ELIGIBLE_BUT_PRODUCER_SKIPPED","cause_status":"ROOT_CAUSE_NOT_YET_PROVED","root_cause_closed":False,"diagnostic_action":"RECONCILE_EXACT_JOB_CONDITION_AND_RUNNER","repair_direction":"RECOVER_GITHUB_TRIGGER_EXECUTION_EVIDENCE","required_regression":"TEST_ELIGIBLE_PARENT_AND_PRODUCER_START"})
                except Exception as exc:meta["trigger_evidence_error"]=label(type(exc).__name__)
            result["lanes"][lane]=meta
            continue
        stop=prehttp_evidence(run,path,lane,days[0],job_doc,read_log=cached_log if cached_logs is not None else None) if len(days)==1 else None
        if stop is not None:meta["pre_http_guard_evidence"]=stop
        try:
            if len(found)!=1 or len(matches)!=1:raise ValueError("artifact_missing_or_ambiguous")
            a,day=found[0];meta.update(artifact_id=a["id"],target_day=day)
            with tempfile.TemporaryDirectory(prefix="kyoto_incident_") as t:
                root=Path(t);raw=root/"raw"
                from diagnostics.kyoto_forensic_continuity import recover_archive_download
                required_members=("receipt.json",) if lane=="workout" else ("manifest.json","originals.tar.gz.aesgcm")
                cipher,meta["archive_transport_recovery"]=recover_archive_download(rid,a,root,required_members=required_members)
                key=os.environ.get("ARCHIVE_KEY","")
                if lane=="workout":meta.update(workout(cipher,day,rid,key,result["created_at"]))
                else:
                    read_aes(cushion_reader if lane=="cushion" else reader,cipher,raw,day,rid,key)
                    field_review=review_g05_originals(raw,day,reader) if lane in ("pc","auxiliary") else None
                    meta.update(inspect_source(raw,day,lane,field_review=field_review))
                    if lane=="pc" and day=="20261129" and item_reader is not None:
                        meta["independent_item_replay"]=review_item_originals(raw,day,rid,item_reader)
                    if lane=="postrace" and postrace_reader is not None:
                        try:meta["postrace_navigation_replay"]=replay_postrace(raw,day,postrace_reader)
                        except Exception as exc:meta["postrace_navigation_replay_error"]=label(type(exc).__name__)
                    if lane in ("pc","sp","auxiliary"):
                        try:
                            spec=importlib.util.spec_from_file_location("trusted_adaptive_repair",Path(reader)/"diagnostics/kyoto_adaptive_repair.py")
                            mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod)
                            meta["adaptive_repair_replay"]=replay_adaptive(raw,day,lane,mod.recover_action)
                        except Exception as exc:
                            meta["adaptive_repair_replay_error"]=label(type(exc).__name__)
                meta["artifact_authenticated"]=meta.get("ciphertext_authenticated") is True
        except Exception as exc:
            meta.update(error_class=label(type(exc).__name__),error_code=label(str(exc)),incidents=[{"stage":"ARCHIVE","cause_status":"ROOT_CAUSE_NOT_YET_PROVED","root_cause_closed":False,"diagnostic_action":REPAIR["ARCHIVE"][0],"repair_direction":REPAIR["ARCHIVE"][1],"required_regression":REPAIR["ARCHIVE"][2]}])
            if stop is not None:
                # Keep original archive error details, but do not confuse the
                # consequence of a pre-HTTP stop with its direct cause.
                meta.update(source_acquisition_state="PRE_HTTP_STOP_NO_SOURCE_CREDIT",
                            archive_error_secondary_unresolved=True,
                            incidents=[prehttp_incident(stop)])
        if stop is not None and meta.get("artifact_authenticated") is True:
            # Unexpected authenticated data must be investigated, not erased.
            meta["pre_http_evidence_conflicts_with_authenticated_archive"]=True
            meta.setdefault("incidents",[]).append(prehttp_incident(stop))
        result["lanes"][lane]=meta
    from diagnostics.kyoto_forensic_continuity import obligations
    result["open_repair_obligations"]=obligations(result)
    result["item_repair_worklist"]=item_repair_worklist(result)
    return result
def write_report(report,out):
    out=Path(out);out.mkdir(parents=True,exist_ok=True)
    data=canonical(report);sha=digest(data);(out/"report.json").write_bytes(data+b"\n")
    rid=report["source_run_id"];marker=f"<!-- kyoto-incident:{rid}:{sha} -->"
    lines=[marker,f"### 自動障害診断 / run {rid}",f"- workflow revision: {report['workflow_head_sha']}",f"- JSON canonical SHA256: {sha}",f"- [実行原本・ログ](https://github.com/{REPO}/actions/runs/{rid})",
           "- 原本は既存暗号化保全。原因が未立証の項目を完了扱いしない。"]
    for lane,m in report["lanes"].items():
        lines.append(f"\n**{lane.upper()}** / artifact {m.get('artifact_id','MISSING')} / authenticated {m.get('artifact_authenticated',False)}")
        if m.get("archive_transport_recovery",{}).get("state")=="EXACT_ID_ZIP_RECOVERED":
            q=m["archive_transport_recovery"]
            lines.append(f"- 同一原本IDの別経路復旧: artifact {q['artifact_id']} / ZIP SHA256 {q['zip_sha256']} / authenticated={m.get('artifact_authenticated',False)}")
        if m.get("pre_http_guard_evidence"):
            e=m["pre_http_guard_evidence"]
            lines.append(f"- 取得前停止証拠: job {e['job_id']} / {e['code']} / guard_reason_verified={e['guard_reason_verified']} / source_success_certified=False")
            if e.get("job_log_sha256"):
                lines.append(f"- 実ログSHA256 {e['job_log_sha256']} / UTC {e['guard_exception_utc']}")
            if "run_registration_delay_seconds" in e:
                lines.append(f"- 予約からrun登録まで {e['run_registration_delay_seconds']} 秒（GitHub内部原因は未確定）")
            if m.get("archive_error_secondary_unresolved"):
                lines.append("- 原本欠落・復号エラーは二次的な未解決記録として保全し、取得前停止の原因と混同しない。")
        for i in m.get("incidents",[]):
            lines.append(f"- {i['stage']} / {i.get('code','UNKNOWN')} / {i['cause_status']} / blocked_by={i.get('blocked_by')}")
            lines.append(f"  - 再現: {i['diagnostic_action']} → 修正: {i['repair_direction']} → 検証: {i['required_regression']}")
            if i.get("missing_evidence"):lines.append(f"  - 不足証拠: {i['missing_evidence']}")
            if i.get("missing_races"):lines.append(f"  - 原本未保存R: {i['missing_races']} / index {i.get('index_state','UNKNOWN')}")
            if i.get("affected_races"):lines.append(f"  - 照合対象R: {i['affected_races']} / 原本存在・receipt上の直接理由（独立原因立証とは区別）")
        for r in m.get("adaptive_repair_replay",[]):
            lines.append(f"- 自動修復再検証: {r['stage']} / {r['state']} / 原本 {r.get('source_sha256','UNKNOWN')} / 規則 {r.get('rule_sha256','UNKNOWN')} / {r.get('error_code','')}")
        if "postrace_navigation_replay" in m:
            lines.append(f"- 夜間原本の自動修復候補: {len(m['postrace_navigation_replay'])} 件（実原本再解析・次回は新規ページで再照合、取得成功認定なし）")
        if "independent_item_replay" in m:
            q=m["independent_item_replay"]
            lines.append(f"- PC項目別実原本再解析: {q['state']} / reader {q['reader_sha']} / counts {q.get('counts',{})} / 同一slotのみ、日次完全性・原因閉鎖は未認定")
        if m.get("postrace_navigation_replay_error"):
            lines.append("- 夜間原本の再解析失敗: "+m["postrace_navigation_replay_error"])
        if m.get("adaptive_repair_replay_error"):
            lines.append("- 自動修復再検証自体が失敗: "+m["adaptive_repair_replay_error"])
        if m.get("trigger_evidence"):
            q=m["trigger_evidence"]
            lines.append(f"- 親起動証拠: {q['state']} / 親run {q['parent_run_id']} / UTC {q['parent_created_utc']} / 条件 {q['gate_reasons']} / artifact {q['artifact_id']} / 提供者内部原因未認定")
        if m.get("source_acquisition_state")=="PRODUCER_SKIP_CONDITION_VERIFIED":
            lines.append("- 取得ジョブのスキップ条件は独立照合済み。取得成功は認定しない。")
        elif m.get("source_acquisition_state")=="PRODUCER_NOT_EXECUTED_SKIP_REASON_UNVERIFIED":
            lines.append("- 対応取得ジョブはスキップ（理由・正当性は未確認）。取得試行後の原本消失と区別し、取得成功は認定しない。")
        elif not m.get("incidents"):lines.append("- 診断対象の欠落未検出（全取得成功の認定ではない）")
    # The durable comment retains stage worklists plus exact archive references;
    # full per-item evidence stays in the separately uploaded JSON.
    lines.append("\n全項目の証拠・レース別状態・原本ハッシュは同診断実行の report.json。次回前に再現・修正・検証・本番再照合の証拠を追記する。")
    if "open_repair_obligations" in report:
        obligations=report["open_repair_obligations"]
        (out/"open_repair_obligations.json").write_bytes(canonical({"schema":"kyoto_open_repair_obligations.v1","source_run_id":rid,"rows":obligations})+b"\n")
        lines.append(f"- 未解決の修復項目: {len(obligations)} 件。原因未特定は保留・次回修復必須。詳細: open_repair_obligations.json")
    if "item_repair_worklist" in report:
        rows=report["item_repair_worklist"]
        (out/"item_repair_worklist.json").write_bytes(canonical({"schema":"kyoto_incident_item_worklist.v1","source_run_id":rid,"rows":rows})+b"\n")
        lines.append(f"- PC項目別補完候補: {len(rows)} 件（単一原本内の未立証、日次統合後に修復対象を絞る）。詳細: item_repair_worklist.json")
    if "metadata_recovery" in report:
        for field,row in report["metadata_recovery"].items():
            lines.append(f"- {field} メタデータ自動復旧: complete={row['complete']} / {row['attempts']}")
    if "run_log_zip_recovery" in report:
        z=report["run_log_zip_recovery"]
        lines.append(f"- 第三ログ経路: {z['state']} / ZIP SHA256 {z.get('zip_sha256','UNAVAILABLE')} / 個別job帰属未認定")
    if "forensic_evidence" in report:
        evidence=report["forensic_evidence"]
        lines.append(f"- 次回修復用の実行証拠: {evidence['state']} / ciphertext SHA256 {evidence.get('ciphertext_sha256','UNAVAILABLE')}")
        for log in evidence.get("log_index",[]):
            lines.append(f"  - job {log['job_id']}: {log['state']} / {log.get('sha256','UNAVAILABLE')}")
    (out/"summary.md").write_text("\n".join(lines)+"\n",encoding="utf-8")
def main():
    p=argparse.ArgumentParser();p.add_argument("--run-id",type=int,required=True);p.add_argument("--reader",required=True);p.add_argument("--cushion-reader",required=True);p.add_argument("--postrace-reader");p.add_argument("--item-reader");p.add_argument("--out",required=True);a=p.parse_args()
    if a.run_id<=0 or os.environ.get("GITHUB_REPOSITORY")!=REPO:raise ValueError("repository_or_run_invalid")
    out=Path(a.out);out.mkdir(parents=True,exist_ok=True)
    try:write_report(diagnose_run(a.run_id,a.reader,a.cushion_reader,a.postrace_reader,evidence_out=out,item_reader=a.item_reader),out)
    except Exception as exc:
        (out/"diagnosis_failure.json").write_bytes(canonical({"schema":"kyoto_diagnosis_failure.v1","source_run_id":a.run_id,"state":"DIAGNOSIS_INCOMPLETE_REPAIR_REQUIRED","error_class":type(exc).__name__,"next_action":"REOPEN_EXACT_SOURCE_RUN_AND_JOB_LOGS","root_cause_proved":False})+b"\n")
        raise SystemExit("DIAGNOSIS_INCOMPLETE:"+type(exc).__name__) from None
if __name__=="__main__":main()
