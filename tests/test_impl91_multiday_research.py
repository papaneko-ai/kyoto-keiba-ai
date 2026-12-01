import unittest,copy
from diagnostics.impl91_multiday_research import calc,evaluate,one_pair,published_pairs,merge_cards,MODELS,FORM,ACT,REST,digest
def fixture():
    return {1:{"start":"2026-11-28T05:00:00+00:00","source":{"captured_at_utc":"2026-11-28T04:00:00+00:00"},"rows":[{"number":n,"frame":1 if n<3 else 2,"name":str(n),"cancelled":False,"values":f} for n,f in [(1,{FORM:.8,ACT:3,REST:12}),(2,{}),(3,{FORM:.2,ACT:0,REST:60}),(4,{FORM:.5})]]}}
class MultiDay(unittest.TestCase):
    def test_models(self):
        p=calc(fixture());self.assertEqual(p[1]["available"],{FORM:3,ACT:2,REST:2})
        for m in MODELS:
            for market in ("q","b"):self.assertAlmostEqual(sum(v for _,v in p[1]["models"][m][market]),1)
        self.assertEqual(evaluate(p,{1:(1,2)})["scored"],1)
    def test_missing_not_zero(self):
        d=fixture();a=calc(d);d[1]["rows"][1]["values"]={ACT:0};b=calc(d)
        self.assertNotEqual(a[1]["models"]["ACTIVITY"],b[1]["models"]["ACTIVITY"])
    def test_order(self):
        d=fixture();p=calc(d);d[1]["rows"].reverse();self.assertEqual(p,calc(d))
    def test_cancellation(self):
        d=fixture();d[1]["rows"][0]["cancelled"]=True
        self.assertEqual(evaluate(calc(d),{1:(1,2)})["scored"],0)
    def test_labels(self):
        v={"payout_per_100":{"1-2":1000},"refunded_pairs":[]};p={"state":"OFFICIAL_PUBLISHED","value":v,"value_digest":digest(v)}
        self.assertEqual(published_pairs(p),(1,2));p["value_digest"]="0"*64;self.assertIsNone(published_pairs(p))
        self.assertIsNone(one_pair({"1-2":1000,"1-3":2000}))
    def test_conflicting_rosters(self):
        d=fixture();e=copy.deepcopy(d);e[1]["rows"][0]["name"]="wrong"
        self.assertEqual(merge_cards([d,e]),({},[1]))
    def test_bad_feature(self):
        d=fixture();d[1]["rows"][0]["values"][REST]=-1
        with self.assertRaises(ValueError):calc(d)
