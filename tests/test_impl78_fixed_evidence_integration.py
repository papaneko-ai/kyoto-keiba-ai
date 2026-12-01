import unittest
from diagnostics.impl78_fixed_evidence_integration import parse_market_segment
class AnchoredOfficialPayout(unittest.TestCase):
    def test_later_vote_counts_do_not_veto_verified_payout(self):
        rows=[{"text":"単勝:100円複勝:200円枠連:100円","bbox":[0,0,1,1]},
              {"text":"単勝100円複勝200円枠連(1-2)350円","bbox":[0,2,1,3]},
              {"text":"馬連1,250円馬単2000円","bbox":[0,4,1,5]},
              {"text":"枠連票数計123的中(1-2)10","bbox":[0,6,1,7]},
              {"text":"馬連票数計123的中10","bbox":[0,8,1,9]}]
        a=rows[1]["bbox"]
        self.assertEqual(parse_market_segment(rows,"枠連",a)[0]["payout_per_100"],{"1-2":350})
        q=parse_market_segment(rows,"馬連",a)[0]
        self.assertEqual(q["state"],"PUBLISHED_AMOUNT_ONLY")
        self.assertEqual(q["amounts"],[1250])
        self.assertNotIn("payout_per_100",q)
        self.assertIsNone(parse_market_segment(rows,"馬連",None)[0])
    def test_full_pair_and_ambiguity(self):
        rows=[{"text":"単勝100円複勝200円枠連発売なし","bbox":[0,2,1,3]},
              {"text":"馬連(2-3)1,250円馬単2000円","bbox":[0,4,1,5]}]
        a=rows[0]["bbox"]
        self.assertEqual(parse_market_segment(rows,"馬連",a)[0]["payout_per_100"],{"2-3":1250})
        self.assertEqual(parse_market_segment(rows,"枠連",a)[0]["state"],"NOT_OFFERED")
        self.assertIsNone(parse_market_segment(rows+[rows[1]],"馬連",a)[0])
