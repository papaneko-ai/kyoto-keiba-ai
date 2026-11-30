"""Derive real PC/SP JRA race-specific odds market actions from official HTML.
Never synthesizes CNAME tokens, odds, or source publication state.
"""
from bs4 import BeautifulSoup
from hashlib import sha256
import re
from diagnostics.jra_odds_phase import source_final_odds_detected

ACTION=re.compile(r"doAction\s*\(\s*['\"](/JRADB/accessO\.html)['\"]\s*,\s*['\"]([^'\"]+)['\"]\s*\)")
MARKETS={"馬連":"quinella","枠連":"bracket_quinella"}
class MarketNavigationError(ValueError):pass

def find_market_links(raw,*,expected_race_day,expected_race_number,expected_host="jra.jp",allow_partial=False):
    if not isinstance(raw,bytes) or not 0<len(raw)<=1500000:
        raise MarketNavigationError("invalid_original_html")
    if not re.fullmatch(r"20\d{6}",expected_race_day) or not 1<=expected_race_number<=12:
        raise MarketNavigationError("invalid_race_identity")
    if expected_host not in ("jra.jp","www.jra.go.jp","sp.jra.jp","app.jra.jp"):
        raise MarketNavigationError("unapproved_market_host")
    soup=BeautifulSoup(raw.decode("cp932",errors="replace"),"html.parser")
    if not soup.title or "オッズ" not in soup.title.get_text():
        raise MarketNavigationError("not_official_odds_page")
    result={};states={}
    mobile=expected_host in ("sp.jra.jp","app.jra.jp")
    formal=soup.select(".oddsSelectBtnArea" if mobile else "#contentsBody ul.nav.pills")
    anchors=[a for node in formal for a in node.select("a")] if formal else soup.select("a")
    all_anchors=soup.select("a")
    for label,market in MARKETS.items():
        def observed_tokens(nodes):
            tokens=set()
            for a in nodes:
                if a.get_text(" ",strip=True)!=label:continue
                match=ACTION.search(a.get("onclick",""))
                if not match:continue
                token=match.group(2)
                if (not token.startswith(("pw","sw")) or expected_race_day not in token
                    or f"{expected_race_number:02d}{expected_race_day}" not in token
                    or not re.fullmatch(r"[A-Za-z0-9]+/[A-Za-z0-9]+",token)):continue
                tokens.add(token)
            return tokens
        tokens=observed_tokens(anchors)
        disabled=mobile and any(n.get_text(" ",strip=True)==label for n in soup.select(".oddsSelectBtnArea li.oddsSelectBtnDisabled"))
        # An existing preferred container is not a completeness assertion.
        # Recover only a missing family via its own observed action. Never
        # replace an ambiguous route or override an explicit disabled state.
        if formal and not tokens and not disabled:
            tokens=observed_tokens(all_anchors)
        if len(tokens)!=1:
            if not allow_partial:raise MarketNavigationError(market+"_unique_link_missing")
            states[market]="AMBIGUOUS_LINK" if tokens else "SOURCE_DISABLED" if disabled else "NO_VERIFIED_LINK"
            continue
        token=next(iter(tokens))
        is_mobile=token.startswith("sw")
        if (expected_host in ("sp.jra.jp","app.jra.jp"))!=is_mobile:
            if not allow_partial:raise MarketNavigationError("unexpected_channel_token")
            states[market]="CHANNEL_MISMATCH"
            continue
        states[market]="OBSERVED"
        result[market]={"official_post_url":f"https://{expected_host}/JRADB/accessO.html",
            "form_parameter":"cname","cname":token,
            "cname_sha256":sha256(token.encode()).hexdigest()}
    if not result:raise MarketNavigationError("no_observed_market_links")
    return {"schema_version":"jra_official_market_navigation.v1",
        "source_sha256":sha256(raw).hexdigest(),
        "race_date":expected_race_day,"race_number":expected_race_number,
        "markets":result,
        **({"market_link_states":states} if allow_partial else {}),
        "source_final_odds_detected":source_final_odds_detected(raw),
        "prices_verified":False,"prediction_ready":False,"training_ready":False}
