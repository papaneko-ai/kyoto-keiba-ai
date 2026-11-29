import unittest
from diagnostics.jra_odds_phase import source_final_odds_detected,source_odds_phase,source_phase_blocks_live,source_not_published_detected
from diagnostics.jra_market_source_chain import _html_race_identity
from diagnostics.jra_official_market_navigation import find_market_links,MarketNavigationError
C="発売締切直後に表示される最終オッズは、その後に競走除外が発生した場合、変動します。"
def pc(label="11時12分現在オッズ",notice=C):
    return ('<title>単勝オッズ</title><div id="contentsBody"><div class="cell time"><strong>'+label+'</strong></div><div class="caution narrow mt30"><ul><li><span class="txt">'+notice+'</span></li></ul></div></div>').encode("cp932")
def sp(label="11:14現在オッズ",race=5,notice=C):
    return (f'<title>単勝オッズ</title><h2 class="oddsSubTitle">2026年11月29日(日曜) 5回京都8日 {race}R {label}</h2><div class="oddsSSIArea"><p class="ssiOddsComment">{notice}</p></div>').encode("cp932")
class ActualPhaseRegression(unittest.TestCase):
    def test_positive_status_independent_of_unrelated_text(self):
        for make,live,final in ((pc,"11時12分現在オッズ","最終オッズ"),(sp,"11:14現在オッズ","最終オッズ")):
            for notice in ("",C,"最終オッズ","オッズは未発表","未知の文言・最終オッズ・誤った案内"):
                raw=make(live,notice=notice)+("<aside>最終オッズ オッズは未発表 "+notice+"</aside>").encode("cp932")
                self.assertEqual(source_odds_phase(raw),"CURRENT")
                self.assertFalse(source_final_odds_detected(raw))
                self.assertFalse(source_not_published_detected(raw))
                self.assertFalse(source_phase_blocks_live(raw))
            raw=make(final,notice="11時12分現在オッズ")
            self.assertTrue(source_final_odds_detected(raw))
            self.assertTrue(source_phase_blocks_live(raw))
            self.assertEqual(source_odds_phase(make("")),"STRUCTURE_UNKNOWN")
            self.assertTrue(source_phase_blocks_live(make("")))
            self.assertTrue(source_not_published_detected(make("オッズは未発表")))
        conflict=pc()+('<div id="contentsBody"><div class="cell time"><strong>最終オッズ</strong></div></div>').encode("cp932")
        self.assertEqual(source_odds_phase(conflict),"STRUCTURE_UNKNOWN")
        self.assertTrue(source_phase_blocks_live(conflict))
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

    def test_individual_market_structural_isolation(self):
        def anchor(label,token):return f'<a onclick="doAction(\'/JRADB/accessO.html\',\'{token}\')">{label}</a>'
        q=anchor("馬連","sw154ouS0920261129/A0")
        b=anchor("枠連","sw153ouS0920261129/B0")
        raw=sp(race=9)+('<div class="oddsSelectBtnArea"><ul><li>'+q+'</li><li>'+b+anchor("枠連","sw153ouS0920261129/C0")+'</li></ul></div><aside>'+anchor("馬連","sw154ouS0920261129/D0")+'</aside>').encode("cp932")
        result=find_market_links(raw,expected_race_day="20261129",expected_race_number=9,expected_host="sp.jra.jp",allow_partial=True)
        self.assertEqual(set(result["markets"]),{"quinella"})
        self.assertEqual(result["market_link_states"],{"quinella":"OBSERVED","bracket_quinella":"AMBIGUOUS_LINK"})
        self.assertFalse(result["prices_verified"])
