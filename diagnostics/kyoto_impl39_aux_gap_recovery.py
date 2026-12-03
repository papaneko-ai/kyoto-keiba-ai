"""Nov29 afternoon recovery of only unresolved prestart market/profile evidence.

Preserve the initial 15-call/180-second refresh, same no-redirect client and
pacer. A separately bounded recovery phase shares refusal state and seals
the original receipt and G06 bundle. No source request in prior-archive replay.
"""
import json,subprocess,tempfile,time,re
from hashlib import sha256
from pathlib import Path
from datetime import timedelta,datetime,timezone
from zoneinfo import ZoneInfo
from types import SimpleNamespace
from diagnostics.kyoto_acquisition_context import valid_meeting_day, observed_meeting_day
from dataclasses import replace
from urllib.error import HTTPError
from urllib.parse import urlsplit
from diagnostics.kyoto_g04_all_horse_profiles import _utc
from diagnostics.kyoto_g03_to_g06_input_adapter import records_from_g03
from diagnostics.kyoto_impl30_day_coverage import extract_slot
from diagnostics.kyoto_impl30_profile_resume import candidates
from diagnostics.kyoto_nov15_encrypted_evidence import decrypt_evidence
from diagnostics.kyoto_nov15_two_original_observer import _read

DAY="20261129"
REPO="papaneko-ai/kyoto-keiba-ai"
MAX_EXTRA=20
MAX_TOTAL=35
INITIAL_SECONDS=180
TOTAL_SECONDS=300
RECOVERY_SECONDS=120
MARKETS=("quinella","bracket_quinella")
def empty_prior():
    return {"starts":{},"profiles":{},"slots":[],"errors":[],"sp_links":{},"sp_slots":[]}

def prior_archive_order(observed):
    """Give every observed lane an opportunity within the existing 45s budget.
    Latest within each lane; no all-PC-before-SP queue. PC before SP for the
    same morning run lets the existing independent mobile parser reuse context.
    """
    lanes={lane:sorted({rid for rid,ch in observed if ch==lane},reverse=True)
           for lane in ("pc","sp","auxiliary")}
    order=sorted(lanes,key=lambda lane:(-(lanes[lane][0] if lanes[lane] else 0),
                                        ("pc","sp","auxiliary").index(lane)))
    return [(lanes[lane][i],lane) for i in range(max(map(len,lanes.values()),default=0))
            for lane in order if i<len(lanes[lane])]

def market_primary_plan(records,current,roster,prior,day,clock):
    """A proven same-race path can guide a missing market, independently of
    the other market. No missing archive is treated as a failed source; no
    source speed/coverage superiority is inferred from unequal observations.
    The caller supplies revalidated authenticated original observations.
    """
    out={}
    for n,item in records.items():
        row=current.get(str(n))
        if item is None or row is None:continue
        spec=item["race_spec"]
        incumbent=item["primary_channel"]
        links={"PC":bool(spec.pc_racecard_url),"SP":bool(spec.sp_racecard_url)}
        routes={};support={}
        try:
            now=_utc(clock());cutoff=_utc(item["verified_start_utc"])
            if spec.race_day!=day or spec.race_number!=n or now>=cutoff:continue
            cancelled=sorted(h["number"] for h in roster[str(n)]["runners"] if h.get("cancelled") is True)
            for market in MARKETS:
                evidence={"PC":[],"SP":[]}
                for slot in [*prior.get("slots",[]),*prior.get("sp_slots",[])]:
                    try:
                        if slot["day"]!=day or not str(slot["run_id"]).isdigit() or int(slot["run_id"])<=0:continue
                        old=slot["races"][str(n)]
                        if old.get("pc_context_state") or any(old.get(k)!=row.get(k) for k in ("named_roster_digest","start_utc")):continue
                        if old.get("roster_digest")!=row.get("roster_digest") and old.get("numbers")!=sorted(int(x) for x in row["horses"]):continue
                        m=old["markets"][market];channel=m["channel"]
                        if channel not in links or not links[channel] or m["cancelled_horses"]!=cancelled:continue
                        stamp=_utc(m["utc"])
                        if observed_meeting_day(stamp)!=day or not stamp<cutoff or stamp>now:continue
                        if not re.fullmatch(r"[0-9a-f]{64}",m["sha256"]) or type(m["pair_count"]) is not int or m["pair_count"]<=0:continue
                        ev={"run_id":str(slot["run_id"]),"sha256":m["sha256"],"utc":stamp.isoformat()}
                        if ev not in evidence[channel]:evidence[channel].append(ev)
                    except (KeyError,ValueError,TypeError,AttributeError,OverflowError):continue
                known=[c for c in ("PC","SP") if evidence[c]]
                chosen=known[0] if len(known)==1 else incumbent
                if not links.get(chosen):
                    chosen=next((c for c in ("PC","SP") if links[c]),None)
                if chosen is None:break
                routes[market]=chosen
                support[market]={"channel":chosen,"proofs":{c:sorted(evidence[c],key=lambda x:(x["utc"],x["run_id"],x["sha256"])) for c in evidence},
                    "reason":"ONLY_ONE_AUTHENTICATED_SAME_RACE_PATH_PROVED" if len(known)==1 else "KEEP_INCUMBENT_NO_COMPARABLE_ADVANTAGE",
                    "performance_advantage_proven":False}
            if set(routes)==set(MARKETS):
                out[n]={"primary":routes,"evidence":support}
        except (KeyError,ValueError,TypeError,AttributeError,OverflowError):continue
    return out

def load_prior(day,repo,key,run_id,*,monotonic=time.monotonic):
    from diagnostics.kyoto_meeting_source_index import source_run_batches,legacy_observer,legacy_auxiliary
    from itertools import chain
    result=empty_prior()
    if not valid_meeting_day(day) or repo!=REPO or not str(run_id).isdigit():
        raise ValueError("aux_recovery_identity")
    end=monotonic()+45
    def timeout(cap):
        left=end-monotonic()
        if left<=0:raise TimeoutError("prior_recovery_budget")
        return min(left,cap)
    def api(path):
        return json.loads(subprocess.check_output(["gh","api",path],text=True,stderr=subprocess.DEVNULL,timeout=timeout(8)))
    conflicts=set()
    # Process each returned page before fetching the next. An incomplete history
    # or one failing workflow does not discard independently usable archives.
    batches=source_run_batches(day,repo,api,("pc","sp","auxiliary"),result["errors"],
        legacy=legacy_observer(day,strict=True)+legacy_auxiliary(day),exclude_run_id=run_id)
    for rid,lane in chain.from_iterable(prior_archive_order(batch) for batch in batches):
        if monotonic()>=end:break
        try:
            arts=api(f"repos/{repo}/actions/runs/{rid}/artifacts?per_page=100")
            name=f"kyoto-{lane}-{rid}-{day}"
            if arts["total_count"]!=len(arts["artifacts"]) or len([a for a in arts["artifacts"] if a.get("name")==name and a.get("expired") is False])!=1:continue
            with tempfile.TemporaryDirectory(prefix="kyoto_aux_recovery_prior_") as tmp:
                base=Path(tmp);cipher=base/"cipher";cipher.mkdir();raw=base/"raw"
                subprocess.run(["gh","run","download",str(rid),"--repo",repo,"--name",name,"--dir",str(cipher)],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,check=True,timeout=timeout(12))
                decrypt_evidence(cipher,raw,key_hex=key,repo=repo,run_id=str(rid),day=day)
                if lane=="sp":
                    from diagnostics.kyoto_weekend_postflight import check_originals
                    from diagnostics.kyoto_impl31_sp_saved_roster_audit import assess_checked
                    post=check_originals(raw,day=day,channel="SP")
                    links={}
                    checked=assess_checked(raw,day,post,observed_links=links)
                    for race,urls in links.items():
                        known=result["sp_links"].setdefault(race,{})
                        for url,stamp in urls.items():
                            if url not in known or _utc(stamp)<_utc(known[url]):known[url]=stamp
                    try:
                        from diagnostics.kyoto_impl39_sp_market_union import assess,context
                        slot=assess(raw,day,rid,post,checked,context(result["slots"],day))
                        if slot["day"]==day and slot["run_id"]==str(rid):
                            result["sp_slots"].append(slot)
                    except Exception as exc:
                        result["errors"].append({"run_id":rid,"lane":"sp_market_replay","error_class":type(exc).__name__})
                    continue
                slot=extract_slot(raw,day,rid)
                if slot["day"]!=day or slot["run_id"]!=str(rid):raise ValueError("prior_slot_identity")
                result["slots"].append(slot)
                for race,row in slot["races"].items():
                    n=int(race);start=row["start_utc"]
                    if n in result["starts"] and result["starts"][n]!=start:conflicts.add(n)
                    else:result["starts"][n]=start
                try:
                    for k,item in candidates(raw,day,rid).items():
                        existing=result["profiles"].get(k)
                        if existing is None or _utc(item["captured_at_utc"])>_utc(existing["captured_at_utc"]):
                            result["profiles"][k]=item
                except (OSError,ValueError,KeyError,TypeError):pass
        except Exception as exc:result["errors"].append({"run_id":rid,"error_class":type(exc).__name__})
    for n in conflicts:result["starts"].pop(n,None)
    return result

class RecoveryTransport:
    def __init__(self,client,within,pacer,state,*,start,monotonic=time.monotonic,read=_read):
        self.client,self.within,self.pacer,self.state=client,within,pacer,state
        self.monotonic,self.read=monotonic,read
        self.initial=state["requests"]
        self.end=min(start+TOTAL_SECONDS,monotonic()+RECOVERY_SECONDS)
        self.refused=False
        self.race_cutoff=None
        self.clock=None
        self.profile_cutoffs={}
        self.market_cap=MAX_EXTRA
        self.market_end=self.end
    def check(self,url,*,profile=False):
        u=urlsplit(url)
        paths=("/JRADB/accessU.html",) if profile else ("/JRADB/accessD.html","/JRADB/accessO.html")
        hosts=("jra.jp","www.jra.go.jp") if profile else ("jra.jp","www.jra.go.jp","sp.jra.jp","app.jra.jp")
        if (u.scheme!="https" or u.netloc not in hosts or u.path not in paths or u.fragment):
            raise ValueError("aux_recovery_origin")
        if (self.refused or self.state["refused"] or not self.within()
            or self.state["requests"]>=MAX_TOTAL or self.state["requests"]-self.initial>=MAX_EXTRA
            or self.monotonic()>=self.end):
            raise ValueError("aux_recovery_boundary")
        cutoff=self.profile_cutoffs.get(url) if profile else self.race_cutoff
        if cutoff is None or self.clock is None or (not profile and _utc(self.clock())>=cutoff):
            raise ValueError("aux_recovery_race_cutoff")
        if not profile and (self.state["requests"]-self.initial>=self.market_cap or self.monotonic()>=self.market_end):
            raise ValueError("aux_market_reserve_for_profiles")
    def open(self,request,timeout=20):
        url=request.full_url
        profile=urlsplit(url).path=="/JRADB/accessU.html"
        self.check(url,profile=profile)
        limit=self.end if profile else self.market_end
        cutoff=self.profile_cutoffs[url] if profile else self.race_cutoff
        remaining=limit-self.monotonic()
        if not profile:remaining=min(remaining,(cutoff-_utc(self.clock())).total_seconds())
        if remaining<=0:raise ValueError("aux_recovery_boundary")
        from diagnostics.kyoto_shared_transport_opener import LeasedSourceOpener
        if isinstance(self.client,LeasedSourceOpener):
            def still_allowed():
                # Count is incremented for this attempt below, so do not
                # reapply the pre-increment request-count gate after waiting.
                return (not self.refused and not self.state["refused"] and self.within()
                    and (profile or _utc(self.clock())<cutoff))
            self.client.allowed=still_allowed
            self.client.deadline=lambda:limit if profile else min(limit,self.monotonic()+(cutoff-_utc(self.clock())).total_seconds())
        self.state["requests"]+=1
        try:return self.client.open(request,timeout=min(timeout,remaining))
        except HTTPError as exc:
            if exc.code in (401,403,429) or 300<=exc.code<400:self.state["refused"]=True
            raise
        except ValueError:
            self.state["refused"]=True;raise
    def profile(self,url):
        self.check(url,profile=True);self.pacer.before_request();self.check(url,profile=True)
        try:return self.read(self,url)
        except HTTPError as exc:
            if exc.code in (401,403,429) or 300<=exc.code<400:self.state["refused"]=True
            raise
        except ValueError as exc:
            if not str(exc).startswith("aux_"):self.state["refused"]=True
            raise

def missing_records(records,current,prior,roster,clock):
    """Keep only unstarted races without a prior exact dual-market proof."""
    result={}
    for n,item in records.items():
        row=current.get(str(n))
        try:
            if not item or _utc(clock())>=_utc(item["verified_start_utc"]):
                result[n]=None;continue
        except (ValueError,KeyError,TypeError,AttributeError):
            result[n]=None;continue
        # The records adapter has independently verified the G03 original.
        # Missing secondary coverage is uncertainty about reuse, not a veto
        # on new acquisition. The live G06 collector revalidates the roster.
        result[n]=item
        if not isinstance(row,dict):continue
        try:
            cancelled=sorted(h["number"] for h in roster[str(n)]["runners"] if h.get("cancelled") is True)
        except (ValueError,KeyError,TypeError,AttributeError):
            continue
        # All lanes use one authenticated, time-bound same-run pair rule.
        # A legacy PC completion flag alone cannot suppress acquisition.
        complete=False
        try:
            from diagnostics.kyoto_impl30_day_coverage import same_slot_market_pairs
            day=item["race_spec"].race_day
            cutoff=_utc(item["verified_start_utc"]);now=_utc(clock())
            candidates=[];numbers=sorted(int(x) for x in row["horses"])
            for slot in [*prior.get("slots",[]),*prior.get("sp_slots",[])]:
                try:
                    if slot["day"]!=day or not str(slot["run_id"]).isdigit() or int(slot["run_id"])<=0:continue
                    old=slot["races"][str(n)]
                    if old.get("pc_context_state") or old.get("named_roster_digest")!=row["named_roster_digest"] or _utc(old["start_utc"])!=cutoff:continue
                    if old.get("roster_digest")!=row["roster_digest"] and old.get("numbers")!=numbers:continue
                    markets={}
                    for m in MARKETS:
                        p=old.get("markets",{}).get(m)
                        if not isinstance(p,dict):continue
                        try:
                            if p.get("channel") not in ("PC","SP") or type(p.get("pair_count")) is not int or p["pair_count"]<=0 or sorted(p["cancelled_horses"])!=cancelled or _utc(p["utc"])>now:continue
                            markets[m]=p
                        except (KeyError,TypeError,ValueError,AttributeError):continue
                    candidates.append((slot["run_id"],{"markets":markets}))
                except (KeyError,TypeError,ValueError,AttributeError):continue
            complete=bool(same_slot_market_pairs(candidates,day,cutoff))
        except (KeyError,TypeError,ValueError,AttributeError):pass
        result[n]=None if complete else item
    return result

def bind_observed_sp(records,prior,clock):
    """Attach only same-day, unambiguous archived SP discovery evidence.

    The live existing capture still rechecks the fresh SP page and PC roster.
    No SP route is synthesized from the PC link.
    """
    from diagnostics.kyoto_impl31_sp_saved_roster_audit import exact_mobile_race
    from diagnostics.jra_one_shot_market_capture import SourceChainError
    result=dict(records)
    for n,item in records.items():
        if not item:continue
        try:
            spec=item["race_spec"]
            cutoff=_utc(item["verified_start_utc"]);now=_utc(clock())
            day=spec.race_day
            if not valid_meeting_day(day) or spec.race_number!=n or now>=cutoff:continue
            links=prior.get("sp_links",{}).get(str(n),{})
            eligible=[]
            for url,stamp in links.items():
                try:
                    t=_utc(stamp)
                    if observed_meeting_day(t)==day and t<=now and t<cutoff and exact_mobile_race(url,day,n):eligible.append(url)
                except (ValueError,TypeError,AttributeError):continue
            if len(eligible)!=1:continue
            bound=replace(spec,sp_racecard_url=eligible[0]).validate(require_channels=("PC","SP"))
            result[n]={**item,"race_spec":bound}
        except (SourceChainError,ValueError,TypeError,KeyError,AttributeError):continue
    return result

def cached_profile_proved(prior,row,race,horse,url,day,cutoff,now):
    """Reserve network only for a genuinely unresolved profile/history.
    Reuse the already independently replayed slot proofs, not a receipt PASS.
    Both fields must bind the exact cached bytes, horse, URL, roster and cutoff.
    The normal G04 capture still independently revalidates every reused item.
    """
    try:
        number=horse["number"]
        cached=prior["profiles"][(race,number)]
        raw=cached["raw"];when=_utc(cached["captured_at_utc"])
        from diagnostics.kyoto_g04_all_horse_profiles import MAX_PROFILE
        if (cached["day"]!=day or cached["name"]!=horse["name"] or cached["url"]!=url
            or not re.fullmatch(r"[0-9]+",str(cached["run_id"])) or type(raw) is not bytes
            or not 0<len(raw)<=MAX_PROFILE or sha256(raw).hexdigest()!=cached["sha256"]
            or observed_meeting_day(when)!=day or not when<cutoff or when>now):
            return False
        for slot in prior["slots"]:
            if slot.get("day")!=day or str(slot.get("run_id"))!=str(cached["run_id"]):continue
            old=slot.get("races",{}).get(str(race))
            if not isinstance(old,dict) or any(old.get(k)!=row.get(k) for k in ("roster_digest","named_roster_digest","start_utc")):continue
            fields=old["horses"][str(number)]
            if all(fields[f]["sha256"]==cached["sha256"] and _utc(fields[f]["utc"])==when
                   and re.fullmatch(r"[0-9a-f]{64}",fields[f]["value_digest"]) for f in ("profile","prior_form")):
                return True
    except (KeyError,TypeError,ValueError,AttributeError,OSError):
        pass
    return False

def plan_profile_reserve(records,current,roster,prior,transport,day,clock):
    # Keep the verified URL cutoff for each horse, even for cached items, so
    # G04 can still try to repair one if its independent recheck fails.
    proven=set();unresolved=set()
    for n,item in records.items():
        row=current.get(str(n))
        if not item:continue
        try:runners=roster[str(n)]["runners"]
        except (KeyError,TypeError,AttributeError):
            unresolved.add((n,None));continue
        if not isinstance(runners,list):
            unresolved.add((n,None));continue
        for h in runners:
            try:
                from diagnostics.jra_pending_profile_plan import trusted_url
                parent="www.jra.go.jp" if item["race_spec"].pc_racecard_url.startswith("https://www.jra.go.jp/") else "jra.jp"
                url=trusted_url(h["profile_navigation"],parent_host=parent)
                cutoff=_utc(item["verified_start_utc"]);now=_utc(clock())
                transport.profile_cutoffs[url]=min(cutoff,transport.profile_cutoffs.get(url,cutoff))
                key=(n,h["number"])
                if row and cached_profile_proved(prior,row,n,h,url,day,cutoff,now):proven.add(key)
                else:unresolved.add(key)
            except (ValueError,TypeError,KeyError,AttributeError):continue
    # The existing total/time/refusal constraints are unchanged. Only release
    # the old unnecessary reserve if all eligible profile cells are proven.
    if unresolved:
        transport.market_cap=12
        transport.market_end=max(transport.monotonic(),transport.end-35)
    return {"reused_profile_history_proofs":len(proven),"unresolved_profile_history_cells":len(unresolved),
            "market_request_cap":transport.market_cap,"profile_reserve_active":bool(unresolved)}

def repair(root,*,day,prior,transport,clock):
    from diagnostics.kyoto_g06_all12_capture import run_twelve
    from diagnostics.kyoto_g06_nested_bundle import bundle_g06,bundle_interrupted_g06,BundleError
    from diagnostics.kyoto_g04_all_horse_profiles import capture
    root=Path(root)
    out={"schema":"kyoto_aux_gap_recovery.v1","prior_slots":len(prior["slots"]),"prior_errors":prior["errors"],"markets_attempted":False,"profiles_attempted":False,"source_only":True}
    if not valid_meeting_day(day):raise ValueError("aux_recovery_day")
    transport.clock=clock
    try:
        try:current=extract_slot(root,day,0)
        except Exception as exc:
            current={"races":{}}
            out["coverage_replay_error_class"]=type(exc).__name__
        try:records=records_from_g03(root,day=day,skip_invalid_races=True)
        except Exception as exc:
            records={n:None for n in range(1,13)}
            out["market_input_error_class"]=type(exc).__name__
        roster=json.loads((root/"g03_receipt.json").read_text())["races"]
        # Profile navigation needs an authenticated roster, not a successful
        # prestart market input. Reuse that original even after the race.
        profile_records=dict(records)
        try:
            from diagnostics.kyoto_g03_independent_partial import verify_partial
            for n in verify_partial(root,expected_day=day)["observed_race_numbers"]:
                original=roster[str(n)]
                start=datetime.fromisoformat(f"{day[:4]}-{day[4:6]}-{day[6:]}T{original['start_time_jst']}:00").replace(tzinfo=ZoneInfo("Asia/Tokyo")).astimezone(timezone.utc).isoformat()
                profile_records[n]={"race_spec":SimpleNamespace(pc_racecard_url=original["source_url"]),"verified_start_utc":start}
        except Exception as exc:out["profile_source_replay_error_class"]=type(exc).__name__
        # The profile reserve and market route plans are independent.
        # If either planner fails retain its error, use no unproved route,
        # and continue with the independently eligible other family.
        try:
            out["profile_reserve_plan"]=plan_profile_reserve(profile_records,current["races"],roster,prior,transport,day,clock)
        except Exception as exc:
            out["profile_reserve_error_class"]=type(exc).__name__
            transport.market_cap=min(transport.market_cap,12)
            transport.market_end=max(transport.monotonic(),min(transport.market_end,transport.end-35))
        # Baseline inputs have already been independently verified. A reuse
        # planner crash may cost an extra request, but cannot erase them.
        missing={}
        for n,item in records.items():
            try:missing[n]=item if item and _utc(clock())<_utc(item["verified_start_utc"]) else None
            except (KeyError,ValueError,TypeError,AttributeError):missing[n]=None
        plans={}
        try:
            missing=missing_records(records,current["races"],prior,roster,clock)
            try:
                missing=bind_observed_sp(missing,prior,clock)
            except Exception as exc:
                # An optional archived route must not erase verified PC inputs.
                out["sp_link_binding_error_class"]=type(exc).__name__
            # An optional SP route indicator must not veto the other family.
            out["sp_link_bound_races"]=[n for n,v in missing.items() if isinstance(v,dict) and getattr(v.get("race_spec"),"sp_racecard_url","")]
            try:
                plans=market_primary_plan(missing,current["races"],roster,prior,day,clock)
            except Exception as exc:
                out["market_route_error_class"]=type(exc).__name__
        except Exception as exc:
            out["market_planning_error_class"]=type(exc).__name__
        out.setdefault("sp_link_bound_races",[])
        out["market_target_races"]=[n for n,v in missing.items() if v is not None]
        out["market_primary_plans"]=plans
        if out["market_target_races"] and not transport.state["refused"]:
            stage=root/"g06_unsealed"
            def before_race(item):
                transport.race_cutoff=_utc(item["verified_start_utc"])
            try:
                out["markets_attempted"]=True
                summary=run_twelve(stage,records=missing,authorized_live_http=True,
                    before_race=before_race,openers={"PC":transport,"SP":transport},request_pacer=transport.pacer,
                    capture_deadline_monotonic=transport.market_end,monotonic_clock=transport.monotonic,
                    market_primary_by_race={n:p["primary"] for n,p in plans.items()})
                out["paired_market_races"]=summary["verified_dual_market_races"]
            except Exception as exc:out["market_error_class"]=type(exc).__name__
            finally:
                if stage.is_dir():
                    try:bundle_g06(stage,root/"g06_source_bundle.tar.gz")
                    except (BundleError,OSError,ValueError,TypeError,KeyError) as exc:
                        # A market packing fault must not prevent profile acquisition.
                        # Never remove the unsealed source or label it certified.
                        out["market_bundle_error_class"]=type(exc).__name__
                        out["market_bundle_error"]=str(exc)[:120]
                        if isinstance(exc,BundleError) and str(exc)=="batch_receipt_missing":
                            try:bundle_interrupted_g06(stage,root/"g06_source_bundle.tar.gz")
                            except (BundleError,OSError,ValueError,TypeError,KeyError) as fallback:
                                out["market_bundle_recovery_error_class"]=type(fallback).__name__
        if (current["races"] or any(profile_records.values())) and not transport.state["refused"]:
            out["profiles_attempted"]=True
            summary=capture(root=root,day=day,fetch=transport.profile,clock=clock,allowed=True,
                allow_partial=True,isolate_invalid_links=True,deadline_monotonic=transport.end,
                monotonic=transport.monotonic,prior_profiles=prior["profiles"])
            out["profiles_verified"]=summary["profile_verified_count"]
            out["profiles_reused"]=summary["profiles_reused_count"]
    except Exception as exc:out["recovery_error_class"]=type(exc).__name__
    out["extra_http_requests"]=transport.state["requests"]-transport.initial
    out["source_success_certified"]=False
    return out
