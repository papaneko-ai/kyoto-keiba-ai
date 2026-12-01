import copy,unittest
from diagnostics.impl84_fixed_progress import historical_groups,summarize_fixed
from diagnostics.kyoto_fixed_risk_worklist import resolution_state
class FixedProgress(unittest.TestCase):
    def ledger(self):
        return {"fixed":{"stages":6,"items":89,"risks":25},
            "groups":{"prestart_moisture":48,"finality_correction":23,"early_market":17,"official_non_sale":1},
            "closed":[{"id":"A","group":"official_non_sale","proof_run":1}]}
    def test_counts_derive_from_verified_receipts(self):
        verified=self.ledger();fixed=copy.deepcopy(verified)
        g=historical_groups(fixed,verified)
        self.assertEqual(sum(x["closed"] for x in g.values()),1)
        verified["closed"].append({"id":"B","group":"early_market","proof_run":2})
        self.assertEqual(sum(x["closed"] for x in historical_groups(copy.deepcopy(verified),verified).values()),2)
        stages={f"E0{i}":{"formally_closed":False} for i in range(1,7)}
        p=summarize_fixed(stages,g,{"total":25,"independently_closed":2,"closure_eligible":2})
        self.assertEqual(p["items"],{"total":89,"closed":1,"remaining":88})
        self.assertEqual(p["risks"]["closed"],2)
        self.assertEqual(p["stages"]["closed"],0)
        self.assertEqual(summarize_fixed(stages,g,{"total":25,"independently_closed":25,"closure_eligible":25})["stages"]["closed"],1)
    def test_duplicate_unverified_or_dropped_record_rejected(self):
        verified=self.ledger()
        for bad in ([verified["closed"][0]]*2,[],[{"id":"invented","group":"official_non_sale"}]):
            with self.assertRaises(ValueError):historical_groups({**verified,"closed":bad},verified)
    def test_generic_pass_does_not_close_any_risk(self):
        for n in range(1,26):
            self.assertFalse(resolution_state(f"GAP-{n:02d}",{"closed":True,"success":True}))
