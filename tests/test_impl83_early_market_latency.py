import unittest,tempfile
from unittest.mock import patch
from datetime import datetime,timezone,timedelta
from hashlib import sha256
from pathlib import Path
from diagnostics.jra_one_shot_market_capture import capture,DEFAULT_RACE_SPEC,same_session_racecard
from tests.test_jra_one_shot_market_capture import html,LINK
from tests.test_jra_market_source_chain import MENU,Q,B,RUNNERS,html as page
from tests.test_kyoto_impl31_sp_gap_plan import pc,DAY,NOW
from diagnostics.kyoto_impl31_sp_gap_plan import plan_from_pc
class EarlyMarketLatency(unittest.TestCase):
    def test_reuse_saves_one_get_without_retiming_original(self):
        now=datetime(2026,11,7,6,40,tzinfo=timezone.utc);start=now+timedelta(minutes=5)
        opener=object();spec=DEFAULT_RACE_SPEC
        card=html(LINK)
        def response(raw,url,token=None,stamp=now):
            return {"raw":raw,"sha256":sha256(raw).hexdigest(),"bytes":len(raw),"captured_at_utc":stamp.isoformat(),
                "requested_url":url,"response_url":url,"http_status":200,"method":"POST" if token else "GET",
                "observed_action_token":token,"post_body_sha256":None,"post_body_size":0}
        original=response(card,spec.pc_racecard_url,stamp=now-timedelta(seconds=20))
        for seed,expected in ((None,4),((opener,original),3),((object(),original),4),
            ((opener,{**original,"captured_at_utc":(now-timedelta(seconds=91)).isoformat()}),4),
            ((opener,{**original,"sha256":"0"*64}),4)):
            calls=[]
            def fetch(_opener,channel,url,**kw):
                token=kw.get("cname");calls.append(token)
                raw=(card if not token else [page("オッズ",MENU),page("馬連",Q),page("枠連",B)][len([x for x in calls if x])-1])
                return response(raw,url,token)
            with tempfile.TemporaryDirectory() as d,patch("diagnostics.jra_one_shot_market_capture.datetime",wraps=datetime) as clock,patch("diagnostics.jra_one_shot_market_capture.http_fetch",side_effect=fetch),patch("diagnostics.jra_one_shot_market_capture.verify_live_racecard_roster",return_value={"count":len(RUNNERS)}):
                clock.now.return_value=now
                r=capture(d,channel="PC",verified_start_utc=start.isoformat(),active_runners=RUNNERS,now_utc=now.isoformat(),
                    race_spec=spec,opener=opener,authorized_live_http=True,pacer=object(),racecard_seed=seed)
                self.assertEqual(len(calls),expected,r)
                self.assertTrue((Path(d)/"quinella_original.html").is_file())
                self.assertTrue((Path(d)/"bracket_quinella_original.html").is_file())
                self.assertEqual(r.get("racecard_gets_avoided",0),4-expected)
                if expected==3:
                    self.assertEqual(r["request_receipts"][0]["captured_at_utc"],original["captured_at_utc"])
                    self.assertEqual(r["independent_racecard_observations_added"],0)
    def test_feedback_fallback_keeps_expired_last(self):
        prior={"day":DAY,"mode":"START_FIRST","window_seconds":180,
            "measured_targets":{"3":{"cutoff_utc":"2026-11-29T01:50:00+00:00","outcome":"NO_PAIR_WITHIN_WINDOW"}}}
        p=plan_from_pc(pc(),DAY,42,NOW,prior)
        self.assertEqual(p["mode"],"BASELINE")
        self.assertEqual(p["race_order"][-1],1)
        self.assertEqual(sorted(p["race_order"]),list(range(1,13)))
