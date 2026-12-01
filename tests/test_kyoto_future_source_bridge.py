import unittest,copy
from diagnostics.kyoto_future_source_bridge import choose,materialize,finalize,ACT,REST,MASS,DELTA
from diagnostics.impl89_actual_prestart_features import observed
DAY="20270104";T="2027-01-04T00:00:00+00:00";START="2027-01-04T02:00:00+00:00"
def source(t=T,rid=1):return {"captured_at_utc":t,"run_id":rid,"source_sha256":"a"*64}
def slot():
    p=source()
    return {"ref":[1,2,"pc","b"*40,"c"*64],"errors":[],"races":{"1":{"race":1,"start_utc":START,"roster_digest":"d"*64,"card":p,
        "horses":{str(n):{"number":n,"frame":n,"name":str(n),"cancelled":False,"fields":{ACT:observed(2,p),REST:observed(20,p)},"profile_state":"SOURCE_NOT_ESTABLISHED"} for n in (1,2,3)},
        "weight_values":{"1":{MASS:480,DELTA:0}},"conditions":{"weather":"clear"}}}}
class Bridge(unittest.TestCase):
    def test_independent_cells(self):
        a=slot();b=copy.deepcopy(a);b["races"]["1"]["weight_values"]={"2":{MASS:460}}
        c,err=materialize([a,b],DAY);finalize(c)
        r=c[(DAY,1)];self.assertEqual(r["rows"][0]["values"][DELTA],0)
        self.assertEqual(r["rows"][1]["values"][MASS],460);self.assertNotIn(MASS,r["rows"][2]["values"])
        self.assertEqual(r["latest_feature_utc"],T);self.assertFalse(r["outcomes_included"])
    def test_conflict_local(self):
        a=slot();b=copy.deepcopy(a);b["races"]["1"]["weight_values"]={"1":{MASS:470},"2":{MASS:460}}
        c,err=materialize([a,b],DAY);r=c[(DAY,1)]
        self.assertNotIn(MASS,r["rows"][0]["values"]);self.assertEqual(r["rows"][1]["values"][MASS],460)
        self.assertEqual(r["rows"][0]["values"][DELTA],0)
    def test_selection(self):
        a=(1,source());b=(2,source("2027-01-04T01:00:00+00:00",2))
        self.assertEqual(choose([a,b]),b);self.assertEqual(choose([b,a]),b)
        self.assertIsNone(choose([a,(3,source())]))
