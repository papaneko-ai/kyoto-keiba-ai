import copy,unittest
from diagnostics.impl89_fixed_progress import *
class E89Fixed(unittest.TestCase):
    def test_missing_or_metadata_only_never_closes(self):
        self.assertFalse(profile_resolution(None))
        self.assertFalse(profile_resolution({"kind":"ACTUAL_151_G04_ORIGINALS_AND_PENDING_RECOVERY","passed":True}))
    def test_exact_roster_and_cutoff_negative(self):
        # Synthetic structural proof only; actual CI uses authenticated artifact.
        rows=[];rid=46205662799;aid,ash=SOURCES[rid]
        for n in range(1,13):
            for h in range(1,14 if n<=7 else 13):
                i=len(rows);rows.append({"race":n,"horse":h,"run_id":rid,"artifact_id":aid,"archive_sha256":ash,
                    "source_sha256":"a"*64,"source_utc":"2026-11-29T01:00:00Z","cutoff_utc":"2026-11-29T06:00:00Z","roster_digest":"b"*64,
                    "history_status":"HISTORY_TABLE_PARSED","prior_finishes":int(i<124),"nonfinish_rows":13 if i==0 else 0,
                    "administrative_events":11 if i==0 else 0,"same_day_or_future_excluded":0,"current_jockey_from_card_present":i!=150,"permanent_id_verified":False})
        self.assertEqual(len(rows),151)
        q={"schema":"kyoto_e89_actual_g04_cutoff_continuity.v1","day":"20261129","p2_run":P2_RUN,"p2_artifact":P2_ART,"p2_dataset_sha256":P2_DATA,
           "races":12,"registered_horses":151,"profile_originals_reopened":151,"prior_finish_horses":124,"no_valid_finish_horses":27,
           "nonfinish_rows":13,"administrative_events":11,"same_day_or_future_excluded":0,"current_jockey_present":150,"permanent_ids_verified":0,
           "selected_source_archives":4,"new_source_http_requests":0,"new_historical_credit":0,"profile_proofs":rows,
           "independent_negative":{"pending_g03_and_g04_recovered":True,"corrupt_profile_only_rejected":True,"false_cutoff_only_rejected":True,"original_restored":True,"unaffected_peer_count":150}}
        p={"kind":"ACTUAL_151_G04_ORIGINALS_AND_PENDING_RECOVERY","collector":PIN,"proof_run":G04_RUN,"proof_artifact":G04_ART,"proof_archive_sha256":G04_ZIP,
           "p2_run":P2_RUN,"p2_artifact":P2_ART,"p2_dataset_sha256":P2_DATA,"report":q}
        self.assertTrue(profile_resolution(p))
        bad=copy.deepcopy(p);bad["report"]["profile_proofs"][0]["source_utc"]="2026-11-29T06:00:00Z"
        self.assertFalse(profile_resolution(bad))
        bad=copy.deepcopy(p);bad["report"]["profile_proofs"][0]["horse"]=2
        self.assertFalse(profile_resolution(bad))
        bad=copy.deepcopy(p);bad["report"]["profile_proofs"][0]["permanent_id_verified"]=True
        self.assertFalse(profile_resolution(bad))
