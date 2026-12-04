"""Afternoon-only supplementary racecard/track acquisition.

Existing morning 8 slots, PC/SP collector and database remain unchanged.
Only observed current-day official links. Previously authenticated schedule
evidence prioritizes races approaching start; missing schedule is not a veto.
Nov29: bounded missing-market/profile recovery after the existing refresh. Encrypted originals, not model inputs.
"""
import argparse,json,os,re,tempfile,time,subprocess
from datetime import datetime,timedelta,timezone
from diagnostics.kyoto_acquisition_context import valid_meeting_day,require_meeting_day
from pathlib import Path
from hashlib import sha256
from diagnostics.kyoto_nov29_public_forms import PC_HOME,PC_ENTRY,observed_action,post_form
from urllib.error import HTTPError
from urllib.request import build_opener,HTTPCookieProcessor
from http.cookiejar import CookieJar
from diagnostics.kyoto_nov15_two_original_observer import SOURCE,_read,NoRedirect
from diagnostics.jra_official_link_repair import unique_observed
from diagnostics.jra_one_shot_market_capture import RequestPacer
from diagnostics.kyoto_g03_all_races import links,acquire_all
from diagnostics.kyoto_g03_independent_partial import verify_partial
from diagnostics.kyoto_g03_to_g06_input_adapter import records_from_g03
from diagnostics.kyoto_g05_conditions import compile_saved
from diagnostics.kyoto_g05_official_track import capture_kyoto_track,KYOTO_TRACK_PAGE
from diagnostics.kyoto_nov15_encrypted_evidence import encrypt_evidence,decrypt_evidence
from diagnostics.kyoto_impl25_c12_all_runs_handoff import _gh,_download
from diagnostics.kyoto_meeting_source_index import source_runs,legacy_observer,legacy_auxiliary
from diagnostics.kyoto_g04_all_horse_profiles import _utc

DAYS=("20261128","20261129")
WORKFLOW="kyoto-20261128-29-auxiliary-refresh.yml"
NAME="Kyoto Nov28-29 afternoon auxiliary refresh"

def prior_starts(day,repo,key):
    found={};conflicts=set()
    deadline=time.monotonic()+45
    def remaining(cap):
        budget=deadline-time.monotonic()
        if budget<=0:raise TimeoutError("prior_archive_budget")
        return min(cap,budget)
    def api(endpoint):
        return json.loads(subprocess.check_output(["gh","api",endpoint],text=True,stderr=subprocess.DEVNULL,timeout=remaining(8)))
    try:
        for rid in source_runs(day,repo,api,"pc",[],legacy=legacy_observer(day)):
            if time.monotonic()>=deadline:break
            try:
                with tempfile.TemporaryDirectory(prefix="kyoto_aux_prior_") as tmp:
                    base=Path(tmp);cipher=base/"cipher";cipher.mkdir();raw=base/"raw"
                    subprocess.run(["gh","run","download",str(rid),"--repo",repo,"--name",f"kyoto-pc-{rid}-{day}","--dir",str(cipher)],
                        stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,check=True,timeout=remaining(20))
                    decrypt_evidence(cipher,raw,key_hex=key,repo=repo,run_id=str(rid))
                    verified=verify_partial(raw,expected_day=day)["verified_race_numbers"]
                    records=records_from_g03(raw,day=day,skip_invalid_races=True)
                    for race in verified:
                        item=records[race]
                        if not item:continue
                        start=item["verified_start_utc"]
                        if race in found and found[race]!=start:conflicts.add(race)
                        else:found[race]=start
                    if len(found)==12:break
            except Exception:continue
    except Exception:return {}
    return {r:s for r,s in found.items() if r not in conflicts}

def targets(observed,starts,now,*,horizon_minutes=75):
    # Start times prioritize urgent observations, not membership in the
    # acquisition set. Late/future/unknown-time originals remain researchable.
    def priority(race):
        try:
            start=_utc(starts[race])
            if now<start<=now+timedelta(minutes=horizon_minutes):return (0,start,race)
            if start>now:return (2,start,race)
            return (3,start,race)
        except (ValueError,KeyError,TypeError,AttributeError):
            return (1,now,race)
    return sorted(observed,key=priority)

def collect(root,*,day,starts,fetch,clock,public_form_navigation=False):
    root=Path(root);root.mkdir()
    from diagnostics.kyoto_durable_raw_journal import preserve_saved_original
    report={"schema":"kyoto_impl30_auxiliary_refresh.v1","day":day,"source_only":True,
            "prediction_ready":False,"target_races":[],"verified_races":[]}
    try:
        if public_form_navigation:
            require_meeting_day(day)
            home=fetch(PC_HOME)
            (root/"official_pc_navigation_home.html").write_bytes(home)
            report["navigation_home_sha256"]=sha256(home).hexdigest()
            report["navigation_home_captured_at_utc"]=clock()
            preserve_saved_original(root/"official_pc_navigation_home.html",home,{"sha256":report["navigation_home_sha256"],"bytes":len(home),"captured_at_utc":report["navigation_home_captured_at_utc"],"source_url":PC_HOME})
            repairs=[]
            token,_=observed_action(home,day,"entry",repair_evidence=repairs)
            if repairs:report["adaptive_navigation_repairs"]=repairs
            report["selection_action"]=token
            selection=fetch(PC_ENTRY,token=token,referer=PC_HOME)
            (root/"official_selection.html").write_bytes(selection)
            report["selection_sha256"]=sha256(selection).hexdigest()
            report["selection_captured_at_utc"]=clock()
            preserve_saved_original(root/"official_selection.html",selection,{"sha256":report["selection_sha256"],"bytes":len(selection),"captured_at_utc":report["selection_captured_at_utc"],"source_url":PC_ENTRY})
            token,_=observed_action(selection,day,"meeting",repair_evidence=repairs)
            if repairs:report["adaptive_navigation_repairs"]=repairs
            report["meeting_action"]=token
            meeting_url=PC_ENTRY
            meeting=fetch(meeting_url,token=token,referer=PC_ENTRY)
            report["meeting_sha256"]=sha256(meeting).hexdigest()
            report["meeting_captured_at_utc"]=clock()
            report["navigation_mode"]="PUBLIC_FORM_POST"
        else:
            selection=fetch(SOURCE)
            (root/"official_selection.html").write_bytes(selection)
            meeting_url=unique_observed(selection,SOURCE,lambda label,token: "京都" in label and day in token)
            meeting=fetch(meeting_url)
        observed=links(meeting,meeting_url,day)
        chosen=targets(observed,starts,_utc(clock()))
        report["target_races"]=chosen
        reverse={url:race for race,url in observed.items()}
        def selected_fetch(url):
            if url not in reverse:raise ValueError("unobserved_race_url")
            return fetch(url)
        stage=root/"g03_tmp"
        try:
            acquire_all(day=day,root=stage,meeting_raw=meeting,meeting_url=meeting_url,
                        fetch=selected_fetch,captured_at_utc=clock,allowed=True,
                        race_order=chosen+[n for n in range(1,13) if n not in chosen])
        finally:
            if stage.is_dir():
                for p in stage.iterdir():
                    name=p.name if p.name in ("official_meeting.html","g03_receipt.json") else "g03_"+p.name
                    p.rename(root/name)
                stage.rmdir()
        evidence=verify_partial(root,expected_day=day)
        report["observed_races"]=evidence["observed_race_numbers"]
        report["verified_races"]=evidence["verified_race_numbers"]
        if report["verified_races"]:
            conditions=compile_saved(root,day=day,allow_partial=True)
            report["observed_field_values"]=conditions["observed_field_values"]
    except Exception as exc:
        report["racecard_error_class"]=type(exc).__name__
    try:
        track=capture_kyoto_track(root,day,fetch,clock,allowed=True)
        report["track_state"]=track["state"]
    except Exception as exc:report["track_error_class"]=type(exc).__name__
    (root/"receipt.json").write_text(json.dumps(report,ensure_ascii=False,sort_keys=True,indent=2)+"\n",encoding="utf8")
    return report

def bounded_auxiliary_fetch(client,within,*,monotonic=time.monotonic,pacer=None,read=_read,post=post_form,public_form_navigation=False):
    """Reserve one request and a start-time margin for independent track data.
    Refusal and the existing overall budget still apply to both sources.
    The margin is not a guarantee of HTTP completion (socket timeout is separate).
    """
    pacer=pacer if pacer is not None else RequestPacer(min_gap_seconds=2.0)
    state={"requests":0,"refused":False}
    # Public form path needs three navigation requests + twelve cards + one track.
    # Use one of the existing shared 35-call recovery allowance, not a new total.
    cap=16 if public_form_navigation else 15
    end=monotonic()+180
    def check(url):
        track=url==KYOTO_TRACK_PAGE
        if state["refused"] or not within() or state["requests"]>=cap or monotonic()>=end:
            raise ValueError("auxiliary_request_budget_or_refusal")
        if not track and (state["requests"]>=cap-1 or monotonic()>=end-16):
            raise ValueError("auxiliary_track_reserve")
    def fetch(url,*,token=None,referer=None):
        if token is not None and url!=PC_ENTRY:raise ValueError('auxiliary_invalid_form_target')
        check(url)
        pacer.before_request()
        check(url)  # pacing can cross either deadline or the live window
        from diagnostics.kyoto_shared_transport_opener import LeasedSourceOpener
        if isinstance(client,LeasedSourceOpener):
            client.deadline=lambda:end if url==KYOTO_TRACK_PAGE else end-16
            client.allowed=lambda:within() and not state["refused"]
        state["requests"]+=1
        try:return post(client,token,referer) if token is not None else read(client,url)
        except HTTPError as exc:
            if exc.code in (401,403,429):state["refused"]=True
            raise
        except ValueError:
            state["refused"]=True
            raise
    return fetch,state

def main():
    p=argparse.ArgumentParser();p.add_argument("--day",required=True,type=require_meeting_day);p.add_argument("--out",required=True,type=Path);a=p.parse_args()
    day=a.day;repo=os.environ["GITHUB_REPOSITORY"];rid=os.environ["GITHUB_RUN_ID"];key=os.environ["ARCHIVE_KEY"]
    now=lambda:datetime.now(timezone.utc)
    def within():
        # Execution permission and finite shared transport budgets remain.
        # The clock identifies the observation, not an acquisition whitelist.
        return os.environ.get("KYOTO_TARGET_DAY")==day and os.environ.get("KYOTO_AUX_HTTP_APPROVED")=="YES"
    if os.environ.get("KYOTO_TARGET_DAY")!=day or os.environ.get("KYOTO_AUX_HTTP_APPROVED")!="YES" or os.environ.get("GITHUB_EVENT_NAME") not in ("schedule","workflow_dispatch") or not re.fullmatch(r"[a-fA-F0-9]{64}",key) or not within():
        raise ValueError("auxiliary_live_window_or_authorization")
    # Use the latest authenticated morning slot, but do not block live work
    # merely because it was not available. All HTTP still follows fresh links.
    from diagnostics.kyoto_impl39_aux_gap_recovery import load_prior,RecoveryTransport,repair,empty_prior,REPO
    recovery_enabled=True
    prior=None
    if recovery_enabled:
        if repo!=REPO or not str(rid).isdigit():raise ValueError("aux_recovery_identity")
        try:
            prior=load_prior(day,repo,key,rid)
        except Exception as exc:
            # Prior archive access is optional; keep the authorized fresh
            # racecard/track capture even if that independent path fails.
            prior=empty_prior()
            prior["errors"].append({"lane":"prior","error_class":type(exc).__name__})
    starts=prior["starts"] if recovery_enabled else prior_starts(day,repo,key)
    client=build_opener(NoRedirect(),HTTPCookieProcessor(CookieJar()))
    from diagnostics.kyoto_weekend_remote_claim_runtime import active_transport_for_meeting
    from diagnostics.kyoto_shared_transport_opener import LeasedSourceOpener
    lease=active_transport_for_meeting(day)
    pacer=RequestPacer(min_gap_seconds=2.0)
    start=time.monotonic()
    if lease is not None:
        client=LeasedSourceOpener(client,lease,deadline=lambda:start+180,allowed=within)
    fetch,state=bounded_auxiliary_fetch(client,within,pacer=pacer,public_form_navigation=True)
    with tempfile.TemporaryDirectory(prefix="kyoto_aux_refresh_") as d:
        from diagnostics.kyoto_weekend_remote_claim_runtime import active_original_journal
        from diagnostics.kyoto_durable_raw_journal import journal_scope
        journal=None;setup_error=None
        try:journal=active_original_journal(day,Path(d),"auxiliary",deadline=start+180)
        except Exception as exc:setup_error=type(exc).__name__
        with journal_scope(journal):
            root=Path(d)/"raw";report=collect(root,day=day,starts=starts,fetch=fetch,clock=lambda:now().isoformat(),public_form_navigation=True)
            if journal is not None:report["raw_journal"]=journal.report()
            if setup_error is not None:report["raw_journal_setup_error_class"]=setup_error
            (root/"receipt.json").write_text(json.dumps(report,ensure_ascii=False,sort_keys=True,indent=2)+"\n",encoding="utf8")
            if recovery_enabled:
                import shutil
                candidate=Path(d)/"recovery"
                # A later optional-stage failure leaves an already authenticated
                # initial archive, even if the recovery process is interrupted.
                encrypt_evidence(root,a.out,key_hex=key,repo=repo,run_id=rid)
                recovered=a.out.with_name(a.out.name+".recovered")
                backup=a.out.with_name(a.out.name+".base")
                try:
                    shutil.copytree(root,candidate)
                    transport=RecoveryTransport(client,within,pacer,state,start=start)
                    report["gap_recovery"]=repair(candidate,day=day,prior=prior,transport=transport,clock=lambda:now().isoformat())
                    if journal is not None:report["raw_journal"]=journal.report()
                    (candidate/"receipt.json").write_text(json.dumps(report,ensure_ascii=False,sort_keys=True,indent=2)+"\n",encoding="utf8")
                    encrypt_evidence(candidate,recovered,key_hex=key,repo=repo,run_id=rid)
                    a.out.rename(backup)
                    try:recovered.rename(a.out)
                    finally:
                        if not a.out.exists() and backup.exists():backup.rename(a.out)
                except Exception as exc:
                    if not a.out.exists():raise
                    print("RECOVERY_SEAL_FAILED_BASE_REFRESH_RETAINED="+type(exc).__name__)
                finally:
                    # Backup/recovered are ciphertext-only; never upload plaintext.
                    for pth in (backup,recovered):
                        if pth.exists():shutil.rmtree(pth)
            else:
                encrypt_evidence(root,a.out,key_hex=key,repo=repo,run_id=rid)
    print(json.dumps({"verified_races":report["verified_races"],"observed_field_values":report.get("observed_field_values",0),"http_requests":state["requests"],"source_only":True},sort_keys=True))

def saved_slots(day,repo,key):
    """Re-open encrypted afternoon artifacts; preserve errors and morning data."""
    from diagnostics.kyoto_impl30_day_coverage import extract_slot
    slots=[];errors=[]
    try:
        for rid in source_runs(day,repo,_gh,"auxiliary",errors,legacy=legacy_auxiliary(day)):
            try:
                with tempfile.TemporaryDirectory(prefix="kyoto_aux_read_") as d:
                    base=Path(d);cipher=base/"cipher";cipher.mkdir();raw=base/"raw"
                    _download(rid,f"kyoto-auxiliary-{rid}-{day}",cipher,repo)
                    decrypt_evidence(cipher,raw,key_hex=key,repo=repo,run_id=str(rid))
                    receipt=json.loads((raw/"receipt.json").read_text())
                    if receipt.get("day")!=day or receipt.get("schema")!="kyoto_impl30_auxiliary_refresh.v1":raise ValueError("auxiliary_identity")
                    slots.append(extract_slot(raw,day,rid))
            except Exception as exc:errors.append({"run_id":rid,"error_class":type(exc).__name__})
    except Exception as exc:errors.append({"error_class":type(exc).__name__})
    return slots,errors

if __name__=="__main__":main()

