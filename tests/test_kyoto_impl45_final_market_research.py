import tempfile,unittest
from pathlib import Path
from hashlib import sha256
from unittest.mock import Mock
from urllib.error import HTTPError
from diagnostics.kyoto_impl45_final_market_research import collect,final_phase,inspect,MARKETS
from diagnostics.jra_one_shot_market_capture import ObservedRaceSpec
from diagnostics.jra_market_integrity_gate import normal_sales_open
from datetime import date
DAY="20261129";STAMP="2026-11-29T06:45:00+00:00";BEFORE="2026-11-29T00:20:00+00:00"
URL="https://www.jra.go.jp/JRADB/accessD.html?CNAME=pw01dde0108202605010120261129%2FAB"
POST="https://www.jra.go.jp/JRADB/accessO.html"
SPEC=ObservedRaceSpec(DAY,1,"2026-11-29_KYOTO_1R","京都",URL,"",normal_sales_open(date(2026,11,29)).isoformat())
RECORD={"race_spec":SPEC,"verified_start_utc":"2026-11-29T01:00:00+00:00","active_runners":((1,1),(2,2),(3,3))}
HEADING="2026年11月29日 5回京都9日 1レース"
TOKEN="pw151ouS1230120261129Z/AB"
TOKENS={"quinella":"pw151ouM1230120261129Z/BC","bracket_quinella":"pw151ouW1230120261129Z/CD"}
def page(title,body,phase="最終オッズ"):
    return ('<html><title>'+title+'</title><div id="contentsBody">'+HEADING+'<div class="race_header"><div class="cell time">発走時刻：<strong>9時40分</strong></div><div class="right set_live_btn"><div class="refresh_line"><div class="cell time"><strong>'+phase+'</strong></div></div></div></div>'+body+'</div></html>').encode("cp932")
def action(label,token):
    return '<a onclick="doAction(\'/JRADB/accessO.html\',\''+token+'\')">'+label+'</a>'
CARD=page("出馬表",'<div id="race_related_link"><li class="odds">'+action("オッズ",TOKEN)+'</li></div>',"9時20分現在オッズ")
MENU=page("オッズ",'<ul class="nav pills">'+action("馬連",TOKENS["quinella"])+action("枠連",TOKENS["bracket_quinella"])+'</ul>')
M=page("馬連オッズ",'<table class="basic narrow-xy umaren">1 2 12.3 3 4.1</table><table class="basic narrow-xy umaren">2 3 5.5</table>')
B=page("枠連オッズ",'<table class="basic narrow-xy waku">1 --- 2 4.1 3 6.5</table><table class="basic narrow-xy waku">2 --- 3 11.0</table><table class="basic narrow-xy waku">3 ---</table>')
E={"source_url":URL,"sha256":sha256(CARD).hexdigest(),"captured_at_utc":BEFORE}
def response(raw,token):
    return {"raw":raw,"sha256":sha256(raw).hexdigest(),"bytes":len(raw),"captured_at_utc":STAMP,
            "requested_url":POST,"response_url":POST,"method":"POST","observed_action_token":token,"http_status":200}
class HistoricalFinal(unittest.TestCase):
    def test_both_final_matrices_no_prestart_credit(self):
        with tempfile.TemporaryDirectory() as tmp:
            fetch=Mock(side_effect=[response(MENU,TOKEN),response(M,TOKENS["quinella"]),response(B,TOKENS["bracket_quinella"])])
            r=collect(Path(tmp)/"raw",CARD,RECORD,E,fetch,lambda:STAMP)
            self.assertEqual(r["http_attempts"],3,r)
            self.assertTrue(all(r["markets"][k]["matrix_parsed"] for k in MARKETS),r)
            self.assertEqual(r["prestart_credit"],0);self.assertFalse(r["prediction_ready"])
            self.assertEqual((Path(tmp)/"raw/official_quinella_odds.html").read_bytes(),M)
    def test_local_market_failure_preserves_other_but_refusal_stops(self):
        for code,headers,calls in ((503,{},3),(403,{},2),(503,{"Retry-After":"60"},2)):
            with self.subTest(code=code,headers=headers),tempfile.TemporaryDirectory() as tmp:
                fetch=Mock(side_effect=[response(MENU,TOKEN),HTTPError(POST,code,"error",headers,None),response(B,TOKENS["bracket_quinella"])])
                r=collect(Path(tmp)/"raw",CARD,RECORD,E,fetch,lambda:STAMP)
                self.assertEqual(fetch.call_count,calls,r)
                self.assertEqual("bracket_quinella" in r["markets"],calls==3)
    def test_current_or_caution_not_final_and_bad_market_preserved(self):
        current=page("馬連オッズ","最終オッズの一般注意書き","12時00分現在オッズ")
        self.assertFalse(final_phase(current))
        self.assertFalse(inspect(current,"quinella",SPEC,RECORD["active_runners"])["final_page_observed"])
        with tempfile.TemporaryDirectory() as tmp:
            fetch=Mock(side_effect=[response(MENU,TOKEN),response(current,TOKENS["quinella"]),response(B,TOKENS["bracket_quinella"])])
            root=Path(tmp)/"raw";r=collect(root,CARD,RECORD,E,fetch,lambda:STAMP)
            self.assertEqual((root/"official_quinella_odds.html").read_bytes(),current)
            self.assertTrue(r["markets"]["bracket_quinella"]["matrix_parsed"])
            self.assertFalse(r["markets"]["quinella"]["final_page_observed"])
    def test_observed_start_field_is_independent_and_conflicting_status_rejected(self):
        self.assertTrue(final_phase(M))
        extra=M.decode("cp932").replace('<strong>最終オッズ</strong>','<strong>最終オッズ</strong><strong>12時00分現在オッズ</strong>').encode("cp932")
        self.assertFalse(final_phase(extra))
        outside=M.decode("cp932").replace('class="refresh_line"','class="not_a_status"').encode("cp932")
        self.assertFalse(final_phase(outside))
    def test_no_historical_request_before_start(self):
        with tempfile.TemporaryDirectory() as tmp:
            fetch=Mock();r=collect(Path(tmp)/"raw",CARD,RECORD,E,fetch,lambda:BEFORE)
            fetch.assert_not_called();self.assertEqual(r["http_attempts"],0)
if __name__=="__main__":unittest.main()
