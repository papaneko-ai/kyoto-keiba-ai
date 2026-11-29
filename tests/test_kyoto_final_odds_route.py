import tempfile,unittest
from pathlib import Path
from hashlib import sha256
from urllib.error import HTTPError
from diagnostics.kyoto_final_odds_route import collect_one,seed_from_result,parse_final_matrix,structured_final,FinalOddsRejected
from tests.test_kyoto_impl30_postrace_day import result,ROSTER
DAY="20261128";R=1;STAMP="2026-11-28T13:00:00Z";HOST="https://jra.jp";URL=HOST+"/JRADB/accessS.html"
def h(x):return x.encode("cp932")
def result_source():
    page=result(R).replace(b'<html>',b'<html><head><title>'+h('レース結果 JRA')+b'</title></head>')
    anchor=h('<ul id="race_related_link"><li class="odds"><a onclick="doAction(\'/JRADB/accessO.html\',\'pw151ouS123'+f'{R:02d}{DAY}'+'Z/AA\')">オッズ</a></li></ul>')
    return page.replace(b'</html>',anchor+b'</html>')
def metadata(raw):
    return {"source_url":URL,"captured_at_utc":STAMP,"sha256":sha256(raw).hexdigest(),"bytes":len(raw)}
def menu():
    a=lambda label,t:f'<a onclick="doAction(\'/JRADB/accessO.html\',\'{t}\')">{label}</a>'
    return h('<html><title>オッズ JRA</title><h1>2026年11月28日 5回京都7日 1レース</h1><div id="contentsBody"><div class="cell time"><strong>最終オッズ</strong></div><ul class="nav pills">'+a("馬連","pw15q12301"+DAY+"/A")+a("枠連","pw15b12301"+DAY+"/B")+'</ul></div></html>')
def market(which,phase="最終オッズ"):
    if which=="quinella":label="馬連オッズ";table='<table class="basic narrow-xy umaren"><tr><td>1</td><td>2</td><td>4.0</td></tr></table>'
    else:label="枠連オッズ";table='<table class="basic narrow-xy waku"><tr><td>1</td><td>-</td><td>2</td><td>3.0</td></tr></table><table class="basic narrow-xy waku"><tr><td>2</td><td>-</td></tr></table>'
    return h('<html><title>'+label+'</title><h1>2026年11月28日 5回京都7日 1レース</h1><div id="contentsBody"><div class="cell time"><strong>'+phase+'</strong></div>'+table+'</div></html>')
class FinalOdds(unittest.TestCase):
    def run_capture(self,fail=None,phase="最終オッズ",registered=ROSTER):
        raw=result_source();calls=[]
        def fetch(channel,url,*,cname,referer):
            calls.append(cname)
            if "pw151ouS" in cname:body=menu()
            elif "pw15q" in cname:
                if fail:raise HTTPError(url,fail,"injected",{},None)
                body=market("quinella",phase)
            else:body=market("bracket_quinella")
            return {"raw":body,"sha256":sha256(body).hexdigest(),"bytes":len(body),"captured_at_utc":STAMP,
                    "requested_url":url,"response_url":url,"observed_action_token":cname,"method":"POST"}
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)/"raw";out=collect_one(root,result_raw=raw,result_meta=metadata(raw),day=DAY,race=R,fetch=fetch,expected_registered=registered)
            self.assertTrue((root/"receipt.json").is_file())
            self.assertTrue((root/"odds_menu.html").is_file(),out)
            return out,calls,{p.name for p in root.iterdir()}
    def test_final_two_markets_no_prestart(self):
        out,calls,files=self.run_capture()
        self.assertEqual(len(calls),3)
        self.assertTrue(all(x["state"]=="FINAL_MARKET_OBSERVED" for x in out["markets"].values()),out)
        self.assertEqual(out["prestart_credit"],0);self.assertFalse(out["prediction_ready"])
    def test_market_local_failure_does_not_stop_other(self):
        out,calls,files=self.run_capture(fail=503)
        self.assertEqual(len(calls),3);self.assertEqual(out["markets"]["bracket_quinella"]["state"],"FINAL_MARKET_OBSERVED")
        self.assertFalse(out["global_stop"])
    def test_refusal_stops_next_market(self):
        out,calls,files=self.run_capture(fail=429)
        self.assertEqual(len(calls),2);self.assertTrue(out["global_stop"])
    def test_current_and_roster_conflict_preserve_original(self):
        out,calls,files=self.run_capture(phase="12時00分現在オッズ")
        self.assertEqual(out["markets"]["quinella"]["state"],"ORIGINAL_SAVED")
        self.assertEqual(out["markets"]["quinella"]["validation_reason"],"explicit_final_phase_unproven")
        self.assertEqual(out["markets"]["bracket_quinella"]["state"],"FINAL_MARKET_OBSERVED")
        out,calls,files=self.run_capture(registered=((1,1,"wrong"),ROSTER[1]))
        self.assertEqual(len(calls),3);self.assertIn("quinella.html",files)
        self.assertTrue(all(x["state"]=="ORIGINAL_SAVED" for x in out["markets"].values()))
    def test_final_status_semantics_not_emphasis_count(self):
        final=market("quinella")
        mark=h("<strong>最終オッズ</strong>")
        def with_status(value):
            return final.replace(mark,mark+h("<strong>"+value+"</strong>"))
        self.assertTrue(structured_final(final))
        self.assertTrue(structured_final(with_status("参考情報")))
        self.assertTrue(structured_final(final.replace(mark,h("<strong>注意事項</strong>")+mark)))
        for other in ("最終オッズ","12時00分現在オッズ","オッズは未発表"):
            self.assertFalse(structured_final(with_status(other)),other)
        self.assertFalse(structured_final(market("quinella","12時00分現在オッズ")))
        self.assertFalse(structured_final(final.replace(mark,b"").replace(b"</html>",mark+b"</html>")))
    def test_seed_identity_and_sha(self):
        raw=result_source();m=metadata(raw)
        self.assertTrue(seed_from_result(raw,m,DAY,R)["direct_race_action"])
        with self.assertRaises(FinalOddsRejected):seed_from_result(raw+b"x",m,DAY,R)
        with self.assertRaises(FinalOddsRejected):seed_from_result(raw,m,DAY,2)
    def test_observed_result_button_and_generic_menu(self):
        raw=result_source().replace(b'<a onclick=',b'<a class="btn-def btn-sm blue btn-block" onclick=',1)
        generic=h('<a onclick="doAction(\'/JRADB/accessO.html\',\'pw15oli00/AA\')">オッズ</a>')
        raw=raw.replace(b'</html>',generic+b'</html>')
        self.assertTrue(seed_from_result(raw,metadata(raw),DAY,R)["direct_race_action"])
        wrong=raw.replace(b'pw151ouS12301'+DAY.encode(),b'pw151ouS12302'+DAY.encode())
        with self.assertRaises(FinalOddsRejected):seed_from_result(wrong,metadata(wrong),DAY,R)
        conflict=raw.replace(b'</html>',generic.replace(b'pw15oli00',b'pw15other00')+b'</html>')
        with self.assertRaises(FinalOddsRejected):seed_from_result(conflict,metadata(conflict),DAY,R)
        start=raw.index(b'<a class="btn-def')
        extra=raw.replace(b'</html>',raw[start:raw.index(b'</a>',start)+4].replace(b'Z/AA',b'Z/BB')+b'</html>')
        with self.assertRaises(FinalOddsRejected):seed_from_result(extra,metadata(extra),DAY,R)
    def test_cancelled_pairs_not_required_or_priced(self):
        raw=h('<html><title>馬連オッズ</title><table class="basic narrow-xy umaren"><tr><td>1</td><td>2</td><td>-</td><td>3</td><td>4.0</td></tr></table><table class="basic narrow-xy umaren"><tr><td>2</td><td>3</td><td>-</td></tr></table></html>')
        out=parse_final_matrix(raw,"quinella",((1,1),(2,2),(3,3)),((1,1),(3,3)))
        self.assertEqual(out["pairs"],[{"pair":[1,3],"odds":"4.0"}])
        with self.assertRaises(FinalOddsRejected):parse_final_matrix(raw.replace(b'<td>-</td>',b'<td>9.0</td>',1),"quinella",((1,1),(2,2),(3,3)),((1,1),(3,3)))
if __name__=="__main__":unittest.main()
