"""Existing official SP discovery connected to actual per-race hybrid fallback."""
import json,tempfile,unittest
from pathlib import Path
from hashlib import sha256
from datetime import datetime,timezone,date
from unittest.mock import patch,Mock
from diagnostics.jra_one_shot_market_capture import capture_hybrid,ObservedRaceSpec
from diagnostics.jra_market_integrity_gate import normal_sales_open
from diagnostics.kyoto_g06_sp_bridge import ObservedSPFallback

DAY="20270104"
NOW=datetime(2027,1,4,0,20,tzinfo=timezone.utc)
START="2027-01-04T02:00:00Z"
def spec(n):
    return ObservedRaceSpec(DAY,n,f"2027-01-04_KYOTO_{n}R","京都",f"https://jra.jp/JRADB/accessD.html?CNAME=pw01dde010820270101{n:02d}{DAY}%2FAA","",normal_sales_open(date(2027,1,4)).isoformat())
def url(n,suffix="AA"):
    return f"https://sp.jra.jp/JRADB/accessD.html?CNAME=sw01dde010820270101{n:02d}{DAY}%2F{suffix}"
def discovery_fixture(root,*,tamper=False,ambiguous=False,terminal=False):
    root.mkdir()
    text=f'<a href="{url(1)}">京都 1R</a><a href="{url(2)}">京都 2R</a>'
    if ambiguous:text+=f'<a href="{url(1,"BB")}">京都 1R</a>'
    raw=("<html>"+text+"</html>").encode()
    name="official_sp_discovery_1.html";(root/name).write_bytes(raw)
    doc={"schema":"kyoto_weekend_sp_independent_discovery.v1","day":DAY,"not_pc_derived":True,
         "stop_followup_http":terminal,"attempts":[{"file":name,"sha256":"0"*64 if tamper else sha256(raw).hexdigest(),
         "bytes":len(raw),"url":"https://sp.jra.jp/","captured_at_utc":NOW.isoformat()}]}
    (root/"sp_discovery_receipt.json").write_text(json.dumps(doc))

def proof(n):
    return {"state":"VERIFIED_OBSERVED_SP_ANCHOR","url":url(n),"source_sha256":"a"*64,
        "filename":"official_sp_discovery_1.html","captured_at_utc":NOW.isoformat()}
def recover(both=False):
    return {"markets":{"quinella":{"state":"VERIFIED"},"bracket_quinella":{"state":"VERIFIED" if both else "MISSING"}},"cancellation_conflict":False}
class LazySPBridge(unittest.TestCase):
    def test_discovery_is_lazy_replayed_once_and_local_ambiguity(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/"sp_discovery";calls=[]
            def discover(p,**kw):calls.append(kw);discovery_fixture(p,ambiguous=True)
            client=Mock(stop_reason=None)
            bridge=ObservedSPFallback(path,DAY,client,object(),deadline=110,clock=lambda:100,wall=lambda:NOW,discovery=discover)
            self.assertFalse(path.exists())
            self.assertEqual(bridge(spec(1),START)["state"],"SP_ANCHOR_NOT_UNIQUELY_OBSERVED")
            self.assertEqual(bridge(spec(2),START)["url"],url(2))
            self.assertEqual(len(calls),1)
            self.assertTrue((path/"official_sp_discovery_1.html").is_file())
            client.stop_reason="TERMINAL_HTTP_OR_TRANSPORT"
            self.assertEqual(bridge(spec(2),START)["state"],"SP_ACCESS_OR_TRANSPORT_STOPPED")
    def test_bad_original_or_terminal_never_supplies_url(self):
        for options,expected in [({"tamper":True},"SP_ANCHOR_NOT_UNIQUELY_OBSERVED"),({"terminal":True},"SP_ACCESS_OR_TRANSPORT_STOPPED")]:
            with tempfile.TemporaryDirectory() as d:
                def discover(p,**kw):discovery_fixture(p,**options)
                bridge=ObservedSPFallback(Path(d)/"sp_discovery",DAY,Mock(stop_reason=None),object(),deadline=110,
                    clock=lambda:100,wall=lambda:NOW,discovery=discover)
                self.assertEqual(bridge(spec(1),START),{"state":expected})
    def test_only_unverified_market_moves_to_sp_in_same_race(self):
        calls=[];resolved=[]
        def capture(folder,**kw):
            calls.append((kw["channel"],kw.get("requested_markets"),kw["race_spec"].sp_racecard_url))
            folder.mkdir(parents=True)
            (folder/"official_racecard.html").write_bytes(b"fixture")
            return {"state":"PARTIAL_MARKET_ORIGINALS_CAPTURED","race_id":spec(1).race_id,"channel":kw["channel"]}
        def resolver(s,start):resolved.append(s.race_number);return proof(s.race_number)
        with tempfile.TemporaryDirectory() as d,patch("diagnostics.jra_one_shot_market_capture.capture",side_effect=capture),patch("diagnostics.kyoto_g06_item_level_recovery.recover_saved_markets",return_value=recover()):
            out=Path(d)/"r01"
            rec=capture_hybrid(out,primary_channel="PC",race_spec=spec(1),verified_start_utc=START,
                active_runners=((1,1),(2,2)),authorized_live_http=True,now_utc=NOW.isoformat(),
                expected_named_runners=((1,1,"A"),(2,2,"B")),sp_resolver=resolver,shared_pacer=object())
            self.assertEqual(calls,[("PC",None,""),("SP",("bracket_quinella",),url(1))])
            self.assertEqual(resolved,[1]);self.assertTrue(rec["other_channel_link_observed"])
            self.assertTrue((out/"pc"/"official_racecard.html").is_file())
            self.assertEqual(rec["route_basis"]["lazy_sp_anchor"]["source_sha256"],"a"*64)
            self.assertFalse(rec["prediction_ready"])
    def test_healthy_complete_or_terminal_paths_add_no_discovery(self):
        for state,reason,local in [("SOURCE_FROZEN",None,False),("CAPTURE_BLOCKED","HTTP Error 403",False),
             ("CAPTURE_BLOCKED","HTTP Error 429",False),("CAPTURE_BLOCKED","SSLError:TLS",False),
             ("OFFICIAL_NOT_PUBLISHED",None,False),("CUTOFF_PASSED_NO_HTTP",None,False)]:
            def capture(folder,**kw):
                return {"state":state,"race_id":spec(1).race_id,"channel":kw["channel"],"reason":reason,
                        "local_transport_failure":local,"pre_race_prices_accepted":state=="SOURCE_FROZEN"}
            with tempfile.TemporaryDirectory() as d,patch("diagnostics.jra_one_shot_market_capture.capture",side_effect=capture) as c:
                resolver=Mock(side_effect=AssertionError("unexpected discovery"))
                capture_hybrid(Path(d)/"r01",primary_channel="PC",race_spec=spec(1),verified_start_utc=START,
                    active_runners=((1,1),(2,2)),authorized_live_http=True,now_utc=NOW.isoformat(),sp_resolver=resolver)
                resolver.assert_not_called();self.assertEqual(c.call_count,1)
    def test_both_already_independently_verified_or_wrong_anchor_no_second_http(self):
        for both,wrong in [(True,False),(False,True)]:
            resolver=Mock(return_value=proof(2 if wrong else 1))
            with tempfile.TemporaryDirectory() as d,patch("diagnostics.jra_one_shot_market_capture.capture",return_value={"state":"PARTIAL_MARKET_ORIGINALS_CAPTURED","race_id":spec(1).race_id,"channel":"PC"}) as c,patch("diagnostics.kyoto_g06_item_level_recovery.recover_saved_markets",return_value=recover(both)):
                capture_hybrid(Path(d)/"r01",primary_channel="PC",race_spec=spec(1),verified_start_utc=START,
                    active_runners=((1,1),(2,2)),authorized_live_http=True,now_utc=NOW.isoformat(),sp_resolver=resolver)
                self.assertEqual(c.call_count,1)
                if both:resolver.assert_not_called()
