import unittest
from datetime import datetime,timezone
from urllib.request import Request
from urllib.error import HTTPError
from diagnostics.kyoto_impl39_aux_gap_recovery import RecoveryTransport,missing_records,MAX_EXTRA,bind_observed_sp
from diagnostics.jra_one_shot_market_capture import ObservedRaceSpec,capture_hybrid
from diagnostics.jra_market_integrity_gate import normal_sales_open
from datetime import date
import tempfile
STAMP="2026-11-29T04:00:00Z"
END="2026-11-29T04:30:00Z"
URL="https://www.jra.go.jp/JRADB/accessO.html"
class Client:
    def __init__(self):self.calls=[];self.code=None
    def open(self,request,timeout):
        self.calls.append(request.full_url)
        if self.code:raise HTTPError(request.full_url,self.code,"test",{},None)
        return object()
class Pacer:
    def before_request(self):pass
class AuxGap(unittest.TestCase):
    def make(self):
        c=Client();state={"requests":15,"refused":False}
        t=RecoveryTransport(c,lambda:True,Pacer(),state,start=0,monotonic=lambda:180)
        t.clock=lambda:STAMP;t.race_cutoff=datetime.fromisoformat(END.replace("Z","+00:00"))
        return c,state,t
    def test_caps_and_refusal(self):
        c,s,t=self.make()
        for i in range(MAX_EXTRA):t.open(Request(URL))
        with self.assertRaises(ValueError):t.open(Request(URL))
        self.assertEqual(len(c.calls),MAX_EXTRA);self.assertEqual(s["requests"],35)
        c,s,t=self.make();c.code=429
        with self.assertRaises(HTTPError):t.open(Request(URL))
        with self.assertRaises(ValueError):t.profile("https://www.jra.go.jp/JRADB/accessU.html")
        self.assertTrue(s["refused"]);self.assertEqual(len(c.calls),1)
    def test_cutoff_origin_initial_refusal(self):
        c,s,t=self.make();t.clock=lambda:END
        with self.assertRaises(ValueError):t.open(Request(URL))
        t.clock=lambda:STAMP
        with self.assertRaises(ValueError):t.open(Request("https://example.org/JRADB/accessO.html"))
        s["refused"]=True
        with self.assertRaises(ValueError):t.open(Request(URL))
        self.assertEqual(c.calls,[])
    def test_reserve_for_profiles_and_pacing_cutoff(self):
        c,s,t=self.make()
        t.market_cap=12
        for i in range(12):t.open(Request(URL))
        with self.assertRaisesRegex(ValueError,"reserve_for_profiles"):t.open(Request(URL))
        u="https://www.jra.go.jp/JRADB/accessU.html"
        t.profile_cutoffs[u]=datetime.fromisoformat(END.replace("Z","+00:00"))
        t.read=lambda opener,url:opener.open(Request(url),timeout=12)
        t.profile(u)
        self.assertEqual(len(c.calls),13)
        t.pacer.before_request=lambda:setattr(t,"clock",lambda:END)
        # An authenticated profile URL remains researchable after its race.
        # The market request path still rejects late prestart capture.
        t.profile(u)
        self.assertEqual(len(c.calls),14)
        with self.assertRaisesRegex(ValueError,"race_cutoff"):t.open(Request(URL))
    def test_sp_market_hosts_share_budget_refusal_and_keep_profiles_pc_only(self):
        c,s,t=self.make()
        for host in ("sp.jra.jp","app.jra.jp"):
            for path in ("accessD.html","accessO.html"):
                t.open(Request(f"https://{host}/JRADB/{path}"))
            with self.assertRaisesRegex(ValueError,"aux_recovery_origin"):
                t.open(Request(f"https://{host}/JRADB/accessU.html"))
        for bad in ("https://sp.jra.jp.evil.invalid/JRADB/accessO.html", "https://app.jra.jp:443/JRADB/accessO.html", "https://x@app.jra.jp/JRADB/accessO.html", "https://sp.jra.jp/JRADB/accessO.html#x"):
            with self.assertRaisesRegex(ValueError,"aux_recovery_origin"):t.open(Request(bad))
        for _ in range(MAX_EXTRA-4):t.open(Request(URL))
        with self.assertRaisesRegex(ValueError,"aux_recovery_boundary"):t.open(Request("https://sp.jra.jp/JRADB/accessO.html"))
        self.assertEqual(s["requests"],35);self.assertEqual(len(c.calls),20)
        c,s,t=self.make();c.code=429
        with self.assertRaises(HTTPError):t.open(Request("https://app.jra.jp/JRADB/accessO.html"))
        with self.assertRaisesRegex(ValueError,"aux_recovery_boundary"):t.open(Request(URL))
        self.assertTrue(s["refused"]);self.assertEqual(len(c.calls),1)
    def test_only_observed_link_binds_and_existing_hybrid_uses_same_transport(self):
        day="20261129"
        pc="https://www.jra.go.jp/JRADB/accessD.html?CNAME=pw01dde01082026050601"+day+"%2FAA"
        sp="https://app.jra.jp/JRADB/accessD.html?CNAME=sw01dde01082026050601"+day+"%2FAA"
        alt=sp.replace("app.jra.jp","sp.jra.jp")
        spec=ObservedRaceSpec(day,1,"2026-11-29_KYOTO_1R","\u4eac\u90fd",pc,"",normal_sales_open(date(2026,11,29)).isoformat())
        row={"race_spec":spec,"verified_start_utc":END,"active_runners":((1,1),(2,2)),"expected_named_runners":((1,1,"A"),(2,2,"B")),"primary_channel":"PC"}
        def bind(urls):return bind_observed_sp({1:row},{"sp_links":{"1":urls}},lambda:STAMP)[1]["race_spec"]
        for bad in ({},{sp:END},{sp:"2026-11-28T04:00:00Z"},{sp:STAMP,alt:STAMP},{sp.replace("50601","50602"):STAMP}):
            self.assertEqual(bind(bad).sp_racecard_url,"")
        self.assertEqual(bind({sp:"2026-11-28T23:30:00Z"}).sp_racecard_url,sp)
        bound=bind({sp:STAMP});self.assertEqual(bound.sp_racecard_url,sp);self.assertEqual(bound.pc_racecard_url,pc)
        self.assertEqual(row["race_spec"].sp_racecard_url,"")
        c,s,t=self.make()
        def stub(out,**kw):
            channel=kw["channel"];opener=kw["opener"]
            self.assertIs(opener,t)
            opener.open(Request(pc if channel=="PC" else sp))
            return {"channel":channel,"race_id":spec.race_id,"state":"CAPTURE_BLOCKED" if channel=="PC" else "SOURCE_FROZEN","pre_race_prices_accepted":channel=="SP","reason":"transient" if channel=="PC" else None}
        with tempfile.TemporaryDirectory() as d:
            result=capture_hybrid(d,primary_channel="PC",race_spec=bound,verified_start_utc=END,active_runners=row["active_runners"],expected_named_runners=row["expected_named_runners"],authorized_live_http=True,now_utc=STAMP,openers={"PC":t,"SP":t},shared_pacer=t.pacer,capture_fn=stub)
        self.assertEqual(result["selected_channel"],"SP");self.assertEqual(c.calls,[pc,sp]);self.assertEqual(s["requests"],17)
    def test_archive_budget_interleaves_pc_sp_and_auxiliary(self):
        from diagnostics.kyoto_impl39_aux_gap_recovery import prior_archive_order
        observed=[(8,"pc"),(8,"sp"),(7,"pc"),(7,"sp"),(10,"auxiliary"),(9,"auxiliary"),(6,"pc")]
        order=prior_archive_order(observed)
        self.assertEqual(order[:3],[(10,"auxiliary"),(8,"pc"),(8,"sp")])
        self.assertEqual(set(order),set(observed))
        self.assertEqual(prior_archive_order([]),[])

    def test_market_path_proof_selects_each_family_and_rejects_conflicts(self):
        from diagnostics.kyoto_impl39_aux_gap_recovery import market_primary_plan
        import copy
        day="20261129";pc="https://www.jra.go.jp/JRADB/accessD.html?CNAME=pw01dde01082026050601"+day+"%2FAA"
        sp="https://app.jra.jp/JRADB/accessD.html?CNAME=sw01dde01082026050601"+day+"%2FAA"
        spec=ObservedRaceSpec(day,1,"2026-11-29_KYOTO_1R","\u4eac\u90fd",pc,sp,normal_sales_open(date(2026,11,29)).isoformat())
        records={1:{"race_spec":spec,"verified_start_utc":END,"primary_channel":"PC"}}
        row={"roster_digest":"a","named_roster_digest":"b","start_utc":END,"horses":{"1":{},"2":{}}}
        roster={"1":{"runners":[{"number":1},{"number":2}]}}
        def slot(ch,m,rid):
            return {"day":day,"run_id":str(rid),"races":{"1":{**row,"markets":{m:{"channel":ch,"cancelled_horses":[],"sha256":"a"*64,"utc":STAMP,"pair_count":1}}}}}
        prior={"slots":[slot("PC","bracket_quinella",7)],"sp_slots":[slot("SP","quinella",8)]}
        def plan(p):return market_primary_plan(records,{"1":row},roster,p,day,lambda:STAMP)[1]
        self.assertEqual(plan(prior)["primary"],{"quinella":"SP","bracket_quinella":"PC"})
        self.assertFalse(plan(prior)["evidence"]["quinella"]["performance_advantage_proven"])
        reverse={"slots":[slot("PC","quinella",7)],"sp_slots":[slot("SP","bracket_quinella",8)]}
        self.assertEqual(plan(reverse)["primary"],{"quinella":"PC","bracket_quinella":"SP"})
        both={"slots":[slot("PC","quinella",7)],"sp_slots":[slot("SP","quinella",8)]}
        self.assertEqual(plan(both)["primary"]["quinella"],"PC")
        self.assertEqual(plan({})["primary"],{"quinella":"PC","bracket_quinella":"PC"})
        for mutate in (
            lambda p:p["sp_slots"][0].update(day="20261128"),
            lambda p:p["sp_slots"][0]["races"]["1"].update(named_roster_digest="conflict"),
            lambda p:p["sp_slots"][0]["races"]["1"].update(pc_context_state="PC_SP_ROSTER_OR_START_DISAGREEMENT"),
            lambda p:p["sp_slots"][0]["races"]["1"]["markets"]["quinella"].update(cancelled_horses=[1]),
            lambda p:p["sp_slots"][0]["races"]["1"]["markets"]["quinella"].update(utc=END),
            lambda p:p["sp_slots"][0]["races"]["1"]["markets"]["quinella"].update(sha256="bad"),
        ):
            bad=copy.deepcopy(prior);mutate(bad)
            self.assertEqual(plan(bad)["primary"]["quinella"],"PC")
        self.assertEqual(market_primary_plan(records,{"1":row},roster,prior,day,lambda:END),{})
        from dataclasses import replace
        records[1]["race_spec"]=replace(spec,sp_racecard_url="")
        self.assertEqual(plan(prior)["primary"]["quinella"],"PC")

    def test_live_hybrid_executes_split_and_bidirectional_market_primary(self):
        from unittest.mock import patch
        from pathlib import Path
        day="20261129"
        pc="https://www.jra.go.jp/JRADB/accessD.html?CNAME=pw01dde01082026050601"+day+"%2FAA"
        sp="https://app.jra.jp/JRADB/accessD.html?CNAME=sw01dde01082026050601"+day+"%2FAA"
        spec=ObservedRaceSpec(day,1,"2026-11-29_KYOTO_1R","\u4eac\u90fd",pc,sp,normal_sales_open(date(2026,11,29)).isoformat())
        for route in ({"quinella":"SP","bracket_quinella":"PC"},{"quinella":"PC","bracket_quinella":"SP"},{"quinella":"SP","bracket_quinella":"SP"},{"quinella":"PC","bracket_quinella":"PC"}):
            calls=[];proved=set()
            def capture(out,**kw):
                channel=kw["channel"];targets=kw["requested_markets"];calls.append((channel,targets))
                self.assertTrue(all(route[m]==channel for m in targets))
                proved.update(targets)
                Path(out).mkdir()
                (Path(out)/"official_racecard.html").write_bytes(b"fixture")
                return {"channel":channel,"race_id":spec.race_id,"state":"SOURCE_FROZEN" if len(targets)==2 else "PARTIAL_MARKET_ORIGINALS_CAPTURED","pre_race_prices_accepted":len(targets)==2,"requested_markets":list(targets)}
            def recovered(*args,**kw):
                return {"markets":{m:{"state":"VERIFIED" if m in proved else "MISSING"} for m in route}}
            with tempfile.TemporaryDirectory() as d,patch("diagnostics.jra_one_shot_market_capture.capture",side_effect=capture),patch("diagnostics.kyoto_g06_item_level_recovery.recover_saved_markets",side_effect=recovered):
                result=capture_hybrid(d,primary_channel="PC",race_spec=spec,verified_start_utc=END,active_runners=((1,1),(2,2)),authorized_live_http=True,now_utc=STAMP,market_primary=route)
            self.assertEqual(proved,set(route))
            self.assertEqual(result["route_basis"]["market_primary"],route)
            self.assertEqual(len(calls),len(set(route.values())))
        # Global access refusal cannot be evaded merely because another family
        # had selected the other channel.
        for code in (401,403,429):
            with tempfile.TemporaryDirectory() as d,patch("diagnostics.jra_one_shot_market_capture.capture",return_value={"channel":"PC","race_id":spec.race_id,"state":"CAPTURE_BLOCKED","reason":"HTTP Error "+str(code)}) as f:
                capture_hybrid(d,primary_channel="PC",race_spec=spec,verified_start_utc=END,active_runners=((1,1),(2,2)),authorized_live_http=True,now_utc=STAMP,market_primary={"quinella":"PC","bracket_quinella":"SP"})
                f.assert_called_once()

    def test_exact_prior_pair_skip_and_conflicts(self):
        import copy
        from types import SimpleNamespace
        item={"verified_start_utc":END,"race_spec":SimpleNamespace(race_day="20261129")}
        row={"roster_digest":"a","named_roster_digest":"b","start_utc":END,"horses":{"1":{}}}
        old={**row,"paired_same_slot":True,"markets":{m:{"cancelled_horses":[],"utc":STAMP,
             "channel":"PC","sha256":"a"*64,"value_digest":"b"*64,"pair_count":1} for m in ("quinella","bracket_quinella")}}
        roster={"1":{"runners":[{"number":1}]}}
        slot={"day":"20261129","run_id":"7","races":{"1":old}}
        def run(prior,clock=STAMP):
            return missing_records({1:item},{"1":row},{"slots":[prior]},roster,lambda:clock)[1]
        self.assertIsNone(run(slot))
        for mutate in (
            lambda x:x.update(day="20261128"),
            lambda x:x.update(run_id="bad"),
            lambda x:x["races"]["1"].update(roster_digest="different"),
            lambda x:x["races"]["1"].update(pc_context_state="conflict"),
            lambda x:x["races"]["1"]["markets"].pop("quinella"),
            lambda x:x["races"]["1"]["markets"]["quinella"].update(utc="2026-11-29T04:01:00Z"),
            lambda x:x["races"]["1"]["markets"]["quinella"].update(sha256="bad"),
            lambda x:x["races"]["1"]["markets"]["quinella"].update(cancelled_horses=[1]),
        ):
            bad=copy.deepcopy(slot);mutate(bad)
            self.assertIs(run(bad),item)
        # A stale completion flag is not decisive; the actual pair is.
        noflag=copy.deepcopy(slot);noflag["races"]["1"]["paired_same_slot"]=False
        self.assertIsNone(run(noflag))
        self.assertIsNone(run(slot,END))

    def test_reuse_same_run_sp_and_complementary_markets_not_cross_run(self):
        import copy
        from types import SimpleNamespace
        day="20261129";item={"verified_start_utc":END,"race_spec":SimpleNamespace(race_day=day)}
        row={"roster_digest":"a","named_roster_digest":"b","start_utc":END,"horses":{"1":{},"2":{}}}
        roster={"1":{"runners":[{"number":1},{"number":2}]}}
        def slot(rid,channel,fields):
            return {"day":day,"run_id":str(rid),"races":{"1":{**row,"markets":{m:{"channel":channel,"cancelled_horses":[],"utc":STAMP,
                "sha256":"a"*64,"value_digest":"b"*64,"pair_count":1} for m in fields}}}}
        pc=slot(7,"PC",["quinella"]);sp=slot(7,"SP",["bracket_quinella"])
        def plan(p):return missing_records({1:item},{"1":row},p,roster,lambda:STAMP)[1]
        prior={"slots":[pc],"sp_slots":[sp]}
        self.assertIsNone(plan(prior))
        self.assertIsNone(plan({"slots":[],"sp_slots":[slot(8,"SP",["quinella","bracket_quinella"])]}))
        for mutate in (
            lambda p:p["sp_slots"][0].update(run_id="8"),
            lambda p:p["sp_slots"][0].update(day="20261128"),
            lambda p:p["sp_slots"][0]["races"]["1"].update(named_roster_digest="conflict"),
            lambda p:p["sp_slots"][0]["races"]["1"].update(pc_context_state="PC_SP_ROSTER_OR_START_DISAGREEMENT"),
            lambda p:p["sp_slots"][0]["races"]["1"]["markets"]["bracket_quinella"].update(sha256="bad"),
            lambda p:p["sp_slots"][0]["races"]["1"]["markets"]["bracket_quinella"].update(cancelled_horses=[1]),
            lambda p:p["sp_slots"][0]["races"]["1"]["markets"]["bracket_quinella"].update(utc="2026-11-29T04:01:00Z"),
        ):
            bad=copy.deepcopy(prior);mutate(bad)
            self.assertIs(plan(bad),item)
        self.assertIsNone(plan(prior))
    def test_bad_prior_row_and_race_do_not_block_healthy_market_plan(self):
        item={"verified_start_utc":END}
        records={1:{"verified_start_utc":"invalid"},2:item}
        row={"roster_digest":"a","named_roster_digest":"b","start_utc":END}
        got=missing_records(records,{"1":row,"2":row},{"slots":[None,{"races":None},{"races":{}}]},
                            {"2":{"runners":[{"number":1}]}},lambda:"2026-11-29T04:25:00Z")
        self.assertIsNone(got[1]);self.assertIs(got[2],item)
    def test_missing_coverage_or_optional_route_keeps_eligible_acquisition(self):
        from unittest.mock import patch
        from pathlib import Path
        import json
        from diagnostics.kyoto_impl39_aux_gap_recovery import repair
        eligible={"verified_start_utc":END}
        records={1:eligible,2:eligible,3:None,4:{"verified_start_utc":STAMP}}
        row={"roster_digest":"a","named_roster_digest":"b","start_utc":END}
        got=missing_records(records,{"2":row},{"slots":[]},{},lambda:STAMP)
        self.assertIs(got[1],eligible)
        self.assertIs(got[2],eligible)
        self.assertIsNone(got[3])
        self.assertIsNone(got[4])
        c,s,t=self.make()
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);(root/"g03_receipt.json").write_text(json.dumps({"races":{}}))
            with patch("diagnostics.kyoto_impl39_aux_gap_recovery.extract_slot",side_effect=ValueError("coverage")),patch("diagnostics.kyoto_impl39_aux_gap_recovery.records_from_g03",return_value={1:eligible}),patch("diagnostics.kyoto_impl39_aux_gap_recovery.bind_observed_sp",side_effect=ValueError("optional route")),patch("diagnostics.kyoto_impl39_aux_gap_recovery.plan_profile_reserve",return_value={}),patch("diagnostics.kyoto_impl39_aux_gap_recovery.market_primary_plan",return_value={}),patch("diagnostics.kyoto_g06_all12_capture.run_twelve",return_value={"verified_dual_market_races":1}) as market,patch("diagnostics.kyoto_g04_all_horse_profiles.capture",return_value={"profile_verified_count":0,"profiles_reused_count":0}) as profile:
                result=repair(root,day="20261129",prior={"slots":[],"sp_slots":[],"errors":[],"profiles":{}},transport=t,clock=lambda:STAMP)
            self.assertEqual(result["coverage_replay_error_class"],"ValueError")
            self.assertEqual(result["sp_link_binding_error_class"],"ValueError")
            self.assertEqual(result["market_target_races"],[1])
            self.assertTrue(result["markets_attempted"])
            self.assertIs(market.call_args.kwargs["records"][1],eligible)
            profile.assert_called_once()

    def test_market_bundle_error_preserves_profile_collection(self):
        from unittest.mock import patch
        from pathlib import Path
        import json
        from diagnostics.kyoto_impl39_aux_gap_recovery import repair
        from diagnostics.kyoto_g06_nested_bundle import BundleError
        c,s,t=self.make()
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);(root/"g03_receipt.json").write_text(json.dumps({"races":{"1":{"runners":[]}}}))
            records={1:{"verified_start_utc":END}}
            def capture(stage,**kwargs):
                stage.mkdir();(stage/"raw_retained.html").write_bytes(b"fixture")
                return {"verified_dual_market_races":0}
            with patch("diagnostics.kyoto_impl39_aux_gap_recovery.extract_slot",return_value={"races":{"1":{}}}),patch("diagnostics.kyoto_impl39_aux_gap_recovery.records_from_g03",return_value=records),patch("diagnostics.kyoto_impl39_aux_gap_recovery.missing_records",return_value=records),patch("diagnostics.kyoto_impl39_aux_gap_recovery.bind_observed_sp",return_value=records),patch("diagnostics.kyoto_impl39_aux_gap_recovery.plan_profile_reserve",return_value={}),patch("diagnostics.kyoto_impl39_aux_gap_recovery.market_primary_plan",return_value={}),patch("diagnostics.kyoto_g06_all12_capture.run_twelve",side_effect=capture),patch("diagnostics.kyoto_g06_nested_bundle.bundle_g06",side_effect=BundleError("fixture")),patch("diagnostics.kyoto_g04_all_horse_profiles.capture",return_value={"profile_verified_count":2,"profile_reused_count":1}) as profile:
                got=repair(root,day="20261129",prior={"slots":[],"errors":[],"profiles":{}},transport=t,clock=lambda:STAMP)
            self.assertTrue(got["profiles_attempted"],got);profile.assert_called_once()
            self.assertEqual(got["profiles_verified"],2)
            self.assertEqual(got["market_bundle_error_class"],"BundleError")
            self.assertTrue((root/"g06_unsealed"/"raw_retained.html").exists())
    def test_proven_cached_profiles_release_only_unneeded_market_reserve(self):
        from hashlib import sha256
        from types import SimpleNamespace
        from diagnostics.kyoto_impl39_aux_gap_recovery import plan_profile_reserve
        from diagnostics.jra_pending_profile_plan import trusted_url
        day="20261129"
        href="/JRADB/accessU.html?CNAME=pw01dud01012023123456%2FAA"
        url=trusted_url(href,parent_host="www.jra.go.jp")
        raw=b"authenticated fixture bytes";d=sha256(raw).hexdigest()
        row={"roster_digest":"a","named_roster_digest":"b","start_utc":END}
        proof={"sha256":d,"utc":STAMP,"value_digest":"a"*64}
        old={**row,"horses":{"1":{"profile":dict(proof),"prior_form":dict(proof)}}}
        horse={"number":1,"name":"A","profile_navigation":href}
        prior={"profiles":{(1,1):{"day":day,"name":"A","url":url,"raw":raw,"sha256":d,"captured_at_utc":STAMP,"run_id":"7"}},
               "slots":[{"day":day,"run_id":"7","races":{"1":old}}]}
        records={1:{"race_spec":SimpleNamespace(pc_racecard_url="https://www.jra.go.jp/JRADB/accessD.html"),"verified_start_utc":END}}
        roster={"1":{"runners":[horse]}}
        def plan(p):
            c,s,t=self.make()
            result=plan_profile_reserve(records,{"1":row},roster,p,t,day,lambda:STAMP)
            return c,s,t,result
        c,s,t,p=plan(prior)
        self.assertEqual(p,{"reused_profile_history_proofs":1,"unresolved_profile_history_cells":0,"market_request_cap":MAX_EXTRA,"profile_reserve_active":False})
        self.assertEqual(t.market_end,t.end)
        self.assertIn(url,t.profile_cutoffs)
        for i in range(MAX_EXTRA):t.open(Request(URL))
        self.assertEqual(len(c.calls),20)
        with self.assertRaises(ValueError):t.open(Request(URL))
        import copy
        for mutate in (
            lambda x:x["slots"][0]["races"]["1"]["horses"]["1"].pop("prior_form"),
            lambda x:x["profiles"][(1,1)].update(raw=b"tampered"),
            lambda x:x["profiles"][(1,1)].update(url="https://example.invalid"),
            lambda x:x["profiles"][(1,1)].update(captured_at_utc=END),
            lambda x:x["slots"][0]["races"]["1"].update(named_roster_digest="wrong"),
            lambda x:x["slots"][0].update(run_id="8"),
        ):
            bad=copy.deepcopy(prior);mutate(bad)
            c,s,t,p=plan(bad)
            self.assertEqual(p["unresolved_profile_history_cells"],1)
            self.assertTrue(p["profile_reserve_active"])
            self.assertEqual(t.market_cap,12)
            self.assertEqual(t.market_end,t.end-35)

    def test_reuse_planner_crash_preserves_verified_unstarted_inputs(self):
        from unittest.mock import patch
        from pathlib import Path
        import json
        from diagnostics.kyoto_impl39_aux_gap_recovery import repair
        c,s,t=self.make()
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);(root/"g03_receipt.json").write_text(json.dumps({"races":{}}))
            eligible={"verified_start_utc":END};records={1:eligible,2:{"verified_start_utc":STAMP},3:None}
            with patch("diagnostics.kyoto_impl39_aux_gap_recovery.extract_slot",return_value={"races":{}}),patch("diagnostics.kyoto_impl39_aux_gap_recovery.records_from_g03",return_value=records),patch("diagnostics.kyoto_impl39_aux_gap_recovery.missing_records",side_effect=RuntimeError("reuse planner crash")),patch("diagnostics.kyoto_impl39_aux_gap_recovery.plan_profile_reserve",return_value={}),patch("diagnostics.kyoto_g06_all12_capture.run_twelve",return_value={"verified_dual_market_races":1}) as market,patch("diagnostics.kyoto_g04_all_horse_profiles.capture",return_value={"profile_verified_count":0,"profiles_reused_count":0}):
                got=repair(root,day="20261129",prior={"slots":[],"sp_slots":[],"errors":[],"profiles":{}},transport=t,clock=lambda:STAMP)
            self.assertEqual(got["market_target_races"],[1])
            self.assertEqual(got["market_planning_error_class"],"RuntimeError")
            self.assertIs(market.call_args.kwargs["records"][1],eligible)
            self.assertIsNone(market.call_args.kwargs["records"][2])

if __name__=="__main__":unittest.main()
