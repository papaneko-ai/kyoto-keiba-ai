"""P1 early Japanese-day ordering and shared-budget continuity, offline."""
import unittest,json
from datetime import datetime,timezone
from unittest.mock import patch
from diagnostics.kyoto_impl31_sp_gap_plan import plan_from_pc,feedback
from diagnostics.kyoto_impl30_day_coverage import extract_slot
from tests.test_kyoto_impl31_sp_gap_plan import pc,DAY
from tests.test_kyoto_impl30_day_coverage import ActualOriginalTests
class EarlyDay(unittest.TestCase):
    def test_jst_early_pc_plan_and_feedback(self):
        x=pc()
        now=datetime(2026,11,28,23,40,tzinfo=timezone.utc)
        for row in x["day_coverage_slot"]["races"].values():
            row["racecard"]["utc"]="2026-11-28T23:30:00Z"
        row=x["day_coverage_slot"]["races"]["3"]
        row["markets"]={"quinella":{"utc":"2026-11-28T23:35:00Z","channel":"PC","sha256":"b"*64,"pair_count":10}}
        plan=plan_from_pc(x,DAY,42,now)
        self.assertEqual(plan["mode"],"GAP_FIRST")
        self.assertEqual(plan["market_order_by_race"]["3"],["bracket_quinella","quinella"])
        self.assertEqual(sorted(plan["race_order"]),list(range(1,13)))
        post={"source_rows":[{"filename":f"r03_official_sp_{name}.html","captured_at_utc":"2026-11-28T23:41:00Z"} for name in ("racecard","quinella_odds","bracket_quinella_odds")],"sp_race_integrity":{"3":{"state":"DIGEST_UTC_CHECKED_ONLY","both_market_originals_verified_bytes":True}}}
        self.assertEqual(feedback(plan,{},post,DAY,42)["raw_pair_recovered_races"],[3])
        self.assertIsNone(plan_from_pc(x,DAY,42,datetime(2026,11,28,14,40,tzinfo=timezone.utc)))
class Checkpoint(unittest.TestCase):
    setUp=ActualOriginalTests.setUp
    def test_start_checkpoint_precedes_slow_market_input(self):
        from tests.test_kyoto_impl30_day_coverage import DAY
        calls=[]
        def checkpoint(slot):
            calls.append("checkpoint")
            self.assertEqual(len(slot["races"]),12)
            self.assertFalse(slot["market_replay_complete"])
        def fail(*a,**k):
            calls.append("market")
            raise ValueError("market input failure")
        with patch("diagnostics.kyoto_impl30_day_coverage.records_from_g03",side_effect=fail):
            result=extract_slot(self.root,DAY,101,market_planning_only=True,planning_checkpoint=checkpoint)
        self.assertEqual(calls,["checkpoint","market"])
        self.assertEqual(len(result["races"]),12)
        self.assertEqual(result["market_input_error"],"ValueError")
