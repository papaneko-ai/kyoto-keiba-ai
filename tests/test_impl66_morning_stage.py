import hashlib
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch, Mock
from urllib.error import HTTPError
from diagnostics.kyoto_sp_observed_source import _capture_sp_observed_markets

DAY="20261129"
# Use the same observed source action form as the existing offline fixtures.
CARD='<a onclick="doAction(\'/JRADB/accessO.html\',\'sw01oddsmenu20261129/AA\')">オッズ</a>'.encode("cp932")
def menu(phase, links=True):
    actions='<a onclick="doAction(\'/JRADB/accessO.html\',\'sw01market1220261129/AA\')">馬連</a><a onclick="doAction(\'/JRADB/accessO.html\',\'sw01bracket1220261129/BB\')">枠連</a>' if links else ''
    return ('<title>オッズ</title><h2 class="oddsSubTitle">'+phase+'</h2>'+actions+'<aside>最終オッズ</aside>').encode("cp932")
class StageEvidenceTests(unittest.TestCase):
    def collect(self, phase, *, links=True, fail_second=False, card=CARD):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td);rec={"network_requests_started":0};calls=[]
            def fetch(opener,channel,url,*,cname,referer,pacer):
                calls.append(cname)
                if fail_second and "bracket" in cname:
                    raise HTTPError(url,403,"refusal",{},None)
                raw=menu(phase,links) if "oddsmenu" in cname else menu("11:00現在オッズ",False)
                return {"raw":raw,"sha256":hashlib.sha256(raw).hexdigest(),"captured_at_utc":"2026-11-29T02:00:00Z"}
            with patch("diagnostics.kyoto_sp_observed_source.http_fetch",side_effect=fetch):
                _capture_sp_observed_markets(root,object(),card,"https://sp.jra.jp/JRADB/accessD.html",DAY,12,rec,Mock())
            return rec,calls,sorted(p.name for p in root.iterdir())
    def test_raw_collection_independent_of_menu_phase(self):
        for phase in ("最終オッズ","オッズは未発表","11:00現在オッズ","不明"):
            with self.subTest(phase=phase):
                rec,calls,files=self.collect(phase)
                self.assertEqual(len(calls),3)
                self.assertEqual(len(files),3)
                self.assertEqual(rec["sp_market_state"],"BOTH_RAW_MARKET_ORIGINALS_CAPTURED_UNVALIDATED")
                self.assertFalse(rec["sp_odds_originals_verified"])
                self.assertEqual(set(rec["sp_observed_market_action_sha256"]),{"quinella","bracket_quinella"})
    def test_no_observed_links_no_guessed_requests(self):
        rec,calls,files=self.collect("最終オッズ",links=False)
        self.assertEqual(len(calls),1)
        self.assertEqual(rec["sp_market_state"],"FINAL_OR_UNPUBLISHED")
        self.assertEqual(len(files),1)
    def test_partial_preserved_after_terminal_second_market(self):
        rec,calls,files=self.collect("11:00現在オッズ",fail_second=True)
        self.assertEqual(len(calls),3)
        self.assertEqual(rec["sp_bracket_quinella_http_status"],403)
        self.assertEqual(rec["sp_market_terminal_stage"],"MARKET_HTTP:bracket_quinella")
        self.assertEqual(rec["sp_market_state"],"PARTIAL_RAW_MARKET_ORIGINALS_CAPTURED_UNVALIDATED")
        self.assertIn("official_sp_quinella_odds.html",files)
    def test_pre_http_failure_stage(self):
        rec,calls,files=self.collect("11:00現在オッズ",card=b"<html></html>")
        self.assertEqual(calls,[])
        self.assertEqual(rec["sp_market_error_stage"],"RACECARD_ACTION")
        self.assertEqual(rec["sp_market_error_code"],"odds_navigation_ambiguous_or_missing")
