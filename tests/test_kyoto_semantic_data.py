import copy,unittest
from diagnostics.kyoto_semantic_data import weight_semantics,feature_weight_change,nonapplicable,apply_first_starts,summarize,digest,status
from diagnostics.kyoto_semantic_weight_replay import selected_sources
DAY="20261129";UTC="2026-11-29T01:00:00+00:00";START="2026-11-29T02:00:00+00:00"
F="body_weight_change_kg";M="body_weight_kg";H="a"*64
def fixture():
    mass={"family":M,"horse":"1","sha256":H,"utc":UTC,"run_id":"12"}
    c={"counts":{F:{"expected":2,"verified":1,"unknown_denominator_races":0},M:{"expected":2,"verified":2,"unknown_denominator_races":0}},
        "races":[{"race":1,"state":"GAPS","missing":[{"family":F,"horse":"1"}],"bound_evidence":[mass,{"family":F,"horse":"2"}],"weight_not_applicable":[]}],
        "full_acquisition_certified":False,"all_reviewed_cells_present":False}
    r={"races":{"1":{"state":"ROSTER_VERIFIED","start_utc":START,"named_roster_digest":H,"horses":{"1":{F:{"state":"MISSING"}},"2":{}}}}}
    p={"day":DAY,"race":1,"horse":"1","run_id":"12","artifact_id":34,"archive_sha256":"b"*64,"sha256":H,"utc":UTC,"start_utc":START,"named_roster_digest":H,"observed_text":"480kg (初出走)","value_digest":digest(480)}
    return c,r,p
class Semantic(unittest.TestCase):
    def test_separate_acquisition_applicability_and_interpretation_axes(self):
        self.assertEqual(status("ACQUISITION_FAILED")["acquisition"],"NOT_ACQUIRED")
        self.assertEqual(status("PARSE_FAILED")["acquisition"],"ORIGINAL_OBSERVED")
        self.assertEqual(status("PARSE_FAILED")["applicability"],"UNKNOWN")
        self.assertEqual(status("NOT_YET_DUE")["applicability"],"UNKNOWN")
        self.assertEqual(status("NOT_PUBLISHED")["acquisition"],"ORIGINAL_OBSERVED")
        self.assertEqual(status("VERIFIED_NOT_APPLICABLE")["applicability"],"NOT_APPLICABLE")
    def test_zero_first_start_and_unknown_are_distinct(self):
        self.assertEqual(weight_semantics("480kg (0)")["change"],0)
        self.assertEqual(weight_semantics("４８０ｋｇ（＋４）")["change"],4)
        self.assertEqual(weight_semantics("480kg (初出走)")["state"],"FIRST_START")
        self.assertIsNone(weight_semantics("480kg (初出走)")["change"])
        for x in ("","480kg","480kg (--)", "480kg (未発表)","初出走","480kg (初出走) 2"):
            self.assertEqual(weight_semantics(x)["state"],"UNKNOWN")
        self.assertTrue(feature_weight_change("480kg (初出走)")["first_start"])
        self.assertIsNone(feature_weight_change("480kg")["first_start"])
        self.assertFalse(feature_weight_change("480kg (0)")["first_start"])
    def test_numeric_and_fixed_counts_remain_unchanged_and_idempotent(self):
        c,r,p=fixture();original=copy.deepcopy(c)
        out,ledger=apply_first_starts(c,[p],DAY,["12"],r)
        self.assertEqual(c,original);self.assertEqual(out["counts"],c["counts"])
        self.assertEqual(out["races"][0]["missing"],[])
        self.assertEqual(len(ledger["first_start_rows"]),1)
        self.assertFalse(ledger["first_start_rows"][0]["numeric_credit"])
        self.assertEqual(summarize(out)["families"][F],{"fixed_observed_inventory":2,"verified_value_count":1,"not_applicable_verified":1,"applicable_inventory":1,"resolved_count":2,"unresolved_known_inventory":0,"unknown_denominator_races":0})
        self.assertEqual(apply_first_starts(out,[p],DAY,["12"],r)[0],out)
    def test_reject_wrong_identity_time_value_blank_or_conflict(self):
        for k,v in (("day","20261128"),("run_id","99"),("sha256","c"*64),("utc",START),("named_roster_digest","d"*64),("observed_text","480kg"),("value_digest",digest(481)),("archive_sha256","bad"),("artifact_id",0)):
            c,r,p=fixture();p[k]=v
            self.assertEqual(apply_first_starts(c,[p],DAY,["12"],r)[0],c,(k,v))
        c,r,p=fixture()
        self.assertEqual(apply_first_starts(c,[p],DAY,["12"],r,[(1,"1")])[0],c)
        r["races"]["1"]["horses"]["1"][F]["state"]="SAME_TIMESTAMP_CONFLICT"
        self.assertEqual(apply_first_starts(c,[p],DAY,["12"],r)[0],c)
    def test_invalid_first_start_claim_cannot_block_valid_horse(self):
        c,r,p=fixture()
        got,ledger=apply_first_starts(c,[None,{"race":1},p],DAY,["12"],r)
        self.assertEqual(len(ledger["first_start_rows"]),1)
        self.assertEqual(len(ledger["rejected"]),2)
        self.assertEqual(got["counts"],c["counts"])
    def test_common_transaction_independence_for_all_families(self):
        from diagnostics.kyoto_semantic_data import commit_verified_cell
        from diagnostics.kyoto_day_item_repair_worklist import ROUTES,HORSE
        for f in ROUTES:
            # A malformed claim has no mutation; an independent valid claim still commits.
            h="1" if f in HORSE else None
            gap={"family":f,**({"horse":h} if h else {})}
            row={"missing":[gap],"bound_evidence":[]}
            c={"counts":{f:{"expected":1,"verified":0}}}
            proof={**gap,"run_id":"1","utc":UTC,"sha256":H,"value_digest":digest(0)}
            old=copy.deepcopy((c,row))
            self.assertEqual(commit_verified_cell(c,row,f,{**proof,"sha256":"bad"},horse=h),"PROOF_IDENTITY")
            self.assertEqual((c,row),old)
            self.assertEqual(commit_verified_cell(c,row,f,proof,horse=h),"ADDED")
            saved=copy.deepcopy((c,row))
            self.assertEqual(commit_verified_cell(c,row,f,proof,horse=h),"ALREADY_PRESENT")
            self.assertEqual((c,row),saved)
    def test_common_rules_do_not_exempt_other_families(self):
        with self.assertRaises(ValueError):nonapplicable("profile","OFFICIAL_FIRST_START",{"proof":1})
        with self.assertRaises(ValueError):nonapplicable(F,"UNKNOWN",{"proof":1})
        with self.assertRaises(ValueError):nonapplicable(F,"OFFICIAL_FIRST_START",{})
        c,r,p=fixture();c["races"][0]["weight_not_applicable"]=[{"family":F,"horse":"3","reason":"OFFICIAL_PRESTART_CANCELLATION"}]
        out,_=apply_first_starts(c,[p],DAY,["12"],r)
        s=summarize(out)["families"][F]
        self.assertEqual((s["fixed_observed_inventory"],s["not_applicable_verified"],s["applicable_inventory"],s["resolved_count"]),(3,2,1,3))
    def test_source_selection_is_field_specific_and_bounded_to_exact_lane(self):
        c,r,p=fixture()
        md={"two-source-production-observer.yml":{"runs":[{"id":12,"artifacts":{"pc":{"state":"PRESENT","ids":[34]},"sp":{"state":"PRESENT","ids":[35]}}}]}}
        self.assertEqual(list(selected_sources(c,md)),[("12","pc",34)])
        c["races"][0]["bound_evidence"][0]["channel"]="SP"
        self.assertEqual(list(selected_sources(c,md)),[("12","sp",35)])
if __name__=="__main__":unittest.main()
