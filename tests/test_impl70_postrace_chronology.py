import unittest
from diagnostics.kyoto_impl43_postrace_items import chains
DAY="20261129"
def entry(rid,h,state="EXPLICIT_FINAL",family="official_result",result_h=None,value="a",correction=False):
    if state=="MISSING_OR_REJECTED":return {"run_id":rid,"items":{"fields":{},"errors":{family:"missing_original"}}}
    p={"utc":f"2026-11-29T{h:02d}:00:00Z","state":state,"value_digest":value*64,"sha256":"b"*64,"correction":correction}
    if family!="official_result":p["result_utc"]=f"2026-11-29T{result_h or h:02d}:00:00Z"
    return {"run_id":rid,"items":{"fields":{family:p},"errors":{}}}
def run(rows,f="official_result"):return chains({1:rows},DAY)["races"]["1"][f]
class Chronology(unittest.TestCase):
    def test_later_pending_low_id(self):
        rows=[entry(20,10),entry(10,11,"OBSERVED_NOT_EXPLICIT_FINAL")]
        self.assertEqual(run(rows)["state"],"LATER_EVIDENCE_UNRESOLVED")
        self.assertEqual(run(rows),run(rows[::-1]))
    def test_earlier_pending_high_id(self):
        self.assertEqual(run([entry(10,11),entry(20,10,"OBSERVED_NOT_EXPLICIT_FINAL")])["state"],"VERIFIED_OBSERVATION_CHAIN")
    def test_untimed_gap(self):
        x=run([entry(20,10),entry(10,None,"MISSING_OR_REJECTED")])
        self.assertEqual(x["state"],"TIMING_EVIDENCE_UNRESOLVED")
        self.assertEqual(x["untimed_missing_run_ids"],["10"])
        self.assertEqual(len(x["revisions"]),1)
    def test_payout_both_clocks(self):
        f="quinella_payout"
        self.assertEqual(run([entry(20,10,family=f,result_h=11),entry(10,10,"OBSERVED_NOT_EXPLICIT_FINAL",f,12)],f)["state"],"LATER_EVIDENCE_UNRESOLVED")
    def test_conflict_and_correction(self):
        self.assertEqual(run([entry(1,10),entry(2,10,value="c",correction=True)])["state"],"CONFLICT")
        x=run([entry(20,10),entry(10,11,value="c",correction=True)])
        self.assertEqual([p["proof"]["run_id"] for p in x["revisions"]],["20","10"])
        self.assertFalse(x["settlement_authorized"])
