import copy,unittest
from tests.test_kyoto_future_research_bank import fixture,bank
from diagnostics.kyoto_future_research_bank import packet
from diagnostics.kyoto_future_packet_audit import audit
class Audit(unittest.TestCase):
    def input(self):
        b=bank();c=fixture("20261205");available="2026-11-30T01:00:00+00:00"
        p=packet({("20261205",1):c},b,decision_utc="2026-12-05T01:00:00+00:00",bank_available_utc=available,mode="PROSPECTIVE_CANDIDATE")
        return {"packet":p,"inputs":{"20261205:1":c},"source_run":1},b,available
    def test_external_cutoff(self):
        p,b,a=self.input()
        r=audit(p,b,a,created="2026-12-05T01:05:00+00:00",completed="2026-12-05T02:05:00+00:00",zip_digest="b"*64)
        self.assertEqual(r["prestart_artifact_races"],1)
        r=audit(p,b,a,created="2026-12-05T02:01:00+00:00",completed="2026-12-05T02:05:00+00:00",zip_digest="b"*64)
        self.assertEqual(r["late_artifact_races"],1);self.assertEqual(r["prestart_artifact_races"],0)
    def test_input_tamper(self):
        p,b,a=self.input();p["inputs"]["20261205:1"]["rows"][0]["values"]["recent_90day_date_count"]=88
        with self.assertRaises(ValueError):audit(p,b,a,created="2026-12-05T01:05:00+00:00",completed="2026-12-05T02:05:00+00:00",zip_digest="b"*64)
    def test_bank_available(self):
        p,b,a=self.input()
        with self.assertRaises(ValueError):audit(p,b,"2026-11-30T01:01:00+00:00",created="2026-12-05T01:05:00+00:00",completed="2026-12-05T02:05:00+00:00",zip_digest="b"*64)
