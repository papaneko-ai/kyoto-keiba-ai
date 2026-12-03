import json,tempfile,unittest
from pathlib import Path
from hashlib import sha256
from unittest.mock import patch
from diagnostics.kyoto_g06_item_level_recovery import recover_saved_markets
from diagnostics.kyoto_g06_market_link_evidence import observed_market_links
from diagnostics.kyoto_g06_missing_market_retry import recover_one
from tests.test_kyoto_g06_item_level_recovery import setup,SPEC,RUNNERS,START,TIME
from tests.test_jra_market_source_chain import html,B,TOKEN2
class Test(unittest.TestCase):
    def prepare(self,root):
        setup(root,"PC",["quinella"])
        p=Path(root)/"pc";rp=p/"receipt.json";rec=json.loads(rp.read_text())
        menu=next(x for x in rec["request_receipts"] if x["step"]=="odds_menu")
        raw=(p/"official_odds_menu.html").read_bytes()
        for n in (1,2):
            name="odds_navigation_"+str(n)
            (p/("official_"+name+".html")).write_bytes(raw)
            rec["request_receipts"].append({**menu,"step":name})
        rp.write_text(json.dumps(rec))
        return p,rec
    def assess(self,root):
        return recover_saved_markets(root,race_spec=SPEC,active_runners=RUNNERS,verified_start_utc=START)
    def test_all_intermediates_copied_in_recovery(self):
        with tempfile.TemporaryDirectory() as tmp:
            p,rec=self.prepare(tmp)
            self.assertIsNotNone(self.assess(tmp)["markets"]["quinella"]["selected"])
            raw=html("枠連オッズ",B)
            def fetch(*args,**kw):
                return dict(raw=raw,sha256=sha256(raw).hexdigest(),bytes=len(raw),captured_at_utc=TIME,requested_url=args[2],response_url=args[2],observed_action_token=TOKEN2,method="POST")
            with patch("diagnostics.kyoto_g06_missing_market_retry.http_fetch",side_effect=fetch) as mock:
                recover_one(root=tmp,channel="PC",market="bracket_quinella",race_spec=SPEC,active_runners=RUNNERS,verified_start_utc=START,now_utc=TIME,opener=object())
                self.assertEqual(mock.call_count,1)
            for n in (1,2):
                name=f"official_odds_navigation_{n}.html"
                self.assertEqual((p/name).read_bytes(),(Path(tmp)/"pc_recovery"/name).read_bytes())
            self.assertTrue(self.assess(tmp)["both_markets_verified"])
    def test_bad_shared_navigation_is_local_and_raw_observation_retained(self):
        for fault in ("missing","tamper","time","orphan"):
            with tempfile.TemporaryDirectory() as tmp:
                p,rec=self.prepare(tmp);setup(tmp,"SP",["bracket_quinella"])
                target=p/"official_odds_navigation_1.html"
                if fault=="missing":target.unlink()
                elif fault=="tamper":target.write_bytes(b"corrupt")
                elif fault=="time":
                    next(x for x in rec["request_receipts"] if x["step"]=="odds_navigation_1")["captured_at_utc"]="2026-11-07T07:00:00Z"
                    (p/"receipt.json").write_text(json.dumps(rec))
                else:
                    rec["request_receipts"]=[x for x in rec["request_receipts"] if x["step"]!="odds_navigation_1"]
                    (p/"receipt.json").write_text(json.dumps(rec))
                x=self.assess(tmp)
                self.assertIsNone(x["markets"]["quinella"]["selected"])
                self.assertIsNotNone(x["markets"]["bracket_quinella"]["selected"])
                self.assertTrue(any(v["channel"]=="PC" for v in x["market_original_observations"]))
                self.assertFalse(observed_market_links(tmp,race_spec=SPEC,verified_start_utc=START)["PC"]["observed"])
                with patch("diagnostics.kyoto_g06_missing_market_retry.http_fetch") as fetch:
                    with self.assertRaises(ValueError):recover_one(root=tmp,channel="PC",market="bracket_quinella",race_spec=SPEC,active_runners=RUNNERS,verified_start_utc=START,now_utc=TIME,opener=object())
                    fetch.assert_not_called()
