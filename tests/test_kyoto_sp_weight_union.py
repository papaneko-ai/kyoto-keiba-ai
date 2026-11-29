import copy,unittest
from diagnostics.kyoto_sp_weight_union import apply_sp_weights
DAY="20261129";NOW="2026-11-29T00:20:00+00:00";START="2026-11-29T01:00:00+00:00"
def fixture():
    fs=("body_weight_kg","body_weight_change_kg")
    checked={"races":[{"race":1,"state":"GAPS","missing":[{"family":f,"horse":h} for f in fs for h in ("1","2")],"bound_evidence":[]}],
        "counts":{f:{"expected":2,"verified":0,"unknown_denominator_races":0} for f in fs},"full_acquisition_certified":False}
    source={"races":{"1":{"state":"ROSTER_VERIFIED","roster_digest":"a"*64,"named_roster_digest":"b"*64,"start_utc":START,"horses":{"1":{},"2":{}}}}}
    p={"sha256":"c"*64,"utc":NOW,"value_digest":"d"*64,"channel":"SP","source_kind":"INDEPENDENT_SP_PRESTART_WEIGHT"}
    slot={"day":DAY,"run_id":"10","sp_card_weight_observations":{"1":{"roster_digest":"a"*64,"named_roster_digest":"b"*64,"start_utc":START,"numbers":[1,2],"card_sha256":"c"*64,"card_utc":NOW,"fields":{"1":{"body_weight_kg":p}}}}}
    return checked,source,slot
class WeightUnionTests(unittest.TestCase):
    def test_missing_cells_only_and_idempotent_replay(self):
        c,b,s=fixture();got,ledger=apply_sp_weights(c,b,[s],{10},DAY)
        self.assertEqual(ledger["added_by_field"],{"body_weight_kg":1,"body_weight_change_kg":0})
        self.assertEqual(got["counts"]["body_weight_kg"]["verified"],1)
        self.assertEqual(len(got["races"][0]["missing"]),3)
        self.assertFalse(got["full_acquisition_certified"])
        self.assertEqual(apply_sp_weights(c,b,[s],{10},DAY),(got,ledger))
        self.assertEqual(c["counts"]["body_weight_kg"]["verified"],0)
    def test_wrong_roster_day_cutoff_hash_run_never_credit(self):
        c,b,s=fixture()
        for key,value in (("named_roster_digest","e"*64),("card_sha256","f"*64),("card_utc",START),("numbers",[2,1]),("start_utc",NOW)):
            bad=copy.deepcopy(s);bad["sp_card_weight_observations"]["1"][key]=value
            self.assertEqual(apply_sp_weights(c,b,[bad],{10},DAY)[0]["counts"],c["counts"])
        self.assertEqual(apply_sp_weights(c,b,[s],{11},DAY)[0]["counts"],c["counts"])
        self.assertEqual(apply_sp_weights(c,b,[{**s,"day":"20261128"}],{10},DAY)[0]["counts"],c["counts"])
    def test_same_time_conflict_not_certified(self):
        c,b,s=fixture();bad=copy.deepcopy(s);bad["run_id"]="11";bad["sp_card_weight_observations"]["1"]["fields"]["1"]["body_weight_kg"]["value_digest"]="e"*64
        got,ledger=apply_sp_weights(c,b,[s,bad],{10,11},DAY)
        self.assertEqual(got["counts"],c["counts"]);self.assertEqual(len(ledger["conflicts"]),1)
    def test_existing_pc_proof_preserved_or_conflict(self):
        c,b,s=fixture();f="body_weight_kg";prev={"sha256":"f"*64,"utc":NOW,"run_id":"9","value_digest":"d"*64,"state":"SOURCE_VERIFIED"}
        b["races"]["1"]["horses"]["1"][f]=prev
        c["races"][0]["bound_evidence"]=[{"family":f,"horse":"1",**prev}];c["races"][0]["missing"].remove({"family":f,"horse":"1"});c["counts"][f]["verified"]=1
        got,ledger=apply_sp_weights(c,b,[s],{10},DAY)
        self.assertEqual(got["races"][0]["bound_evidence"],c["races"][0]["bound_evidence"])
        self.assertEqual(ledger["added_by_field"][f],0)
        prev["value_digest"]="e"*64
        got,ledger=apply_sp_weights(c,b,[s],{10},DAY)
        self.assertEqual(got["counts"][f]["verified"],0);self.assertEqual(len(ledger["conflicts"]),1)
if __name__=="__main__":unittest.main()
