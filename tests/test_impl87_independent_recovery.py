import json,hashlib,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from diagnostics.kyoto_condition_cutoff_replay import header_start,proofs,attach_cutoffs
from diagnostics.kyoto_meeting_condition_union import combine
from diagnostics.kyoto_g06_sp_bridge import recoverable_pc_gap
from diagnostics.kyoto_final_odds_runtime import open_archive,WORKFLOW,REPO
from diagnostics.kyoto_nov15_encrypted_evidence import encrypt_evidence
from tests.test_kyoto_final_odds_runtime import fixture_api,zipped,KEY,DAY as FINAL_DAY
from tests.test_kyoto_g03_all_races import DAY,meeting,card,PARENT
from diagnostics.kyoto_g03_all_races import links
class E87(unittest.TestCase):
    def test_condition_cutoff_independent_from_bad_roster(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td);m=meeting([1]);url=links(m,PARENT,DAY)[1]
            raw=card(3).replace(b'class="num">2',b'class="num">1')
            (p/"official_meeting.html").write_bytes(m)
            (p/"g03_official_racecard_01.html").write_bytes(raw)
            doc={"schema":"kyoto_g03_all_races.v1","day":DAY,"meeting_url":PARENT,"meeting_sha256":hashlib.sha256(m).hexdigest(),
                "races":{"1":{"state":"SOURCE_OR_PARSE_FAILED","original_file":"official_racecard_01.html","source_url":url,"original_sha256":hashlib.sha256(raw).hexdigest(),"original_bytes":len(raw),"captured_at_utc":"2026-11-21T00:01:00Z"}}}
            (p/"g03_receipt.json").write_text(json.dumps(doc))
            c={"day":DAY,"races":{"1":{"state":"NO_VERIFIED_ROSTER","horses":{},"markets":{}}}}
            got=attach_cutoffs(DAY,c,{(10,"pc"):(p,{"authenticated_originals":True,"artifact_id":20})})
            self.assertEqual(got["races"]["1"]["state"],"NO_VERIFIED_ROSTER")
            self.assertEqual(got["races"]["1"]["condition_start_evidence"]["start_utc"],"2026-11-21T02:05:00+00:00")
            s={"run_id":11,"artifact_id":21,"lane":"moisture","observation":{"day":DAY,"venue":"京都","source_sha256":"a"*64,
               "captured_at_utc":"2026-11-21T00:30:00Z","official_publication_time_verified":False,"prediction_ready":False,
               "observations":[{"measurement_utc":"2026-11-20T23:00:00Z","fields":{"turf_moisture_finish_pct":"9.5"}}]}}
            self.assertEqual(combine(DAY,got,[s])["prestart_counts"]["turf_moisture_finish_pct"],1)
            s["observation"]["captured_at_utc"]="2026-11-21T02:05:00Z"
            self.assertEqual(combine(DAY,got,[s])["prestart_counts"]["turf_moisture_finish_pct"],0)
            (p/"g03_official_racecard_01.html").write_bytes(raw+b"bad")
            self.assertEqual(proofs(p,DAY,10,20),{})
    def test_header_does_not_use_footer_or_wrong_race(self):
        for raw in (card(3,race=2),card(3,venue="東京"),card(3,time="発走 11:05 発走 11:10")):
            with self.assertRaises(ValueError):header_start(raw,DAY,1)
        raw=card(3,time="").replace(b"</html>","<p>発走 11:05</p></html>".encode("cp932"))
        with self.assertRaises(ValueError):header_start(raw,DAY,1)
    def test_observer_whole_gap(self):
        base={"state":"FAILED_CLOSED","error_class":"ObservationRejected","error_code":"official_anchor_parse_rejected","selection_sha256":"a"*64}
        self.assertTrue(recoverable_pc_gap(None,base))
        self.assertFalse(recoverable_pc_gap(None,{**base,"selection_sha256":None}))
        self.assertFalse(recoverable_pc_gap(None,{**base,"error_class":"HTTPError","error_code":"HTTP Error 429"}))
        self.assertTrue(recoverable_pc_gap(None,{**base,"error_class":"HTTPError","error_code":"HTTP Error 503"}))
        self.assertFalse(recoverable_pc_gap(None,{"state":"FAILED_CLOSED","error_class":"URLError"}))
    def test_exact_postrace_archive_fallback(self):
        with tempfile.TemporaryDirectory() as td,patch("diagnostics.kyoto_nov15_encrypted_evidence.DAY",FINAL_DAY):
            p=Path(td);raw=p/"raw";raw.mkdir();(raw/"receipt.json").write_text("{}")
            enc=p/"enc";encrypt_evidence(raw,enc,key_hex=KEY,repo=REPO,run_id=31)
            blob=zipped(enc);get,a=fixture_api(blob);calls=[]
            def api(path):
                calls.append(path)
                if "/artifacts?" in path and "&name=" not in path:return {"total_count":2,"artifacts":[a]}
                return get(path)
            reopened,proof=open_archive(p/"reopen",FINAL_DAY,31,WORKFLOW,KEY,get=api,fetch_zip=lambda _:blob)
            self.assertEqual((reopened/"receipt.json").read_text(),"{}")
            self.assertEqual(proof["artifact_id"],32);self.assertTrue(any("&name=" in p for p in calls))
            def bad(path):
                if "&name=" in path:return {"total_count":1,"artifacts":[{**a,"name":"wrong"}]}
                return api(path)
            with self.assertRaisesRegex(ValueError,"exact_archive_name_mismatch"):
                open_archive(p/"bad",FINAL_DAY,31,WORKFLOW,KEY,get=bad,fetch_zip=lambda _:self.fail("wrong archive"))
    def test_same_time_result_seed_conflict_is_local(self):
        from diagnostics.kyoto_final_odds_runtime import parent_results
        from datetime import datetime,timezone
        stamp="2026-11-29T08:00:00Z"
        runs=[{"id":1,"path":".github/workflows/kyoto-20261128-29-postrace-evidence.yml"},{"id":2,"path":".github/workflows/kyoto-20261128-29-postrace-evidence.yml"}]
        def reopen(path,*a,**kw):
            rid=int(str(path).split("_")[-1])
            return {"r01_result.html":(b"one"+str(rid).encode(),{"captured_at_utc":stamp}),"r02_result.html":(b"two",{"captured_at_utc":stamp})},{},[]
        with tempfile.TemporaryDirectory() as td,patch("diagnostics.kyoto_final_odds_runtime.run_batches",return_value=[runs]),patch("diagnostics.kyoto_final_odds_runtime.open_archive",side_effect=lambda p,*a,**kw:(p,{})),patch("diagnostics.kyoto_final_odds_runtime.reopen_navigation",side_effect=reopen),patch("diagnostics.kyoto_final_odds_runtime.seed_from_result",side_effect=lambda raw,*a:{"seed_sha256":hashlib.sha256(raw).hexdigest()}):
            selected,seeds,errors=parent_results(Path(td),DAY,None,KEY)
        self.assertEqual(set(selected),{2});self.assertEqual(len(seeds),4)
        self.assertIn({"race":1,"state":"SAME_TIMESTAMP_RESULT_SEED_CONFLICT"},errors)
