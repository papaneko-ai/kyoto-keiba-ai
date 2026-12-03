"""Verify saved PC/SP market originals independently; no network or URL synthesis."""
from __future__ import annotations
import json
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
from diagnostics.jra_market_source_chain import _html_race_identity
from diagnostics.jra_official_market_navigation import find_market_links
from diagnostics.jra_odds_matrix_parser import parse_matrix
from diagnostics.kyoto_g06_roster_aware_bracket import parse_bracket_with_roster
from diagnostics.jra_market_integrity_gate import MarketEvidence, check

MARKETS=("quinella","bracket_quinella")
FILES={"quinella":"quinella_original.html","bracket_quinella":"bracket_quinella_original.html"}

def index_request_steps(receipt):
    """Canonical per-step inventory: malformed siblings cannot veto good bytes.

    Conflicting duplicates are never resolved by list order. A conflict in a
    shared navigation dependency blocks that chain; a market conflict blocks
    only that market. The receipt and original files remain untouched.
    """
    rows=receipt.get("request_receipts")
    if not isinstance(rows,list):raise ValueError("request_inventory_invalid")
    groups={};invalid=[]
    for row in rows:
        if not isinstance(row,dict) or not isinstance(row.get("step"),str) or not row["step"]:
            invalid.append("INVALID_REQUEST_STEP");continue
        name=row["step"]
        groups.setdefault(name,{})[json.dumps(row,sort_keys=True,ensure_ascii=False)]=row
    conflicts=sorted(name for name,group in groups.items() if len(group)>1)
    steps={name:next(iter(group.values())) for name,group in groups.items() if len(group)==1}
    if any(name in ("racecard","odds_menu") or name.startswith("odds_navigation_") for name in conflicts):
        raise ValueError("shared_navigation_receipt_conflict")
    return steps,conflicts,invalid

def _read_verified(directory,name,step):
    path=directory/name
    if path.is_symlink() or not path.is_file():
        raise ValueError("original_missing")
    raw=path.read_bytes()
    if not raw or len(raw)!=step.get("bytes") or sha256(raw).hexdigest()!=step.get("sha256"):
        raise ValueError("original_receipt_mismatch")
    return raw

def _utc(value):
    if not isinstance(value,str):
        raise ValueError("invalid_utc")
    dt=datetime.fromisoformat(value.replace("Z","+00:00"))
    if dt.tzinfo is None or dt.utcoffset()!=timezone.utc.utcoffset(None):
        raise ValueError("non_utc_time")
    return dt

def saved_sunday_sp_navigation(directory,steps,race_spec,cutoff):
    """Reopen actual same-day SP card and every observed POST in saved chain.
    Called inside authenticated original replay, never synthesizes a route.
    """
    from urllib.parse import urlsplit
    from diagnostics.kyoto_acquisition_context import observed_meeting_day
    from diagnostics.kyoto_impl31_sp_saved_roster_audit import exact_mobile_race
    from diagnostics.jra_one_shot_market_capture import exact_odds_action,observed_next_market_action
    first=steps["racecard"]
    url=first["requested_url"]
    if (not exact_mobile_race(url,race_spec.race_day,race_spec.race_number)
        or (race_spec.sp_racecard_url and race_spec.sp_racecard_url!=url)
        or first.get("response_url")!=url or first.get("method")!="GET"):
        raise ValueError("saved_sp_card_origin")
    host=urlsplit(url).netloc
    post_url=f"https://{host}/JRADB/accessO.html"
    start=_utc(first["captured_at_utc"])
    if observed_meeting_day(start)!=race_spec.race_day or start>=cutoff:
        raise ValueError("saved_sp_card_time")
    raw=_read_verified(directory,"official_racecard.html",first)
    if not _html_race_identity(raw,race_spec.race_day,race_spec.venue,race_spec.race_number):
        raise ValueError("saved_sp_card_identity")
    token=exact_odds_action(raw,"SP",race_day=race_spec.race_day,race_number=race_spec.race_number)
    nav=sorted(k for k in steps if k.startswith("odds_navigation_"))
    if nav not in ([],["odds_navigation_1"],["odds_navigation_1","odds_navigation_2"]):
        raise ValueError("saved_sp_navigation_gap")
    for i,name in enumerate(["odds_menu",*nav]):
        st=steps[name]
        stamp=_utc(st["captured_at_utc"])
        if (st.get("requested_url")!=post_url or st.get("response_url")!=post_url
            or st.get("method")!="POST" or st.get("observed_action_token")!=token
            or observed_meeting_day(stamp)!=race_spec.race_day or not start<=stamp<cutoff):
            raise ValueError("saved_sp_navigation_origin_action_time")
        raw=_read_verified(directory,"official_"+name+".html",st)
        start=stamp
        if i<len(nav):
            token=observed_next_market_action(raw,"SP",race_spec,step=i)
    if not _html_race_identity(raw,race_spec.race_day,race_spec.venue,race_spec.race_number):
        raise ValueError("saved_sp_menu_identity")
    return host

def verified_navigation_inventory(directory,steps,race_spec,cutoff):
    """Verify every observed intermediate page, not only the last menu.
    A legacy receipt without transport fields stays a byte/UTC proof, not
    proof of a reconstructed POST chain. Never discard independently saved
    raw observations merely because a navigation proof is incomplete.
    """
    from diagnostics.kyoto_acquisition_context import observed_meeting_day
    nav=sorted(k for k in steps if k.startswith("odds_navigation_"))
    if nav not in ([],["odds_navigation_1"],["odds_navigation_1","odds_navigation_2"]):
        raise ValueError("saved_navigation_gap")
    disk={p.name for p in directory.glob("official_odds_navigation_*.html")}
    if disk!={"official_"+k+".html" for k in nav}:
        raise ValueError("saved_navigation_inventory_mismatch")
    prev=None
    for key in ("racecard","odds_menu",*nav):
        item=steps[key]
        raw=_read_verified(directory,"official_"+key+".html",item)
        stamp=_utc(item["captured_at_utc"])
        if observed_meeting_day(stamp)!=race_spec.race_day or stamp>=cutoff or (prev is not None and stamp<prev):
            raise ValueError("saved_navigation_time_order")
        prev=stamp
    return nav

def observed_market_origin(directory,steps,race_spec,cutoff,channel):
    """Select by observed source role, never by a particular meeting date.

    Retain the historical replay interface for old receipts without complete
    transport metadata. A modern racecard route must prove its entire saved
    navigation chain; an incomplete new-host claim cannot downgrade to legacy.
    """
    from urllib.parse import urlsplit
    from diagnostics.kyoto_acquisition_context import official_hosts
    from diagnostics.kyoto_impl31_sp_saved_roster_audit import exact_mobile_race
    spec_url=getattr(race_spec,"pc_racecard_url" if channel=="PC" else "sp_racecard_url","") or ""
    first=steps.get("racecard",{})
    observed_url=first.get("requested_url","") or ""
    spec_host=urlsplit(spec_url).hostname
    observed_host=urlsplit(observed_url).hostname
    allowed=official_hosts(channel)
    if any(h and h not in allowed for h in (spec_host,observed_host)):
        raise ValueError("saved_market_origin_unapproved")
    if spec_host and observed_host and spec_host!=observed_host:
        raise ValueError("saved_market_origin_conflict")
    host=observed_host or spec_host or allowed[0]
    verified_navigation_inventory(directory,steps,race_spec,cutoff)
    if channel=="SP":
        modern=host=="app.jra.jp" or bool(first.get("response_url")) or any(
            u and exact_mobile_race(u,race_spec.race_day,race_spec.race_number)
            for u in (spec_url,observed_url))
        if modern:
            return saved_sunday_sp_navigation(directory,steps,race_spec,cutoff),True
    return host,False

def observe_saved_market_originals(folder, *, race_id=None):
    """Replay individually bound bytes without requiring roster, menu or cutoff.
    This output is research evidence, never an odds certification.
    """
    from diagnostics.jra_odds_matrix_parser import market_observation_reference
    folder=Path(folder);observations=[]
    for channel,subdirectory in (("PC","pc"),("SP","sp"),("PC","pc_recovery"),("SP","sp_recovery")):
        directory=folder/subdirectory;receipt=directory/"receipt.json"
        try:
            if receipt.is_symlink() or not receipt.is_file():continue
            rec=json.loads(receipt.read_text(encoding="utf8"))
            if rec.get("channel")!=channel or (race_id is not None and rec.get("race_id")!=race_id):continue
            rows=rec.get("request_receipts")
            if not isinstance(rows,list):continue
            for market in MARKETS:
                claims={}
                for step in rows:
                    if not isinstance(step,dict) or step.get("step")!=market:continue
                    try:
                        raw=_read_verified(directory,FILES[market],step)
                        stamp=_utc(step["captured_at_utc"]).isoformat()
                        obs=market_observation_reference(raw,market,channel=channel,stamp=stamp)
                        claims[(obs["source_sha256"],stamp)]={"subdirectory":subdirectory,"filename":FILES[market],
                            "receipt_race_id":rec.get("race_id"),**obs}
                    except (ValueError,KeyError,TypeError,OSError,AttributeError):continue
                # Retain competing observed times; only exact duplicates collapse.
                observations.extend(claims[k] for k in sorted(claims))
        except (ValueError,KeyError,TypeError,OSError,AttributeError):continue
    return observations

def recover_saved_markets(folder, *, race_spec,active_runners,verified_start_utc,observe=True):
    """Keep individually verified market and time, never equate cross-channel quotes."""
    folder=Path(folder)
    from diagnostics.kyoto_acquisition_context import observed_meeting_day
    cutoff=_utc(verified_start_utc)
    verified={}
    blocked=[]
    observations=observe_saved_market_originals(folder,race_id=race_spec.race_id) if observe else []
    for channel,subdirectory in (("PC","pc"),("SP","sp"),
                                 ("PC","pc_recovery"),("SP","sp_recovery")):
        directory=folder/subdirectory
        receipt_file=directory/"receipt.json"
        if receipt_file.is_symlink() or not receipt_file.is_file():
            continue
        try:
            rec=json.loads(receipt_file.read_text(encoding="utf-8"))
            if rec.get("race_id")!=race_spec.race_id or rec.get("channel")!=channel:
                raise ValueError("receipt_race_channel_mismatch")
            if rec.get("state") in ("REJECT_FINAL_ODDS","OFFICIAL_NOT_PUBLISHED","CUTOFF_PASSED_NO_HTTP","WAIT_FOR_OFFICIAL_SALES"):
                raise ValueError("unsafe_market_phase")
            steps,conflicts,invalid=index_request_steps(rec)
            for name in conflicts:blocked.append({"channel":channel,"market":name if name in MARKETS else None,"reason":"CONFLICTING_REQUEST_STEP"})
            for reason in invalid:blocked.append({"channel":channel,"market":None,"reason":reason})
            if "racecard" not in steps or "odds_menu" not in steps:
                raise ValueError("missing_racecard_or_menu_receipt")
            racecard=_read_verified(directory,"official_racecard.html",steps["racecard"])
            if not _html_race_identity(racecard,race_spec.race_day,race_spec.venue,race_spec.race_number):
                raise ValueError("racecard_identity_mismatch")
            menu_step="odds_menu"
            nav=sorted((k for k in steps if k.startswith("odds_navigation_")),key=lambda s:int(s.rsplit("_",1)[-1]))
            if nav:
                menu_step=nav[-1]
            menu_file=("official_odds_menu.html" if menu_step=="odds_menu"
                       else "official_odds_navigation_"+menu_step.rsplit("_",1)[-1]+".html")
            menu=_read_verified(directory,menu_file,steps[menu_step])
            if not _html_race_identity(menu,race_spec.race_day,race_spec.venue,race_spec.race_number):
                raise ValueError("menu_identity_mismatch")
            host,strict_mobile=observed_market_origin(directory,steps,race_spec,cutoff,channel)
            links=find_market_links(menu,expected_race_day=race_spec.race_day,
                expected_race_number=race_spec.race_number,expected_host=host,allow_partial=True)
            if links["source_final_odds_detected"]:
                raise ValueError("final_odds_menu")
            for market in MARKETS:
                if market not in steps:
                    continue
                try:
                    step=steps[market]
                    raw=_read_verified(directory,FILES[market],step)
                    if not _html_race_identity(raw,race_spec.race_day,race_spec.venue,race_spec.race_number):
                        raise ValueError("market_identity_mismatch")
                    if _utc(step["captured_at_utc"])>=cutoff or _utc(steps[menu_step]["captured_at_utc"])>=cutoff:
                        raise ValueError("after_start")
                    link=links["markets"][market]
                    if strict_mobile and (step.get("response_url")!=link["official_post_url"] or observed_meeting_day(_utc(step["captured_at_utc"]))!=race_spec.race_day or _utc(step["captured_at_utc"])<_utc(steps[menu_step]["captured_at_utc"])):
                        raise ValueError("saved_sp_market_origin_time")
                    if (step.get("requested_url")!=link["official_post_url"] or
                        step.get("observed_action_token")!=link["cname"] or step.get("method")!="POST"):
                        raise ValueError("unobserved_market_action")
                    from diagnostics.kyoto_impl30_cancelled_market import parse_current_market
                    parsed,effective=parse_current_market(raw,market,active_runners,racecard=racecard,
                        racecard_utc=steps["racecard"]["captured_at_utc"],market_utc=step["captured_at_utc"],
                        start_utc=verified_start_utc,day=race_spec.race_day,race=race_spec.race_number)
                    if parsed["historical_final_detected"]:
                        raise ValueError("final_odds_original")
                    quotes=tuple((p["pair"][0],p["pair"][1],p["odds"]) for p in parsed["pairs"])
                    validation=check(MarketEvidence(race_spec.race_id,market,"LIVE_PRE_RACE",
                        step["requested_url"],step["captured_at_utc"],step["sha256"],len(raw),
                        tuple(effective),quotes,True,True),
                        race_start_utc=verified_start_utc,source_bytes=raw)
                    if not validation["usable"]:
                        raise ValueError("market_gate:"+validation["reason"])
                    row={"channel":channel,"source_url":step["requested_url"],
                        "sha256":step["sha256"],"captured_at_utc":step["captured_at_utc"],
                        "pair_count":len(quotes),"cancelled_horses":parsed.get("cancelled_horses",[]),"source_menu_sha256":steps[menu_step]["sha256"]}
                    verified.setdefault(market,[]).append(row)
                except (ValueError,KeyError,TypeError,IndexError,AttributeError,OSError) as exc:
                    blocked.append({"channel":channel,"market":market,"reason":str(exc)[:150]})
        except (ValueError,KeyError,TypeError,IndexError,AttributeError,OSError) as exc:
            blocked.append({"channel":channel,"market":None,"reason":str(exc)[:150]})
    attempts={}
    for market in MARKETS:
        if market in verified:
            candidates=sorted(verified[market],key=lambda x:(x["captured_at_utc"],x["channel"]))
            attempts[market]={"state":"VERIFIED","selected":candidates[0],"candidates":candidates}
        else:
            attempts[market]={"state":"PENDING_RECOVERY","selected":None,"candidates":[]}
    good=all(attempts[m]["state"]=="VERIFIED" for m in MARKETS)
    selected=[attempts[m]["selected"] for m in MARKETS if attempts[m]["selected"]]
    # Never merge incompatible active rosters. Preserve verified individual
    # observations for diagnosis, but block combined market certification.
    conflict=len({tuple(x.get("cancelled_horses",[])) for x in selected})>1
    if conflict:
        good=False
        blocked.append({"channel":None,"market":None,"reason":"cross_market_cancellation_conflict"})
    return {"schema":"kyoto_g06_item_level_recovery.v1","race_id":race_spec.race_id,
        "markets":attempts,"blocked_evidence":blocked,"both_markets_verified":good,
        **({"market_original_observations":observations} if observations else {}),
        "cancellation_conflict":conflict,
        "mixed_channel":good and len({x["channel"] for x in selected})>1,
        "simultaneous_snapshot_asserted":False,"prediction_ready":False,
        "g06_certified":False,"network_requests":0}
