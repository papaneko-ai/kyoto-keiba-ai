import copy,unittest
from diagnostics.impl85_fixed_progress import *
class ActualRecoveryRiskTests(unittest.TestCase):
    def proof(self):
        return {"kind":"ACTUAL_ORIGINAL_INTERRUPTION_AND_SALVAGE_RECHECK","candidate_run":PROOF_RUN,"candidate_head":PIN,
            "proof_artifact":PROOF_ARTIFACT,"proof_archive_sha256":PROOF_SHA,"report":{
            "schema":"kyoto_e85_actual_interrupted_original_proof.v1","source_run":46233921159,"source_artifact":15299436164,
            "source_head":"3cd78e1ae2cc43869c78a59186c4f41541c3828f","archive_sha256":"fd18ed9b3a9acbd37d5bff60336f484158b59b67d3664878eb870acacc742652",
            "old_reader":"162377d6be654569fbbf05c6669a1d5b4d549852","original_day":"20261129","source_http_requests":0,
            "new_live_coverage_credit":0,"physical_runner_loss_proved":False,
            "cases":[{"mode":mode,"independent_old_reader_verified_races":[12],"raw_sha256":SOURCE_SHA,"original_utc":SOURCE_UTC,
            "original_checkpoint_sha256":CHECKPOINT_SHA,"full_acquisition_certified":False,"unknown_member_excluded":bad}
            for mode,bad in (("interrupted_before_parse",False),("unexpected_member_and_missing_mirror",True))]}}
    def test_specific_evidence_and_wrong_risk(self):
        p=self.proof()
        self.assertTrue(actual_recovery_proof("GAP-07",p));self.assertTrue(actual_recovery_proof("GAP-22",p))
        self.assertFalse(actual_recovery_proof("GAP-08",p))
        p["report"]["cases"][0]["raw_sha256"]="0"*64
        self.assertFalse(actual_recovery_proof("GAP-22",p))
        self.assertTrue(actual_recovery_proof("GAP-07",p))
        p["report"]["cases"][1]["unknown_member_excluded"]=False
        self.assertFalse(actual_recovery_proof("GAP-07",p))
    def test_original_time_and_exact_archive_binding(self):
        for key,val in (("original_utc","2026-12-01T00:00:00Z"),("independent_old_reader_verified_races",[]),
                        ("full_acquisition_certified",True),("original_checkpoint_sha256","f"*64)):
            p=self.proof();p["report"]["cases"][1][key]=val
            self.assertFalse(actual_recovery_proof("GAP-07",p))
        p=self.proof();p["proof_archive_sha256"]="f"*64
        self.assertFalse(actual_recovery_proof("GAP-22",p))
