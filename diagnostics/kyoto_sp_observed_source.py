"""SP original collection from independently saved official SP navigation.

This adapter deliberately does not synthesize SP CNAME tokens from PC values.
It reuses the existing SP navigation parser and bounded official transport.
"""
from __future__ import annotations
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
import json,time,os,tempfile
from diagnostics.jra_pc_sp_benchmark import observed_sp_race_links_from_saved_navigation
from diagnostics.jra_one_shot_market_capture import http_fetch, RequestPacer, LIMIT
from diagnostics.jra_odds_phase import source_odds_phase

class SPSourceError(ValueError):
    pass

from diagnostics.jra_one_shot_market_capture import persist_original_once

def checkpoint_sp_receipt(root,receipt):
    """Persist the current source identities before the next HTTP or parser.
    Incomplete is not a complete capture and never authorizes prediction."""
    root=Path(root);target=root/"sp_receipt.json";temp=None
    try:
        if target.is_symlink():raise SPSourceError("unsafe_sp_receipt")
        with tempfile.NamedTemporaryFile(mode="w",encoding="utf8",dir=root,prefix=".sp_receipt_",delete=False) as f:
            temp=Path(f.name);json.dump(receipt,f,ensure_ascii=False,sort_keys=True,indent=2)
            f.write("\n");f.flush();os.fsync(f.fileno())
        os.replace(temp,target)
    except (OSError,ValueError,TypeError) as exc:
        receipt["sp_checkpoint_error_class"]=type(exc).__name__
    finally:
        if temp is not None:
            try:temp.unlink(missing_ok=True)
            except OSError:pass

def capture_observed_sp(out, *, navigation_original, navigation_url, race_day,
                        navigation_captured_utc, race_number, opener,
                        pacer=None):
    """Collect one SP racecard through a *saved* official SP navigation anchor.

    Navigation is provided by the official SP navigation capture stage, not
    guessed by substituting PC CNAME or fabricated race identifiers.
    """
    if type(navigation_original) is not bytes or not 0 < len(navigation_original) <= LIMIT:
        raise SPSourceError("sp_navigation_original_missing")
    if type(race_number) is not int or not 1 <= race_number <= 12:
        raise SPSourceError("sp_race_number_invalid")
    try:
        nav_time=datetime.fromisoformat(navigation_captured_utc.replace("Z","+00:00"))
        if nav_time.utcoffset()!=timezone.utc.utcoffset(None):
            raise ValueError("not utc")
        links=observed_sp_race_links_from_saved_navigation(
            navigation_original, source_url=navigation_url,
            source_sha256=sha256(navigation_original).hexdigest(),
            race_day=race_day)
    except (ValueError,TypeError,AttributeError) as exc:
        raise SPSourceError("sp_navigation_provenance_invalid") from exc
    candidates=[x for x in links["race_links"] if x["race_number"]==race_number]
    if len(candidates)!=1:
        raise SPSourceError("sp_race_link_not_independently_observed")
    root=Path(out)
    if root.is_symlink() or root.exists() or not root.parent.is_dir():
        raise SPSourceError("sp_capture_directory_existing_or_invalid")
    root.mkdir()
    raw_path=root/"official_sp_navigation.html"
    raw_path.write_bytes(navigation_original)
    receipt={"schema":"kyoto_sp_observed_original.v1", "channel":"SP",
             "day":race_day, "race_number":race_number,
              "local_target_race_key":f"KYOTO:{race_day}:{race_number:02d}",
             "navigation_source_url":navigation_url,
             "navigation_sha256":sha256(navigation_original).hexdigest(),
             "navigation_captured_at_utc":navigation_captured_utc,
             "racecard_url":candidates[0]["url"],
             "racecard_fetched":False, "market_verified":False,
             "pc_sp_parity_verified":False, "network_requests_started":1}
    try:
        page=http_fetch(opener, "SP", candidates[0]["url"],
                        pacer=pacer or RequestPacer(min_gap_seconds=2.0))
        persist_original_once(root,"official_sp_racecard.html",page["raw"],page)
        receipt.update(racecard_sha256=page["sha256"],
                       racecard_bytes=page["bytes"],
                       racecard_captured_at_utc=page["captured_at_utc"],
                       racecard_fetched=True)
        receipt["state"]="SP_ORIGINAL_CAPTURED_NOT_ROSTER_VERIFIED"
    except Exception as exc:
        receipt["state"]="SP_FETCH_FAILED_ORIGINAL_NAVIGATION_RETAINED"
        receipt["error_class"]=type(exc).__name__
    (root/"sp_receipt.json").write_text(
        json.dumps(receipt,ensure_ascii=False,sort_keys=True,indent=2)+"\n",
        encoding="utf8")
    return receipt

def capture_verified_sp_seed(originals, *, race_day, race_number, source_url,
                             opener, pacer=None, include_odds=False, market_order=None):
    """Independently sourced official SP racecard, not a transformed PC URL.

    The seed must be observed outside the PC navigation chain (e.g. official
    SP search result). It is not evidence of a general future-day discovery
    mechanism. Saves raw bytes *before* testing the SP HTML structure.
    """
    from urllib.parse import urlsplit, parse_qs
    import re
    root=Path(originals)
    if not root.is_dir() or root.is_symlink():
        raise SPSourceError("shared_originals_missing")
    for name in ("official_sp_racecard.html","sp_receipt.json"):
        if (root/name).exists() or (root/name).is_symlink():
            raise SPSourceError("sp_original_already_exists")
    url=urlsplit(source_url)
    try:
        query=parse_qs(url.query,strict_parsing=True)
        token=query["CNAME"][0]
    except (KeyError,ValueError,IndexError):
        raise SPSourceError("sp_source_url_invalid")
    if (url.scheme!="https" or url.netloc not in ("sp.jra.jp","app.jra.jp")
        or url.path!="/JRADB/accessD.html" or url.fragment
        or set(query)!={"CNAME"} or len(query["CNAME"])!=1
        or not re.fullmatch(r"sw[A-Za-z0-9]+/[A-Za-z0-9]+",token)
        or race_day not in token or
        not re.search(rf"{race_number:02d}{race_day}",token)):
        raise SPSourceError("sp_source_url_unverified")
    receipt={"schema":"kyoto_sp_seed_capture.v1","channel":"SP",
             "day":race_day,"race_number":race_number,
              "local_target_race_key":f"KYOTO:{race_day}:{race_number:02d}",
             "observed_sp_source_url":source_url,
             "source_discovery":"INDEPENDENT_SP_OFFICIAL_RESULT",
             "network_requests_started":1,
             "racecard_fetched":False,"market_verified":False,
             "pc_sp_parity_verified":False}
    shared_pacer=pacer or RequestPacer(min_gap_seconds=2.0)
    receipt["state"]="SP_RAW_CAPTURE_IN_PROGRESS"
    receipt["capture_complete"]=False
    checkpoint_sp_receipt(root,receipt)
    try:
        request_start=time.monotonic()
        page=http_fetch(opener,"SP",source_url,
                        pacer=shared_pacer)
        receipt["racecard_elapsed_ms"]=round((time.monotonic()-request_start)*1000,2)
        persist_original_once(root,"official_sp_racecard.html",page["raw"],page)
        receipt.update(state="SP_ORIGINAL_CAPTURED_NOT_ROSTER_VERIFIED",
                       racecard_fetched=True,
                       racecard_sha256=page["sha256"],
                       racecard_bytes=page["bytes"],
                       racecard_captured_at_utc=page["captured_at_utc"])
        checkpoint_sp_receipt(root,receipt)
        if include_odds:
            _capture_sp_observed_markets(
                root,opener,page["raw"],source_url,race_day,
                race_number,receipt,shared_pacer,market_order=market_order)
    except Exception as exc:
        receipt["state"]="SP_HTTP_FAILED"
        receipt["error_class"]=type(exc).__name__
    receipt["capture_complete"]=receipt.get("racecard_fetched") is True and (not include_odds or receipt.get("sp_market_stage")=="RAW_COLLECTION_COMPLETE")
    checkpoint_sp_receipt(root,receipt)
    return receipt


def _capture_sp_observed_markets(root, opener, racecard, referer,
                                 day, number, receipt, pacer, *, market_order=None):
    from urllib.parse import urlsplit
    source_host=urlsplit(referer).hostname
    if source_host not in ("sp.jra.jp","app.jra.jp"):
        raise SPSourceError("unapproved_sp_market_referer_host")
    """Capture menu and both markets only through saved on-page SP actions."""
    from types import SimpleNamespace
    from diagnostics.jra_one_shot_market_capture import (
        exact_odds_action,observed_next_market_action,SourceChainError)
    from diagnostics.jra_official_market_navigation import (
        find_market_links,MarketNavigationError)
    receipt["sp_odds_originals_verified"]=False
    receipt["sp_market_stage"]="RACECARD_ACTION"
    receipt["sp_market_phase_history"]=[]
    try:
        token=exact_odds_action(racecard,"SP",race_day=day,race_number=number)
        seen={token}
        receipt["sp_market_stage"]="MENU_HTTP"
        receipt["network_requests_started"]+=1
        page=http_fetch(opener,"SP",f"https://{source_host}/JRADB/accessO.html",
                        cname=token,referer=referer,pacer=pacer)
        persist_original_once(root,"official_sp_odds_menu.html",page["raw"],page)
        receipt["sp_odds_menu_sha256"]=page["sha256"]
        receipt["sp_odds_menu_captured_at_utc"]=page["captured_at_utc"]
        receipt["sp_odds_menu_action"]=token
        checkpoint_sp_receipt(root,receipt)
        menu=page["raw"]
        links=None
        spec=SimpleNamespace(race_day=day,race_number=number)
        for idx in range(3):
            receipt["sp_market_stage"]="MENU_LINK_DISCOVERY"
            phase=source_odds_phase(menu)
            receipt["sp_market_phase_history"].append({"page_index":idx,"phase":phase})
            # A menu phase is not a certification of either individual market.
            # Retain and follow exact independently observed links as raw evidence.
            # The separate prestart bridge still checks each original and timestamp.
            try:
                links=find_market_links(
                    menu,expected_race_day=day,
                    expected_race_number=number,expected_host=source_host,allow_partial=True)
                receipt["sp_market_link_states"]=links["market_link_states"]
                receipt["sp_observed_market_action_sha256"]={m:v["cname_sha256"] for m,v in links["markets"].items()}
                break
            except MarketNavigationError:
                if phase in ("FINAL","NOT_PUBLISHED"):
                    receipt["sp_market_state"]="FINAL_OR_UNPUBLISHED"
                    return
                if idx==2:
                    receipt["sp_market_state"]="NAVIGATION_NOT_OBSERVED"
                    return
                receipt["sp_market_stage"]="NEXT_MENU_ACTION"
                token=observed_next_market_action(menu,"SP",spec,step=idx)
                if token in seen:
                    receipt["sp_market_state"]="CYCLE_REJECTED"
                    return
                seen.add(token)
                receipt["sp_market_stage"]="NEXT_MENU_HTTP"
                receipt["network_requests_started"]+=1
                page=http_fetch(opener,"SP",f"https://{source_host}/JRADB/accessO.html",
                                cname=token,referer=f"https://{source_host}/JRADB/accessO.html",
                                pacer=pacer)
                name=f"official_sp_odds_navigation_{idx+1}.html"
                persist_original_once(root,name,page["raw"],page)
                receipt[f"sp_odds_navigation_{idx+1}_sha256"]=page["sha256"]
                receipt[f"sp_odds_navigation_{idx+1}_captured_at_utc"]=page["captured_at_utc"]
                receipt[f"sp_odds_navigation_{idx+1}_action"]=token
                checkpoint_sp_receipt(root,receipt)
                menu=page["raw"]
        if links is None:
            return
        default=("quinella","bracket_quinella")
        order=tuple(market_order) if isinstance(market_order,(tuple,list)) and tuple(market_order) in (default,default[::-1]) else default
        if order!=default:receipt["sp_market_request_order"]=list(order)
        for market in order:
            if market not in links["markets"]:continue
            item=links["markets"][market]
            receipt["sp_market_stage"]="MARKET_HTTP:"+market
            receipt["network_requests_started"]+=1
            try:
                page=http_fetch(opener,"SP",item["official_post_url"],
                                cname=item["cname"],
                                referer=f"https://{source_host}/JRADB/accessO.html",
                                pacer=pacer)
            except Exception as exc:
                # Transport classification is independent of the meeting date.
                from urllib.error import HTTPError, URLError
                transient=(isinstance(exc,HTTPError) and exc.code in (404,408,500,502,503,504)) or isinstance(exc,(TimeoutError,ConnectionError)) or (isinstance(exc,URLError) and not isinstance(exc,HTTPError) and isinstance(exc.reason,(TimeoutError,ConnectionError)))
                receipt[f"sp_{market}_error_class"]=type(exc).__name__
                if isinstance(exc,HTTPError):
                    receipt[f"sp_{market}_http_status"]=exc.code
                if not transient:
                    receipt["sp_market_terminal_stage"]=receipt["sp_market_stage"]
                    break
                # A different, independently observed market remains eligible.
                # No retry of this action and no bypass of refusal/rate limit.
                continue
            persist_original_once(root,f"official_sp_{market}_odds.html",page["raw"],page)
            receipt[f"sp_{market}_sha256"]=page["sha256"]
            receipt[f"sp_{market}_captured_at_utc"]=page["captured_at_utc"]
            receipt[f"sp_{market}_action"]=item["cname"]
            checkpoint_sp_receipt(root,receipt)
            try:
                receipt[f"sp_{market}_source_phase"]=source_odds_phase(page["raw"])
            except (ValueError,TypeError,AttributeError):
                receipt[f"sp_{market}_source_phase"]="PHASE_UNVERIFIED"
        receipt["sp_market_stage"]="RAW_COLLECTION_COMPLETE"
        n=sum(f"sp_{m}_sha256" in receipt for m in ("quinella","bracket_quinella"))
        receipt["sp_market_state"]=("BOTH_RAW_MARKET_ORIGINALS_CAPTURED_UNVALIDATED" if n==2 else "PARTIAL_RAW_MARKET_ORIGINALS_CAPTURED_UNVALIDATED" if n==1 else "MARKET_PATH_UNAVAILABLE")
    except Exception as exc:
        receipt["sp_market_state"]="MARKET_PATH_UNAVAILABLE"
        receipt["sp_market_error_class"]=type(exc).__name__
        receipt["sp_market_error_stage"]=receipt["sp_market_stage"]
        if isinstance(exc,SourceChainError) and __import__("re").fullmatch(r"[a-z0-9_]{1,120}",str(exc)):
            receipt["sp_market_error_code"]=str(exc)


def compare_saved_pc_sp(originals, *, race_day):
    """Purely offline roster parity; equal horse number, frame, and name required."""
    from diagnostics.jra_pc_sp_benchmark import pc_rows,sp_rows
    root=Path(originals)
    pc=root/"official_racecard.html"
    sp=root/"official_sp_racecard.html"
    result={"schema":"kyoto_pc_sp_original_comparison.v1",
            "day":race_day,"PC":{"captured":pc.is_file()},
            "SP":{"captured":sp.is_file()},
            "full_roster_parity_verified":False,
            "channel_preference_certified":False}
    if not sp.is_file() or not pc.is_file():
        result["state"]="NEED_BOTH_ORIGINALS"
        return result
    try:
        receipt=json.loads((root/"receipt.json").read_text(encoding="utf8"))
        sp_receipt=json.loads((root/"sp_receipt.json").read_text(encoding="utf8"))
        race=receipt["racecard_number"]
        if (receipt.get("day")!=race_day or sp_receipt.get("day")!=race_day
            or sp_receipt.get("race_number")!=race
            or sha256(pc.read_bytes()).hexdigest()!=receipt.get("racecard_sha256")
            or sha256(sp.read_bytes()).hexdigest()!=sp_receipt.get("racecard_sha256")):
            raise ValueError("race_identity_or_digest_mismatch")
        result["race_number"]=race
        pc_parsed=pc_rows(pc.read_bytes(),race,
                          meeting_date=f"{race_day[:4]}-{race_day[4:6]}-{race_day[6:]}")
        sp_parsed=sp_rows(sp.read_bytes())
        result["PC"].update(captured=True,runner_count=len(pc_parsed),
                            sha256=receipt["racecard_sha256"])
        result["SP"].update(captured=True,runner_count=len(sp_parsed),
                            sha256=sp_receipt["racecard_sha256"])
        result["PC"]["elapsed_ms"]=receipt.get("racecard_elapsed_ms")
        result["SP"]["elapsed_ms"]=sp_receipt.get("racecard_elapsed_ms")
        result["PC"]["bytes"]=len(pc.read_bytes())
        result["SP"]["bytes"]=len(sp.read_bytes())
        result["single_sample_speed_winner"]=(
            "PC" if isinstance(result["PC"]["elapsed_ms"],(int,float))
                    and isinstance(result["SP"]["elapsed_ms"],(int,float))
                    and result["PC"]["elapsed_ms"]<result["SP"]["elapsed_ms"]
            else "SP" if isinstance(result["PC"]["elapsed_ms"],(int,float))
                    and isinstance(result["SP"]["elapsed_ms"],(int,float))
                    and result["SP"]["elapsed_ms"]<result["PC"]["elapsed_ms"]
            else None)
        result["full_roster_parity_verified"]=pc_parsed==sp_parsed
        result["state"]=("ROSTER_PARITY_MATCH" if pc_parsed==sp_parsed
                         else "ROSTER_PARITY_MISMATCH")
    except (ValueError,KeyError,TypeError,OSError) as exc:
        result["state"]="ROSTER_COMPARISON_UNVERIFIED"
        result["error_class"]=type(exc).__name__
    return result
