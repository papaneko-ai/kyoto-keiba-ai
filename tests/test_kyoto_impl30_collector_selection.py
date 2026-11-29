import io,json,unittest
from diagnostics.kyoto_impl30_collector_selection import choose,verify_preflight,PREFLIGHT,choose_deployed,DEPLOYED_RECEIPT,AUXILIARY_MARKET_BUDGET_RECEIPT
A="a"*40;B="b"*40;REPO="papaneko-ai/kyoto-keiba-ai"
class TestSelection(unittest.TestCase):
    def test_saturday_ignores_override(self):
        self.assertEqual(choose("20261128",A,B,lambda x:self.fail("unnecessary API")),(A,"BASELINE"))
    def test_sunday_valid_override(self):
        self.assertEqual(choose("20261129",A,B,lambda x:x==B),(B,"EXACT_PREFLIGHT_VERIFIED_OVERRIDE"))
    def test_unverified_candidate_preserves_opportunity(self):
        self.assertEqual(choose("20261129",A,B,lambda x:False),(A,"OVERRIDE_NOT_VERIFIED_BASELINE_RETAINED"))
    def test_api_error_preserves_opportunity(self):
        def offline(x):raise TimeoutError()
        self.assertEqual(choose("20261129",A,B,offline),(A,"PREFLIGHT_UNAVAILABLE_BASELINE_RETAINED"))
    def test_invalid_override_never_interpolated(self):
        self.assertEqual(choose("20261129",A,"x\nBAD=1",lambda x:self.fail("invalid override checked")),(A,"OVERRIDE_INVALID_BASELINE_RETAINED"))
    def test_bad_baseline_or_day_rejected(self):
        for day,sha in (("20261122",A),("20261129","main")):
            with self.assertRaises(ValueError):choose(day,sha,B,lambda x:True)
    def test_exact_preflight_run_identity(self):
        good={"head_sha":B,"status":"completed","conclusion":"success","event":"push",
              "head_repository":{"full_name":REPO},"path":".github/workflows/"+PREFLIGHT}
        def check(row):
            def fetch(request,timeout):
                self.assertIn("head_sha="+B,request.full_url);self.assertEqual(timeout,8)
                return io.BytesIO(json.dumps({"workflow_runs":[row]}).encode())
            return verify_preflight(B,REPO,"dummy",fetch)
        self.assertTrue(check(good))
        for key,value in (("head_sha",A),("status","in_progress"),("conclusion","failure"),
                          ("event","pull_request"),("head_repository",{"full_name":"other/repo"}),
                          ("path",".github/workflows/old.yml")):
            with self.subTest(key=key):self.assertFalse(check({**good,key:value}))
    def test_deployed_receipt_retains_verified_sunday_on_api_outage(self):
        d=DEPLOYED_RECEIPT
        def offline(x):raise TimeoutError()
        for failure,reason in ((offline,"PREFLIGHT_UNAVAILABLE_EXACT_DEPLOYED_RECEIPT"),
                               (lambda x:False,"PREFLIGHT_INDEX_NOT_CONFIRMED_EXACT_DEPLOYED_RECEIPT")):
            self.assertEqual(choose_deployed(d["day"],d["baseline"],d["override"],failure,repo=d["repo"]),(d["override"],reason))
        self.assertEqual(choose_deployed(d["day"],d["baseline"],d["override"],lambda x:True,repo=d["repo"]),(d["override"],"EXACT_PREFLIGHT_VERIFIED_OVERRIDE"))
    def test_deployed_receipt_does_not_authorize_other_release_or_repo(self):
        d=DEPLOYED_RECEIPT
        for day,base,override,repo in (
            ("20261128",d["baseline"],d["override"],d["repo"]),
            (d["day"],A,d["override"],d["repo"]),
            (d["day"],d["baseline"],B,d["repo"]),
            (d["day"],d["baseline"],d["override"],"other/repo"),
            (d["day"],d["baseline"],"not-a-sha",d["repo"])):
            with self.subTest(day=day,base=base,override=override,repo=repo):
                self.assertEqual(choose_deployed(day,base,override,lambda x:False,repo=repo),choose(day,base,override,lambda x:False))
    def test_production_entry_uses_receipt_and_matches_configured_pins(self):
        import os,tempfile
        from pathlib import Path
        from unittest.mock import patch
        from diagnostics import kyoto_impl30_collector_selection as selector
        d=DEPLOYED_RECEIPT
        wf=(Path(__file__).resolve().parents[1]/".github/workflows/kyoto-20261128-29-two-source-production-observer.yml").read_text()
        self.assertIn("DEFAULT_COLLECTOR_SHA: '"+d["baseline"]+"'",wf)
        self.assertIn("SUNDAY_OVERRIDE_SHA: '"+d["override"]+"'",wf)
        with tempfile.TemporaryDirectory() as td:
            out=Path(td)/"out"
            env={"KYOTO_TARGET_DAY":d["day"],"DEFAULT_COLLECTOR_SHA":d["baseline"],"SUNDAY_OVERRIDE_SHA":d["override"],"GITHUB_REPOSITORY":d["repo"],"GITHUB_OUTPUT":str(out)}
            with patch.dict(os.environ,env),patch.object(selector,"verify_preflight",side_effect=TimeoutError):
                selector.main()
            self.assertEqual(out.read_text().splitlines(),["collector_sha="+d["override"],"selection_reason=PREFLIGHT_UNAVAILABLE_EXACT_DEPLOYED_RECEIPT"])
    def test_emergency_receipt_preserves_legacy_independent_reader_and_exact_pins(self):
        from pathlib import Path
        from diagnostics.kyoto_impl30_collector_selection import IMPL39_DEPLOYED_RECEIPT, IMPL43_ODDS_DEPLOYED_RECEIPT, IMPL43_G05_DEPLOYED_RECEIPT, IMPL43_PHASE_DEPLOYED_RECEIPT, IMPL43_POSITIVE_DEPLOYED_RECEIPT, IMPL43_NO_CASCADE_DEPLOYED_RECEIPT, IMPL43_FIELD_INDEPENDENCE_DEPLOYED_RECEIPT, POSTRACE_SP_INPUT_RECEIPT
        prior=IMPL39_DEPLOYED_RECEIPT
        current=IMPL43_ODDS_DEPLOYED_RECEIPT
        self.assertEqual(prior["override"],"fed005c89fcfa940c479538ee983f211598a6640")
        self.assertEqual(current["parent_override"],prior["override"])
        self.assertEqual(current["override"],"401efc06319228ff3e1964cc9d593b9ff4df506e")
        self.assertEqual(current["preflight_run"],46212279186)
        self.assertEqual(current["original_replay_run"],46212119164)
        self.assertEqual(POSTRACE_SP_INPUT_RECEIPT["validated_sp_parser_source"],prior["override"])
        self.assertEqual(IMPL43_G05_DEPLOYED_RECEIPT["parent_override"],current["override"])
        self.assertEqual(IMPL43_G05_DEPLOYED_RECEIPT["override"],"562c7b3bfc7ccba6fefb8c25f0821149b8314c6c")
        self.assertEqual(IMPL43_G05_DEPLOYED_RECEIPT["preflight_run"],46213786901)
        self.assertEqual(IMPL43_G05_DEPLOYED_RECEIPT["original_replay_run"],46214315313)
        self.assertEqual(IMPL43_PHASE_DEPLOYED_RECEIPT["parent_override"],IMPL43_G05_DEPLOYED_RECEIPT["override"])
        self.assertEqual(IMPL43_PHASE_DEPLOYED_RECEIPT["override"],"4393a29b40fc405645b60813ea310200208f9f93")
        self.assertEqual(IMPL43_PHASE_DEPLOYED_RECEIPT["preflight_run"],46215365436)
        self.assertEqual(IMPL43_PHASE_DEPLOYED_RECEIPT["original_replay_run"],46215397514)
        self.assertEqual(IMPL43_POSITIVE_DEPLOYED_RECEIPT["parent_override"],IMPL43_PHASE_DEPLOYED_RECEIPT["override"])
        self.assertEqual(IMPL43_POSITIVE_DEPLOYED_RECEIPT["override"],"d3272bdbc9043ceb52c1f0a654ba60f996e3ebf3")
        self.assertEqual(IMPL43_POSITIVE_DEPLOYED_RECEIPT["preflight_run"],46215897620)
        self.assertEqual(IMPL43_POSITIVE_DEPLOYED_RECEIPT["original_replay_run"],46215972379)
        self.assertEqual(IMPL43_NO_CASCADE_DEPLOYED_RECEIPT["parent_override"],IMPL43_POSITIVE_DEPLOYED_RECEIPT["override"])
        self.assertEqual(IMPL43_NO_CASCADE_DEPLOYED_RECEIPT["override"],"180ab4242d14b36b16c15981e67c3eef3188f02f")
        self.assertEqual(IMPL43_NO_CASCADE_DEPLOYED_RECEIPT["preflight_run"],46218212393)
        self.assertEqual(IMPL43_NO_CASCADE_DEPLOYED_RECEIPT["reused_original_replay_run"],46215972379)
        self.assertEqual(IMPL43_FIELD_INDEPENDENCE_DEPLOYED_RECEIPT["parent_override"],IMPL43_NO_CASCADE_DEPLOYED_RECEIPT["override"])
        self.assertEqual(IMPL43_FIELD_INDEPENDENCE_DEPLOYED_RECEIPT["override"],"e6a6e209d4bff1d47d91e693c6d80ef920f05304")
        self.assertEqual(IMPL43_FIELD_INDEPENDENCE_DEPLOYED_RECEIPT["preflight_run"],46218547450)
        self.assertEqual(IMPL43_FIELD_INDEPENDENCE_DEPLOYED_RECEIPT["reused_original_replay_run"],46215972379)
        self.assertEqual(DEPLOYED_RECEIPT["parent_override"],IMPL43_FIELD_INDEPENDENCE_DEPLOYED_RECEIPT["override"])
        self.assertEqual(DEPLOYED_RECEIPT["override"],"bf0504b524291915627ab0998218ce2f5a9e2188")
        self.assertEqual(DEPLOYED_RECEIPT["preflight_run"],46219048367)
        self.assertEqual(DEPLOYED_RECEIPT["reused_original_replay_run"],46215972379)
        root=Path(__file__).resolve().parents[1]/".github/workflows"
        aux=AUXILIARY_MARKET_BUDGET_RECEIPT
        self.assertEqual(aux["parent_source"],DEPLOYED_RECEIPT["override"])
        self.assertEqual(aux["source"],"109625542d7ea22887fa65d41fbbff3c22838a76")
        self.assertEqual(aux["preflight_run"],46223805727)
        self.assertEqual(aux["artifact_id"],15294718700)
        from diagnostics.kyoto_impl30_collector_selection import AUXILIARY_MARKET_ITEM_RECOVERY_RECEIPT as item
        self.assertEqual(item["previous_source"],aux["source"])
        self.assertEqual(item["source"],"cd4ebdc588c4c17126c8eeeb8a8fe0a10c77e4ce")
        self.assertEqual(item["preflight_run"],46229291502)
        self.assertEqual(item["day"],"20261129")
        from diagnostics.kyoto_impl30_collector_selection import AUXILIARY_MARKET_PRIMARY_RECEIPT as primary, MOISTURE_ORIGINAL_REVIEW_RECEIPT as moisture
        self.assertEqual(primary["previous_source"],item["source"])
        self.assertEqual(primary["source"],"8303fcd8b90356644a94102c7c56371ce781910b")
        self.assertEqual(primary["day"],"20261129")
        self.assertEqual(primary["preflight_run"],46231000152)
        self.assertEqual(primary["original_replay_run"],46231073533)
        self.assertEqual(primary["authenticated_originals"],11)
        self.assertFalse(primary["performance_advantage_proven"])
        self.assertEqual(primary["new_market_credit"],0)
        self.assertEqual(moisture["original_artifact_sha256"],"d56418405594ff9ca771b26b61abdbfbbeab6b25441929f377bd4913bbf8cf3d")
        for field in ("original_artifact_sha256","replay_artifact_sha256","raw_sha256"):
            self.assertRegex(moisture[field],r"^[0-9a-f]{64}$")
        self.assertEqual(moisture["historical_fields"],4)
        self.assertEqual(moisture["prestart_credit"],0)
        self.assertFalse(moisture["publication_time_verified"])
        for name in ("auxiliary-refresh","result-handoff"):
            content=(root/("kyoto-20261128-29-"+name+".yml")).read_text()
            expected=primary["source"] if name=="auxiliary-refresh" else DEPLOYED_RECEIPT["override"]
            unexpected=DEPLOYED_RECEIPT["override"] if name=="auxiliary-refresh" else primary["source"]
            self.assertIn(expected,content)
            self.assertNotIn(unexpected,content)
            self.assertNotIn(item["source"],content)
            self.assertNotIn(aux["source"],content)
            self.assertNotIn(IMPL43_POSITIVE_DEPLOYED_RECEIPT["override"],content)
            self.assertNotIn(IMPL43_NO_CASCADE_DEPLOYED_RECEIPT["override"],content)
            self.assertNotIn(IMPL43_FIELD_INDEPENDENCE_DEPLOYED_RECEIPT["override"],content)
            self.assertNotIn(IMPL43_PHASE_DEPLOYED_RECEIPT["override"],content)
            self.assertNotIn(IMPL43_G05_DEPLOYED_RECEIPT["override"],content)
            self.assertNotIn(current["override"],content)
            self.assertNotIn(prior["override"],content)
if __name__=="__main__":unittest.main()
