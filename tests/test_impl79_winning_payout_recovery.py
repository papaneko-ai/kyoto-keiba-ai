import unittest
from diagnostics.kyoto_pdf_circled_runner import recognize,SHAPES
from diagnostics.impl79_winning_payout_recovery import compare
from diagnostics.kyoto_postrace_observation_ledger import digest
class GlyphRecovery(unittest.TestCase):
    def test_shape_identity_not_gid_or_payout(self):
        shapes={v:k for k,v in SHAPES.items()}
        self.assertEqual(recognize([shapes[3],shapes[5]]),(3,5))
        self.assertIsNone(recognize([shapes[5],shapes[3]]))
        self.assertIsNone(recognize([shapes[3],"0"*64]))
        self.assertIsNone(recognize([shapes[3],shapes[3]]))
    def test_refunds_do_not_veto_winning_amount_pair(self):
        v={"payout_per_100":{"3-5":2580},"refunded_pairs":[[1,16]]}
        obs=[{"value":v,"value_digest":digest(v)}]
        out=compare({"3-5":2580},obs)
        self.assertEqual(out["state"],"NEXT_DAY_OFFICIAL_WINNING_PAYOUT_MATCH")
        self.assertEqual(out["refund_state"],"REFUND_OBSERVATIONS_RETAINED_NOT_INDEPENDENTLY_RECONCILED")
        self.assertFalse(out["strict_finality_credit"])
        self.assertEqual(compare({"3-5":2500},obs)["state"],"PUBLISHED_WINNING_PAYOUT_UNRECONCILED")
        self.assertEqual(compare({"3-5":2580},[{"value":v,"value_digest":"0"*64}])["state"],"NO_AUTHENTICATED_OBSERVATION")
