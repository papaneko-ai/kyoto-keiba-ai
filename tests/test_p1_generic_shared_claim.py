import tempfile,unittest
from pathlib import Path
from diagnostics.kyoto_shared_capture_reservation import key,valid_claim_key,ReservationError
from diagnostics.kyoto_weekend_remote_claim_runtime import active_claims_for_weekend
from diagnostics.kyoto_impl23_claim_preflight import check
from diagnostics.kyoto_turso_capture_claims import TursoCaptureClaims
from tests.test_kyoto_turso_capture_claims import FakeRemote,TOKEN,URL
from tests.test_kyoto_g06_claim_execution import Tests as BatchTests
from tests.test_kyoto_impl23_production_claim_activation import environment
REPO="papaneko-ai/kyoto-keiba-ai"
DAY="20270104"
def env(slot="utc-0015"):
    return {**environment(),"GITHUB_EVENT_NAME":"workflow_dispatch","GITHUB_REPOSITORY":REPO,"GITHUB_REF":"refs/heads/main",
        "GITHUB_WORKFLOW_REF":REPO+"/.github/workflows/kyoto-meeting-source.yml@refs/heads/main",
        "GITHUB_JOB":"pc","GITHUB_RUN_ATTEMPT":"1","KYOTO_TARGET_DAY":DAY,"KYOTO_SLOT_ID":slot,
        "KYOTO_SHARED_CLAIM_APPROVED_PRODUCTION_HOST":"kyoto-ai-test-fixture.turso.io","KYOTO_SHARED_CLAIM_TURSO_URL":URL,
        "KYOTO_SHARED_CLAIM_TURSO_TOKEN":TOKEN}
class Generic(unittest.TestCase):
    def test_existing_schema_new_day_and_distinct_slots(self):
        with tempfile.TemporaryDirectory() as root:
            transport=FakeRemote(Path(root)/"remote.sqlite")
            db=TursoCaptureClaims(url=URL,token=TOKEN,transport=transport);db.prepare_schema()
            for slot in ("utc-0015","utc-0115","utc-0210","utc-0255","precore-utc-2330"):
                e=env(slot);ctx=active_claims_for_weekend(DAY,environ=e,transport=transport,now_epoch=10000)
                self.assertTrue(ctx["enabled"]);self.assertEqual(ctx["claim_slot"],slot)
                self.assertTrue(check(DAY,environ=e,transport=transport,now_epoch=10000)["remote_schema_verified"])
                k=key(day=DAY,slot=slot,race=1,channel="PC",market="racecard")
                self.assertTrue(valid_claim_key(k))
                x=db.claim(claim_key=k,owner="worker_one",now_epoch=10000)
                self.assertTrue(x["must_fetch"])
                self.assertFalse(db.claim(claim_key=k,owner="worker_two",now_epoch=10000)["must_fetch"])
                self.assertTrue(db.abandon(claim_key=k,owner="worker_one",generation=x["generation"],now_epoch=10001)["released"])
                self.assertTrue(db.claim(claim_key=k,owner="worker_two",now_epoch=10001)["must_fetch"])
            self.assertFalse(valid_claim_key("v2:20270230:utc-0015:01:PC:racecard"))
            self.assertFalse(valid_claim_key("v2:20270104:manual:01:PC:racecard"))
            self.assertNotEqual(key(day="20261121",slot=0,race=1,channel="PC",market="racecard"),key(day="20261121",slot="utc-0015",race=1,channel="PC",market="racecard"))
    def test_manual_or_untrusted_scope_cannot_activate(self):
        for changes in ({"KYOTO_SLOT_ID":"manual"},{"GITHUB_REF":"refs/heads/test"},{"GITHUB_WORKFLOW_REF":"other"},{"GITHUB_JOB":"sp"},{"KYOTO_TARGET_DAY":"20270105"}):
            self.assertFalse(active_claims_for_weekend(DAY,environ={**env(),**changes})["enabled"])
        with self.assertRaises(ReservationError):active_claims_for_weekend(DAY,environ={**env(),"KYOTO_SHARED_CLAIM_PRODUCTION_APPROVED":"NO"})
        self.assertFalse(active_claims_for_weekend(DAY,environ={**env(),"KYOTO_SHARED_CLAIM_ACTIVATE":"NO"})["enabled"])
    def test_run_attempt_owner_distinct(self):
        x=active_claims_for_weekend(DAY,environ=env())
        y=active_claims_for_weekend(DAY,environ={**env(),"GITHUB_RUN_ATTEMPT":"2"})
        self.assertNotEqual(x["claim_owner"],y["claim_owner"])
class Batch(BatchTests):
    def test_generic_local_success_does_not_make_durable_done(self):
        first=self.execute_batch("generic_first",slot="utc-0015")
        self.assertEqual(first["verified_dual_market_races"],1)
        self.assertEqual(first["records"][10]["claim_commit_state"],"LOCAL_CAPTURE_SAVED_LEASE_RELEASED_NO_DURABLE_REUSE")
        second=self.execute_batch("generic_retry_after_lost_archive",slot="utc-0015",owner="streamlit_node_2")
        self.assertEqual(second["verified_dual_market_races"],1)
        self.assertEqual(self.calls,[11,11])
