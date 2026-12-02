import unittest,copy
from diagnostics.kyoto_future_postrace_score import *
def entry():
    c={"start":"2027-01-04T02:00:00+00:00"};k="20270104:1"
    p={"packet_sha256":"a"*64,"bank_sha256":"b"*64,"predictions":{k:{"start_utc":c["start"],"candidates":{"UNIFORM":{"quinella":[[[1,2],.5],[[1,3],.5]],"bracket":[[[1,1],.5],[[1,2],.5]]}}}}}
    return {"body":{"packet":p,"inputs":{k:c}},"audit":{"packet_sha256":p["packet_sha256"],"bank_sha256":p["bank_sha256"],"races":{k:{"state":"PRESTART_ARTIFACT_TIME_VERIFIED","artifact_created_utc":"2027-01-04T01:00:00+00:00"}}},"packet_artifact":1,"audit_artifact":2}
def item(pair):
    v={"payout_per_100":{pair:100},"refunded_pairs":[]}
    return {"state":"OFFICIAL_PUBLISHED","value":v,"value_digest":label_digest(v),"utc":"2027-01-04T03:00:00+00:00","result_utc":"2027-01-04T03:00:00+00:00","sha256":"c"*64,"result_sha256":"d"*64,"correction":False}
class Score(unittest.TestCase):
    def test_markets_independent(self):
        s,c=select_packets([entry()],"20270104");k="20270104:1"
        r=score_day(s,{k:{"fields":{"quinella_payout":item("1-2"),"bracket_quinella_payout":item("1-1")}}},mode="PROSPECTIVE_RESEARCH")
        self.assertEqual(r["prospective_scored_races"],1);self.assertEqual(r["metrics"]["bracket"]["UNIFORM"]["scored_races"],1)
        r=score_day(s,{k:{"fields":{"quinella_payout":item("1-2")}}},mode="RETROSPECTIVE_CONTRACT_TEST")
        self.assertEqual(r["prospective_scored_races"],0);self.assertNotIn("bracket",r["metrics"])
    def test_late_and_tie(self):
        a=entry();b=copy.deepcopy(a);k="20270104:1"
        b["audit"]["races"][k]["state"]="ARTIFACT_TOO_LATE"
        self.assertEqual(select_packets([b],"20270104"),({},{}))
        b=copy.deepcopy(a);b["body"]["packet"]["predictions"][k]["candidates"]["UNIFORM"]["quinella"]=[[[1,2],.3],[[1,3],.7]]
        self.assertEqual(select_packets([a,b],"20270104")[0],{})
        self.assertEqual(select_packets([b,a],"20270104")[0],{})
    def test_latest(self):
        a=entry();b=copy.deepcopy(a);k="20270104:1"
        b["audit"]["races"][k]["artifact_created_utc"]="2027-01-04T01:30:00+00:00";b["packet_artifact"]=3
        self.assertEqual(select_packets([b,a],"20270104"),select_packets([a,b],"20270104"))
        self.assertEqual(select_packets([a,b],"20270104")[0][k]["packet_artifact"],3)
    def test_label_proof(self):
        a=item("1-2");a["value"]["payout_per_100"]["1-3"]=100
        self.assertIsNone(single_label(a,"quinella","2027-01-04T02:00:00+00:00"))
        a["value_digest"]=label_digest(a["value"]);self.assertIsNone(single_label(a,"quinella","2027-01-04T02:00:00+00:00"))
    def test_fault_isolation(self):
        selected,_=select_packets([entry()],"20270104")
        k="20270104:1";other="20270104:2";broken="20270104:3"
        selected[other]=copy.deepcopy(selected[k]);selected[broken]={"prediction":{}}
        bad=item("1-2");del bad["result_sha256"]
        report=score_day(selected,{
            k:{"fields":{"quinella_payout":bad,"bracket_quinella_payout":item("1-1")}},
            other:{"fields":{"quinella_payout":item("1-2"),"bracket_quinella_payout":item("1-1")}},
        },mode="PROSPECTIVE_RESEARCH")
        self.assertEqual(report["races"][k]["markets"]["quinella"]["state"],"MARKET_EVIDENCE_UNESTABLISHED")
        self.assertEqual(report["races"][broken]["markets"]["quinella"]["state"],"RACE_INPUT_UNESTABLISHED")
        self.assertEqual(report["metrics"]["quinella"]["UNIFORM"]["scored_races"],1)
        self.assertEqual(report["metrics"]["bracket"]["UNIFORM"]["scored_races"],2)
        self.assertEqual(report["prospective_scored_races"],2)
    def test_invalid_candidate_does_not_poison_other_market(self):
        selected,_=select_packets([entry()],"20270104")
        k="20270104:1";p=selected[k]["prediction"]["candidates"]
        p["BROKEN"]=copy.deepcopy(p["UNIFORM"]);p["BROKEN"]["quinella"]=None
        report=score_day(selected,{k:{"fields":{"quinella_payout":item("1-2"),"bracket_quinella_payout":item("1-1")}}},mode="PROSPECTIVE_RESEARCH")
        self.assertNotIn("quinella",report["metrics"])
        self.assertEqual(set(report["metrics"]["bracket"]),{"BROKEN","UNIFORM"})
