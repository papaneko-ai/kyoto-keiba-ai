import unittest,copy
from diagnostics.impl80_result_refund_support import ordered_roster,reconcile_refunds,exact_cancel_card,order_support,DAY
from diagnostics.kyoto_postrace_observation_ledger import digest
class ResultRefundSupport(unittest.TestCase):
    def fixture(self):
        words=[(20.96,30,38.2,37,"812",0,0,0),(49.46,30,70,37,"馬名",0,0,1)]
        self.assertIsNone(ordered_roster(words,[18.72,0,100,10],[18,50,100,60],12))
        words=[(20.96,30,27.96,37,"1"),(29.45,30,36.45,37,"1"),(49.46,30,70,37,"馬名"),
               (20.96,40,27.96,47,"2"),(29.45,40,36.45,47,"2"),(49.46,40,70,47,"馬名")]
        roster=ordered_roster(words,[18.72,0,100,10],[18,60,100,70],2)
        self.assertEqual([x["horse"] for x in roster],[1,2])
        return roster
    def test_roster_inventory(self):
        self.fixture()
    def test_cancel_refunds_scope_and_conflict(self):
        roster=self.fixture()
        card={"run_id":"101","sha256":"a"*64,"utc":"2026-11-29T00:00:00Z","family":"racecard"}
        p={**card,"day":DAY,"state":"CANCELLATION_STATUS_FROM_REPLAYED_CARD","registered_horse_count":2,"cancelled_horses":[2]}
        cov={"registered_horses":2,"cancellation_status_verified":True,"bound_evidence":[card],
             "weight_not_applicable":[{"reason":"OFFICIAL_PRESTART_CANCELLATION","horse":"2","evidence":p}]}
        rows=[{"text":"22テスト牡2鹿56(出走取消)","bbox":[1,2,3,4]},
              {"text":"〔出走取消〕テスト号は、疾病のため出走取消。","bbox":[1,2,3,4]},
              {"text":"(1頭)","bbox":[1,2,3,4]},{"text":"馬連票数差引計100(返還計5)的中10","bbox":[1,2,3,4]}]
        winning={"1-3":100};v={"payout_per_100":winning,"refunded_pairs":[[1,2]]};obs=[{"value":v,"value_digest":digest(v),"state":"OFFICIAL_PUBLISHED"}]
        self.assertEqual(reconcile_refunds(rows,roster,cov,obs,winning)["state"],"OFFICIAL_CANCELLATION_REFUND_SCOPE_MATCH")
        bad=copy.deepcopy(cov);bad["weight_not_applicable"][0]["evidence"]["sha256"]="b"*64
        self.assertIsNone(exact_cancel_card(bad,DAY))
        self.assertNotEqual(reconcile_refunds(rows[:-1],roster,cov,obs,winning)["state"],"OFFICIAL_CANCELLATION_REFUND_SCOPE_MATCH")
        self.assertNotEqual(reconcile_refunds(rows,roster,cov,obs,{"1-2":100})["state"],"OFFICIAL_CANCELLATION_REFUND_SCOPE_MATCH")
    def test_order_is_not_finality(self):
        r=self.fixture();d=digest([(1,1,"1"),(2,2,"2")])
        got=order_support([],r,{},[{"state":"OBSERVED_NOT_EXPLICIT_FINAL","value_digest":d}])
        self.assertEqual(got["state"],"ORDER_CONSISTENT_WITH_OBSERVED_RANKS")
        self.assertFalse(got["explicit_pdf_rank_certified"])
        self.assertFalse(got["correction_history_certified"])
