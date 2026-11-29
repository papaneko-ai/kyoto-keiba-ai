"""Per-market recovery order from original-bound current links and failures.
No HTTP or inference of an unobserved official URL; no arbitrary source score.
This is the recovery-path portion of the per-family routing contract.
"""
def recovery_order(market,incumbent,links,attempts):
    if market not in ("quinella","bracket_quinella") or incumbent not in ("PC","SP"):raise ValueError("route_identity")
    eligible=[c for c in ("PC","SP") if links.get(c,{}).get("observed") is True and market in links[c].get("markets",{})]
    failed={a["channel"] for a in attempts if a.get("channel") in eligible and a.get("market_errors",{}).get(market,{}).get("isolated") is True}
    channels=sorted(eligible,key=lambda c:(c in failed,c!=incumbent,c))
    return {"family":market,"channels":channels,"incumbent":incumbent,
            "observed_link_channels":eligible,"local_failure_channels":sorted(failed),
            "reason":"PREFER_UNFAILED_OBSERVED_SOURCE" if failed else "PRESERVE_INCUMBENT_IF_COMPARISON_UNAVAILABLE",
            "new_http_requests":0}
