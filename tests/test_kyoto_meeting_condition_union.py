import unittest,json,tempfile
from pathlib import Path
from unittest.mock import patch
from diagnostics.kyoto_meeting_condition_union import combine
DAY="20270104"
def observation(lane,when="2027-01-04T00:00:00Z",value="9.5"):
    o={"day":DAY,"venue":"京都","source_sha256":"a"*64,"captured_at_utc":when,
       "official_publication_time_verified":False,"prediction_ready":False}
    if lane=="cushion":o.update(cushion_value=value,measurement_utc="2027-01-03T22:00:00Z")
    else:o["observations"]=[{"measurement_utc":"2027-01-03T22:00:00Z","fields":{"turf_moisture_finish_pct":value,"dirt_moisture_turn4_pct":"4"}}]
    return o
def source(n,lane,**kw):return {"run_id":n,"artifact_id":n+10,"lane":lane,"observation":observation(lane,**kw)}
COV={"day":DAY,"races":{"1":{"state":"ROSTER_VERIFIED","start_utc":"2027-01-04T01:00:00Z"},
                       "2":{"state":"ROSTER_VERIFIED","start_utc":"2027-01-04T05:00:00Z"},"3":{"state":"UNKNOWN"}}}
class Conditions(unittest.TestCase):
    def test_late_original_is_retained_but_only_later_race_eligible(self):
        out=combine(DAY,COV,[source(1,"cushion"),source(2,"moisture",when="2027-01-04T02:00:00Z")])
        self.assertEqual(out["prestart_counts"]["cushion_value"],2)
        self.assertEqual(out["prestart_counts"]["turf_moisture_finish_pct"],1)
        self.assertEqual(len(out["observations"]),3)
        self.assertFalse(out["full_data_acquisition_certified"])
    def test_conflict_is_local_and_not_silent_overwrite(self):
        out=combine(DAY,COV,[source(1,"cushion"),source(2,"cushion",value="8.5"),source(3,"moisture")])
        self.assertEqual(out["races"]["1"]["fields"]["cushion_value"]["state"],"CONFLICT")
        self.assertEqual(out["prestart_counts"]["dirt_moisture_turn4_pct"],2)
    def test_unverified_original_does_not_veto_sibling(self):
        bad=source(1,"cushion");bad["observation"]["source_sha256"]="invalid"
        out=combine(DAY,COV,[bad,source(2,"moisture")])
        self.assertEqual(len(out["errors"]),1);self.assertEqual(out["prestart_counts"]["turf_moisture_finish_pct"],2)
    def test_condition_recovery_is_independent_of_roster_conflict(self):
        c={"day":DAY,"races":{"1":{"state":"ROSTER_OR_START_CONFLICT","independent_track_cutoff_utc":"2027-01-04T01:00:00Z"},"2":{"state":"UNKNOWN"}}}
        out=combine(DAY,c,[source(1,"moisture"),source(2,"cushion",when="2027-01-04T02:00:00Z")])
        self.assertEqual(out["prestart_counts"]["turf_moisture_finish_pct"],1)
        self.assertEqual(out["prestart_counts"]["cushion_value"],0)
        self.assertEqual(out["races"]["1"]["unresolved_fields"]["cushion_value"],"NO_AUTHENTICATED_PRESTART_CAPTURE")
        self.assertEqual(out["races"]["1"]["unresolved_fields"]["dirt_moisture_finish_pct"],"NO_OBSERVATION")
        self.assertEqual(out["races"]["2"]["unresolved_fields"]["cushion_value"],"START_TIME_UNVERIFIED")
    def test_historical_only_stays_research(self):
        old=source(1,"moisture");old["source_kind"]="HISTORICAL_RESEARCH"
        out=combine(DAY,COV,[old])
        self.assertEqual(len(out["observations"]),2);self.assertEqual(out["prestart_counts"]["turf_moisture_finish_pct"],0)
if __name__=="__main__":unittest.main()
