"""Post-race final odds route from independently authenticated result pages.

Separate historical collection, never paper-trade or prediction inputs. Each
observed official market is captured and checked independently. This core uses
an injected bounded transport; it does not schedule or initiate real HTTP.
"""
from collections import Counter
from datetime import timedelta
from hashlib import sha256
from itertools import combinations
from pathlib import Path
from urllib.error import HTTPError,URLError
from urllib.parse import urlsplit
import json,re
from bs4 import BeautifulSoup
from diagnostics.jra_one_shot_market_capture import ACTION,exact_odds_action,observed_next_market_action
from diagnostics.jra_market_source_chain import _html_race_identity
from diagnostics.jra_official_market_navigation import find_market_links,MarketNavigationError
from diagnostics.jra_odds_phase import source_odds_phase
from diagnostics.jra_market_integrity_gate import utc
from diagnostics.parse_jra_result_roster import extract_result_roster
from diagnostics.kyoto_cancel_odds_classifier import classify_odds_cell

MARKETS=("quinella","bracket_quinella")
HOSTS=("jra.jp","www.jra.go.jp")
LIMIT=1_500_000
class FinalOddsRejected(ValueError):pass

def seed_from_result(raw,meta,day,race):
    """Call only on a result page returned by independent reopen_navigation."""
    u=urlsplit(meta["source_url"]);t=utc(meta["captured_at_utc"])
    if (type(raw) is not bytes or not 0<len(raw)<=LIMIT or sha256(raw).hexdigest()!=meta["sha256"]
        or len(raw)!=meta["bytes"] or u.scheme!="https" or u.netloc not in HOSTS
        or u.path!="/JRADB/accessS.html" or u.fragment or t.strftime("%Y%m%d")!=day or not 10<=t.hour<15
        or not _html_race_identity(raw,day,"京都",race)):
        raise FinalOddsRejected("result_seed_identity")
    soup=BeautifulSoup(raw.decode("cp932",errors="strict"),"html.parser")
    if not soup.title or "レース結果" not in soup.get_text(" ",strip=True):
        raise FinalOddsRejected("result_source_title")
    # Archived result pages use a dedicated button, not the pre-race
    # race_related_link container. Bind only its observed token; reject
    # unexpected odds actions, different race/date, and ambiguity.
    pattern=r"pw151ouS[0-9]+"+f"{race:02d}{day}"+r"Z/[A-Za-z0-9]+"
    dedicated=set()
    other=set()
    for a in soup.select("a"):
        if a.get_text(" ",strip=True)!="オッズ":continue
        action=ACTION.search(a.get("onclick",""))
        if action is None:continue
        token=action.group(2)
        if {"btn-def","btn-sm","blue","btn-block"}.issubset(a.get("class",[])):
            dedicated.add(token)
        else:other.add(token)
    if dedicated:
        if len(dedicated)!=1 or not all(re.fullmatch(pattern,t) for t in dedicated):
            raise FinalOddsRejected("result_odds_button_identity_or_ambiguity")
        token=next(iter(dedicated))
        if any(not re.fullmatch(r"pw15oli00/[A-Za-z0-9]+",t) for t in other-{token}):
            raise FinalOddsRejected("result_odds_other_action_ambiguous")
    else:
        token=exact_odds_action(raw,"PC",race_day=day,race_number=race)
    scoped=bool(re.fullmatch(pattern,token))
    return {"day":day,"race":race,"channel":"PC","origin":"https://"+u.netloc,
        "result_url":meta["source_url"],"seed_sha256":meta["sha256"],
        "seed_utc":t.isoformat(),"action":token,"direct_race_action":scoped}

def structured_final(raw):
    soup=BeautifulSoup(raw.decode("cp932",errors="strict"),"html.parser")
    status=soup.select("#contentsBody div.cell.time strong")
    # A dedicated status area may also contain non-status emphasis. Count
    # semantic status claims, not every strong element in that area.
    # Reuse the common phase classifier: duplicate or conflicting recognized
    # states remain unknown; a legacy footer mention cannot qualify.
    final_nodes=[n for n in status if n.get_text(" ",strip=True)=="最終オッズ"]
    return len(final_nodes)==1 and source_odds_phase(raw)=="FINAL"

def result_roster(raw,url,expected=None):
    p=extract_result_roster(raw,url)
    if p["race_count"]!=1 or p["parse_errors"]:raise FinalOddsRejected("result_roster_invalid")
    rows=sorted(p["races"][0]["rows"],key=lambda x:x["horse_number"])
    named=[(r["horse_number"],r["frame_number"],r["horse_name"]) for r in rows]
    if (not 2<=len(named)<=18 or [x[0] for x in named]!=list(range(1,len(named)+1))
        or any(not 1<=x[1]<=8 or not x[2] for x in named) or len({x[2] for x in named})!=len(named)):
        raise FinalOddsRejected("registered_result_roster")
    if expected is not None and named!=sorted(tuple(x) for x in expected):
        raise FinalOddsRejected("result_vs_prerace_roster_conflict")
    # Only explicit non-starter status is excluded. Pulled-up/disqualified
    # runners have started and their eligible odds must not disappear.
    cancelled={r["horse_number"] for r in rows if r["placing"] in ("取消","除外")}
    registered=tuple((n,f) for n,f,_ in named)
    active=tuple((n,f) for n,f in registered if n not in cancelled)
    if len(active)<2:raise FinalOddsRejected("active_result_roster")
    return registered,active,sorted(cancelled),expected is not None

def parse_final_matrix(raw,market,registered,active):
    soup=BeautifulSoup(raw.decode("cp932",errors="strict"),"html.parser")
    if market=="quinella":
        title="馬連オッズ";selector="table.basic.narrow-xy.umaren"
        dimension=len(registered);total=dimension-1;expected=set(combinations([n for n,_ in active],2))
    elif market=="bracket_quinella":
        title="枠連オッズ";selector="table.basic.narrow-xy.waku"
        counts=Counter(f for _,f in active);dimension=max(f for _,f in registered);total=dimension
        expected=set(combinations(sorted(counts),2))|{(f,f) for f,v in counts.items() if v>=2}
    else:raise FinalOddsRejected("market")
    if not soup.title or title not in soup.title.get_text(" ",strip=True):raise FinalOddsRejected("market_title")
    if not expected:raise FinalOddsRejected("no_eligible_market_pairs")
    tables=soup.select(selector)
    if len(tables)!=total:raise FinalOddsRejected("matrix_dimension")
    seen=set();quotes={};excluded=[]
    for i,table in enumerate(tables,1):
        tokens=table.get_text(" ",strip=True).split()
        if not tokens or tokens[0]!=str(i):raise FinalOddsRejected("row_identity")
        values=tokens[1:] if market=="quinella" or len(tokens)%2 else tokens
        if len(values)%2:raise FinalOddsRejected("pair_values")
        last=i if market=="quinella" else i-1
        for k in range(0,len(values),2):
            j=int(values[k]);pair=(i,j);value=values[k+1]
            if not last<j<=dimension or pair in seen:raise FinalOddsRejected("pair_order")
            seen.add(pair);last=j
            cell=classify_odds_cell(value)
            if pair in expected:
                if cell.state!="VALID" or cell.odds<1 or not cell.odds.is_finite():raise FinalOddsRejected("eligible_pair_missing")
                quotes[pair]=str(cell.odds)
            else:
                if cell.state!="CANCELLED" and value not in ("-","--","---","発売なし","対象外"):raise FinalOddsRejected("ineligible_pair_priced")
                excluded.append(list(pair))
    if set(quotes)!=expected:raise FinalOddsRejected("eligible_market_incomplete")
    return {"pair_count":len(quotes),"pairs":[{"pair":list(k),"odds":quotes[k]} for k in sorted(quotes)],
        "excluded_pairs":excluded}

def local_failure(exc):
    if isinstance(exc,HTTPError):
        return exc.code in (404,410,500,502,503,504) and not (exc.headers and exc.headers.get("Retry-After"))
    if isinstance(exc,URLError):return isinstance(exc.reason,TimeoutError)
    return isinstance(exc,TimeoutError)

def collect_one(root,*,result_raw,result_meta,day,race,fetch,expected_registered=None,requested_markets=MARKETS):
    """Transport must enforce the approved shared cap, pacing and global refusal.
    The independent original collector receives only a verified result seed.
    No source request occurs until the seed is independently identified.
    """
    requested=tuple(requested_markets)
    if not requested or len(set(requested))!=len(requested) or any(m not in MARKETS for m in requested):raise FinalOddsRejected("requested_market_identity")
    root=Path(root);root.mkdir()
    out={"schema":"kyoto_final_odds_historical_capture.v1","day":day,"race":race,
        "prestart_credit":0,"prediction_ready":False,"source_only":True,
        "requests":[],"requested_markets":list(requested),"markets":{m:{"state":"UNOBSERVED" if m in requested else "NOT_REQUESTED_PRIOR_VERIFIED"} for m in MARKETS},"global_stop":False}
    def save(name,token,referer,seed):
        url=seed["origin"]+"/JRADB/accessO.html"
        page=fetch("PC",url,cname=token,referer=referer)
        raw=page["raw"];t=utc(page["captured_at_utc"])
        if (type(raw) is not bytes or not 0<len(raw)<=LIMIT or page["sha256"]!=sha256(raw).hexdigest()
            or page["bytes"]!=len(raw) or page["requested_url"]!=url or page["response_url"]!=url
            or page["observed_action_token"]!=token or page["method"]!="POST" or t<utc(seed["seed_utc"])
            or t.strftime("%Y%m%d")!=day or not 10<=t.hour<15):
            raise FinalOddsRejected("response_identity_or_time")
        with (root/name).open("xb") as f:f.write(raw)
        out["requests"].append({"file":name,**{k:v for k,v in page.items() if k!="raw"}})
        return raw
    try:
        seed=seed_from_result(result_raw,result_meta,day,race)
        out["seed"]={k:v for k,v in seed.items() if k!="action"}
        (root/"result_seed.html").write_bytes(result_raw)
        roster=None
        try:roster=result_roster(result_raw,result_meta["source_url"],expected_registered)
        except Exception as e:out["roster_error_class"]=type(e).__name__
        menu=save("odds_menu.html",seed["action"],seed["result_url"],seed)
        url=seed["origin"]+"/JRADB/accessO.html";seen={seed["action"]}
        for step in range(3):
            try:
                if not _html_race_identity(menu,day,"京都",race):raise MarketNavigationError("menu_race_identity")
                links=find_market_links(menu,expected_race_day=day,expected_race_number=race,
                    expected_host=urlsplit(url).hostname,allow_partial=True)
                break
            except MarketNavigationError:
                if step>=2:raise
                # Existing generic observed navigation; never synthesize CNAME.
                spec=type("Spec",(),{"race_day":day,"race_number":race})()
                token=observed_next_market_action(menu,"PC",spec,step=step)
                if token in seen:raise FinalOddsRejected("navigation_cycle")
                seen.add(token);menu=save(f"odds_navigation_{step+1}.html",token,url,seed)
        for market in MARKETS:
            if market not in requested:continue
            if market not in links["markets"]:
                out["markets"][market]={"state":"OBSERVED_LINK_UNAVAILABLE","link_state":links.get("market_link_states",{}).get(market)}
                continue
            link=links["markets"][market]
            if link["official_post_url"]!=url:
                out["markets"][market]={"state":"MARKET_LINK_ORIGIN_REJECTED"}
                continue
            try:
                raw=save(market+".html",link["cname"],url,seed)
            except Exception as e:
                out["markets"][market]={"state":"MARKET_REQUEST_FAILED","error_class":type(e).__name__,"isolated":local_failure(e)}
                if not local_failure(e):out["global_stop"]=True;break
                continue
            row={"state":"ORIGINAL_SAVED","source_sha256":sha256(raw).hexdigest(),
                 "captured_at_utc":out["requests"][-1]["captured_at_utc"]}
            try:
                if not structured_final(raw):raise FinalOddsRejected("explicit_final_phase_unproven")
                if not _html_race_identity(raw,day,"京都",race):raise FinalOddsRejected("market_race_identity_unproven")
                if roster is None:raise FinalOddsRejected("roster_unverified")
                registered,active,cancelled,matched=roster
                matrix=parse_final_matrix(raw,market,registered,active)
                row.update(state="FINAL_MARKET_OBSERVED",cancelled_horses=cancelled,
                           prerace_roster_crosschecked=matched,**matrix)
            except Exception as e:
                row["validation_error_class"]=type(e).__name__
                if isinstance(e,FinalOddsRejected):row["validation_reason"]=str(e)
            out["markets"][market]=row
    except Exception as e:
        out["error_class"]=type(e).__name__
        if isinstance(e,HTTPError) and not local_failure(e):out["global_stop"]=True
        if isinstance(e,FinalOddsRejected) and str(e)=="response_identity_or_time":out["global_stop"]=True
    finally:
        (root/"receipt.json").write_text(json.dumps(out,ensure_ascii=False,sort_keys=True)+"\n",encoding="utf8")
    return out
