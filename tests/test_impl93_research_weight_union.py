import unittest,copy
from diagnostics.impl93_complete_research_weight_union import merge,MASS,DELTA
def src(t,r=1):
    return {"captured_at_utc":t,"run_id":r,"source_sha256":"a"*64}
def card():
    p=src("2026-11-29T01:00:00+00:00")
    return {"rows":[{"number":1,"cancelled":False,"values":{MASS:450}},{"number":2,"cancelled":False,"values":{}},{"number":3,"cancelled":True,"values":{}}],"extra_provenance":{"1":{MASS:p}},"condition_observations":{}}
class Union(unittest.TestCase):
    def test_preserve_and_fill(self):
        c=card();old=copy.deepcopy(c);p=src("2026-11-29T01:30:00+00:00",2)
        v,a,b=merge(c,[{"horses":{1:{MASS:451,DELTA:0},2:{MASS:470},3:{MASS:500}},"condition":{"weather":"clear"},"source":p}])
        self.assertEqual(c,old);self.assertEqual(v["rows"][0]["values"],{MASS:450,DELTA:0})
        self.assertEqual(v["rows"][1]["values"][MASS],470)
        self.assertEqual(v["rows"][2]["values"],{});self.assertEqual(b,[])
    def test_conflict_local(self):
        c=card();p=src("2026-11-29T01:00:00+00:00",2)
        v,a,b=merge(c,[{"horses":{1:{MASS:452},2:{MASS:470}},"condition":{},"source":p}])
        self.assertNotIn(MASS,v["rows"][0]["values"]);self.assertEqual(v["rows"][1]["values"][MASS],470);self.assertEqual(len(b),1)
    def test_order(self):
        c=card();a={"horses":{2:{MASS:470}},"condition":{},"source":src("2026-11-29T01:30:00+00:00")}
        b={"horses":{2:{MASS:472}},"condition":{},"source":src("2026-11-29T01:40:00+00:00",2)}
        self.assertEqual(merge(c,[a,b]),merge(c,[b,a]));self.assertEqual(merge(c,[a,b])[0]["rows"][1]["values"][MASS],472)
    def test_same_time_new_conflict(self):
        c=card();p=src("2026-11-29T01:30:00+00:00")
        a={"horses":{2:{MASS:470}},"condition":{},"source":p}
        b={"horses":{2:{MASS:472}},"condition":{},"source":{**p,"run_id":2}}
        v,added,conflicts=merge(c,[a,b]);self.assertNotIn(MASS,v["rows"][1]["values"]);self.assertEqual(len(conflicts),1)
