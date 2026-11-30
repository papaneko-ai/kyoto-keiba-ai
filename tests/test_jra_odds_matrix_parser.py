import unittest
from diagnostics.jra_odds_matrix_parser import parse_matrix,OddsMatrixError
def html(market,rows):
    title="馬連オッズ" if market=="quinella" else "枠連オッズ"
    css="umaren" if market=="quinella" else "waku"
    body="".join('<table class="basic narrow-xy '+css+'">'+s+'</table>' for s in rows)
    return ("<html><title>"+title+" JRA</title><body>"+body+"</body></html>").encode("cp932")
class MatrixTests(unittest.TestCase):
 def test_quinella_three(self):
  d=parse_matrix(html("quinella",["1 2 12.3 3 4.1","2 3 5.5"]),"quinella",expected_runners=3)
  self.assertEqual(d["pair_count"],3)
  self.assertFalse(d["pre_race_quote_accepted"])
 def test_bracket_three(self):
  d=parse_matrix(html("bracket_quinella",["1 7.2 2 4.1 3 6.5","2 4.4 3 11.0","3 5.0"]),"bracket_quinella")
  self.assertEqual(d["pair_count"],6)
 def test_wrong_market(self):
  with self.assertRaises(OddsMatrixError):parse_matrix(html("quinella",["1 2 4.5"]),"bracket_quinella")
 def test_incomplete(self):
  with self.assertRaises(OddsMatrixError):parse_matrix(html("quinella",["1 2 3.5","2 3 4.5"]),"quinella")
 def test_missing_price(self):
  with self.assertRaises(OddsMatrixError):parse_matrix(html("quinella",["1 2 3.5","2 3 --"]),"quinella")
 def test_both_markets_reject_malformed_commas_and_classify_cancellation(self):
  for market in ("quinella","bracket_quinella"):
   for raw,reason in (("1,2","invalid"),("取消","cancelled"),("未発売","unavailable"),("締切","unavailable")):
    rows=["1 2 "+raw] if market=="quinella" else ["1 "+raw+" 2 3.0","2 4.0"]
    with self.subTest(market=market,raw=raw),self.assertRaisesRegex(OddsMatrixError,"market_cell_"+reason):
     parse_matrix(html(market,rows),market)
 def test_roster_bracket_rejects_malformed_commas_and_unproved_cancel(self):
  from diagnostics.kyoto_g06_roster_aware_bracket import parse_bracket_with_roster
  for raw,reason in (("1,2","invalid"),("取消","cancelled"),("締切","unavailable")):
   with self.subTest(raw=raw),self.assertRaisesRegex(OddsMatrixError,"market_cell_"+reason):
    parse_bracket_with_roster(html("bracket_quinella",["1 --- 2 "+raw,"2 ---"]),((1,1),(2,2)))
 def test_wrong_expected_runner_count(self):
  with self.assertRaises(OddsMatrixError):parse_matrix(html("quinella",["1 2 3.5"]),"quinella",expected_runners=4)
 def test_1_0_is_valid_market_value(self):
  d=parse_matrix(html("quinella",["1 2 1.0"]),"quinella")
  self.assertEqual(d["pairs"][0]["odds"],"1.0")

class MarketResearchObservation(unittest.TestCase):
    def test_partial_unknown_layout_preserves_cells(self):
        from diagnostics.jra_odds_matrix_parser import observe_market_original,market_observation_reference,parse_matrix,OddsMatrixError
        raw='<html><title>馬連オッズ</title><table class="mobile"><tr><th rowspan="2">1</th><th>2</th><td>4.2</td></tr><tr><th>3</th><td>---</td></tr></table></html>'.encode("cp932")
        with self.assertRaises(OddsMatrixError):parse_matrix(raw,"quinella")
        obs=observe_market_original(raw,"quinella")
        self.assertEqual(obs["acquisition"],"ORIGINAL_OBSERVED")
        self.assertFalse(obs["numeric_credit"])
        self.assertEqual(obs["tables"][0]["rows"][0][-1]["text"],"4.2")
        self.assertEqual(obs["tables"][0]["rows"][1][-1]["text"],"---")
        ref=market_observation_reference(raw,"quinella",channel="SP",stamp="2026-11-29T03:00:00Z")
        self.assertEqual(ref["cell_count"],5)
        self.assertNotIn("tables",ref)
        self.assertEqual(ref,market_observation_reference(raw,"quinella",channel="SP",stamp="2026-11-29T03:00:00Z"))

    def test_saved_market_without_roster_or_menu(self):
        import tempfile,json
        from pathlib import Path
        from hashlib import sha256
        from diagnostics.kyoto_g06_item_level_recovery import observe_saved_market_originals
        raw='<table><tr><th>1</th><th>2</th><td>4.2</td></tr></table>'.encode()
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);p=root/"sp";p.mkdir()
            (p/"quinella_original.html").write_bytes(raw)
            step={"step":"quinella","bytes":len(raw),"sha256":sha256(raw).hexdigest(),"captured_at_utc":"2026-11-29T03:00:00Z"}
            (p/"receipt.json").write_text(json.dumps({"channel":"SP","race_id":"sample","request_receipts":[step,{"step":"bracket_quinella"},step]}))
            got=observe_saved_market_originals(root)
            self.assertEqual(len(got),1)
            self.assertEqual(got[0]["cell_count"],3)
            self.assertFalse(got[0]["numeric_credit"])
            self.assertEqual(got,observe_saved_market_originals(root))


    def test_real_mobile_roles_and_partial_rows(self):
        from diagnostics.jra_odds_matrix_parser import mobile_market_cells,complete_mobile_market
        roster=((1,1),(2,2),(3,2))
        q=('<html><title>馬連オッズ</title><table><tr><th class="kumiNo">1-2</th><td class="oz">4.2</td></tr>'
           '<tr><th class="kumiNo">1-3</th><td class="oz">5.1</td></tr>'
           '<tr><th class="kumiNo">2-3</th><td class="oz">8.1</td></tr></table></html>').encode("cp932")
        self.assertEqual(complete_mobile_market(q,"quinella",roster,roster,[])["pair_count"],3)
        partial=q.replace(b"8.1",b"---")
        self.assertEqual(sum(x["state"]=="VALID" for x in mobile_market_cells(partial,"quinella")["cells"]),2)
        with self.assertRaises(OddsMatrixError):complete_mobile_market(partial,"quinella",roster,roster,[])
        cancelled=q.replace(b'class="oz">5.1',b'class="irr">'+ "取消".encode("cp932")).replace(b'class="oz">8.1',b'class="irr">'+ "取消".encode("cp932"))
        self.assertEqual(complete_mobile_market(cancelled,"quinella",roster,roster[:2],[3])["pair_count"],1)
        b=('<html><title>枠連オッズ</title><table><tr>'
           '<td class="outside"><div>2</div><table><tr><th>2</th><td class="tdoz">8.1</td></tr></table></td>'
           '<td class="outside"><div>1</div><table><tr><th>1</th><td class="tdoz_irr"></td></tr>'
           '<tr><th>2</th><td class="tdoz">4.2</td></tr></table></td></tr></table></html>').encode("cp932")
        self.assertEqual(complete_mobile_market(b,"bracket_quinella",roster,roster,[])["pairs"],
                         [{"pair":[1,2],"odds":"4.2"},{"pair":[2,2],"odds":"8.1"}])
        self.assertEqual(complete_mobile_market(b.replace(b"8.1",b""),"bracket_quinella",roster,roster[:2],[3])["pair_count"],1)
        unknown=b.replace(b"<div>1</div>",b"<div>?</div>")
        self.assertEqual(len(mobile_market_cells(unknown,"bracket_quinella")["cells"]),1)
        with self.assertRaises(OddsMatrixError):complete_mobile_market(unknown,"bracket_quinella",roster,roster,[])

    def test_mobile_frame_caption_and_unassigned_quotes(self):
        from diagnostics.jra_odds_matrix_parser import mobile_market_cells,complete_mobile_market
        roster=((1,1),(2,2),(3,2))
        b=('<html><title>枠連オッズ</title><table><tr>'
           '<td class="outside"><table><caption>2</caption><tr><th>2</th><td class="tdoz">8.1</td></tr></table></td>'
           '<td class="outside"><table><caption>1</caption><tr><th>1</th><td class="tdoz_irr"></td></tr>'
           '<tr><th>2</th><td class="tdoz">4.2</td></tr></table></td></tr></table></html>').encode("cp932")
        self.assertEqual(complete_mobile_market(b,"bracket_quinella",roster,roster,[])["pair_count"],2)
        partial=b.replace(b"<caption>1</caption>",b"<caption>?</caption>")
        obs=mobile_market_cells(partial,"bracket_quinella")
        self.assertEqual(len(obs["cells"]),1)
        self.assertEqual([x["odds"] for x in obs["unassigned_cells"] if x["state"]=="VALID"],["4.2"])

if __name__=="__main__":unittest.main()
