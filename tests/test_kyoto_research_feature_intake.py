import unittest,copy
from diagnostics.kyoto_research_feature_intake import *
def card(day="20261129"):
    return {"day":day,"race":1,"start":"2026-11-29T02:00:00+00:00","rows":[{"number":1,"frame":1,"name":"A","cancelled":False,"values":{MASS:450,DELTA:0}},{"number":2,"frame":2,"name":"B","cancelled":False,"values":{MASS:470}}],"extra_provenance":{"1":{MASS:src(),DELTA:src()},"2":{MASS:src()}}}
def src():
    # 08:00 JST is the meeting day even though UTC is previous date.
    return {"captured_at_utc":"2026-11-28T23:00:00+00:00","source_sha256":"a"*64,"run_id":1}
class Intake(unittest.TestCase):
    def test_jst_and_zero(self):
        c=card();o,s,e=materialize(c,{})
        self.assertEqual(s[MASS]["VALUE"],2);self.assertEqual(s[DELTA]["VALUE"],1);self.assertEqual(s[DELTA]["MISSING"],1);self.assertEqual(o["rows"][0]["values"][DELTA],0);self.assertFalse(e)
    def test_late_local(self):
        c=card();c["extra_provenance"]["1"][MASS]["captured_at_utc"]=c["start"]
        orig=copy.deepcopy(c);o,s,e=materialize(c,{})
        self.assertEqual(s[MASS]["REJECTED"],1);self.assertEqual(o["rows"][1]["values"][MASS],470);self.assertEqual(c,orig)
    def test_cancelled(self):
        c=card();c["rows"][0]["cancelled"]=True;o,s,e=materialize(c,{})
        self.assertEqual(s[MASS]["NOT_APPLICABLE"],1);self.assertNotIn(MASS,o["rows"][0]["values"])
    def test_profile_independent_cell(self):
        c=card();r={"day":c["day"],"race":1,"number":1,"horse_name":"A","frame":1,"start_utc":c["start"],"fields":{"a":{"value":4,"source":src()},"b":{"value":3,"source":{**src(),"captured_at_utc":c["start"]}}}}
        o,s,e=admit_profile(c,[r]);self.assertEqual(s,{"a":1});self.assertEqual(o["rows"][0]["profile_feature_values"],{"a":4});self.assertEqual(len(e),1)
    def test_workout_missing_is_not_zero(self):
        c=card();o,s,e=materialize(c,{})
        self.assertEqual(s[WORK_COUNT]["MISSING"],2);self.assertNotIn(WORK_COUNT,o["rows"][0]["values"])
