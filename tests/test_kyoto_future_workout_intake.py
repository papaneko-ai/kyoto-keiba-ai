import copy,unittest
from diagnostics.kyoto_future_workout_intake import *
from diagnostics.kyoto_day_workout_replay import replay
DAY="20270104";START="2027-01-04T02:00:00+00:00";STAMP="2027-01-03T00:00:00+00:00"
def fixture():
    c={"day":DAY,"race":1,"start":START,"rows":[{"number":n,"frame":n,"name":str(n),"cancelled":False,"values":{"unchanged":n}} for n in (1,2,3)]}
    r={"named_roster_digest":digest([(h["number"],h["frame"],h["name"]) for h in c["rows"]]),"start":START,"horses":{}}
    d={"proof":{"schema":"kyoto_independent_workout_day_replay.v1","day":DAY,"source_http_requests":0,"races":{"1":r},"errors":[]},"records":{"1":{}},"conflict_keys":{}}
    for n in (1,2,3):
        rows=[{"training_date":"2027-01-02","course":"A","distance_m":1000,"elapsed_s":60+n}]
        p={"state":"INDEPENDENT_WORKOUT_SOURCE_REPLAYED","value_digest":digest(rows),"record_count":1,"source_proofs":[{"run_id":"1","sha256":"a"*64,"utc":STAMP,"provider":"example.invalid"}]}
        r["horses"][str(n)]=p;d["records"]["1"][str(n)]={"proof":copy.deepcopy(p),"records":rows}
    return {1:c},d
class Intake(unittest.TestCase):
    def test_future_day_and_local_failures(self):
        c,d=fixture();original=copy.deepcopy(c);d["records"]["1"]["2"]["records"][0]["elapsed_s"]=99
        a,p=attach(c,d,DAY)
        self.assertEqual(c,original)
        self.assertEqual(p["counts"],{WORK_COUNT:2,WORK_REST:2,WORK_SPEED:2})
        self.assertEqual(a[1]["rows"][1]["values"],{"unchanged":2})
        self.assertEqual(a,attach(a,d,DAY)[0])
        self.assertEqual(p["errors"],[[1,2,"WORKOUT_CELL_REJECTED"]])
    def test_late_and_mismatched_roster(self):
        c,d=fixture();d["proof"]["races"]["1"]["horses"]["1"]["source_proofs"][0]["utc"]=START
        d["records"]["1"]["1"]["proof"]=copy.deepcopy(d["proof"]["races"]["1"]["horses"]["1"])
        a,p=attach(c,d,DAY);self.assertNotIn(WORK_COUNT,a[1]["rows"][0]["values"])
        d["proof"]["races"]["1"]["named_roster_digest"]="f"*64
        a,p=attach(c,d,DAY);self.assertEqual(sum(p["counts"].values()),0)
    def test_generic_replay_day(self):
        p=replay(DAY,{},[],b"x"*32)
        self.assertEqual(p["day"],DAY);self.assertEqual(p["races"],{})
        with self.assertRaises(ValueError):replay("20270230",{},[],b"x"*32)
