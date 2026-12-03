"""Join independent result, payout and final-market observations from stored archives.

No HTTP to JRA, no settlement or promotion. Parent result originals are
decrypted once and reused for both reconciliation and final-market replay.
Incomplete history or one family error cannot erase the other observations.
"""
from pathlib import Path
import tempfile
from diagnostics.kyoto_impl30_day_coverage import digest,include_postrace
from diagnostics.kyoto_impl30_postrace_replay import replay_history
from diagnostics.kyoto_final_odds_runtime import parent_results,previous_markets,MARKETS

def match_rosters(coverage,candidates):
    roster={n:None for n in range(1,13)};starts={}
    for n in roster:
        row=coverage.get("races",{}).get(str(n),{})
        if row.get("state")!="ROSTER_VERIFIED":continue
        for named in candidates.get(n,[]):
            try:
                if digest(named)==row.get("named_roster_digest"):
                    start=row["start_utc"]
                    roster[n]=named;starts[n]=start;break
            except (KeyError,TypeError,ValueError,AttributeError):continue
    return roster,starts

def build(day,coverage,candidates,*,repo,key,get,fetch_zip,sale_report_loader=None):
    roster,starts=match_rosters(coverage,candidates);errors=[];opened=[]
    selected={};seeds={};found={};parent_errors=[];final_errors=[]
    with tempfile.TemporaryDirectory(prefix="kyoto_meeting_postrace_union_") as tmp:
        root=Path(tmp)
        try:
            selected,seeds,parent_errors=parent_results(root,day,None,key,get=get,fetch_zip=fetch_zip,opened=opened)
        except Exception as exc:parent_errors.append({"scope":"parent_discovery","error_class":type(exc).__name__})
        try:
            revisions=replay_history(None,day=day,repo=repo,key=key,current_run=None,
                roster=roster,starts=starts,archive_entries=[(rid,path,None) for rid,path,_ in opened],
                index_complete=not parent_errors)
        except Exception as exc:
            revisions={};errors.append({"scope":"postrace_replay","error_class":type(exc).__name__})
        try:
            found,final_errors=previous_markets(root,day,"0",key,selected,seeds,get=get,fetch_zip=fetch_zip)
        except Exception as exc:final_errors.append({"scope":"final_replay","error_class":type(exc).__name__})
    # These are independently replayed final observations, not prestart odds.
    markets={str(n):{m:found[(n,m)] for m in MARKETS if (n,m) in found} for n in range(1,13)}
    items=revisions.get("item_chains",{}).get("races",{})
    counts={f:sum(any(x.get("state")!="MISSING_OR_REJECTED" for x in row.get(f,{}).get("observations",[])) for row in items.values())
            for f in ("official_result","quinella_payout","bracket_quinella_payout")}
    final_counts={m:sum(m in row for row in markets.values()) for m in MARKETS}
    if revisions:
        try:coverage=include_postrace(coverage,revisions,roster=roster,starts=starts)
        except Exception as exc:errors.append({"scope":"strict_coverage_join","error_class":type(exc).__name__})
    united={"schema":"kyoto_meeting_postrace_union.v1","day":day,"roster_races":len(starts),
        "result_seed_races":len(selected),"item_observation_counts":counts,"item_chains":revisions.get("item_chains",{}),
        "postrace_revisions":revisions,"cross_run_source_support":revisions.get("cross_run_source_support",{}),"final_markets":markets,"final_market_counts":final_counts,
        "history_errors":parent_errors+final_errors+errors,"history_index_complete":not(parent_errors or final_errors or errors) and revisions.get("prior_artifact_index_complete") is True,
        "source_network_requests":0,"settlement_authorized":False,"full_data_acquisition_certified":False}
    # Reuse the existing independently verified observation ledger, including
    # when the strict dual-market finality chain remains unresolved.
    try:
        from diagnostics.kyoto_postrace_observation_ledger import build as observation_ledger
        status={"item_chains":revisions.get("item_chains",{}),
                "history_evidence":revisions.get("run_evidence",[]),
                "history_index_complete":revisions.get("prior_artifact_index_complete") is True}
        united["postrace_observation_ledger"]=observation_ledger({"day":day,"postrace_isolated_replay":status},
            authenticated_refs=[proof for _,_,proof in opened])
    except Exception as exc:united["postrace_observation_ledger_error"]=type(exc).__name__
    # Independent report loader is optional; PDF/metadata failures never erase
    # a valid result, payout, or final-odds observation.
    if sale_report_loader is not None:
        try:
            from diagnostics.kyoto_sale_report_union import attach
            report=sale_report_loader(day)
            united["sale_report_union"]=report
            united["market_applicability"]=attach(coverage,united,report)
        except Exception as exc:united["sale_report_error"]=type(exc).__name__
    return coverage,united
