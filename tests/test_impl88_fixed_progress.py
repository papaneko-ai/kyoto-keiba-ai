import copy,unittest
from diagnostics.impl88_fixed_progress import *
class FixedE88(unittest.TestCase):
    def test_no_unpinned_package(self):
        self.assertTrue(negative_drift())
        with self.assertRaises(ValueError):job_contract({"steps":[{"uses":"actions/setup-python@v5","with":{"python-version":"3.11"}},{"run":"python -m pip install --no-deps beautifulsoup4"}]},BASE)
    def test_exact_install_receipt(self):
        p={"kind":"PINNED_SOURCE_DEPENDENCY_ACTUAL_RUNS","prior_main":PRIOR_HEAD,"negative_drift_rejected":True,
           "source_job_contracts":{f+":"+n:{"python":PYTHON,"packages":v} for f,rows in WORKFLOWS.items() for n,v in rows.items()},
           "historical_installs":{k:{"run_id":rid,"job_id":jid,"python":PYTHON,"packages":v} for k,(rid,jid,_,v) in JOBS.items()},
           "current_installed":{"python":PYTHON,"packages":PDF}}
        self.assertTrue(resolution("GAP-17",p))
        q=copy.deepcopy(p);q["historical_installs"].pop("sp")
        self.assertFalse(resolution("GAP-17",q))
        q=copy.deepcopy(p);q["current_installed"]["packages"]["cryptography"]="46.0.6"
        self.assertFalse(resolution("GAP-17",q))
        self.assertFalse(resolution("GAP-02",p))
    def test_anchor_inventory_not_pass_flag(self):
        p={"schema":"kyoto_e88_actual_sp_anchor_resolution.v1","source_run":SOURCE_RUN,"source_artifact":SOURCE_ARTIFACT,"source_head":SOURCE_HEAD,"archive_sha256":SOURCE_SHA,"source_http_requests":0,"live_new_coverage_credit":0,"simulated_label_failure":True,
           "actual_anchors":[{"race":n,"source_sha256":"a"*64,"original_utc":"2026-11-29T03:00:43Z","exact_token_verified":True,"missing_label_recovered":True,"wrong_race_and_venue_rejected":True} for n in range(1,13)]}
        self.assertTrue(exact_anchors(p))
        p["actual_anchors"][4]["race"]=1
        self.assertFalse(exact_anchors(p))
