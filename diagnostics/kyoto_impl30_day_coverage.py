"""Day-wide source coverage from independently revalidated saved originals.

A source observation is not a model input or settlement certificate. Keep
one registered roster denominator per race, original SHA/UTC and run ID.
Dynamic observations may change over time; identical-time disagreements and
different registered rosters remain conflicts, never silently combined.
"""
from datetime import date,datetime,timezone
from zoneinfo import ZoneInfo
from diagnostics.kyoto_acquisition_context import valid_meeting_day
from hashlib import sha256
from pathlib import Path
import json,re,tarfile,tempfile
from diagnostics.kyoto_g03_independent_partial import verify_partial
from diagnostics.kyoto_g03_to_g06_input_adapter import records_from_g03
from diagnostics.kyoto_g04_all_horse_profiles import _utc,_metadata
from diagnostics.kyoto_impl30_profile_resume import candidates
from diagnostics.jra_prior_form_offline import parse_horse_history
from diagnostics.kyoto_g05_conditions import _race_fields,_body_weights
from diagnostics.kyoto_g06_nested_bundle import verify_bundle
from diagnostics.kyoto_g06_item_level_recovery import recover_saved_markets
from bs4 import BeautifulSoup

MARKETS=("quinella","bracket_quinella")
TRACK=("weather","turf_going","dirt_going")
TRACK_EXTRA=("turf_moisture_finish_pct","turf_moisture_turn4_pct","dirt_moisture_finish_pct","dirt_moisture_turn4_pct")
HORSE=("profile","prior_form","body_weight_kg","body_weight_change_kg","workout")
DAYS=("20261121","20261122","20261128","20261129")

def digest(value):
    return sha256(json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(",",":"),allow_nan=False).encode()).hexdigest()

def proof(sha,utc,value=None):
    if not isinstance(sha,str) or not re.fullmatch(r"[0-9a-f]{64}",sha):raise ValueError("invalid_original_digest")
    return {"sha256":sha,"utc":_utc(utc).isoformat(),"value_digest":digest(value)}

def independent_track(root,day):
    """Replay the independent official track original, not its summary flags."""
    from diagnostics.kyoto_g05_official_track import parse_kyoto_track,MAX_HTML
    original=root/"g05_official_kyoto_track.html"
    receipt=root/"g05_track_receipt.json"
    if any(p.is_symlink() or not p.is_file() or not 0<p.stat().st_size<=MAX_HTML for p in (original,receipt)):
        return {}
    try:
        stored=json.loads(receipt.read_text(encoding="utf8"))
        stamp=_utc(stored["captured_at_utc"])
        requested=_utc(stored["requested_at_utc"])
        if stamp.strftime("%Y%m%d")!=day or requested.strftime("%Y%m%d")!=day or requested>stamp:return {}
        replay=parse_kyoto_track(original.read_bytes(),day,stored["source_url"],stamp.isoformat())
        if replay["same_day_official_meeting_heading_verified"] is not True:return {}
        # Legacy authenticated originals remain usable; revalidate their
        # immutable metadata and never grant credit to old value claims.
        new_keys={"condition_observation_utc","moisture_observation_utc","undated_moisture_observations"}
        expected={**replay,"requested_at_utc":requested.isoformat()}
        if stored!=expected:
            legacy_keys=set(expected)-new_keys
            immutable=legacy_keys-set(TRACK+TRACK_EXTRA)-{"state"}
            if set(stored)!=legacy_keys or any(stored[k]!=expected[k] for k in immutable):return {}
            if any(stored[k] is not None and stored[k]!=expected[k] for k in TRACK+TRACK_EXTRA if expected[k] is not None):return {}
        return {k:{**proof(replay["source_sha256"],stamp.isoformat(),replay[k]),
                   "source_kind":"OFFICIAL_INDEPENDENT_TRACK_PAGE","publication_time_independently_verified":False}
                for k in TRACK+TRACK_EXTRA if replay.get(k) is not None}
    except (OSError,ValueError,KeyError,TypeError,AttributeError):return {}

def extract_slot(root,day,run_id,*,market_planning_only=False,planning_checkpoint=None):
    """Called inside authenticated decryption scope, no extra downloads/HTTP."""
    if not valid_meeting_day(day) or not str(run_id).isdigit():raise ValueError("slot_identity")
    if planning_checkpoint is not None and (not market_planning_only or not callable(planning_checkpoint)):
        raise ValueError("planning_checkpoint_scope")
    root=Path(root)
    track={} if market_planning_only else independent_track(root,day)
    try:
        verified=verify_partial(root,expected_day=day)["verified_race_numbers"]
        g03=json.loads((root/"g03_receipt.json").read_text(encoding="utf8"))
    except (OSError,ValueError,KeyError,TypeError):
        if not track:raise
        # Track evidence survives an unrelated racecard failure. No roster
        # or race coverage is inferred from the course-level page.
        return {"day":day,"run_id":str(run_id),"races":{},"independent_track":track}
    # Market authorization/sales timing is not a condition for the other
    # independently authenticated fields in the same original.
    market_input_error=None
    try:records=records_from_g03(root,day=day,skip_invalid_races=True)
    except (OSError,ValueError,KeyError,TypeError,AttributeError) as exc:
        records={}
        market_input_error=type(exc).__name__
    profiles={}
    if not market_planning_only:
        try:profiles=candidates(root,day,run_id,include_partial=True)
        except (ValueError,TypeError,KeyError,OSError):profiles={}
    output={}
    for race in verified:
        original=g03["races"][str(race)]
        roster=original["runners"]
        start=datetime.fromisoformat(f"{day[:4]}-{day[4:6]}-{day[6:]}T{original['start_time_jst']}:00").replace(tzinfo=ZoneInfo("Asia/Tokyo")).astimezone(timezone.utc).isoformat()
        named=tuple((h["number"],h["frame"],h["name"]) for h in roster)
        # Link token is part of the identity digest, never exported in plaintext.
        identity=digest([(h["number"],h["frame"],h["name"],h["profile_navigation"]) for h in roster])
        p=root/f"g03_official_racecard_{race:02d}.html"
        raw=p.read_bytes()
        stamp=original["captured_at_utc"]
        src=proof(original["original_sha256"],stamp,identity)
        row={"roster_digest":identity,"named_roster_digest":digest(named),"start_utc":start,"racecard":src,
             "horses":{str(h["number"]):{} for h in roster},"track":{},"markets":{}}
        output[str(race)]=row
        # Live SP ordering requires race identity, start and market proofs only.
        # Do not spend the acquisition window replaying profiles and conditions.
        if market_planning_only:continue
        try:
            for field,value in _race_fields(raw).items():
                if field in TRACK and value is not None:
                    row["track"][field]=proof(src["sha256"],stamp,value)
        except (ValueError,TypeError,KeyError):pass
        try:
            cancelled={h["number"] for h in roster if h.get("cancelled") is True}
            markers={}
            for n,(mass,delta) in _body_weights(raw,[h["number"] for h in roster],expected_cancelled=cancelled,first_starts=markers).items():
                for field,value in (("body_weight_kg",mass),("body_weight_change_kg",delta)):
                    if value is not None:row["horses"][str(n)][field]=proof(src["sha256"],stamp,value)
                if n in markers and markers[n]==mass and delta is None:
                    row["horses"][str(n)]["weight_change_first_start"]={**proof(src["sha256"],stamp,mass),
                        "source_kind":"INDEPENDENT_PC_PRESTART_WEIGHT_FIRST_START","reason":"OFFICIAL_FIRST_START"}
        except (ValueError,TypeError,KeyError):pass
        for h in roster:
            n=h["number"];item=profiles.get((race,n))
            if not item:continue
            try:
                when=_utc(item["captured_at_utc"]);cutoff=_utc(start)
                if when>=cutoff:continue
                if when.strftime("%Y%m%d")!=day:continue
                # Bind the actual profile heading independently of the history
                # table. A failed history table is not a failed horse identity.
                soup=BeautifulSoup(item["raw"].decode("cp932",errors="replace"),"html.parser")
                identities=set()
                for heading in soup.select("span.txt"):
                    role=heading.select_one("span.opt")
                    if role is None or role.get_text(" ",strip=True)!="競走馬情報":continue
                    isolated=BeautifulSoup(str(heading),"html.parser")
                    for child in isolated.select("span.opt,span.name_en"):child.decompose()
                    identities.add(isolated.get_text(" ",strip=True))
                if identities!={h["name"]}:continue
            except (ValueError,TypeError,KeyError,AttributeError,OSError):continue
            fields=row["horses"][str(n)]
            # Each field has its own evidence and may survive the other's
            # parser failure. Full profile/history certification remains separate.
            try:
                meta=_metadata(item["raw"],h["name"])
                fields["profile"]=proof(item["sha256"],item["captured_at_utc"],meta)
            except (ValueError,TypeError,KeyError,AttributeError,OSError):pass
            try:
                parsed=parse_horse_history(item["raw"],source_url=item["url"],fetched_at_utc=when,
                    prediction_cutoff_utc=cutoff,target_date=date.fromisoformat(f"{day[:4]}-{day[4:6]}-{day[6:]}"),
                    expected_horse_name=h["name"],allow_verified_no_history=True)
                if not parsed["invalid_rows"]:
                    fields["prior_form"]=proof(item["sha256"],item["captured_at_utc"],{
                        k:parsed[k] for k in ("prior_rows","nonfinish_rows","administrative_events","excluded_rows","history_status")})
            except (ValueError,TypeError,KeyError,AttributeError,OSError):pass
    # Release verified race-start ordering before expensive market matrices
    # are parsed. An interrupted planning worker can still make a useful
    # choice without implying that unexamined markets were unavailable.
    if planning_checkpoint is not None and output:
        from copy import deepcopy
        planning_checkpoint({"day":day,"run_id":str(run_id),"races":deepcopy(output),
            "market_planning_only":True,"market_replay_complete":False})
    bundle=root/"g06_source_bundle.tar.gz"
    if bundle.is_file() and not bundle.is_symlink():
        try:
            verify_bundle(bundle)
            with tempfile.TemporaryDirectory(prefix="kyoto_day_markets_") as tmp:
                work=Path(tmp)
                with tarfile.open(bundle,"r:gz") as archive:
                    for member in archive.getmembers():
                        if re.fullmatch(r"r(0[1-9]|1[0-2])/(pc|sp|pc_recovery|sp_recovery)/(receipt\.json|official_racecard\.html|official_odds_menu\.html|official_odds_navigation_\d+\.html|quinella_original\.html|bracket_quinella_original\.html)",member.name):
                            dest=work/member.name
                            dest.parent.mkdir(parents=True,exist_ok=True)
                            dest.write_bytes(archive.extractfile(member).read(1_500_001))
                for key,row in output.items():
                    item=records.get(int(key))
                    if item is None:continue
                    try:
                        verified=recover_saved_markets(work/f"r{int(key):02d}",race_spec=item["race_spec"],
                            active_runners=item["active_runners"],verified_start_utc=item["verified_start_utc"])
                        for market in MARKETS:
                            selected=verified["markets"][market]["selected"]
                            if selected:
                                row["markets"][market]={**proof(selected["sha256"],selected["captured_at_utc"],selected["sha256"]),
                                    "channel":selected["channel"],"pair_count":selected["pair_count"],
                                    "cancelled_horses":selected["cancelled_horses"]}
                        row["paired_same_slot"]=verified["both_markets_verified"]
                    except (ValueError,TypeError,KeyError,OSError):continue
        except (ValueError,TypeError,KeyError,OSError,tarfile.TarError):pass
    return {"day":day,"run_id":str(run_id),"races":output,**({"market_planning_only":True} if market_planning_only else {}),**({"independent_track":track} if track else {}),**({"market_input_error":market_input_error} if market_input_error else {})}

def _valid_source_proof(p,day,cutoff):
    """Accept source-bound proof, never caller-supplied completion flags."""
    try:
        stamp=_utc(p["utc"])
        return (stamp.strftime("%Y%m%d")==day and stamp<cutoff
                and bool(re.fullmatch(r"[0-9a-f]{64}",p["sha256"]))
                and bool(re.fullmatch(r"[0-9a-f]{64}",p["value_digest"])))
    except (ValueError,TypeError,KeyError,AttributeError):
        return False

def _retain_conflict_source(rid,x,day,origin):
    """Keep evidence under its OWN identity; never union incompatible horses."""
    cutoff=_utc(x["start_utc"])
    def fields(mapping,names):
        if not isinstance(mapping,dict):return {}
        return {f:mapping[f] for f in names if _valid_source_proof(mapping.get(f),day,cutoff)}
    horses={h:fields(v,HORSE) for h,v in x["horses"].items()}
    return {"run_id":str(rid),"origin":origin,
            "state":"SOURCE_BOUND_EVIDENCE_NOT_MERGED",
            "roster_digest":x["roster_digest"],"named_roster_digest":x["named_roster_digest"],
            "start_utc":cutoff.isoformat(),
            "racecard":x["racecard"] if _valid_source_proof(x.get("racecard"),day,cutoff) else None,
            "horses":horses,"track":fields(x.get("track"),TRACK),
            "markets":fields(x.get("markets"),MARKETS),
            "pair_certified":False}

def _roster_signature(x):
    return (x["roster_digest"],x["named_roster_digest"],_utc(x["start_utc"]),tuple(sorted(x["horses"])))

def same_slot_market_pairs(rows,day,cutoff):
    """Both independently verified markets in one acquisition run, not one instant.
    Retain earlier complete observations even when later independent quotes arrive.
    Only exact-roster rows from the caller's accepted PC and SP union enter here.
    """
    by_run={}
    for rid,row in rows:
        for market in MARKETS:
            p=row.get("markets",{}).get(market)
            if not _valid_source_proof(p,day,cutoff):continue
            cancelled=p.get("cancelled_horses")
            if (not isinstance(cancelled,list) or any(type(n) is not int or not 1<=n<=18 for n in cancelled)
                or len(set(cancelled))!=len(cancelled)):continue
            by_run.setdefault(str(rid),{}).setdefault(market,[]).append(p)
    result=[]
    for rid,markets in sorted(by_run.items()):
        selected={}
        for market in MARKETS:
            candidates=markets.get(market,[])
            if not candidates:continue
            stamp=max(_utc(p["utc"]) for p in candidates)
            current=[p for p in candidates if _utc(p["utc"])==stamp]
            if len({(p["value_digest"],tuple(sorted(p["cancelled_horses"]))) for p in current})!=1:continue
            selected[market]=max(current,key=lambda p:(p["sha256"],str(p.get("channel","")),digest(p)))
        if set(selected)!=set(MARKETS):continue
        a,b=(selected[m] for m in MARKETS)
        if sorted(a["cancelled_horses"])!=sorted(b["cancelled_horses"]):continue
        channels={p.get("channel") for p in selected.values()}
        result.append({"run_id":rid,"markets":selected,
            "capture_times_utc":{m:_utc(p["utc"]).isoformat() for m,p in selected.items()},
            "capture_span_seconds":abs((_utc(a["utc"])-_utc(b["utc"])).total_seconds()),
            "mixed_channel":channels=={"PC","SP"},"simultaneous_snapshot_asserted":False,
            "prediction_ready":False})
    return result

def sp_weight_proof(row,horse,field,day,cutoff,named):
    """An unrelated SP field or different source card cannot fill a horse cell."""
    if field not in ("body_weight_kg","body_weight_change_kg","weight_change_first_start"):return None
    try:
        card=row["sp_weight_card"];p=row["horse_weights"][horse][field]
        if (row["named_roster_digest"]!=named or _utc(row["start_utc"])!=cutoff
            or not _valid_source_proof(card,day,cutoff) or card["value_digest"]!=digest(named)
            or card.get("channel")!="SP" or card.get("source_kind")!="INDEPENDENT_SP_PRESTART_WEIGHT_CARD"
            or not _valid_source_proof(p,day,cutoff) or p["sha256"]!=card["sha256"]
            or _utc(p["utc"])!=_utc(card["utc"]) or p.get("channel")!="SP"
            or p.get("source_kind")!="INDEPENDENT_SP_PRESTART_WEIGHT"):return None
        if row.get("racecard",{}).get("channel")=="SP" and (
            card["sha256"]!=row["racecard"]["sha256"] or _utc(card["utc"])!=_utc(row["racecard"]["utc"])):return None
        return p
    except (ValueError,TypeError,KeyError,AttributeError):return None

def selected_first_start(rows,mobile,horse,selected,day,cutoff,named,standalone):
    """Bind the explicit applicability proof to the selected current mass.
    A numeric delta or a conflict is handled by the caller; absence is not proof."""
    if selected.get("state")!="SOURCE_VERIFIED":return None
    candidates=[]
    for rid,x in rows:
        if standalone:continue
        try:
            marker=x["horses"][horse]["weight_change_first_start"];mass=x["horses"][horse]["body_weight_kg"];card=x["racecard"]
            if (marker.get("source_kind")=="INDEPENDENT_PC_PRESTART_WEIGHT_FIRST_START"
                and _valid_source_proof(marker,day,cutoff) and marker["sha256"]==card["sha256"]==mass["sha256"]
                and _utc(marker["utc"])==_utc(card["utc"])==_utc(mass["utc"]) and marker["value_digest"]==mass["value_digest"]):
                candidates.append((rid,marker))
        except (KeyError,TypeError,ValueError,AttributeError):continue
    for rid,x in (rows if standalone else mobile):
        p=sp_weight_proof(x,horse,"weight_change_first_start",day,cutoff,named)
        if p is not None:candidates.append((rid,p))
    matches=[]
    for rid,p in candidates:
        try:
            if (p.get("reason")=="OFFICIAL_FIRST_START" and str(rid)==str(selected["run_id"])
                and p["sha256"]==selected["sha256"] and _utc(p["utc"])==_utc(selected["utc"])
                and p["value_digest"]==selected["value_digest"]):matches.append(p)
        except (KeyError,ValueError,TypeError,AttributeError):continue
    if matches:
        return {"state":"VERIFIED_NOT_APPLICABLE","reason":"OFFICIAL_FIRST_START","value":None,
                "numeric_credit":False,"evidence":{**max(matches,key=digest),"run_id":str(selected["run_id"])}}
    return None

def combine(day,slots,*,sp_slots=()):
    """Union by exact roster, never sum slot totals; latest bound observations."""
    if not valid_meeting_day(day):raise ValueError("day_identity")
    by_id={};rejected=[];conflicts=set()
    for slot in slots:
        rid=str(slot.get("run_id","")) if isinstance(slot,dict) else ""
        if (not isinstance(slot,dict) or slot.get("day")!=day or not rid.isdigit()
            or not isinstance(slot.get("races"),dict)):
            rejected.append({"run_id":rid if rid.isdigit() else None,"reason":"INVALID_SLOT_IDENTITY_OR_SHAPE"})
            continue
        if rid in conflicts:
            continue
        if rid in by_id:
            if by_id[rid]==slot:
                rejected.append({"run_id":rid,"reason":"IDENTICAL_DUPLICATE_SLOT_IGNORED"})
            else:
                conflicts.add(rid)
                del by_id[rid]
                rejected.append({"run_id":rid,"reason":"CONFLICTING_DUPLICATE_SLOT"})
            continue
        by_id[rid]=slot
    accepted=[by_id[rid] for rid in sorted(by_id)]
    rejected=[r for r in rejected if r["reason"]!="IDENTICAL_DUPLICATE_SLOT_IGNORED" or r["run_id"] not in conflicts]
    rejected.sort(key=lambda r:(r["run_id"] or "",r["reason"]))
    # Reusable across races even when the caller supplied an iterator.
    sp_slots=tuple(s for s in sp_slots if isinstance(s,dict) and isinstance(s.get("races"),dict)
                   and s.get("day")==day and str(s.get("run_id","")).isdigit())
    races={};totals={"racecards":0,"registered_horses_known":0,"paired_same_slot_races":0,
                     **{k:0 for k in HORSE+TRACK+MARKETS}}
    for n in range(1,13):
        key=str(n)
        rows=[(s["run_id"],s["races"][key]) for s in accepted if key in s["races"]]
        row={"state":"NO_VERIFIED_ROSTER","horses":{},"track":{},"markets":{},"paired_same_slot":False,
             "missing":[]}
        races[key]=row
        standalone=False
        standalone_rows=[]
        # Independently proved SP evidence is read even when PC disagrees.
        # Never infer a roster from a structural-only observation.
        for slot in sp_slots:
            p=slot.get("races",{}).get(key)
            if slot.get("day")!=day or not str(slot.get("run_id","")).isdigit() or not p:continue
            try:
                nums=p["numbers"];card=p["racecard"]
                if (card.get("channel")!="SP" or card.get("source_kind")!="INDEPENDENT_SP_PRESTART_ROSTER"
                    or not 2<=len(nums)<=18 or nums!=list(range(1,len(nums)+1))
                    or not re.fullmatch(r"[0-9a-f]{64}",p["named_roster_digest"])
                    or p["roster_digest"]!=digest({"kind":"INDEPENDENT_SP_PRESTART_ROSTER","named_digest":p["named_roster_digest"]})
                    or card["value_digest"]!=digest(p["roster_digest"]) or not re.fullmatch(r"[0-9a-f]{64}",card["sha256"])
                    or set(p["horses"])!={str(x) for x in nums} or any(p["horses"].values())
                    or _utc(card["utc"])>=_utc(p["start_utc"]) or _utc(card["utc"]).strftime("%Y%m%d")!=day):continue
                # Only condition proofs from this exact independent card
                # are eligible. A bad condition never vetoes its roster.
                track={}
                source=p.get("track",{})
                if isinstance(source,dict):
                    for field in TRACK:
                        q=source.get(field)
                        if not isinstance(q,dict):continue
                        try:
                            if (q.get("channel")=="SP" and q.get("source_kind")=="INDEPENDENT_SP_PRESTART_CARD"
                                and q.get("sha256")==card["sha256"] and _utc(q["utc"])==_utc(card["utc"])
                                and re.fullmatch(r"[0-9a-f]{64}",q["value_digest"])):
                                track[field]=q
                        except (ValueError,TypeError,KeyError,AttributeError):continue
                standalone_rows.append((slot["run_id"],{**p,"track":track}))
            except (KeyError,ValueError,TypeError,AttributeError):continue
        if not rows:
            rows=standalone_rows
            standalone=bool(rows)
        if not rows:
            row["missing"]=["racecard","roster",*TRACK,*MARKETS,"horse_denominator_unknown","official_result","official_payout"]
            continue
        signatures={_roster_signature(x) for _,x in rows}
        independent_mismatch=(not standalone and any(
            _roster_signature(x)[1:] not in {s[1:] for s in signatures}
            for _,x in standalone_rows))
        def choose(pairs,cutoff):
            valid=[]
            for rid,p in pairs:
                if not _valid_source_proof(p,day,cutoff):continue
                stamp=_utc(p["utc"])
                valid.append((stamp,str(rid),p))
            if not valid:return {"state":"MISSING"}
            latest=max(x[0] for x in valid)
            simultaneous=[x for x in valid if x[0]==latest]
            if len({x[2]["value_digest"] for x in simultaneous})!=1:
                return {"state":"SAME_TIMESTAMP_CONFLICT"}
            _,rid,p=max(simultaneous,key=lambda x:(x[1],x[2]["sha256"]))
            return {**p,"state":"SOURCE_VERIFIED","run_id":rid}
        if len(signatures)!=1 or independent_mismatch:
            row["state"]="ROSTER_OR_START_CONFLICT"
            row["missing"]=["resolve_roster_or_start_conflict","horse_denominator_unknown",
                            "paired_market_same_slot","official_result","official_payout"]
            sources=[_retain_conflict_source(r,x,day,"SP_INDEPENDENT" if standalone else "PC_OR_AUX")
                     for r,x in rows]
            if not standalone:
                sources.extend(_retain_conflict_source(r,x,day,"SP_INDEPENDENT") for r,x in standalone_rows)
            sources.sort(key=lambda x:(x["origin"],x["run_id"],x["roster_digest"],digest(x)))
            row["retained_conflict_sources"]=sources
            # Race conditions are not horse-identity dependent. Only proofs
            # bound to an authenticated racecard and earlier than EVERY
            # observed start may fill them. No horse/market denominator vote.
            cutoff=min(_utc(x["start_utc"]) for x in sources)
            row["independent_track_cutoff_utc"]=cutoff.isoformat()
            for field in TRACK:
                bound=[]
                for x in sources:
                    card=x["racecard"];p=x["track"].get(field)
                    if card and p and p["sha256"]==card["sha256"] and _utc(p["utc"])==_utc(card["utc"]):
                        bound.append((x["run_id"],p))
                result=choose(bound,cutoff)
                if result["state"]=="MISSING":
                    result=choose([(s["run_id"],p) for s in accepted
                                   if isinstance((p:=s.get("independent_track",{}).get(field)),dict)
                                   and p.get("source_kind")=="OFFICIAL_INDEPENDENT_TRACK_PAGE"],cutoff)
                row["track"][field]=result
                totals[field]+=int(result["state"]=="SOURCE_VERIFIED")
                if result["state"]!="SOURCE_VERIFIED":row["missing"].append(f"{field}:{result['state']}")
            continue
        ident,named,start_stamp,numbers=next(iter(signatures));cutoff=start_stamp
        start=start_stamp.isoformat()
        row.update(state="ROSTER_VERIFIED",roster_digest=ident,named_roster_digest=named,start_utc=start,racecard=choose([(r,x["racecard"]) for r,x in rows],cutoff))
        if standalone:row["roster_source_channel"]="SP"
        totals["racecards"]+=int(row["racecard"]["state"]=="SOURCE_VERIFIED")
        totals["registered_horses_known"]+=len(numbers)
        mobile=[]
        if not standalone:
            for s in sp_slots:
                p=s.get('races',{}).get(key)
                try:
                    if p and (p.get("roster_digest"),p.get("named_roster_digest"),_utc(p["start_utc"]))==(ident,named,cutoff):
                        mobile.append((s["run_id"],p))
                except (ValueError,TypeError,KeyError,AttributeError):continue
            # A separately proved SP roster with exact named runners and start
            # can fill PC gaps without claiming the PC navigation digest.
            mobile.extend((r,x) for r,x in standalone_rows
                          if _roster_signature(x)[1:]==(named,cutoff,numbers))
        for h in numbers:
            row["horses"][h]={}
            for f in HORSE:
                candidates=[(r,x["horses"][h].get(f)) for r,x in rows]
                # Preserve PC observations, use exact-roster SP weight cells
                # as another source; latest wins, same-time conflicts stay open.
                candidates.extend((r,p) for r,x in (rows if standalone else mobile)
                                  if (p:=sp_weight_proof(x,h,f,day,cutoff,named)) is not None)
                result=choose(candidates,cutoff)
                row["horses"][h][f]=result
                totals[f]+=int(result["state"]=="SOURCE_VERIFIED")
                if result["state"]!="SOURCE_VERIFIED":row["missing"].append(f"horse_{h}:{f}:{result['state']}")
            horse=row["horses"][h]
            if horse["body_weight_change_kg"]["state"]=="MISSING":
                exemption=selected_first_start(rows,mobile,h,horse["body_weight_kg"],day,cutoff,named,standalone)
                if exemption is not None:
                    horse["body_weight_change_kg"]=exemption
                    row["missing"].remove(f"horse_{h}:body_weight_change_kg:MISSING")
        for section,fields in (("track",TRACK),("markets",MARKETS)):
            for f in fields:
                result=choose([(r,x[section].get(f)) for r,x in rows]+([(r,x["markets"].get(f)) for r,x in mobile] if section=="markets" else []),cutoff)
                if section=="track" and result["state"]=="MISSING":
                    result=choose([(r,x.get("track",{}).get(f)) for r,x in mobile],cutoff)
                if section=="track" and result["state"]=="MISSING":
                    # Fill only a missing field; never override a racecard
                    # observation or suppress a same-timestamp conflict.
                    # The existing choose() enforces the race start cutoff.
                    result=choose([(s["run_id"],s.get("independent_track",{}).get(f)) for s in accepted],cutoff)
                row[section][f]=result
                totals[f]+=int(result["state"]=="SOURCE_VERIFIED")
                if result["state"]!="SOURCE_VERIFIED":row["missing"].append(f"{f}:{result['state']}")
        # Preserve same-run PC/SP complementary markets as their own evidence.
        # Latest per-family observations remain independently selected. A later
        # partial run cannot delete an earlier complete pair or turn it into a
        # simultaneous snapshot.
        pairs=same_slot_market_pairs(rows+mobile,day,cutoff)
        if pairs:row["same_slot_market_pairs"]=pairs
        a,b=(row["markets"][m] for m in MARKETS)
        row["paired_same_slot"]=(a["state"]==b["state"]=="SOURCE_VERIFIED" and a["run_id"]==b["run_id"]
            and any(pair["run_id"]==a["run_id"] and all(
                pair["markets"][m]["sha256"]==row["markets"][m]["sha256"]
                and _utc(pair["markets"][m]["utc"])==_utc(row["markets"][m]["utc"])
                and pair["markets"][m]["value_digest"]==row["markets"][m]["value_digest"]
                for m in MARKETS) for pair in pairs))
        totals["paired_same_slot_races"]+=int(row["paired_same_slot"])
        if not row["paired_same_slot"]:row["missing"].append("paired_market_same_slot")
        row["missing"]+=["official_result","official_payout"]
    # Supplementary moisture observations remain separate from the fixed
    # coverage counters and are never treated as measured publication times.
    for row in races.values():
        if row.get("state")=="ROSTER_VERIFIED":
            cutoff=_utc(row["start_utc"])
        elif row.get("state")=="ROSTER_OR_START_CONFLICT" and row.get("independent_track_cutoff_utc"):
            cutoff=_utc(row["independent_track_cutoff_utc"])
        else:continue
        observations={}
        for field in TRACK_EXTRA:
            eligible=[]
            for slot in accepted:
                p=slot.get("independent_track",{}).get(field)
                if not p:continue
                try:
                    stamp=_utc(p["utc"])
                    if stamp.strftime("%Y%m%d")==day and stamp<cutoff and re.fullmatch(r"[0-9a-f]{64}",p["sha256"]):eligible.append((stamp,slot["run_id"],p))
                except (ValueError,TypeError,KeyError,AttributeError):continue
            if not eligible:continue
            latest=max(x[0] for x in eligible);same=[x for x in eligible if x[0]==latest]
            if len({x[2]["value_digest"] for x in same})!=1:continue
            _,rid,p=max(same,key=lambda x:str(x[1]));observations[field]={"state":"SOURCE_VERIFIED", "run_id":rid,**p}
        row["supplementary_track_observations"]=observations
    return {"schema":"kyoto_impl30_day_source_coverage.v1","day":day,"authenticated_pc_slots":len(accepted),
            "totals":totals,"race_denominator":12,"horse_denominator_complete":totals["racecards"]==12,
            "rejected_pc_slots":rejected,
            "races":races,"full_data_acquisition_certified":False,"prediction_ready":False}

def include_postrace(coverage,revisions,*,roster,starts):
    """Bind the independently replayed final-page observation to the same race
    denominator. No summary is promoted to settlement or full certification.
    Called only after replay_history has reopened authenticated original bytes.
    """
    import copy
    report=copy.deepcopy(coverage)
    day=report["day"]
    if revisions.get("day")!=day or revisions.get("schema")!="kyoto_impl30_postrace_replay.v1":
        raise ValueError("postrace_day_or_schema")
    report["postrace_history_index_complete"]=revisions.get("prior_artifact_index_complete") is True
    report["totals"].update(official_result=0,official_payout=0,dual_page_published_source=0,official_published_payout=0)
    for race in range(1,13):
        row=report["races"][str(race)]
        post=revisions["races"].get(str(race),{})
        row["postrace"]={"state":"MISSING_OR_UNVERIFIED"}
        if row["state"]!="ROSTER_VERIFIED" or not roster.get(race) or not starts.get(race):
            continue
        if row["named_roster_digest"]!=digest(roster[race]) or _utc(row["start_utc"])!=_utc(starts[race]):
            row["postrace"]["state"]="ROSTER_OR_START_CONFLICT"
            continue
        # Source publication and explicit finality are separate; no settlement
        # permission is implied by either acquisition counter.
        chain=revisions.get("published_payout_chains",{}).get(str(race),{})
        if chain.get("state")=="CONFLICT":
            row["postrace"]["state"]="PUBLISHED_PAYOUT_CONFLICT"
            continue
        if chain.get("state")=="OFFICIAL_PUBLISHED_PAYOUT_CHAIN" and report["postrace_history_index_complete"]:
            entries=chain.get("revisions",[])
            if entries:
                latest=entries[-1]
                obs=latest.get("observation",{})
                try:
                    if obs.get("official_payout_publication_verified") is not True or obs.get("day")!=day or obs.get("race")!=race:raise ValueError("published_identity")
                    if any(_utc(obs[k])<=_utc(starts[race]) for k in ("result_utc","payout_utc")) or set(obs["markets"])!=set(MARKETS):raise ValueError("published_cutoff_or_markets")
                    row["postrace"].update(state="DUAL_PAGE_OFFICIAL_PUBLISHED_PAYOUT",run_id=latest["run_id"],
                        published_revision=latest["version"],published_chain_sha256=latest["sha256"],
                        result=proof(obs["result_sha256"],obs["result_utc"],obs["markets"]),
                        payout=proof(obs["payout_sha256"],obs["payout_utc"],obs["markets"]),
                        settlement_authorized=False)
                    report["totals"]["dual_page_published_source"]+=1
                    report["totals"]["official_published_payout"]+=1
                except (ValueError,KeyError,TypeError):pass
        if post.get("state")!="SOURCE_REVISION_CHAIN":continue
        if not report["postrace_history_index_complete"]:
            row["postrace"]["state"]="REVISION_HISTORY_INCOMPLETE"
            continue
        entries=post.get("revisions",[])
        if not entries:continue
        latest=entries[-1]
        obs=latest.get("observation",{})
        if obs.get("state")!="DUAL_PAGE_EXPLICIT_FINAL" or obs.get("day")!=day or obs.get("race")!=race:
            continue
        try:
            if any(_utc(obs[k])<=_utc(starts[race]) for k in ("result_utc","payout_utc")):continue
            if set(obs["markets"])!=set(MARKETS):continue
            result=proof(obs["result_sha256"],obs["result_utc"],obs["markets"])
            payout=proof(obs["payout_sha256"],obs["payout_utc"],obs["markets"])
        except (ValueError,KeyError,TypeError):continue
        row["postrace"]={"state":"DUAL_PAGE_FINAL_SOURCE_RECONCILED",
                         "result":result,"payout":payout,"run_id":latest["run_id"],
                         "revision":latest["version"],"settlement_authorized":False}
        report["totals"]["official_result"]+=1
        report["totals"]["official_payout"]+=1
        row["missing"]=[x for x in row["missing"] if x not in ("official_result","official_payout")]
    return report
