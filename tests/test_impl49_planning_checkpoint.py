"""Keep verified acquisition ordering when full market replay is interrupted."""
import json,sys,tempfile,unittest,subprocess
from pathlib import Path
from datetime import datetime,timezone
from unittest.mock import patch
from diagnostics.kyoto_impl31_handoff_budget import _invoke,_planning_checkpoint
from diagnostics.kyoto_impl31_sp_gap_plan import plan_from_pc
from tests.test_impl49_generic_sp_feedback import current,DAY,REPO,NOW,prior

def checkpoint():
    v=current()
    v.update(channel="PC",day=DAY,state="RACE_START_PLANNING_ORIGINALS_RECHECKED_ONLY",
             official_live_market_accepted=False,prediction_ready=False)
    s=v.pop("day_coverage_slot")
    s.update(market_planning_only=True,market_replay_complete=False)
    for r in s["races"].values():
        r.pop("paired_same_slot",None)
    v["market_planning_slot"]=s
    return v

class PlanningCheckpoint(unittest.TestCase):
    def test_verified_starts_order_and_unknown_markets_not_failure(self):
        v=checkpoint();plan=plan_from_pc(v,DAY,43,NOW,prior(42)["sp_gap_feedback"])
        self.assertEqual(plan["mode"],"START_FIRST")
        self.assertEqual(plan["reason"],"VERIFIED_RACE_STARTS_MARKET_REPLAY_INCOMPLETE")
        self.assertEqual(plan["race_order"][:3],[2,4,3])
        self.assertEqual(sorted(plan["race_order"]),list(range(1,13)))
        self.assertEqual(plan["targets"],{})
        self.assertEqual(plan["previous_measured_targets"],{})
        self.assertFalse(plan["official_market_success_claimed"])
        plan=plan_from_pc(v,DAY,43,datetime(2027,1,4,1,25,tzinfo=timezone.utc))
        self.assertEqual(plan["race_order"][0],2)
        self.assertEqual(plan["urgent_prestart_market_unassessed_races"],[2])
        self.assertEqual(plan["urgent_prestart_missing_market_races"],[])
    def test_actual_killed_worker_preserves_checkpoint(self):
        import time
        value=checkpoint()
        original=subprocess.Popen
        def worker(args,**kwargs):
            output=Path(args[-1]).with_name("planning_checkpoint.json")
            source="import pathlib,time; p=pathlib.Path("+repr(str(output))+"); p.write_text("+repr(json.dumps(value))+"); time.sleep(60)"
            return original([sys.executable,"-c",source],**kwargs)
        with patch("diagnostics.kyoto_impl31_handoff_budget.subprocess.Popen",side_effect=worker):
            t=time.monotonic()
            got=_invoke(("plan-pc",DAY,REPO,43,"PC"),t+1)
            self.assertLess(time.monotonic()-t,4)
        self.assertEqual(got,value)
    def test_reject_unbound_incomplete_or_claiming_checkpoint(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"planning_checkpoint.json"
            for key,val in (("day","20270105"),("ciphertext_authenticated",False),("official_live_market_accepted",True)):
                v=checkpoint();v[key]=val;p.write_text(json.dumps(v))
                self.assertIsNone(_planning_checkpoint(p,DAY,43,"PC"))
            v=checkpoint();v["market_planning_slot"]["run_id"]="42";p.write_text(json.dumps(v))
            self.assertIsNone(_planning_checkpoint(p,DAY,43,"PC"))
            v=checkpoint();v["market_planning_slot"]["market_replay_complete"]=True;p.write_text(json.dumps(v))
            self.assertIsNone(_planning_checkpoint(p,DAY,43,"PC"))
            p.write_text("{");self.assertIsNone(_planning_checkpoint(p,DAY,43,"PC"))
