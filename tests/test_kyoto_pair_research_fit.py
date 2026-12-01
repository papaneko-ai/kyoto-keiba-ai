import copy,unittest
from diagnostics.kyoto_pair_research_fit import *
def card(day,race=1):
    return {"day":day,"race":race,"start":day[:4]+"-"+day[4:6]+"-"+day[6:]+"T02:00:00+00:00","first_feature_utc":day[:4]+"-"+day[4:6]+"-"+day[6:]+"T00:00:00+00:00","rows":[{"number":n,"frame":1 if n<3 else 2,"cancelled":False,"values":v} for n,v in ((1,{ACT:4,REST:12,MASS:460,DELTA:2}),(2,{ACT:3,REST:20,MASS:440,DELTA:-4}),(3,{ACT:0,REST:90,MASS:480,DELTA:0}),(4,{}))]}
def inputs():
    c=card("20261128");k=(c["day"],c["race"]);return {k:c},{k:{"day":k[0],"race":k[1],"pair":[1,2],"observed_utc":"2026-11-28T03:00:00+00:00"}}
class Fit(unittest.TestCase):
    def test_real_optimizer_math(self):
        c,l=inputs();m=fit(c,l,EXTENDED)
        self.assertLess(m["final_objective"],m["initial_objective"])
        self.assertTrue(any(abs(x)>1e-6 for x in m["coefficients"]))
        p=predict(card("20261129"),m)
        for field in ("quinella","bracket"):self.assertAlmostEqual(sum(v for _,v in p[field]),1)
        self.assertEqual(len(p["quinella"]),6)
    def test_gradient(self):
        c,l=inputs();x,_=matrix(next(iter(c.values())),EXTENDED);b=(.2,-.4,.1,.3)
        v,g=objective([(x,(1,2))],b,1)
        for j in range(4):
            a=list(b);a[j]+=1e-5;z,_=objective([(x,(1,2))],a,1)
            self.assertAlmostEqual((z-v)/1e-5,g[j],places=4)
    def test_bad_chronology(self):
        c,l=inputs();m=fit(c,l,DATE)
        with self.assertRaises(ValueError):predict(card("20261127"),m)
        with self.assertRaises(ValueError):predict(card("20261128"),m)
        l[next(iter(l))]["observed_utc"]="2026-11-28T01:00:00+00:00"
        with self.assertRaises(ValueError):fit(c,l,DATE)
    def test_missing_and_zero(self):
        c=card("20261128");x,_=matrix(c,EXTENDED);c["rows"][3]["values"][DELTA]=0;y,_=matrix(c,EXTENDED)
        self.assertNotEqual(x,y)
    def test_model_integrity(self):
        c,l=inputs();m=fit(c,l,DATE);m["coefficients"][0]+=1
        with self.assertRaises(ValueError):predict(card("20261129"),m)
    def test_order_and_labels_separate(self):
        c,l=inputs();m=fit(c,l,DATE);e=card("20261129");p=predict(e,m);e["rows"].reverse()
        self.assertEqual(p,predict(e,m))
        k=(e["day"],e["race"]);a=evaluate({k:p},{k:(1,2)});b=evaluate({k:p},{k:(1,3)})
        self.assertNotEqual(a,b);self.assertEqual(p,predict(e,m))
    def test_cancel(self):
        c,l=inputs();m=fit(c,l,DATE);e=card("20261129");e["rows"][0]["cancelled"]=True
        self.assertFalse(any(1 in p for p,v in predict(e,m)["quinella"]))
    def test_tampered_key(self):
        c,l=inputs();l[next(iter(l))]["race"]=2
        with self.assertRaises(ValueError):fit(c,l,DATE)
