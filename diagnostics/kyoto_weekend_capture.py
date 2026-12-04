"""Two-day, two-lane source observation. Never fabricate official JRA URLs.

PC and SP run in separate jobs with separate raw directories and proofs.  The
SP lane requires an independently observed current-day official SP URL.
Production is strictly bounded, read-only, source-only; no wagers or prediction.
"""
from __future__ import annotations
from diagnostics.kyoto_acquisition_context import require_meeting_day
import argparse
import json
import os
import re
import shutil
import time
from datetime import datetime, timezone
from http.cookiejar import CookieJar
from pathlib import Path
from urllib.request import HTTPCookieProcessor, build_opener

from diagnostics.kyoto_safe_stop_artifact import record_pre_http_stop

DAYS = {"20261121", "20261122", "20261128", "20261129"}
CHANNELS = {"PC", "SP"}
SUCCESS_PC = {
    "NOV15_MEETING_ORIGINALS_OBSERVED_NOT_RACECARD",
    "NOV15_RACECARD_ORIGINAL_OBSERVED_ROSTER_UNVERIFIED",
}


def validate_day(day: str, *, live: bool) -> None:
    # A date identifies the requested meeting, not whether research is allowed.
    require_meeting_day(day)


def _write_receipt(root: Path, details: dict) -> None:
    target = root / "receipt.json"
    with target.open("x", encoding="utf8") as file:
        json.dump(details, file, sort_keys=True, ensure_ascii=False, indent=2)
        file.write("\n")


def _no_claim(day: str, channel: str, state: str, **other) -> dict:
    return dict(
        schema="kyoto_weekend_source_lane.v1",
        day=day, channel=channel, state=state,
        source_only=True, real_racecard_verified=False,
        both_markets_verified=False, prediction_ready=False,
        paper_trade_authorized=False, real_wager_authorized=False,
        **other,
    )


def capture(day: str, channel: str, output: str, *, live: bool,
            sp_source_url: str = "", opener=None) -> dict:
    """Acquire observed sources under explicit runtime permission, independent of prediction time."""
    validate_day(day, live=live)
    if os.getenv("KYOTO_TARGET_DAY") != day:
        raise ValueError("capture_day_binding_invalid_zero_http")
    if channel not in CHANNELS:
        raise ValueError("invalid_channel")
    root = Path(output)
    if root.exists() or root.is_symlink() or not root.parent.is_dir():
        raise ValueError("capture_root_not_fresh")
    if not live and opener is None:
        raise ValueError("offline_mock_opener_required")
    if live and os.getenv("GITHUB_EVENT_NAME") not in ("schedule", "workflow_dispatch"):
        raise ValueError("unapproved_live_event")
    # GitHub rerun is explicit operator action. A previous attempt is not
    # evidence of complete source acquisition: do not suppress recovery.
    if live and os.getenv("KYOTO_WEEKEND_HTTP_APPROVED") != "YES":
        raise ValueError("explicit_live_approval_missing_zero_http")
    if live and not re.fullmatch(r"[0-9a-fA-F]{64}",os.getenv("ARCHIVE_KEY","")):
        raise ValueError("archive_key_missing_zero_http")
    root.mkdir()
    from diagnostics.kyoto_weekend_remote_claim_runtime import active_transport_for_meeting
    from diagnostics.kyoto_shared_transport_opener import LeasedSourceOpener
    transport_lease=active_transport_for_meeting(day) if live else None
    def source_opener(client,deadline=None):
        return LeasedSourceOpener(client,transport_lease,deadline=deadline) if transport_lease is not None else client
    # Only the preverified policy table can alter budgets. An unavailable
    # Saturday artifact never stops Sunday acquisition.
    from diagnostics.kyoto_impl30_nextday_adaptation import recover,budgets,POLICY
    policy,policy_reason="BASELINE","NO_ADAPTATION_EVIDENCE"
    if live:
        try:
            policy,policy_reason=recover(day,repo=os.getenv("GITHUB_REPOSITORY",""),
                collector_sha=os.getenv("COLLECTOR_SHA",""),key=os.getenv("ARCHIVE_KEY",""))
            if policy not in POLICY or not isinstance(policy_reason,str) or not re.fullmatch(r"[A-Za-z0-9_]{1,200}",policy_reason):
                policy,policy_reason="BASELINE","ADAPTATION_DECISION_INVALID"
        except Exception:
            policy,policy_reason="BASELINE","ADAPTATION_RUNTIME_EXCEPTION"
        # Do not expose exception contents, keys, or source URLs. Preserve only
        # the selected policy and its bounded reason in the encrypted archive.
        # An unrecordable changed policy is not applied; baseline acquisition
        # remains available even if this optional diagnostic cannot be written.
        policy_path=root/"nextday_applied_policy.json"
        try:
            selected_pc,selected_sp=budgets(policy)
            with policy_path.open("x",encoding="utf8") as f:
                json.dump({"schema":"kyoto_nextday_applied_policy.v1","day":day,
                    "channel":channel,"selected_policy":policy,"reason":policy_reason,
                    "pc_market_seconds":selected_pc,"sp_seconds":selected_sp,
                    "observed_at_utc":datetime.now(timezone.utc).isoformat(),
                    "source_coverage_proved":False,"improvement_proved":False},f,sort_keys=True)
        except (OSError,ValueError):
            policy,policy_reason="BASELINE","ADAPTATION_RECEIPT_WRITE_FAILED"
            try:
                policy_path.unlink(missing_ok=True)
            except OSError:
                pass
    market_seconds,sp_seconds=budgets(policy)
    print("NEXTDAY_APPLIED_POLICY="+policy+";REASON="+policy_reason+
          ";PC_MARKET_SECONDS="+str(market_seconds)+";SP_SECONDS="+str(sp_seconds))
    if channel == "PC":
        from diagnostics.kyoto_nov15_two_original_observer import observe
        from diagnostics.kyoto_p1_nov14_official_one_shot_nav import NoRedirect
        from diagnostics.jra_one_shot_market_capture import RequestPacer
        from diagnostics.kyoto_g03_weekend_bridge import collect_after_observer
        pc_client=opener if opener is not None else build_opener(NoRedirect(),HTTPCookieProcessor(CookieJar()))
        pc_pacer=RequestPacer(min_gap_seconds=2.0)
        # Nov22 actual market originals arrived after six races had started.
        # Acquire time-sensitive G06 first after G03, then use the remaining
        # shared budget for G05/G04. Reserve five minutes for profiles and
        # preserve the existing absolute 17-minute source/seal boundary.
        pc_capture_start_monotonic=time.monotonic()
        g06_sealing_reserve_deadline=pc_capture_start_monotonic+market_seconds
        g04_market_reserve_deadline=pc_capture_start_monotonic+1020.0
        pc_client=source_opener(pc_client,lambda:g04_market_reserve_deadline)
        try:
            result = observe(
                root / "pc_originals", now_utc=datetime.now(timezone.utc).isoformat(),
                opener=pc_client, allowed=True, include_observed_racecard=True,
                include_observed_odds_menu=not live, pacer=pc_pacer,
                **({"public_form_navigation":True} if live else {}))
            # Preserve the full observer receipt with every actual SHA, URL and
            # UTC timestamp. A separate summary is returned to the job log only.
            out = _no_claim(day, channel, result["state"],
                            observed_http_requests_started=result["http_requests_started"],
                            captured_originals=bool(result.get("selection_sha256")))
            out["pc_observer_error_class"]=result.get("error_class")
            code=result.get("error_code","")
            out["pc_observer_error_code"]=code if isinstance(code,str) and re.fullmatch(r"[A-Za-z0-9_]{1,120}",code) else None
            out["pc_selection_saved"]=bool(result.get("selection_sha256"))
            out["pc_meeting_saved"]=bool(result.get("meeting_sha256"))
            # A failed G03 link acquisition does not invalidate independent
            # saved observer originals or the separately observed Kyoto track.
            market_seed_cache={} if live and os.getenv("GITHUB_EVENT_NAME")=="workflow_dispatch" else None
            incremental=market_seed_cache is not None
            g03={"complete":False,"network_requests_started":0}
            stream=None
            rejected_inputs={}
            pc_gap_states={}
            def advance(expected_race=None):
                nonlocal stream,g03
                if stream is None:return None
                try:
                    race,staging=next(stream)
                except StopIteration as done:
                    g03=done.value
                    stream=None
                    return None
                except Exception as exc:
                    out["g03_capture_state"]="G03_EXCEPTION_PRESERVE_OTHER_SOURCES"
                    out["g03_error_class"]=type(exc).__name__
                    stream=None
                    return None
                if expected_race is None:return None
                if race!=expected_race:raise ValueError("incremental_race_order_mismatch")
                try:
                    pc_gap_states[race]=json.loads((staging/"g03_receipt.json").read_text(encoding="utf8"))["races"][str(race)]
                except (OSError,ValueError,KeyError,TypeError):pass
                from diagnostics.kyoto_g03_to_g06_input_adapter import records_from_g03
                return records_from_g03(staging,day=day,skip_invalid_races=True,
                    rejections=rejected_inputs)[race]
            if incremental:
                from diagnostics.kyoto_g03_weekend_bridge import iter_after_observer
                stream=iter_after_observer(original_root=root/"pc_originals",day=day,
                    opener=pc_client,pacer=pc_pacer,market_seed_cache=market_seed_cache)
            else:
                try:
                    g03=collect_after_observer(original_root=root / "pc_originals",
                                               day=day,opener=pc_client,pacer=pc_pacer,
                                               **({"market_seed_cache":market_seed_cache} if market_seed_cache is not None else {}))
                except Exception as exc:
                    g03={"complete":False,"network_requests_started":0}
                    out["g03_capture_state"]="G03_EXCEPTION_PRESERVE_OTHER_SOURCES"
                    out["g03_error_class"]=type(exc).__name__
            # G06 starts from exact G03 saved official URLs, named rosters
            # and verified race times. Partial G03 does not cancel the rest.
            # Existing PC opener and pacer are reused; no synthetic SP link.
            out["g06_twelve_race_market_attempted"]=False
            try:
                from diagnostics.kyoto_g03_to_g06_input_adapter import records_from_g03
                from diagnostics.kyoto_g06_all12_capture import run_twelve
                from diagnostics.kyoto_g06_nested_bundle import bundle_g06
                source_inputs={n:None for n in range(1,13)} if incremental else records_from_g03(
                    root/"pc_originals",day=day,skip_invalid_races=True,rejections=rejected_inputs)
                out["g06_individual_race_input_rejections"]=rejected_inputs
                if incremental or any(x is not None for x in source_inputs.values()):
                    g06_root=root/"g06_unsealed"
                    if transport_lease is not None:pc_client.deadline=lambda:g06_sealing_reserve_deadline
                    try:
                        from diagnostics.kyoto_weekend_remote_claim_runtime import active_claims_for_weekend
                        claim_context=active_claims_for_weekend(day) if live else {"enabled":False}
                        claim_options={k:v for k,v in claim_context.items()
                           if k in ("claim_client","claim_slot","claim_owner","claim_now_epoch","claim_clock")}
                        # Use the existing independent SP discovery only when
                        # an actual PC race/market gap requires the other path.
                        # Reuse its originals within this batch; a healthy PC
                        # path adds no discovery requests.
                        route_options={}
                        if live and os.getenv("KYOTO_DURABLE_MARKET_ACTIVATE")=="YES":
                            if claim_context["enabled"] and isinstance(claim_context["claim_slot"],str):
                                from diagnostics.kyoto_durable_original_checkpoint import DurableOriginalCheckpoint
                                from diagnostics.kyoto_durable_market_reuse import DurableMarketReuse
                                route_options["durable_reuse"]=DurableMarketReuse(DurableOriginalCheckpoint(
                                    claim_context["claim_client"],os.environ["ARCHIVE_KEY"]))
                            else:
                                out["g06_durable_market_state"]="NOT_CONFIGURED_EXISTING_CAPTURE_RETAINED"
                        if live:
                            from diagnostics.kyoto_g06_sp_bridge import ObservedSPFallback
                            from diagnostics.kyoto_sp_all12_observed_capture import _SPTransportBoundary
                            sp_client=source_opener(opener if opener is not None else build_opener(NoRedirect(),HTTPCookieProcessor(CookieJar())),lambda:g06_sealing_reserve_deadline)
                            sp_transport=_SPTransportBoundary(sp_client,g06_sealing_reserve_deadline,time.monotonic)
                            bridge=ObservedSPFallback(root/"sp_discovery",day,sp_transport,pc_pacer,
                                deadline=g06_sealing_reserve_deadline,clock=time.monotonic)
                            # Keep already selected durable reuse and other optional lanes.
                            route_options["sp_resolver"]=bridge
                            route_options["openers"]={"PC":pc_client,"SP":sp_transport}
                            if incremental:
                                def missing_sp(race):
                                    # Only recover local PC gaps. A refusal or
                                    # unclassified transport failure is never
                                    # an invitation to bypass the source.
                                    from diagnostics.kyoto_g06_sp_bridge import recoverable_pc_gap
                                    if not recoverable_pc_gap(pc_gap_states.get(race),result):
                                        return {"state":"PC_GAP_REFUSAL_OR_UNESTABLISHED","both_markets_verified":False}
                                    return bridge.capture_missing(race,**claim_options)
                                route_options["missing_record_capture"]=missing_sp
                        else:
                            route_options["openers"]={"PC":pc_client}
                        from diagnostics.kyoto_durable_raw_journal import RawOriginalJournal,journal_scope
                        journal=None
                        if live and os.getenv("KYOTO_DURABLE_ORIGINAL_ACTIVATE")=="YES" and claim_context["enabled"]:
                            try:
                                from diagnostics.kyoto_durable_original_checkpoint import DurableOriginalCheckpoint
                                identity="raw/"+day+"/"+os.environ["GITHUB_RUN_ID"]+"/"+os.environ["GITHUB_RUN_ATTEMPT"]+"/pc"
                                journal=RawOriginalJournal(DurableOriginalCheckpoint(
                                    claim_context["claim_client"],os.environ["ARCHIVE_KEY"]),g06_root,identity,
                                    deadline=g06_sealing_reserve_deadline)
                            except Exception as exc:
                                out["g06_raw_journal_setup_error_class"]=type(exc).__name__
                        try:
                            with journal_scope(journal):
                                markets=run_twelve(g06_root,records=source_inputs,
                                    capture_deadline_monotonic=g06_sealing_reserve_deadline,
                                    monotonic_clock=time.monotonic,
                                    authorized_live_http=live,
                                    request_pacer=pc_pacer,**route_options,
                                    **({"market_seed_cache":market_seed_cache} if market_seed_cache is not None else {}),
                                    **({"record_supplier":advance,"expected_day":day} if incremental else {}),
                                    **claim_options)
                        finally:
                            if journal is not None:out["g06_raw_journal"]=journal.report()
                        out["g06_individual_race_inputs_usable"]=sum(x is not None for x in source_inputs.values())
                        out["g06_incremental_card_market_interleaving"]=incremental
                        # Configuration is not evidence of a completed remote lease.
                        out["g06_shared_claim_state"]=(
                            ("CONFIGURED_PRODUCTION_TURSO" if os.getenv("KYOTO_SHARED_CLAIM_TARGET")=="PRODUCTION"
                             else "CONFIGURED_ISOLATED_TURSO") if claim_context["enabled"]
                            else "OPTIONAL_COORDINATION_NOT_CONFIGURED")
                        if claim_context["enabled"]:
                            from diagnostics.kyoto_g06_claim_evidence import summarize_claims
                            claim_evidence=summarize_claims(markets.get("records",[]), day=day,
                                slot=claim_context["claim_slot"])
                            out["g06_shared_claim_evidence"]=claim_evidence["status"]
                            evidence_path=g06_root/"g06_shared_claim_evidence.json"
                            with evidence_path.open("x",encoding="utf8") as evidence_file:
                                json.dump(claim_evidence,evidence_file,sort_keys=True,indent=2)
                                evidence_file.write("\n")
                        out["g06_twelve_race_market_attempted"]=True
                        out["g06_paired_market_races"]=markets["verified_dual_market_races"]
                        out["g06_markets_prediction_authorized"]=False
                        out["g06_downstream_inbox_created"]=bool(markets.get("downstream_intake_created"))
                    except Exception as exc:
                        out["g06_source_state"]="MARKET_BATCH_EXCEPTION_PARTIAL_ORIGINALS_SAVED"
                        out["g06_error_class"]=type(exc).__name__
                    finally:
                        if transport_lease is not None:pc_client.deadline=lambda:g04_market_reserve_deadline
                        if g06_root.is_dir():
                            from diagnostics.kyoto_g06_nested_bundle import (
                                BundleError,bundle_interrupted_g06)
                            try:
                                archive=bundle_g06(g06_root,root/"g06_source_bundle.tar.gz")
                            except BundleError as exc:
                                if str(exc)!="batch_receipt_missing":
                                    raise
                                # Recover only previously saved bytes, not market
                                # success claims; existing AES-GCM seals the bundle.
                                archive=bundle_interrupted_g06(
                                    g06_root,root/"g06_source_bundle.tar.gz")
                            out["g06_nested_originals_sealed_in_parent"]=archive["state"]
            except Exception as exc:
                out["g06_source_state"]="G03_TO_G06_INTEGRATION_NOT_VERIFIED"
                out["g06_error_class"]=type(exc).__name__
            finally:
                # Even setup/market failures cannot suppress remaining
                # racecard acquisition; finish the same stream, no repeat GET.
                import sys
                active_error=sys.exc_info()[0]
                if active_error is not None and not issubclass(active_error,Exception):
                    if stream is not None:stream.close()
                else:
                    while stream is not None:
                        advance()
            out.setdefault("g06_individual_race_inputs_usable",0)
            out["g03_all_race_originals_observed"]=bool(g03.get("complete"))
            out["g03_network_requests_started"]=g03.get("network_requests_started",0)
            out["g03_bridge_state"]=g03.get("state")
            # Independently recheck valid G03 race originals before downstream
            # G04/G05. Full-12 certification is not weakened by this path.
            partial_verified=[]
            observed_races=[]
            try:
                from diagnostics.kyoto_g03_independent_partial import verify_partial
                partial_proof=verify_partial(root/"pc_originals",expected_day=day)
                partial_verified=partial_proof["verified_race_numbers"]
                observed_races=partial_proof["observed_race_numbers"]
                out["g03_independently_observed_races"]=observed_races
                out["g03_independently_verified_races"]=partial_verified
                out["g03_partial_source_excluded"]=partial_proof["excluded_races"]
            except Exception as exc:
                out["g03_partial_proof_error_class"]=type(exc).__name__
                code=str(exc)
                out["g03_partial_proof_error_code"]=code if re.fullmatch(r"[A-Za-z0-9_]{1,120}",code) else None
            # G05 uses exactly the saved same-day racecards, no new network.
            # Missing or unpublished weather, body weight, workout remain null,
            # never zero/imputed and never a betting authorization.
            out["g05_source_contract_saved"]=False
            if partial_verified:
                try:
                    from diagnostics.kyoto_g05_conditions import compile_saved
                    g05=compile_saved(root / "pc_originals",day=day,
                        allow_partial=(not bool(g03.get("complete")) or len(partial_verified)<12))
                    out["g05_source_contract_saved"]=True
                    out["g05_observed_field_values"]=g05["observed_field_values"]
                    out["g05_workout_source_verified"]=False
                except Exception as exc:
                    out["g05_capture_state"]="G05_INCOMPLETE_OR_SOURCE_REJECTED"
                    out["g05_error_class"]=type(exc).__name__
            # The official published Kyoto track page is a separate JRA source.
            # At 09:15 it may still show an earlier meeting; preserve bytes,
            # never promote stale data. Existing shared pacer/no-redirect remains.
            out["g05_kyoto_track_source_saved"]=False
            # The official Kyoto conditions page has an independently fixed
            # observed URL. It must not depend on any G03 racecard succeeding.
            if (root / "pc_originals").is_dir():
                try:
                    from diagnostics.kyoto_g05_official_track import capture_kyoto_track
                    from diagnostics.kyoto_nov15_two_original_observer import _read
                    track=capture_kyoto_track(
                        root / "pc_originals",day=day,
                        fetch=lambda url: (pc_pacer.before_request(),_read(pc_client,url))[1],
                        clock=lambda:datetime.now(timezone.utc).isoformat(),allowed=True)
                    out["g05_kyoto_track_source_saved"]=True
                    out["g05_same_day_track_heading_verified"]=track[
                        "same_day_official_meeting_heading_verified"]
                except Exception as exc:
                    out["g05_track_capture_state"]="G05_TRACK_SOURCE_UNAVAILABLE_OR_REJECTED"
                    out["g05_track_error_class"]=type(exc).__name__
            # C10: record which *saved*, independently bound supplementary
            # evidence is available and which workout fields remain unknown.
            # This starts no extra HTTP and cannot block G06 market collection.
            try:
                from diagnostics.kyoto_impl25_c10_auxiliary_coverage import save as save_auxiliary_coverage
                aux=save_auxiliary_coverage(root/"pc_originals",day)
                out["c10_auxiliary_coverage_saved"]=True
                out["c10_workout_source_independently_verified"]=aux["workout_source_independently_verified"]
                out["c10_independent_kyoto_track_sha_verified"]=aux["g05_kyoto_track_independent_source_original_sha_verified"]
            except Exception as exc:
                out["c10_auxiliary_coverage_saved"]=False
                out["c10_auxiliary_coverage_error_class"]=type(exc).__name__
            # G04 follows only independently revalidated G03 originals.
            # Reuse the same official-only, no-redirect and paced GET client.
            # A G04 failure must not discard the successful G03 originals.
            out["g04_all_horse_profiles_parsed"]=False
            if observed_races:
                try:
                    from diagnostics.kyoto_g04_all_horse_profiles import capture as g04_capture
                    from diagnostics.kyoto_nov15_two_original_observer import _read
                    prior_profiles={}
                    # First planned slot has no earlier scheduled capture.
                    # In later slots, bounded GitHub-only recovery runs AFTER
                    # expiring market requests; a failed lookup is not a veto.
                    if live:
                        from diagnostics.kyoto_weekend_retry_guard import EARLY
                        early=EARLY.get(day,())
                        if not early or os.getenv("GITHUB_EVENT_SCHEDULE")!=early[0]:
                            try:
                                from diagnostics.kyoto_impl30_profile_resume import recover
                                resume_deadline=min(time.monotonic()+45.0,g04_market_reserve_deadline-60.0)
                                if resume_deadline>time.monotonic():
                                    prior_profiles,resume= recover(day,os.environ["GITHUB_REPOSITORY"],
                                        os.environ["ARCHIVE_KEY"],os.environ["GITHUB_RUN_ID"],
                                        deadline=resume_deadline)
                                    out["g04_prior_slot_recovery"]=resume
                            except Exception as exc:
                                out["g04_prior_slot_recovery"]={"error_class":type(exc).__name__}
                    g04=g04_capture(
                        root=root / "pc_originals",day=day,
                        fetch=lambda url: (pc_pacer.before_request(),_read(pc_client,url))[1],
                        clock=lambda:datetime.now(timezone.utc).isoformat(),allowed=True,
                        allow_partial=True,
                        isolate_invalid_links=True,
                        deadline_monotonic=g04_market_reserve_deadline,
                        monotonic=time.monotonic,prior_profiles=prior_profiles)
                    out["g04_all_horse_profiles_parsed"]=bool(g04["all_profiles_parsed"])
                    out["g04_profiles_verified"]=g04["profile_verified_count"]
                    out["g04_profiles_expected"]=g04["expected_horses"]
                    out["g04_profiles_reused"]=g04.get("profiles_reused_count",0)
                    out["g04_prior_profiles_rejected"]=g04.get("prior_profile_rejected_count",0)
                    out["g04_profiles_invalid_navigation"]=g04["invalid_profile_navigation_count"]
                    out["g04_profiles_deferred_for_g06_budget"]=g04["time_budget_reserved_for_g06_count"]
                except Exception as exc:
                    out["g04_capture_state"]="G04_EXCEPTION_SOURCE_OR_PARSE_BLOCKED"
                    out["g04_error_class"]=type(exc).__name__
            for original in (root / "pc_originals").iterdir():
                if original.is_file():
                    original.rename(root / original.name)
            (root / "pc_originals").rmdir()
            # C11 audits the final set of already saved G03-G06 source bytes,
            # including the now-bundled G06. No additional HTTP; any failure
            # must not discard originals or delay the AES source archive.
            try:
                from diagnostics.kyoto_impl25_c11_per_family_proof import save as save_c11_proof
                proof=save_c11_proof(root,day)
                out["c11_per_family_source_proof_saved"]=True
                out["c11_g03_verified_races"]=proof["g03_verified_races"]
                out["c11_g04_verified_profiles"]=proof["g04_verified_profiles"]
                out["c11_g05_bound_races"]=proof["g05_bound_races"]
                out["c11_g06_locally_verified_dual_market_races"]=proof["g06_paired_market_races_locally_verified"]
            except Exception as exc:
                out["c11_per_family_source_proof_saved"]=False
                out["c11_error_class"]=type(exc).__name__
            return out
        except Exception as exc:
            out = _no_claim(day, channel, "PC_CAPTURE_EXCEPTION",
                            error_class=type(exc).__name__)
            if not (root / "receipt.json").exists():
                _write_receipt(root, out)
            return out
    from diagnostics.kyoto_weekend_remote_claim_runtime import active_original_journal
    from diagnostics.kyoto_durable_raw_journal import journal_scope
    journal=None;setup_error=None
    if live:
        try:
            journal=active_original_journal(day,root,"sp",deadline=time.monotonic()+600)
        except Exception as exc:setup_error=type(exc).__name__
    def write_sp_receipt(out):
        if journal is not None:out["sp_raw_journal"]=journal.report()
        if setup_error is not None:out["sp_raw_journal_setup_error_class"]=setup_error
        _write_receipt(root,out)
    with journal_scope(journal):
        from diagnostics.kyoto_sp_observed_source import capture_verified_sp_seed
        from diagnostics.kyoto_p1_nov14_official_one_shot_nav import NoRedirect
        # No SP token is generated from PC's CNAME. Runtime supply alone is not
        # an independently verified original: the date/race is checked by parser.
        from diagnostics.jra_one_shot_market_capture import RequestPacer
        shared_sp_pacer=RequestPacer(min_gap_seconds=2.0)
        shared_sp_client=opener or build_opener(NoRedirect(), HTTPCookieProcessor(CookieJar()))
        sp_absolute_deadline=time.monotonic()+600.0
        shared_sp_client=source_opener(shared_sp_client,lambda:sp_absolute_deadline)
        discovery_requests=0
        if live:
            # Runtime URL is only an unverified hint. Live requests must originate
            # from saved same-day official SP navigation bytes, never a variable.
            sp_source_url=""
            from diagnostics.kyoto_weekend_sp_discovery import discover
            discovery_root=root / "sp_discovery"
            try:
                found=discover(discovery_root,day=day,opener=shared_sp_client,pacer=shared_sp_pacer)
                discovery_requests=found["network_requests_started"]
                sp_source_url=found["racecard_url"]
            except Exception as exc:
                found={"state":"SP_DISCOVERY_EXCEPTION","network_requests_started":0,
                       "error_class":type(exc).__name__}
            finally:
                if discovery_root.is_dir():
                    for item in discovery_root.iterdir():
                        if item.is_file() and not item.is_symlink():
                            item.rename(root / item.name)
                    discovery_root.rmdir()
            if found.get("stop_followup_http") is True:
                out=_no_claim(day,channel,"SP_DISCOVERY_TERMINAL_HTTP_STOP",
                              observed_http_requests_started=discovery_requests,
                              captured_originals=any(root.glob("official_sp_discovery_*.html")))
                _write_receipt(root,out)
                return out
            # R12 may be absent while other independently observed SP race links
            # are available. Keep those races eligible for isolated collection.
            if not sp_source_url and not (root / "sp_discovery_receipt.json").is_file():
                out=_no_claim(day,channel,found["state"],
                              observed_http_requests_started=discovery_requests,
                              captured_originals=any(root.glob("official_sp_discovery_*.html")))
                _write_receipt(root,out)
                return out
        if not sp_source_url and not live:
            out = _no_claim(day, channel, "SP_OFFICIAL_LINK_NOT_SUPPLIED_ZERO_HTTP",
                            observed_http_requests_started=0)
            write_sp_receipt(out)
            return out
        if live:
            from diagnostics.kyoto_sp_all12_observed_capture import capture_all
            try:
                # Conserve time for AES sealing and evidence upload before the
                # 12-minute SP job hard limit. Never start another race past 4 min.
                deadline=time.monotonic()+sp_seconds
                if transport_lease is not None:shared_sp_client.deadline=lambda:min(deadline,sp_absolute_deadline)
                plan=None
                plan_error=None
                if live:
                    try:
                        from diagnostics.kyoto_impl31_sp_gap_plan import get_plan
                        plan=get_plan(day,os.getenv("GITHUB_REPOSITORY",""),os.getenv("GITHUB_RUN_ID",""),deadline=deadline)
                        if plan is not None:
                            order=plan["race_order"]
                            if (not isinstance(order,(list,tuple)) or
                                any(type(n) is not int for n in order) or
                                sorted(order)!=list(range(1,13))):
                                raise ValueError("invalid_optional_race_order")
                    except Exception as exc:
                        # Optional ordering cannot veto independently proved links.
                        plan=None
                        plan_error=type(exc).__name__
                opts={"race_order":plan["race_order"]} if plan is not None else {}
                if plan is not None and isinstance(plan.get("market_order_by_race"),dict):
                    opts["market_order_by_race"]=plan["market_order_by_race"]
                multi = capture_all(root, day=day, opener=shared_sp_client,
                                    pacer=shared_sp_pacer,
                                    deadline_monotonic=deadline,**opts)
                out = _no_claim(day, channel, "SP_ALL12_OBSERVED_ANCHORS_ATTEMPTED",
                                observed_http_requests_started=discovery_requests + sum(
                                    x.get("network_requests_started", 0) for x in multi["races"].values()),
                                sp_races_attempted=sum(x["state"] != "NO_UNIQUE_SAVED_OFFICIAL_SP_ANCHOR"
                                                       for x in multi["races"].values()),
                                sp_races_with_racecard=sum(x.get("racecard_fetched", False)
                                                           for x in multi["races"].values()),
                                sp_all12_source_proof="PER_RACE_EVIDENCE_NOT_FULL_CERTIFICATION",
                                sp_gap_plan=plan,
                                sp_gap_plan_error_class=plan_error,
                                sp_discovery_pages_rejected=multi.get("discovery_pages_rejected",[]),
                                sp_discovery_state=found.get("state"),
                                sp_discovery_attempts=[{k:a[k] for k in ("state","error_class","bytes") if k in a} for a in found.get("attempts",[])],
                                sp_discovery_candidate_counts={str(k):v.get("candidate_count",0) for k,v in found.get("per_race_observed_navigation_candidates",{}).items()})
            except Exception as exc:
                out = _no_claim(day, channel, "SP_ALL12_CAPTURE_EXCEPTION",
                                error_class=type(exc).__name__)
            write_sp_receipt(out)
            return out
        try:
            result = capture_verified_sp_seed(
                root, race_day=day, race_number=12, source_url=sp_source_url,
                opener=shared_sp_client, include_odds=True, pacer=shared_sp_pacer)
            out = _no_claim(day, channel, result["state"],
                            observed_http_requests_started=discovery_requests+result.get("network_requests_started", 0),
                            captured_originals=bool(result.get("racecard_sha256")),
                            source_discovery_claim="EXTERNAL_INDEPENDENT_SP_LINK_UNVERIFIED_AT_RUNTIME")
        except Exception as exc:
            out = _no_claim(day, channel, "SP_CAPTURE_EXCEPTION",
                            error_class=type(exc).__name__)
        write_sp_receipt(out)
        return out


def _preserve_interrupted_originals(src: Path, day: str) -> None:
    """Flatten an interrupted PC capture without rewriting saved evidence.

    Nested observer receipt is retained separately when a wrapper failure
    receipt already exists. All provenance claims remain explicitly unverified.
    """
    # Preflight every known staging member before moving any source.
    # Unknown files, symlinks, oversized payloads and collisions still
    # fail closed; never upload them or silently discard the only original.
    from diagnostics.kyoto_nov15_encrypted_evidence import FILES,_file_cap
    from diagnostics.kyoto_g06_nested_bundle import bundle_g06,bundle_interrupted_g06,BundleError
    if src.is_symlink():raise ValueError("unsafe_interrupted_source")
    moves=[];dirs=[];targets=set()
    g06=src/"g06_unsealed"
    for child in sorted(src.iterdir()):
        if child.is_symlink():raise ValueError("unsafe_interrupted_source_entry")
        if child==g06:
            if not child.is_dir():raise ValueError("unsafe_interrupted_g06_source")
            continue
        if child.is_file():
            if child.name not in FILES or child.stat().st_size>_file_cap(child.name):
                raise ValueError("unexpected_interrupted_original")
            continue
        stage=re.fullmatch(r"sp_stage_(0[1-9]|1[0-2])",child.name)
        if not child.is_dir() or (child.name not in ("pc_originals","sp_discovery") and stage is None):
            raise ValueError("unknown_interrupted_stage")
        dirs.append(child)
        for item in sorted(child.iterdir()):
            if child.name=="pc_originals" and item.name=="g03_tmp" and item.is_dir() and not item.is_symlink():
                dirs.insert(0,item)
                for member in sorted(item.iterdir()):
                    name="g03_"+member.name
                    if (member.is_symlink() or not member.is_file() or name not in FILES
                            or member.stat().st_size>_file_cap(name)):
                        raise ValueError("unsafe_interrupted_g03_member")
                    target=src/name
                    if target.exists() or target.is_symlink() or target in targets:
                        raise ValueError("interrupted_original_collision")
                    targets.add(target);moves.append((member,target))
                continue
            if item.is_symlink() or not item.is_file():raise ValueError("unsafe_interrupted_stage_entry")
            if child.name=="pc_originals":
                name="observer_partial_receipt.json" if item.name=="receipt.json" else item.name
            elif child.name=="sp_discovery":
                name=item.name
                if not (re.fullmatch(r"official_sp_discovery_[1-6]\.html",name) or name=="sp_discovery_receipt.json"):
                    raise ValueError("unexpected_sp_discovery_member")
            else:
                name=f"r{stage.group(1)}_{item.name}"
            if name not in FILES or item.stat().st_size>_file_cap(name):
                raise ValueError("unexpected_interrupted_original")
            target=src/name
            if target.exists() or target.is_symlink() or target in targets:
                raise ValueError("interrupted_original_collision")
            targets.add(target);moves.append((item,target))
    # Recover market originals when the normal finally block was interrupted.
    # The existing G06 bundler independently validates its nested paths and
    # digests. Missing batch receipt gets a failure receipt, never success.
    if g06.is_dir():
        target=src/"g06_source_bundle.tar.gz"
        if target.exists() or target.is_symlink() or target in targets:
            raise ValueError("interrupted_g06_bundle_collision")
        entries=list(g06.rglob("*"))
        if any(p.is_symlink() or (not p.is_file() and not p.is_dir()) for p in entries):
            raise ValueError("unsafe_interrupted_g06_entry")
        if any(p.is_file() for p in entries):
            if (g06/"g06_batch_receipt.json").is_file():bundle_g06(g06,target)
            else:bundle_interrupted_g06(g06,target)
        else:
            # Empty known G06 staging contains no evidence bytes.
            shutil.rmtree(g06)
    for item,target in moves:item.rename(target)
    for child in dirs:child.rmdir()
    # Keep the original staged checkpoint and generate a reader-compatible
    # receipt. Replay errors must not discard the remaining raw files.
    try:
        from diagnostics.kyoto_g03_all_races import recover_interrupted_checkpoint
        recover_interrupted_checkpoint(src,day)
    except (ValueError,KeyError,TypeError,OSError,AttributeError):
        pass
    if not (src / "receipt.json").exists():
        from hashlib import sha256
        files={}
        for item in sorted(src.iterdir()):
            if item.is_symlink() or not item.is_file():
                raise ValueError("unsafe_interrupted_source_entry")
            raw=item.read_bytes()
            files[item.name]={"sha256":sha256(raw).hexdigest(),"bytes":len(raw)}
        _write_receipt(src,{
            "schema":"kyoto_interrupted_source_evidence.v1","day":day,
            "state":"PARTIAL_OR_INTERRUPTED_CAPTURE_UNAUTHENTICATED",
            "source_verified":False,"both_markets_verified":False,
            "prediction_ready":False,"actual_http_attempts":"UNKNOWN",
            "original_files_observed":files,
            "saved_at_utc":datetime.now(timezone.utc).isoformat(),
        })


def seal(day: str, source: str, destination: str, *, key: str, repo: str,
         run_id: str, salvage_partial=True):
    """Encrypt all gathered bytes, including a failed capture receipt.

    No plaintext originals are uploaded. A source-less preflight stop is a
    truthful zero-HTTP JSON artifact; no invented 'success' evidence.
    """
    validate_day(day, live=False)
    src = Path(source)
    dst = Path(destination)
    if dst.exists() or dst.is_symlink() or not dst.parent.is_dir():
        raise ValueError("seal_destination_must_not_exist")
    if not src.is_dir():
        # A missing directory is not evidence that the collector never ran.
        # Preserve the historical receipt schema for past frozen rehearsals;
        # for the upcoming weekend record an unknown request count.
        return record_pre_http_stop(dst,race_day=day,reason="SOURCE_DIRECTORY_ABSENT",http_count_known=False)
    # The existing crypto's day binding derives from target-day environment.
    if os.getenv("KYOTO_TARGET_DAY") != day:
        raise ValueError("crypto_day_binding_invalid")
    import tempfile
    from hashlib import sha256
    from diagnostics.kyoto_nov15_encrypted_evidence import encrypt_evidence,decrypt_evidence
    try:
        _preserve_interrupted_originals(src,day)
        # A successfully returned encrypt() alone is not an independent
        # read-back. Keep the original tree until the on-disk ciphertext
        # is authenticated and its complete plaintext inventory matches.
        with tempfile.TemporaryDirectory(prefix="kyoto_strict_seal_",dir=dst.parent) as tmp:
            stage=Path(tmp)/"encrypted"
            restored=Path(tmp)/"restored"
            result=encrypt_evidence(src,stage,key_hex=key,repo=repo,run_id=run_id)
            decrypt_evidence(stage,restored,key_hex=key,repo=repo,run_id=run_id)
            def inventory(folder):
                return {p.name:(p.stat().st_size,sha256(p.read_bytes()).hexdigest()) for p in folder.iterdir()}
            if inventory(src)!=inventory(restored):raise ValueError("strict_archive_roundtrip_mismatch")
            if dst.exists() or dst.is_symlink():raise ValueError("seal_destination_collision")
            stage.rename(dst)
            result["roundtrip_verified"]=True
    except (ValueError,OSError) as exc:
        if not salvage_partial:raise
        from diagnostics.kyoto_archive_salvage import salvage
        return salvage(src,dst,day=day,key=key,repo=repo,run_id=run_id,strict_error=type(exc).__name__)
    shutil.rmtree(src)
    return result


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--day", required=True,type=require_meeting_day)
    parser.add_argument("--channel",required=True,choices=sorted(CHANNELS))
    parser.add_argument("--source",required=True)
    parser.add_argument("--destination",required=True)
    parser.add_argument("--seal-only",action="store_true")
    args=parser.parse_args()
    if args.seal_only:
        seal(args.day,args.source,args.destination,
             key=os.getenv("ARCHIVE_KEY",""),repo=os.getenv("GITHUB_REPOSITORY",""),
             run_id=os.getenv("GITHUB_RUN_ID",""),salvage_partial=True)
        print("SOURCE_EVIDENCE_SEALED_OR_PRE_HTTP_STOP_RECORDED")
    else:
        rec=capture(args.day,args.channel,args.source,live=True,
                    sp_source_url=os.getenv("SP_INDEPENDENT_OFFICIAL_R12_URL",""))
        print(json.dumps({k:v for k,v in rec.items() if k not in ("source_url",)},
                         sort_keys=True))
if __name__=="__main__":
    main()
