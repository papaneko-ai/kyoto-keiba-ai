import unittest
from diagnostics.jra_odds_phase import source_final_odds_detected
from diagnostics.jra_market_source_chain import _html_race_identity
from diagnostics.jra_official_market_navigation import find_market_links,MarketNavigationError
C="発売締切直後に表示される最終オッズは、その後に競走除外が発生した場合、変動します。"
def pc(label="11時12分現在オッズ",notice=C):
    return ('<title>単勝オッズ</title><div id="contentsBody"><div class="cell time"><strong>'+label+'</strong></div><div class="caution narrow mt30"><ul><li><span class="txt">'+notice+'</span></li></ul></div></div>').encode("cp932")
def sp(label="11:14現在オッズ",race=5,notice=C):
    return (f'<title>単勝オッズ</title><h2 class="oddsSubTitle">2026年11月29日(日曜) 5回京都8日 {race}R {label}</h2><div class="oddsSSIArea"><p class="ssiOddsComment">{notice}</p></div>').encode("cp932")
class ActualPhaseRegression(unittest.TestCase):
    def test_exact_caution_only_with_current_header(self):
        for raw in (pc(),sp()):
            self.assertFalse(source_final_odds_detected(raw))
        for raw in (pc("最終オッズ"),sp("最終オッズ"),pc(""),sp(""),pc(notice="最終オッズ"),sp(notice="最終オッズ"),pc()+b"<p>"+'最終オッズ'.encode("cp932")+b"</p>"):
            self.assertTrue(source_final_odds_detected(raw))
    def test_actual_mobile_header_identity(self):
        self.assertTrue(_html_race_identity(sp(),"20261129","京都",5))
        self.assertFalse(_html_race_identity(sp(),"20261129","京都",6))
        self.assertFalse(_html_race_identity(sp(),"20261128","京都",5))
        self.assertFalse(_html_race_identity(sp(),"20261129","東京",5))
    def test_partial_market_not_pair(self):
        raw=sp(race=9)+('<a onclick="doAction(\'/JRADB/accessO.html\',\'sw154ouS0920261129/A0\')">馬連</a><li class="oddsSelectBtnDisabled"><span>枠連</span></li>').encode("cp932")
        with self.assertRaises(MarketNavigationError):find_market_links(raw,expected_race_day="20261129",expected_race_number=9,expected_host="sp.jra.jp")
        proof=find_market_links(raw,expected_race_day="20261129",expected_race_number=9,expected_host="sp.jra.jp",allow_partial=True)
        self.assertEqual(set(proof["markets"]),{"quinella"})
        self.assertFalse(proof["prices_verified"])
