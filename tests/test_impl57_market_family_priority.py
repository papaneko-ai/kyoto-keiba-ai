"""Family priority reaches actual observed requests; no suppression or new links."""
import unittest,tempfile
from pathlib import Path
from unittest.mock import patch,Mock
from diagnostics.kyoto_impl31_sp_gap_plan import plan_from_pc
from diagnostics.kyoto_sp_observed_source import _capture_sp_observed_markets
from tests.test_kyoto_impl31_sp_gap_plan import pc,DAY,NOW

class FamilyPriority(unittest.TestCase):
    def test_only_missing_family_priority_and_early_plan_not_guess(self):
        data=pc();slot=data["day_coverage_slot"];row=slot["races"]["3"]
        row["markets"]={"quinella":{"channel":"PC","sha256":"a"*64,"utc":"2026-11-29T00:45:00Z","pair_count":15}}
        p=plan_from_pc(data,DAY,42,NOW)
        self.assertEqual(p["market_order_by_race"],{"3":["bracket_quinella","quinella"]})
        row["markets"]["quinella"]["utc"]="2026-11-29T01:15:00Z"
        self.assertNotIn("market_order_by_race",plan_from_pc(data,DAY,42,NOW))
        row["markets"]["quinella"]["utc"]="2026-11-29T00:45:00Z"
        slot["market_replay_complete"]=False
        self.assertNotIn("market_order_by_race",plan_from_pc(data,DAY,42,NOW))
    def test_observed_posts_prioritize_missing_family_and_keep_other(self):
        raw=("<html><a onclick=\"doAction('/JRADB/accessO.html','sw01oddsmenu20261129/AA')\">オッズ</a></html>").encode("cp932")
        menu=("<html><title>オッズ</title><a onclick=\"doAction('/JRADB/accessO.html','sw01market1220261129/AA')\">馬連</a><a onclick=\"doAction('/JRADB/accessO.html','sw01bracket1220261129/BB')\">枠連</a></html>").encode("cp932")
        from hashlib import sha256
        for order,expected in [(["bracket_quinella","quinella"],["bracket12","market12"]),(["bracket_quinella"],["market12","bracket12"])]:
            with tempfile.TemporaryDirectory() as tmp:
                calls=[];receipt={"network_requests_started":0}
                def fetch(opener,channel,url,*,cname,referer,pacer):
                    calls.append(cname);data=menu if "oddsmenu" in cname else b"original"
                    return {"raw":data,"sha256":sha256(data).hexdigest(),"captured_at_utc":"2026-11-29T01:00:00Z"}
                with patch("diagnostics.kyoto_sp_observed_source.http_fetch",side_effect=fetch):
                    _capture_sp_observed_markets(Path(tmp),object(),raw,"https://sp.jra.jp/JRADB/accessD.html",DAY,12,receipt,Mock(),market_order=order)
                self.assertEqual(len(calls),3)
                self.assertTrue(all(x in y for x,y in zip(expected,calls[1:])))
                self.assertTrue((Path(tmp)/"official_sp_quinella_odds.html").exists())
                self.assertTrue((Path(tmp)/"official_sp_bracket_quinella_odds.html").exists())
    def test_batch_passes_per_race_order_only_to_target(self):
        import json
        from hashlib import sha256
        from diagnostics.kyoto_sp_all12_observed_capture import capture_all
        from diagnostics.kyoto_weekend_sp_discovery import SEED
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);raw=("".join(f'<a href="https://sp.jra.jp/JRADB/accessD.html?CNAME=sw01race{n:02d}{DAY}%2FAA">京都 {n}R</a>' for n in (2,3))).encode("cp932")
            (root/"official_sp_discovery_1.html").write_bytes(raw)
            (root/"sp_discovery_receipt.json").write_text(json.dumps({"day":DAY,"attempts":[{"url":SEED,"file":"official_sp_discovery_1.html","sha256":sha256(raw).hexdigest()}]}))
            with patch("diagnostics.kyoto_sp_all12_observed_capture.capture_verified_sp_seed",return_value={"state":"CAPTURED"}) as capture:
                capture_all(root,day=DAY,opener=object(),pacer=Mock(),market_order_by_race={"3":["bracket_quinella","quinella"]})
            self.assertEqual([x.kwargs.get("market_order") for x in capture.call_args_list],[None,["bracket_quinella","quinella"]])
if __name__=="__main__":unittest.main()
