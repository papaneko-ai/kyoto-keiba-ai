import copy,math,unittest
from diagnostics.impl90_actual_p3_replay import forecasts,score,MODELS,FORM,DAY,PDF,canonical
def fixture():
    t="2026-11-29T01:00:00+00:00";start="2026-11-29T02:00:00+00:00"
    src={"captured_at_utc":t,"source_sha256":"a"*64}
    rows=[{"day":DAY,"race":1,"number":n,"frame":1 if n<3 else 2,"start_utc":start,"racecard":src,"roster_digest":"b"*64,"cancelled_at_selected_card":False,"fields":{FORM:{"value":v,"source":src}}} for n,v in ((1,0.8),(2,None),(3,0.2),(4,0.5))]
    return {"schema":"kyoto_p2_actual_prestart_features.v1","day":DAY,"scope":"RETROSPECTIVE_PRESTART_RESEARCH_ONLY","outcomes_included":False,"production_model_eligible":False,"actual_prediction_freeze_proved":False,"roster_conflicts":[],"rows":rows}
def label(pair="1-2"):
    return {"schema":"kyoto_official_winning_payout_reconciliation.v1","day":DAY,"pdf_sha256":PDF,"races":{"1":{"state":"NEXT_DAY_OFFICIAL_WINNING_PAYOUT_MATCH","payout_per_100":{pair:1000}}}}
class Replay(unittest.TestCase):
    def test_models(self):
        p=forecasts(fixture());r=p["1"]
        self.assertEqual(r["missing_form"],1)
        for m in MODELS:
            for market in ("quinella","bracket"):
                self.assertAlmostEqual(sum(v for _,v in r["models"][m][market]),1)
        self.assertEqual(len(r["models"]["UNIFORM_PL"]["quinella"]),6)
        self.assertIn([1,1],[p for p,v in r["models"]["FORM_PL"]["bracket"]])
    def test_order_and_score_isolation(self):
        d=fixture();p=forecasts(d);before=canonical(p)
        self.assertEqual(score(p,label())["scored_races"],1)
        self.assertEqual(score(p,label("1-3"))["scored_races"],1)
        self.assertEqual(canonical(p),before)
        d["rows"].reverse();self.assertEqual(canonical(forecasts(d)),before)
    def test_future(self):
        d=fixture();d["rows"][0]["fields"][FORM]["source"]={"captured_at_utc":d["rows"][0]["start_utc"],"source_sha256":"a"*64}
        with self.assertRaises(ValueError):forecasts(d)
    def test_cancelled(self):
        d=fixture();d["rows"][0]["cancelled_at_selected_card"]=True
        p=forecasts(d);self.assertEqual(p["1"]["active"],3)
        self.assertEqual(score(p,label())["scored_races"],0)
    def test_special_label(self):
        l=label();l["races"]["1"]["payout_per_100"]["1-3"]=1500
        self.assertEqual(score(forecasts(fixture()),l)["skips"]["1"],"MULTIPLE_OR_MISSING_WINNING_PAIR")
    def test_no_outcome_features(self):
        d=fixture();d["outcomes_included"]=True
        with self.assertRaises(ValueError):forecasts(d)
    def test_invalid_form_and_duplicate(self):
        d=fixture();d["rows"][0]["fields"][FORM]["value"]=float("nan")
        with self.assertRaises(ValueError):forecasts(d)
        d=fixture();d["rows"].append(copy.deepcopy(d["rows"][0]))
        with self.assertRaises(ValueError):forecasts(d)
