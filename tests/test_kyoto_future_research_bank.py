import copy,unittest
from diagnostics.kyoto_future_research_bank import *
from diagnostics.kyoto_pair_research_fit import ACT,REST
def fixture(day):
    d=day[:4]+"-"+day[4:6]+"-"+day[6:]
    t=d+"T00:30:00+00:00"
    return {"day":day,"race":1,"start":d+"T02:00:00+00:00","first_feature_utc":t,"latest_feature_utc":t,"outcomes_included":False,
        "rows":[{"number":n,"frame":n,"cancelled":False,"values":{ACT:n,REST:10*n},
          "profile_feature_values":{FORM:n/4,AGE:3},"profile_feature_sources":{f:{"run_id":1,"source_sha256":"a"*64,"captured_at_utc":t} for f in (FORM,AGE)}} for n in (1,2,3)]}
def bank():
    c=fixture("20261129");k=("20261129",1)
    return train_bank({k:c},{k:{"day":k[0],"race":1,"pair":[1,2],"observed_utc":"2026-11-29T03:00:00+00:00"}},source_digest="a"*64,assembled_at="2026-11-30T00:00:00+00:00")
class Bank(unittest.TestCase):
    def test_bank(self):
        b=bank();self.assertTrue(validate_bank(b));self.assertEqual(len(b["models"]),4)
    def test_future_contract(self):
        b=bank();c=fixture("20261205")
        p=packet({("20261205",1):c},b,decision_utc="2026-12-05T01:00:00+00:00",bank_available_utc="2026-11-30T01:00:00+00:00",mode="PROSPECTIVE_CANDIDATE")
        self.assertEqual(len(p["predictions"]["20261205:1"]["candidates"]),5);self.assertFalse(p["actual_prediction_freeze_proved"])
        self.assertEqual(verify_freeze(p,artifact_created_utc="2026-12-05T01:05:00+00:00",workflow_completed_utc="2026-12-05T02:05:00+00:00",artifact_sha256="b"*64)["20261205:1"]["state"],"PRESTART_ARTIFACT_TIME_VERIFIED")
        self.assertEqual(verify_freeze(p,artifact_created_utc="2026-12-05T02:00:00+00:00",workflow_completed_utc="2026-12-05T02:05:00+00:00",artifact_sha256="b"*64)["20261205:1"]["state"],"ARTIFACT_TOO_LATE")
    def test_leakage_and_local_failure(self):
        b=bank();a=fixture("20261129");c=fixture("20261205");d=copy.deepcopy(c);d["race"]=2;d["latest_feature_utc"]=d["start"]
        p=packet({("20261129",1):a,("20261205",1):c,("20261205",2):d},b,decision_utc="2026-12-05T01:00:00+00:00",bank_available_utc="2026-11-30T01:00:00+00:00",mode="RETROSPECTIVE_CONTRACT_TEST")
        self.assertEqual(set(p["predictions"]),{"20261205:1"});self.assertEqual(len(p["skips"]),2)
        with self.assertRaises(ValueError):verify_freeze(p,artifact_created_utc="2026-12-05T01:05:00+00:00",workflow_completed_utc="2026-12-05T02:05:00+00:00",artifact_sha256="b"*64)
    def test_profile_and_bank_integrity(self):
        c=fixture("20261205");c["rows"][0]["profile_feature_sources"][FORM]["captured_at_utc"]=c["start"]
        self.assertNotIn(FORM,profile_values(c)["rows"][0]["values"])
        b=bank();b["models"]["DATE_RIDGE"]["coefficients"][0]+=1
        with self.assertRaises(ValueError):validate_bank(b)

    def test_invalid_numeric_cell_does_not_erase_race(self):
        b=bank();c=fixture("20270104");c["rows"][0]["values"][ACT]="invalid"
        c["rows"][1]["values"][REST]=0
        admitted=prediction_cells(c)
        self.assertNotIn(ACT,admitted["rows"][0]["values"])
        self.assertNotIn(REST,admitted["rows"][1]["values"])
        self.assertEqual(admitted["rows"][2]["values"][ACT],3)
        p=packet({("20270104",1):c},b,decision_utc="2027-01-04T01:00:00+00:00",bank_available_utc="2026-11-30T01:00:00+00:00",mode="PROSPECTIVE_CANDIDATE")
        self.assertEqual(len(p["predictions"]["20270104:1"]["candidates"]),5)
