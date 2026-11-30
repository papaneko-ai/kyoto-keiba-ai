import copy,unittest
from datetime import datetime,timezone
from diagnostics.kyoto_market_applicability import apply,replay_reports,NEG,POS
DAY="20261129"
def fixture():
    rows=[{"race":n,"state":"GAPS","missing":[{"family":"bracket_quinella"},{"family":"paired_market_same_slot"},{"family":"quinella"}],"bound_evidence":[]} for n in range(1,13)]
    coverage={"races":rows,"counts":{f:{"expected":12,"verified":0,"unknown_denominator_races":0} for f in ("bracket_quinella","paired_market_same_slot","quinella")},"full_acquisition_certified":False}
    v={"day":DAY,"capture_state":"ORIGINAL_CAPTURED","original_sha256":{"report.pdf":"a"*64},"pdf_url":"https://www.jra.go.jp/datafile/seiseki/report/2026/observed.pdf","pdf_utc":"2026-11-30T01:00:00+00:00","races":{"9":{"state":NEG,"page":5,"panel":"LEFT"}}}
    evidence={"schema":"kyoto_market_applicability_replay.v1","day":DAY,"index_complete":True,"errors":[],"reports":[{"run_id":1,"artifact_id":2,"archive_sha256":"b"*64,"replayed":v}]}
    return coverage,{"races":{}},evidence
class MarketApplicabilityTests(unittest.TestCase):
    def test_only_official_explicit_non_sale_changes_applicability(self):
        c,raw,p=fixture()
        got,ledger=apply(c,raw,p,DAY)
        self.assertEqual(ledger["non_sale_races"],[9])
        self.assertEqual(got["counts"]["bracket_quinella"]["expected"],11)
        self.assertEqual(got["counts"]["paired_market_same_slot"]["expected"],11)
        self.assertEqual(got["counts"]["quinella"]["expected"],12)
        self.assertEqual(got["gross_counts_before_market_applicability"],c["counts"])
        self.assertEqual(got["races"][8]["missing"],[{"family":"quinella"}])
        self.assertEqual(len(got["races"][8]["market_not_applicable"]),2)
        self.assertFalse(got["full_acquisition_certified"])
        self.assertEqual((got,ledger),apply(c,raw,p,DAY))
        self.assertEqual(c["counts"]["bracket_quinella"]["expected"],12)
    def test_invalid_derived_cell_count_does_not_block_actual_non_sale(self):
        c,raw,p=fixture();c["counts"]["paired_market_same_slot"]["verified"]=12
        got,ledger=apply(c,raw,p,DAY)
        self.assertEqual(got["counts"]["bracket_quinella"]["expected"],11)
        self.assertEqual(got["counts"]["paired_market_same_slot"],c["counts"]["paired_market_same_slot"])
        self.assertEqual(len(ledger["cell_errors"]),1)
        self.assertEqual(got["counts"]["quinella"],c["counts"]["quinella"])
        self.assertFalse(got["all_reviewed_cells_present"])
    def test_missing_link_and_incomplete_archive_never_exempt(self):
        c,raw,p=fixture()
        for state in ("NOT_ESTABLISHED","SOURCE_DISABLED","NO_VERIFIED_LINK"):
            x=copy.deepcopy(p);x["reports"][0]["replayed"]["races"]["9"]["state"]=state
            self.assertEqual(apply(c,raw,x,DAY)[0]["counts"],c["counts"])
        for field,value in (("index_complete",False),("errors",[{"run_id":3}])):
            x={**p,field:value}
            self.assertEqual(apply(c,raw,x,DAY)[0]["counts"],c["counts"])
    def test_positive_conflict_preserves_denominator(self):
        c,raw,p=fixture()
        x=copy.deepcopy(p["reports"][0]);x["run_id"]=3;x["replayed"]["races"]["9"]["state"]=POS
        p["reports"].append(x)
        got,ledger=apply(c,raw,p,DAY)
        self.assertEqual(ledger["conflict_races"],[9]);self.assertEqual(got["counts"],c["counts"])
        p["reports"].pop()
        for row in ({"markets":{"bracket_quinella":{"state":"SOURCE_VERIFIED"}}},{"postrace":{"state":"DUAL_PAGE_OFFICIAL_PUBLISHED_PAYOUT"}}):
            got,ledger=apply(c,{"races":{"9":row}},p,DAY)
            self.assertEqual(ledger["conflict_races"],[9]);self.assertEqual(got["counts"],c["counts"])
    def test_independent_positive_bracket_payout_vetoes_false_non_sale(self):
        c,raw,p=fixture()
        items={"schema":"kyoto_postrace_item_chains.v1","day":DAY,"races":{"9":{"bracket_quinella_payout":{"observations":[{"state":"OFFICIAL_PUBLISHED","value":{"payout_per_100":{"1-2":300}}}]}}}}
        got,ledger=apply(c,raw,p,DAY,postrace_items=items)
        self.assertEqual(got["counts"],c["counts"])
        self.assertEqual(ledger["conflict_races"],[9])
        self.assertFalse(ledger["denominator_changed"])
        items["day"]="20261128"
        self.assertEqual(apply(c,raw,p,DAY,postrace_items=items)[1]["non_sale_races"],[9])
    def test_not_due_does_not_query(self):
        def denied(*a,**kw):raise AssertionError("unexpected_network")
        result=replay_reports(DAY,datetime(2026,11,29,5,tzinfo=timezone.utc),"unused",get=denied,download=denied)
        self.assertEqual(result["state"],"NOT_DUE")
if __name__=="__main__":unittest.main()

class ReportIndexContinuity(unittest.TestCase):
    def test_pr_test_run_is_not_a_source_failure(self):
        rows=[{"id":1,"event":"pull_request","head_branch":"candidate","head_repository":{"full_name":"papaneko-ai/kyoto-keiba-ai"}}]
        out=replay_reports(DAY,datetime(2026,11,30,5,tzinfo=timezone.utc),"unused",get=lambda p:{"total_count":1,"workflow_runs":rows})
        self.assertTrue(out["index_complete"]);self.assertEqual(out["errors"],[]);self.assertEqual(out["state"],"REPLAY_COMPLETE")
    def test_unrelated_manual_target_does_not_block(self):
        row={"id":2,"event":"workflow_dispatch","head_branch":"main","head_repository":{"full_name":"papaneko-ai/kyoto-keiba-ai"},"path":".github/workflows/kyoto-official-market-sale-report.yml","display_title":"kyoto-market-sale-report:20261128","status":"completed"}
        calls=[]
        def get(p):
            calls.append(p)
            return {"total_count":1,"workflow_runs":[row]}
        out=replay_reports(DAY,datetime(2026,11,30,5,tzinfo=timezone.utc),"unused",get=get)
        self.assertTrue(out["index_complete"]);self.assertEqual(out["errors"],[]);self.assertEqual(len(calls),1)
    def test_bad_source_identity_not_silently_certified(self):
        row={"id":2,"event":"workflow_dispatch","head_branch":"wrong"}
        out=replay_reports(DAY,datetime(2026,11,30,5,tzinfo=timezone.utc),"unused",get=lambda p:{"total_count":1,"workflow_runs":[row]})
        self.assertFalse(out["index_complete"]);self.assertEqual(out["errors"][0]["stage"],"RUN_IDENTITY")
