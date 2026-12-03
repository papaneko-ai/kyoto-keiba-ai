import tempfile
import unittest
from pathlib import Path
from diagnostics.kyoto_g06_all12_capture import run_twelve

class LazySealingDeadline(unittest.TestCase):
    def exercise(self, initial, advance):
        clock=[initial]
        calls=[]
        def supplier(race):
            calls.append(race)
            clock[0]+=advance
            return None
        with tempfile.TemporaryDirectory() as root:
            result=run_twelve(Path(root)/"out",records=dict.fromkeys(range(1,13)),
                record_supplier=supplier,expected_day="20270104",
                capture_deadline_monotonic=10,monotonic_clock=lambda:clock[0],
                runner=lambda **kwargs:self.fail("unexpected market HTTP"))
            self.assertTrue((Path(root)/"out"/"g06_batch_receipt.json").is_file())
        return calls,result
    def test_expired_before_first_supplier(self):
        calls,result=self.exercise(10,0)
        self.assertEqual(calls,[])
        self.assertEqual(result["time_budget_reserved_for_sealing_races"],12)
    def test_supplier_crosses_deadline_once(self):
        calls,result=self.exercise(9,1)
        self.assertEqual(calls,[1])
        self.assertEqual(result["time_budget_reserved_for_sealing_races"],12)
    def test_no_deadline_crossing_keeps_other_races_eligible(self):
        calls,result=self.exercise(1,0)
        self.assertEqual(calls,list(range(1,13)))
        self.assertEqual(result["unobserved_link_races"],12)
        self.assertEqual(result["time_budget_reserved_for_sealing_races"],0)
