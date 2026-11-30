"""Independent SP market originals fill PC-bound gaps or separately proved SP-only source rosters."""
from hashlib import sha256
from diagnostics.kyoto_acquisition_context import valid_meeting_day, observed_meeting_day
from datetime import datetime,timezone
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlsplit
import json
from diagnostics.kyoto_impl30_day_coverage import digest,proof,MARKETS
from diagnostics.kyoto_impl31_sp_saved_roster_audit import utc,exact_mobile_race
from diagnostics.jra_pc_sp_benchmark import sp_rows
from diagnostics.jra_one_shot_market_capture import exact_odds_action,observed_next_market_action
from diagnostics.jra_market_source_chain import _html_race_identity
from diagnostics.jra_official_market_navigation import find_market_links
from diagnostics.kyoto_impl30_cancelled_market import parse_current_market
from diagnostics.jra_market_integrity_gate import MarketEvidence,check

def context(slots,day):
    # The caller passes only independently reopened authenticated PC/auxiliary slots.
    result={}
    for n in map(str,range(1,13)):
        found=[]
        for s in slots:
            if s.get("day")!=day:continue
            x=s.get("races",{}).get(n)
            if not x:continue
            try:
                row={k:x[k] for k in ("roster_digest","named_roster_digest","start_utc")}
                row["numbers"]=sorted(int(k) for k in x["horses"])
                if utc(x["racecard"]["utc"])>=utc(row["start_utc"]):continue
                found.append(row)
            except (KeyError,TypeError,ValueError,AttributeError):continue
        if found:
            result[n]=found[0] if all(x==found[0] for x in found) else {"conflict":True}
    return result

def standalone_roster(raw,day,number,stamp,sha):
    """A source-only SP roster needs its own declared count and start.
    Never infer an absent cancellation number, runner count or cutoff.
    """
    from bs4 import BeautifulSoup
    import re
    from datetime import timedelta
    from diagnostics.kyoto_impl31_sp_saved_roster_audit import inspect_heading
    named=inspect_heading(raw,day,number)
    try:text=raw.decode("utf8")
    except UnicodeDecodeError:text=raw.decode("cp932")
    soup=BeautifulSoup(text,"html.parser")
    table=soup.find("table")
    cells=[]
    for tr in table.select("tr"):
        nums=[c for c in tr.find_all("td",recursive=False) if "uban" in c.get("class",[])]
        if not nums:continue
        if len(nums)!=1:raise ValueError("sp_number_ambiguous")
        n=nums[0].get_text(" ",strip=True)
        if not n.isascii() or not n.isdigit():raise ValueError("sp_number_not_explicit")
        cells.append(int(n))
    if cells!=list(range(1,len(named)+1)):raise ValueError("sp_roster_incomplete")
    before=" ".join(str(t).strip() for t in reversed(list(table.previous_elements))
                    if isinstance(t,str) and t.strip())
    colon=re.findall(r"発走(?:予定)?(?:時刻)?\s*[:：]?\s*([01]?\d|2[0-3]):([0-5]\d)",before)
    japanese=re.findall(r"発走(?:予定)?(?:時刻)?\s*[:：]?\s*([01]?\d|2[0-3])\s*時\s*([0-5]?\d)\s*分",before)
    times={(int(h),int(m)) for h,m in colon+japanese}
    if len(times)!=1:raise ValueError("sp_start_unverified")
    h,m=next(iter(times))
    start=datetime(int(day[:4]),int(day[4:6]),int(day[6:]),h,m,tzinfo=timezone(timedelta(hours=9))).astimezone(timezone.utc)
    if observed_meeting_day(stamp)!=day or stamp>=start:raise ValueError("sp_poststart")
    named_digest=digest(named)
    ident=digest({"kind":"INDEPENDENT_SP_PRESTART_ROSTER","named_digest":named_digest})
    return {"roster_digest":ident,"named_roster_digest":named_digest,"start_utc":start.isoformat(),
            "numbers":[n for n,_,_ in named],
            "racecard":{**proof(sha,stamp.isoformat(),ident),"channel":"SP","source_kind":"INDEPENDENT_SP_PRESTART_ROSTER"},
            "horses":{str(n):{} for n,_,_ in named},"track":{}}

def card_track(raw,sha,stamp):
    """Read current conditions independently of navigation and odds parsing."""
    from diagnostics.kyoto_g05_conditions import _race_fields
    result={}
    try:
        for field,value in _race_fields(raw).items():
            if field in ("weather","turf_going","dirt_going") and value is not None:
                result[field]={**proof(sha,stamp.isoformat(),value),"channel":"SP","source_kind":"INDEPENDENT_SP_PRESTART_CARD"}
    except (ValueError,TypeError,KeyError,OSError,AttributeError,IndexError):
        # A conditions parse failure does not veto independent market originals.
        pass
    return result

def card_weights(raw,named,sha,stamp):
    """Extract today's SP bodyweight fields from the dedicated current card.
    Called only after exact authenticated card/roster/start binding. A malformed
    or unpublished horse field never vetoes its peers or other data families.
    """
    import re,unicodedata
    from bs4 import BeautifulSoup
    try:text=raw.decode("utf8")
    except UnicodeDecodeError:text=raw.decode("cp932")
    table=BeautifulSoup(text,"html.parser").find("table")
    if table is None:return {}
    heads=table.select("th.uma")
    if len(heads)!=1 or "馬体重" not in heads[0].get_text(" ",strip=True):return {}
    names={n:name for n,_,name in named}
    seen=set();duplicates=set();result={}
    for tr in table.select("tr"):
        nums=[c for c in tr.find_all("td",recursive=False) if "uban" in c.get("class",[])]
        if len(nums)!=1:continue
        v=nums[0].get_text(" ",strip=True)
        if not v.isascii() or not v.isdigit():continue
        n=int(v)
        if n not in names:continue
        if n in seen:
            duplicates.add(n);continue
        seen.add(n)
        links=tr.select('a[href*="/JRADB/accessU.html"]')
        if len(links)!=1 or links[0].get_text(" ",strip=True)!=names[n]:continue
        candidates=tr.select("span.batai")
        if len(candidates)!=1:continue
        node=candidates[0]
        # A past-performance cell must never masquerade as the current cell.
        if node.find_parent("tr") is not tr or node.find_parent("table") is not table:continue
        t=unicodedata.normalize("NFKC",node.get_text(" ",strip=True)).replace("−","-")
        match=re.fullmatch(r"([2-7][0-9]{2})\s*kg(?:\s*\(([^()]*)\))?",t)
        if not match:continue
        mass=int(match[1]);delta=match[2]
        fields={"body_weight_kg":{**proof(sha,stamp.isoformat(),mass),"channel":"SP","source_kind":"INDEPENDENT_SP_PRESTART_WEIGHT"}}
        if delta is not None and re.fullmatch(r"(?:[+-][0-9]{1,3}|0|±0)",delta.strip()):
            value=0 if delta.strip()=="±0" else int(delta.strip())
            if abs(value)<=199:fields["body_weight_change_kg"]={**proof(sha,stamp.isoformat(),value),"channel":"SP","source_kind":"INDEPENDENT_SP_PRESTART_WEIGHT"}
        result[str(n)]=fields
    for n in duplicates:result.pop(str(n),None)
    return result


def assess(root,day,run_id,post,rosters,pc_context):
    root=Path(root)
    out={"day":day,"run_id":str(run_id),"races":{},"network_requests":0,"sp_card_weight_observations":{}}
    if not valid_meeting_day(day) or post.get("day")!=day or post.get("channel")!="SP":return out
    verified={x["filename"]:x for x in post.get("source_rows",[])}
    # Research observation precedes roster, navigation and complete-matrix
    # recognition. A failed certificate cannot suppress readable originals.
    from diagnostics.jra_odds_matrix_parser import market_observation_reference
    observations=[]
    for n in map(str,range(1,13)):
        for market in MARKETS:
            name=f"r{int(n):02d}_official_sp_{market}_odds.html"
            try:
                meta=verified[name];p=root/name
                if p.is_symlink() or not p.is_file():continue
                raw=p.read_bytes()
                if sha256(raw).hexdigest()!=meta["sha256"]:continue
                obs=market_observation_reference(raw,market,channel="SP",stamp=meta["captured_at_utc"])
                observations.append({"race":int(n),"run_id":str(run_id),"filename":name,**obs})
            except (KeyError,ValueError,TypeError,OSError,AttributeError):continue
    if observations:out["market_original_observations"]=observations
    for n in map(str,range(1,13)):
        pc=pc_context.get(n)
        pc_context_state="PC_ROSTER_CONFLICT" if pc and pc.get("conflict") else None
        if pc_context_state:pc=None
        try:
            number=int(n)
            if n!=str(number) or not 1<=number<=12:continue
            observed=rosters["races"][n]
            if observed["state"] not in ("SP_STRUCTURAL_ROSTER_OBSERVED","SP_SPLIT_LAYOUT_OBSERVED","SP_SPLIT_LAYOUT_PARTIAL"):continue
            if post["sp_race_integrity"][n]["state"] not in ("DIGEST_UTC_CHECKED_ONLY","DIGEST_UTC_PARTIAL"):continue
            prefix=f"r{number:02d}_"
            rec=json.loads((root/(prefix+"sp_receipt.json")).read_text(encoding="utf8"))
            url=rec["observed_sp_source_url"]
            if not exact_mobile_race(url,day,number):continue
            host=urlsplit(url).hostname
            # Authenticate the same SP original independently of any PC
            # roster. An inconsistent PC observation cannot veto valid SP.
            name=prefix+"official_sp_racecard.html";p=root/name;meta=verified[name]
            if p.is_symlink() or not p.is_file() or not 0<p.stat().st_size<=1500000:continue
            raw=p.read_bytes();stamp=utc(meta["captured_at_utc"])
            if (sha256(raw).hexdigest()!=meta["sha256"] or meta["sha256"]!=observed["source_sha256"]
                or stamp!=utc(observed["captured_at_utc"]) or observed_meeting_day(stamp)!=day):continue
            independent=None
            try:
                independent=standalone_roster(raw,day,number,stamp,meta["sha256"])
            except (ValueError,TypeError,KeyError,OSError,AttributeError,IndexError):pass
            if pc is not None:
                try:
                    if independent is not None and (
                        independent["named_roster_digest"]!=pc["named_roster_digest"]
                        or independent["numbers"]!=pc["numbers"]
                        or utc(independent["start_utc"])!=utc(pc["start_utc"])):
                        pc_context_state="PC_SP_ROSTER_OR_START_DISAGREEMENT"
                        pc=None
                except (ValueError,TypeError,KeyError,AttributeError):
                    pc_context_state="PC_CONTEXT_INVALID";pc=None
            standalone=None
            if pc is None:
                if independent is None:continue
                standalone=independent
                if pc_context_state:standalone["pc_context_state"]=pc_context_state
                standalone["track"]=card_track(raw,meta["sha256"],stamp)
                pc=standalone
                # Preserve independently proved card and track before odds.
                out["races"][n]={**standalone,"markets":{},"paired_same_slot":False}
            start=utc(pc["start_utc"])
            def raw_at(name):
                p=root/(prefix+name);m=verified[p.name]
                if not p.is_file() or p.is_symlink() or not 0<p.stat().st_size<=1500000:raise ValueError("sp_original")
                raw=p.read_bytes();stamp=utc(m["captured_at_utc"])
                if sha256(raw).hexdigest()!=m["sha256"] or observed_meeting_day(stamp)!=day or stamp>=start:raise ValueError("sp_original_time")
                return raw,stamp,m["sha256"]
            card,card_time,card_sha=raw_at("official_sp_racecard.html")
            if card_sha!=observed["source_sha256"] or card_time!=utc(observed["captured_at_utc"]):continue
            try: decoded=card.decode("utf8")
            except UnicodeDecodeError: decoded=card.decode("cp932")
            named=sp_rows(decoded.encode("cp932"))
            if digest(named)!=pc["named_roster_digest"] or [x[0] for x in named]!=pc["numbers"]:continue
            registered=tuple((n,f) for n,f,_ in named)
            try:
                weights=card_weights(card,named,card_sha,card_time)
                if weights:
                    out["sp_card_weight_observations"][n]={
                        "roster_digest":pc["roster_digest"],"named_roster_digest":pc["named_roster_digest"],
                        "start_utc":pc["start_utc"],"numbers":pc["numbers"],
                        "card_sha256":card_sha,"card_utc":card_time.isoformat(),"fields":weights}
            except (ValueError,TypeError,KeyError,AttributeError,IndexError):pass
            # The authenticated, prestart, PC-roster-matched mobile card
            # contains current conditions independently of its odds route.
            # Preserve those fields even when the menu or market is absent.
            track=standalone["track"] if standalone is not None else card_track(card,card_sha,card_time)
            if standalone is None and track:
                out["races"][n]={**{k:pc[k] for k in ("roster_digest","named_roster_digest","start_utc")},"track":track,"markets":{},"paired_same_slot":False}
            token=exact_odds_action(card,"SP",race_day=day,race_number=number)
            if token!=rec.get("sp_odds_menu_action"):continue
            menu,menu_time,_=raw_at("official_sp_odds_menu.html")
            if menu_time<card_time:continue
            for i in (1,2):
                name=f"official_sp_odds_navigation_{i}.html"
                if prefix+name not in verified:
                    if i==1 and prefix+"official_sp_odds_navigation_2.html" in verified:raise ValueError("navigation_gap")
                    break
                expected=observed_next_market_action(menu,"SP",SimpleNamespace(race_day=day,race_number=number),step=i-1)
                if rec.get(f"sp_odds_navigation_{i}_action")!=expected:raise ValueError("navigation_action")
                following,stamp,_=raw_at(name)
                if stamp<menu_time:raise ValueError("navigation_time")
                menu,menu_time=following,stamp
            if not _html_race_identity(menu,day,"京都",number):continue
            links=find_market_links(menu,expected_race_day=day,expected_race_number=number,expected_host=host,allow_partial=True)
            if links["source_final_odds_detected"]:continue
            row={**{k:pc[k] for k in ("roster_digest","named_roster_digest","start_utc")},"track":track,"markets":{},"paired_same_slot":False}
            for market in MARKETS:
                try:
                    raw,stamp,sha=raw_at(f"official_sp_{market}_odds.html")
                    link=links["markets"][market]
                    if stamp<menu_time or rec.get(f"sp_{market}_action")!=link["cname"] or not _html_race_identity(raw,day,"京都",number):continue
                    parsed,effective=parse_current_market(raw,market,registered,racecard=card,racecard_utc=card_time.isoformat(),market_utc=stamp.isoformat(),start_utc=start.isoformat(),day=day,race=number)
                    quotes=tuple((p["pair"][0],p["pair"][1],p["odds"]) for p in parsed["pairs"])
                    if parsed["historical_final_detected"]:continue
                    result=check(MarketEvidence(f"{day}_KYOTO_{number}R",market,"LIVE_PRE_RACE",link["official_post_url"],stamp.isoformat(),sha,len(raw),tuple(effective),quotes,True,True),race_start_utc=start.isoformat(),source_bytes=raw)
                    if not result["usable"]:continue
                    row["markets"][market]={**proof(sha,stamp.isoformat(),sha),"channel":"SP","pair_count":len(quotes),"cancelled_horses":parsed.get("cancelled_horses",[])}
                except (KeyError,ValueError,TypeError,OSError,AttributeError,IndexError):continue
            a,b=(row["markets"].get(m) for m in MARKETS)
            row["paired_same_slot"]=bool(a and b and a["cancelled_horses"]==b["cancelled_horses"])
            if standalone is not None:row={**standalone,**row}
            if row["markets"] or row["track"] or standalone is not None:out["races"][n]=row
        except (KeyError,ValueError,TypeError,OSError,AttributeError,IndexError):continue
    return out
