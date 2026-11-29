import copy,unittest
from diagnostics.kyoto_postrace_observation_ledger import build,recovery_route,digest
DAY="20261129";T="2026-11-29T10:01:00+00:00"
def fixture():
    result={"run_id":"101","state":"OBSERVED_NOT_EXPLICIT_FINAL","sha256":"a"*64,"utc":T,"value_digest":"b"*64,"correction":False}
    value={"payout_per_100":{"1-2":200},"refunded_pairs":[]}
    payout={"run_id":"101","state":"OFFICIAL_PUBLISHED","sha256":"c"*64,"utc":T,"value_digest":digest(value),"result_sha256":"a"*64,"result_utc":T,"correction":False,"value":value}
    def chain(x,s):return {"state":s,"observations":[x],"latest":x if s=="VERIFIED_OBSERVATION_CHAIN" else None}
    return {"day":DAY,"postrace_isolated_replay":{"history_index_complete":True,"history_evidence":[{"run_id":101,"recomputed_races":12}],"item_chains":{"schema":"kyoto_postrace_item_chains.v1","day":DAY,"settlement_authorized":False,"races":{"1":{"official_result":chain(result,"UNESTABLISHED"),"quinella_payout":chain(payout,"VERIFIED_OBSERVATION_CHAIN"),"bracket_quinella_payout":{"state":"UNESTABLISHED","observations":[]}}}}},"workflows":{"postrace-evidence.yml":{"runs":[{"id":101,"head_sha":"d"*40,"status":"completed","artifacts":{"postrace":{"state":"PRESENT","ids":[201]}}}]}}}
class ObservationLedger(unittest.TestCase):
    def test_observed_result_and_market_isolation(self):
        r=fixture();before=copy.deepcopy(r);x=build(r)
        self.assertEqual(r,before);self.assertEqual(x,build(r))
        self.assertEqual(x["counts"]["official_result"]["observed"],1)
        self.assertEqual(x["counts"]["official_result"]["published_or_explicit_chain"],0)
        self.assertEqual(x["counts"]["quinella_payout"]["published_or_explicit_chain"],1)
        self.assertEqual(x["counts"]["bracket_quinella_payout"]["observed"],0)
        self.assertFalse(x["settlement_authorized"])
        self.assertEqual(recovery_route(x,1,"official_payout",DAY)["unestablished_families"],["bracket_quinella_payout"])
    def test_bad_value_day_run_and_duplicate_metadata(self):
        for change in ("day","run","value","duplicate"):
            r=fixture();p=r["postrace_isolated_replay"]["item_chains"]["races"]["1"]["quinella_payout"]["observations"][0]
            if change=="day":p["utc"]="2026-11-28T10:00:00Z"
            elif change=="run":p["run_id"]="999"
            elif change=="value":p["value"]["payout_per_100"]["1-2"]=999
            else:r["workflows"]["postrace-evidence.yml"]["runs"]*=2
            x=build(r);self.assertEqual(x["counts"]["quinella_payout"]["observed"],0,change)
            if change!="duplicate":self.assertEqual(x["counts"]["official_result"]["observed"],1)
    def test_conflicting_results_preserve_both(self):
        r=fixture();c=r["postrace_isolated_replay"]["item_chains"]["races"]["1"]["official_result"]
        c["observations"].append({**c["observations"][0],"value_digest":"e"*64})
        x=build(r);p=x["races"]["1"]["official_result"]
        self.assertEqual(p["interpretation"],"CONFLICT");self.assertEqual(len(p["observations"]),2)
        self.assertEqual(x["counts"]["quinella_payout"]["observed"],1)
    def test_incomplete_history_and_unverified_receipt(self):
        r=fixture();r["postrace_isolated_replay"]["history_index_complete"]=False
        x=build(r);self.assertEqual(x["counts"]["official_result"]["observed"],1)
        self.assertEqual(x["counts"]["quinella_payout"]["published_or_explicit_chain"],0)
        r["postrace_isolated_replay"]["history_evidence"]=[]
        self.assertTrue(all(v["observed"]==0 for v in build(r)["counts"].values()))
if __name__=="__main__":unittest.main()
