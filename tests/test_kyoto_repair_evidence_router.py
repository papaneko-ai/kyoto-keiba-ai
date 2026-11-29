import unittest
from diagnostics.kyoto_repair_evidence_router import route,digest
DAY="20270104"
PROOF={"sha256":"a"*64,"run_id":1,"artifact_id":2,"utc":"2027-01-04T10:00:00Z"}
def inputs():
    rows=[{"cell_id":str(i),"day":DAY,"race":1,"family":f,"state":"DAY_UNION_CELL_UNESTABLISHED","next_action":"OLD"} for i,f in enumerate(("quinella","paired_market_same_slot","official_result","official_payout","turf_moisture_finish_pct"))]
    w={"schema":"kyoto_day_item_repair_worklist.v1","day":DAY,"repair_rows":rows,"verified_bound_cells":[]}
    obs={"acquisition":"AUTHENTICATED_OBSERVATION_PRESENT","observations":[PROOF]}
    r={"schema":"kyoto_weekend_closure_review.v1","day":DAY,"day_item_repair_worklist":{"sha256":digest(w),"repair_rows":len(rows),"verified_bound_cells":0},
       "postrace_observation_ledger":{"schema":"kyoto_postrace_observation_ledger.v1","day":DAY,"races":{"1":{"official_result":obs,"quinella_payout":obs}}},
       "independent_moisture_day_replay":{"schema":"kyoto_moisture_day_union.v1","day":DAY,"historical_measurements":[{"family":"turf_moisture_finish_pct","state":"OBSERVED","proofs":[PROOF]}],"races":{}}}
    return r,w
class RepairRoutingTests(unittest.TestCase):
    def test_preserves_identity_and_separates_finality_and_timing(self):
        r,w=inputs();out=route(r,w);d={x["family"]:x for x in out["rows"]}
        self.assertEqual(out["repair_rows_preserved"],5)
        self.assertEqual(d["official_result"]["state"],"OBSERVED_RECONCILE_FINALITY")
        self.assertEqual(d["official_payout"]["unestablished_families"],["bracket_quinella_payout"])
        self.assertEqual(d["turf_moisture_finish_pct"]["state"],"HISTORICAL_ORIGINAL_PRESENT_PRESTART_UNESTABLISHED")
        self.assertEqual(out["new_coverage_credit"],0)
        self.assertTrue(all(not x["cause_closed"] for x in out["rows"]))
        self.assertEqual(out,route(r,w))
    def test_changed_worklist_is_rejected(self):
        r,w=inputs();w["repair_rows"][0]["race"]=2
        with self.assertRaises(ValueError):route(r,w)
    def test_missing_proof_not_treated_as_acquisition(self):
        r,w=inputs();r["postrace_observation_ledger"]["races"]["1"]["official_result"]={"acquisition":"AUTHENTICATED_OBSERVATION_PRESENT","observations":[]}
        self.assertEqual(next(x for x in route(r,w)["rows"] if x["family"]=="official_result")["state"],"ORIGINAL_UNESTABLISHED")
