"""Synthetic-market integration tests: real data is separately archived."""
import unittest
from diagnostics.jra_market_source_chain import audit_source_originals,SourceChainError
HEAD="2026年11月7日（土曜）5回京都1日 11レース"
def html(title,body,final=False):
    return ("<html><title>"+title+" JRA</title><body>"+HEAD+
       ("最終オッズ" if final else "")+body+"</body></html>").encode("cp932")
TOKEN1="pw154ou1008202605011120261107Z/AA"
TOKEN2="pw153ou1008202605011120261107Z/BB"
MENU=("<a onclick=\"return doAction('/JRADB/accessO.html','"+TOKEN1+"')\">馬連</a>"+
      "<a onclick=\"return doAction('/JRADB/accessO.html','"+TOKEN2+"')\">枠連</a>")
Q="".join('<table class="basic narrow-xy umaren">'+str(i)+" "+
          " ".join(f"{j} 3.0" for j in range(i+1,7))+"</table>" for i in range(1,6))
B='<table class="basic narrow-xy waku">1 2.0 2 4.0 3 5.0</table><table class="basic narrow-xy waku">2 3.0 3 5.0</table><table class="basic narrow-xy waku">3 4.0</table>'
RUNNERS=((1,1),(2,1),(3,2),(4,2),(5,3),(6,3))
def run(final=False,late=False,wrong_date=False):
 return audit_source_originals(
   html("単勝・複勝オッズ",MENU,final),
   {"quinella":html("馬連オッズ",Q,final),
    "bracket_quinella":html("枠連オッズ",B,final)},
   {"quinella":"https://jra.jp/JRADB/accessO.html",
    "bracket_quinella":"https://jra.jp/JRADB/accessO.html"},
   race_key="2026-11-07_KYOTO_11R",race_day="20261108" if wrong_date else "20261107",
   venue="京都",race_number=11,channel="PC",
   captured_at_utc="2026-11-07T07:00:00Z" if late else "2026-11-07T00:00:00Z",
   verified_start_utc="2026-11-07T06:45:00Z",
   active_runners=RUNNERS,historical=final)
class Chain(unittest.TestCase):
 def test_two_markets_parsed(self):
  x=run();self.assertEqual(x["markets"]["quinella"]["pair_count"],15)
  self.assertEqual(x["markets"]["bracket_quinella"]["pair_count"],6)
 def test_live_source_validated_but_not_prediction(self):
  x=run();self.assertEqual(x["classification"],"VALIDATED_LIVE_MARKETS_NOT_PREDICTION_RELEASED")
  self.assertFalse(x["prediction_ready"])
 def test_ineligible_same_frame_placeholder_does_not_block_live_market(self):
  from unittest.mock import patch
  from tests import test_jra_market_source_chain as fixtures
  # Frame 1 has one runner, frame 2 has three, frame 3 has two.
  with patch.object(fixtures,"RUNNERS",((1,1),(2,2),(3,2),(4,2),(5,3),(6,3))), patch.object(fixtures,"B",B.replace("1 2.0","1 ---")):
   result=fixtures.run()
  self.assertEqual(result["classification"],"VALIDATED_LIVE_MARKETS_NOT_PREDICTION_RELEASED")
  self.assertEqual(result["markets"]["bracket_quinella"]["pair_count"],5)
 def test_historical_quarantine(self):
  x=run(final=True);self.assertEqual(x["classification"],"QUARANTINED_HISTORICAL_FINAL")
  self.assertFalse(x["markets"]["quinella"]["pre_race_usable"])
 def test_post_start_blocks(self):
  self.assertEqual(run(late=True)["classification"],"BLOCKED_SOURCE_INTEGRITY")
 def test_race_number_suffix_is_not_identity(self):
  from diagnostics.jra_market_source_chain import _html_race_identity
  raw=html("馬連オッズ",Q)
  self.assertFalse(_html_race_identity(raw,"20261107","京都",1))
  self.assertTrue(_html_race_identity(raw,"20261107","京都",11))
 def test_wrong_race_date_blocks(self):
  with self.assertRaises(SourceChainError):run(wrong_date=True)
 def test_determinism(self):
  self.assertEqual(run(),run())
 def test_both_weekend_days_canonical_market_navigation(self):
  from unittest.mock import patch
  from diagnostics.jra_official_market_navigation import find_market_links
  for day in ("20261128","20261129","20270104","20270105"):
   iso=f"{day[:4]}-{day[4:6]}-{day[6:]}"
   def current(raw):
    heading=f"{int(day[:4])}年{int(day[4:6])}月{int(day[-2:])}日"
    return raw.replace("2026年11月7日".encode("cp932"),heading.encode("cp932")).replace(b"20261107",day.encode())
   with patch("diagnostics.jra_market_source_chain.find_market_links",wraps=find_market_links) as nav:
    output=audit_source_originals(current(html("単勝・複勝オッズ",MENU)),{"quinella":current(html("馬連オッズ",Q)),"bracket_quinella":current(html("枠連オッズ",B))},{"quinella":"https://www.jra.go.jp/JRADB/accessO.html","bracket_quinella":"https://www.jra.go.jp/JRADB/accessO.html"},
       race_key=iso+"_KYOTO_11R",race_day=day,venue="京都",race_number=11,channel="PC",
       captured_at_utc=iso+"T00:00:00Z",verified_start_utc=iso+"T06:45:00Z",active_runners=RUNNERS)
    self.assertEqual(nav.call_args.kwargs["expected_host"],"www.jra.go.jp")
    self.assertEqual(output["classification"],"VALIDATED_LIVE_MARKETS_NOT_PREDICTION_RELEASED")
    self.assertFalse(output["prediction_ready"])
 def test_actual_split_mobile_racecard_identity_and_counterexamples(self):
  from diagnostics.jra_market_source_chain import _html_race_identity
  raw=('<html><h1>出馬表</h1><h2 class="subTitle">2026年11月29日 京都</h2><div id="raceTitle"><h3 class="titleBox">12R</h3></div><table>'+
      ''.join('<tr><td class="wban">'+str((n+1)//2)+'</td><td class="uban'+(' keshi' if n==2 else '')+'">'+('取消' if n==2 else str(n))+'</td><td><a href="/JRADB/accessU.html">馬'+str(n)+'</a></td></tr>' for n in range(1,7))+'</table></html>').encode('cp932')
  self.assertTrue(_html_race_identity(raw,"20261129","京都",12))
  future=raw.replace("2026年11月29日".encode("cp932"),"2027年1月5日".encode("cp932"))
  self.assertTrue(_html_race_identity(future,"20270105","京都",12))
  self.assertFalse(_html_race_identity(future,"20270104","京都",12))
  self.assertFalse(_html_race_identity(raw,"20261129","京都",2))
  self.assertFalse(_html_race_identity(raw,"20261129","阪神",12))
  for wrong in (raw.replace("11月29日".encode("cp932"),"11月28日".encode("cp932")),raw.replace(b'>12R<',b'>11R<'),raw.replace(b'>3</td>',b'>4</td>',1),raw.replace("京都".encode("cp932"),"東京".encode("cp932"))):
   self.assertFalse(_html_race_identity(wrong,"20261129","京都",12))
 def test_approved_mobile_host_and_mixed_origin_rejection(self):
  day="20261129"
  def current(raw):return raw.replace("11月7日".encode("cp932"),"11月29日".encode("cp932")).replace(b"20261107",day.encode()).replace(b"pw154ou",b"sw154ou").replace(b"pw153ou",b"sw153ou")
  kwargs=dict(race_key="2026-11-29_KYOTO_11R",race_day=day,venue="京都",race_number=11,channel="SP",captured_at_utc="2026-11-29T00:00:00Z",verified_start_utc="2026-11-29T06:45:00Z",active_runners=RUNNERS)
  menu=current(html("単勝・複勝オッズ",MENU));markets={"quinella":current(html("馬連オッズ",Q)),"bracket_quinella":current(html("枠連オッズ",B))}
  for host in ("sp.jra.jp","app.jra.jp"):
   urls={k:"https://"+host+"/JRADB/accessO.html" for k in markets}
   self.assertEqual(audit_source_originals(menu,markets,urls,**kwargs)["classification"],"VALIDATED_LIVE_MARKETS_NOT_PREDICTION_RELEASED")
  for wrong in ("https://jra.jp/JRADB/accessO.html","https://app.jra.jp/JRADB/accessO.html?wrong=1"):
   with self.assertRaises(SourceChainError):audit_source_originals(menu,markets,{"quinella":"https://app.jra.jp/JRADB/accessO.html","bracket_quinella":wrong},**kwargs)
if __name__=="__main__":unittest.main()
