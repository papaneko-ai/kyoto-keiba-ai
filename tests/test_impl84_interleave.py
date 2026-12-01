import unittest,tempfile
from pathlib import Path
from datetime import datetime,timezone
from unittest.mock import patch
from diagnostics.kyoto_g03_all_races import iter_acquire_all
from diagnostics.kyoto_g03_to_g06_input_adapter import records_from_g03
from diagnostics.kyoto_g06_all12_capture import run_twelve
from tests.test_kyoto_g03_all_races import meeting,card,source_race
DAY="20261121";URL="https://jra.jp/JRADB/accessD.html?CNAME=pw01dli00%2FF3"
class Interleave(unittest.TestCase):
    def test_card_then_market_and_local_failure(self):
        calls=[]
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)
            def fetch(url):
                n=source_race(url);calls.append(("card",n))
                if n==2:raise TimeoutError()
                return card(3+n,race=n)
            stream=iter_acquire_all(day=DAY,root=p/"g03",meeting_raw=meeting(),meeting_url=URL,
                fetch=fetch,captured_at_utc=lambda:"2026-11-21T00:00:00Z",allowed=True)
            def supplier(race):
                self.assertEqual(next(stream),race)
                return records_from_g03(p/"g03",day=DAY,skip_invalid_races=True)[race]
            def runner(out,**kw):
                calls.append(("market",kw["race_spec"].race_number))
                return {"state":"FIXTURE","selected_channel":None}
            records={n:None for n in range(1,13)}
            with patch("diagnostics.kyoto_g06_all12_capture.recover_saved_markets",return_value={"both_markets_verified":False,"markets":{m:{"selected":None} for m in ("quinella","bracket_quinella")}}),patch("diagnostics.kyoto_g06_all12_capture.observed_market_links",return_value={}):
                report=run_twelve(p/"g06",records=records,runner=runner,record_supplier=supplier,expected_day=DAY)
            with self.assertRaises(StopIteration) as done:next(stream)
            self.assertEqual(done.exception.value["missing_races"],[2])
            self.assertEqual(calls[:5],[("card",1),("market",1),("card",2),("card",3),("market",3)])
            self.assertEqual(sum(k=="card" for k,_ in calls),12)
            self.assertEqual(sum(k=="market" for k,_ in calls),11)
            self.assertTrue(report["incremental_card_market_interleaving"])
            self.assertEqual(len(report["records"]),12)
    def test_market_deadline_never_suppresses_card_supplier(self):
        calls=[]
        with tempfile.TemporaryDirectory() as tmp:
            report=run_twelve(Path(tmp)/"g06",records={n:None for n in range(1,13)},runner=lambda *a,**k:self.fail("market after deadline"),
                record_supplier=lambda n:calls.append(n),expected_day=DAY,capture_deadline_monotonic=1,monotonic_clock=lambda:2)
            self.assertEqual(calls,list(range(1,13)))
            self.assertEqual(report["time_budget_reserved_for_sealing_races"],12)
