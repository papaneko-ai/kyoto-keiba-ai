import unittest
from unittest.mock import patch
from diagnostics.kyoto_meeting_postrace_union import build,match_rosters
from diagnostics.kyoto_impl30_day_coverage import digest
DAY="20270104";REPO="papaneko-ai/kyoto-keiba-ai";NAMES=((1,1,"A"),(2,2,"B"))
COVERAGE={"day":DAY,"races":{"1":{"state":"ROSTER_VERIFIED","named_roster_digest":digest(NAMES),"start_utc":"2027-01-04T01:00:00+00:00"},"2":{"state":"UNKNOWN"}}}
class TestPostraceUnion(unittest.TestCase):
    def test_roster_binding_and_independent_partial_markets(self):
        roster,starts=match_rosters(COVERAGE,{1:[((1,1,"wrong"),),NAMES],2:[NAMES]})
        self.assertEqual(roster[1],NAMES);self.assertIsNone(roster[2]);self.assertEqual(set(starts),{1})
        with patch("diagnostics.kyoto_meeting_postrace_union.parent_results",return_value=({1:{}},{},[{"error":"index"}])),patch("diagnostics.kyoto_meeting_postrace_union.replay_history",return_value={"item_chains":{"races":{"1":{"official_result":{"observations":[{"state":"OBSERVED_NOT_EXPLICIT_FINAL"}]}}}}}),patch("diagnostics.kyoto_meeting_postrace_union.previous_markets",return_value=({(1,"quinella"):{"source_sha256":"a"*64}},[])),patch("diagnostics.kyoto_meeting_postrace_union.include_postrace",return_value=COVERAGE):
            coverage,out=build(DAY,COVERAGE,{1:[NAMES]},repo=REPO,key="a"*64,get=None,fetch_zip=None)
        self.assertEqual(coverage,COVERAGE);self.assertEqual(out["item_observation_counts"]["official_result"],1)
        self.assertEqual(out["final_market_counts"],{"quinella":1,"bracket_quinella":0})
        self.assertFalse(out["history_index_complete"]);self.assertFalse(out["settlement_authorized"])
    def test_parent_and_result_failure_cannot_erase_final_reader_receipt(self):
        with patch("diagnostics.kyoto_meeting_postrace_union.parent_results",side_effect=OSError),patch("diagnostics.kyoto_meeting_postrace_union.replay_history",side_effect=ValueError),patch("diagnostics.kyoto_meeting_postrace_union.previous_markets",return_value=({},[{"state":"not_observed"}])) as final:
            coverage,out=build(DAY,COVERAGE,{},repo=REPO,key="a"*64,get=None,fetch_zip=None)
        final.assert_called_once();self.assertEqual(coverage,COVERAGE);self.assertEqual(len(out["history_errors"]),3)
