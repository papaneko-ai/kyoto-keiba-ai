"""Exact trigger-only delta against approved PR168, without source requests."""
import copy, subprocess, unittest
from datetime import datetime,timedelta,timezone
from pathlib import Path
import yaml
from diagnostics.kyoto_impl30_collector_selection import DEPLOYED_RECEIPT,POSTRACE_RECEIPT,POSTRACE_RUNTIME_RECEIPT,POSTRACE_REFUND_RECEIPT,POSTRACE_SP_INPUT_RECEIPT,POSTRACE_INDEPENDENT_READER_RECEIPT,AUXILIARY_MARKET_BUDGET_RECEIPT,SP_CURRENT_WEIGHT_READER_RECEIPT,POSTRACE_ITEM_READER_RECEIPT,AUXILIARY_MARKET_ITEM_RECOVERY_RECEIPT
POSTRACE_PIN=POSTRACE_REFUND_RECEIPT['source']
POSTRACE_PRODUCER_PIN=POSTRACE_SP_INPUT_RECEIPT['source']
from diagnostics.kyoto_impl30_collector_selection import POSTRACE_INPUT_INDEPENDENCE_RECEIPT
POSTRACE_DAY_REF="${{ inputs.race_day == '20261129' && '"+POSTRACE_INPUT_INDEPENDENCE_RECEIPT["source"]+"' || '"+POSTRACE_PRODUCER_PIN+"' }}"
WORKOUT_PIN="0b66d5941b191af84a3d2f6d3682e00d21b525ad"
WORKOUT_SP_READER="fed005c89fcfa940c479538ee983f211598a6640"
SUNDAY_PIN=DEPLOYED_RECEIPT["override"]
SATURDAY_READER="c289c5ec4e6ad322a7e08acf173da3352ed23dba"
DAY_REF="${{ inputs.race_day == '20261129' && '"+SUNDAY_PIN+"' || '"+SATURDAY_READER+"' }}"
ROOT=Path(__file__).resolve().parents[1]
PREFIX="kyoto-20261128-29-"
BASE="425ba294b939a819038afa446a6158d83e2eef40"
SLOTS={"two-source-production-observer":["15 0 28 11 *","15 1 28 11 *","5 2 28 11 *","50 2 28 11 *","15 0 29 11 *","15 1 29 11 *","10 2 29 11 *","55 2 29 11 *"],"auxiliary-refresh":["30 3 28 11 *","30 4 28 11 *","30 5 28 11 *","30 6 28 11 *","30 3 29 11 *","30 4 29 11 *","30 5 29 11 *","30 6 29 11 *"],"postrace-evidence":["0 10 28 11 *","0 13 28 11 *","0 10 29 11 *","0 13 29 11 *"],"result-handoff":["0 12 28 11 *","0 12 29 11 *"],"workout-source":["30 11 27 11 *","30 22 27 11 *","30 11 28 11 *","30 22 28 11 *"]}
NAMES=tuple(SLOTS)+("cushion-source",)
CONFIRM={"two-source-production-observer":"NOV28-29-OBSERVE-READ-ONLY","auxiliary-refresh":"NOV28-29-AUXILIARY-SOURCE-ONLY","postrace-evidence":"NOV28-29-POSTRACE-SOURCE-ONLY","result-handoff":"NOV28-29-HANDOFF-ONLY","workout-source":"NOV28-29-WORKOUT-SOURCE-ONLY","cushion-source":"NOV28-29-CUSHION-SOURCE-ONLY"}
SOURCE_GROUP="${{ github.event_name == 'workflow_dispatch' && format('kyoto-20261128-29-source-{0}', inputs.race_day == '20261128' && '20261128' || '20261129') || format('kyoto-native-isolated-{0}', github.run_id) }}"
WORKOUT_GROUP="${{ (github.event_name == 'workflow_dispatch' || (github.event_name == 'workflow_run' && github.event.workflow_run.event == 'workflow_dispatch')) && format('kyoto-nov28-29-workout-{0}', (github.event_name == 'workflow_dispatch' && inputs.race_day == '20261128' || github.event_name == 'workflow_run' && startsWith(github.event.workflow_run.created_at, '2026-11-28')) && '20261128' || '20261129') || format('kyoto-native-isolated-{0}', github.run_id) }}"
CUSHION_IF="${{ github.repository == 'papaneko-ai/kyoto-keiba-ai' && github.ref == 'refs/heads/main' && ((github.event_name == 'workflow_dispatch' && inputs.confirmation == 'NOV28-29-CUSHION-SOURCE-ONLY') || (github.event_name == 'workflow_run' && github.event.workflow_run.head_repository.full_name == github.repository && github.event.workflow_run.head_branch == 'main' && (startsWith(github.event.workflow_run.created_at, '2026-11-28') || startsWith(github.event.workflow_run.created_at, '2026-11-29')) && github.event.workflow_run.event == 'workflow_dispatch' && (contains(github.event.workflow_run.created_at, 'T00:') || contains(github.event.workflow_run.created_at, 'T01:') || contains(github.event.workflow_run.created_at, 'T03:')))) }}"
HANDOFF_IF="${{ github.event_name == 'workflow_dispatch' && inputs.confirmation == 'NOV28-29-HANDOFF-ONLY' }}"
def doc(name,base=False):
    p=".github/workflows/"+PREFIX+name+".yml"
    raw=subprocess.check_output(["git","show",BASE+":"+p],cwd=ROOT,text=True) if base else (ROOT/p).read_text()
    return yaml.load(raw,Loader=yaml.BaseLoader)
def diagnostic_crons():
    return [s["cron"] for s in doc("native-scheduler-diagnostic")["on"]["schedule"]]
class Isolation(unittest.TestCase):
    def test_exact_live_workflow_delta(self):
        for n in NAMES:
            with self.subTest(workflow=n):
                original=doc(n,True); expected=copy.deepcopy(original)
                if n in SLOTS:
                    self.assertEqual([s["cron"] for s in expected["on"].pop("schedule")],SLOTS[n])
                if n in ("two-source-production-observer","auxiliary-refresh","postrace-evidence"):
                    expected["concurrency"]["group"]=SOURCE_GROUP
                    for j in expected["jobs"].values():
                        old="github.event_name == 'schedule' || (github.event_name == 'workflow_dispatch' && inputs.confirmation == '"+CONFIRM[n]+"')"
                        self.assertEqual(j["if"].count(old),1)
                        j["if"]=j["if"].replace(old,"(github.event_name == 'workflow_dispatch' && inputs.confirmation == '"+CONFIRM[n]+"')")
                elif n=="result-handoff":
                    expected["jobs"]["authenticated-handoff"]["if"]=HANDOFF_IF
                elif n=="workout-source":
                    expected["concurrency"]["group"]=WORKOUT_GROUP
                    j=expected["jobs"]["source-only"]
                    j["if"]=j["if"].replace("(github.event_name == 'schedule' || (github.event_name == 'workflow_dispatch'","((github.event_name == 'workflow_dispatch'").replace("(github.event.workflow_run.event == 'schedule' || github.event.workflow_run.event == 'workflow_dispatch')","(github.event.workflow_run.event == 'workflow_dispatch')")
                elif n=="cushion-source":
                    expected["jobs"]["cushion-source-only"]["if"]=CUSHION_IF
                    expected["jobs"]["trigger-evidence"]=yaml.load("""  trigger-evidence:
    if: ${{ github.repository == 'papaneko-ai/kyoto-keiba-ai' && github.ref == 'refs/heads/main' }}
    runs-on: ubuntu-latest
    timeout-minutes: 2
    steps:
      - uses: actions/checkout@v4
        with:
          ref: ${{ github.sha }}
          persist-credentials: false
      - name: Preserve exact parent event without source requests
        run: python3 -m diagnostics.kyoto_cushion_trigger_evidence --out trigger_evidence
      - uses: actions/upload-artifact@v4
        with:
          name: kyoto-cushion-trigger-${{ github.run_id }}
          path: trigger_evidence/
          if-no-files-found: error
          retention-days: 90
""",Loader=yaml.BaseLoader)["trigger-evidence"]
                # Separately verified daytime and evening source selections only.
                if n=="two-source-production-observer":
                    expected["jobs"]["select-collector"]["env"]["SUNDAY_OVERRIDE_SHA"]=SUNDAY_PIN
                elif n=="auxiliary-refresh":
                    j=expected["jobs"]["afternoon-auxiliary-source"]
                    rec=AUXILIARY_MARKET_BUDGET_RECEIPT
                    self.assertEqual(rec["parent_source"],SUNDAY_PIN)
                    self.assertEqual(rec["day"],"20261129")
                    self.assertEqual(rec["preflight_run"],46223805727)
                    self.assertNotEqual(rec["source"],SUNDAY_PIN)
                    item=AUXILIARY_MARKET_ITEM_RECOVERY_RECEIPT
                    self.assertEqual(item["previous_source"],rec["source"])
                    self.assertEqual(item["preflight_run"],46229291502)
                    self.assertEqual(item["day"],"20261129")
                    from diagnostics.kyoto_impl30_collector_selection import AUXILIARY_MARKET_PRIMARY_RECEIPT as primary
                    self.assertEqual(primary["previous_source"],item["source"])
                    self.assertEqual(primary["day"],"20261129")
                    self.assertEqual(primary["preflight_run"],46231000152)
                    aux_ref=DAY_REF.replace(SUNDAY_PIN,primary["source"])
                    j["steps"][0]["with"]["ref"]=aux_ref
                    for s in j["steps"]:
                        if 'test "$(git rev-parse HEAD)"' in s.get("run",""):
                            s["run"]=s["run"].replace('test "$(git rev-parse HEAD)" = '+repr(SATURDAY_READER),'test "$(git rev-parse HEAD)" = "'+aux_ref+'"')
                elif n=="result-handoff":
                    expected["jobs"]["authenticated-handoff"]["steps"][0]["with"]["ref"]=DAY_REF
                elif n=="workout-source":
                    j=expected["jobs"]["source-only"]
                    old_pin=j["steps"][0]["with"]["ref"]
                    j["steps"][0]["with"]["ref"]=WORKOUT_PIN
                    j["steps"].insert(1,{"uses":"actions/checkout@v4","id":"sp_reader",
                        "if":"${{ env.KYOTO_TARGET_DAY == '20261129' }}","continue-on-error":"true",
                        "with":{"ref":WORKOUT_SP_READER,"path":"trusted-sp-reader","persist-credentials":"false"}})
                    for step in j["steps"]:
                        if 'test "$(git rev-parse HEAD)"' in step.get("run",""):
                            step["run"]=step["run"].replace(repr(old_pin),repr(WORKOUT_PIN))
                            step["env"]["KYOTO_WORKOUT_SP_READER"]="${{ steps.sp_reader.outcome == 'success' && 'trusted-sp-reader' || '' }}"
                elif n=="postrace-evidence":
                    j=expected["jobs"]["postrace-source-evidence"]
                    old_pin=j["steps"][0]["with"]["ref"]
                    self.assertEqual(POSTRACE_INPUT_INDEPENDENCE_RECEIPT["previous_source"],POSTRACE_PRODUCER_PIN)
                    self.assertEqual(POSTRACE_INPUT_INDEPENDENCE_RECEIPT["day"],"20261129")
                    self.assertEqual(POSTRACE_INPUT_INDEPENDENCE_RECEIPT["preflight_run"],46230543512)
                    j["steps"][0]["with"]["ref"]=POSTRACE_DAY_REF
                    for step in j["steps"]:
                        if 'test "$(git rev-parse HEAD)"' in step.get("run",""):
                            step["run"]=step["run"].replace(repr(old_pin),'"'+POSTRACE_DAY_REF+'"')
                if n in ("two-source-production-observer","result-handoff"):
                    changed=0
                    for j in expected["jobs"].values():
                        for step in j.get("steps",[]):
                            if step.get("uses","").startswith("actions/upload-artifact@") and step.get("with",{}).get("retention-days")=="30":
                                step["with"]["retention-days"]="90"
                                changed+=1
                    self.assertEqual(changed,4 if n=="two-source-production-observer" else 2)
                self.assertEqual(doc(n),expected)
                self.assertNotIn("schedule",doc(n)["on"])
                self.assertEqual(doc(n)["on"]["workflow_dispatch"],original["on"]["workflow_dispatch"])
    def test_independent_closure_reader_matches_verified_refund_source(self):
        path=".github/workflows/kyoto-weekend-closure-review.yml"
        # PR177 approved and independently verified the entire closure workflow.
        # Use its exact immutable text; keep the full-file protection, not a partial check.
        expected=subprocess.check_output(["git","show","cacb274c3918d086bfe4e16b3690ca539716f780:"+path],cwd=ROOT,text=True)
        previous="          ref: '"+POSTRACE_RECEIPT['source']+"'\n          path: trusted-reader"
        rec=POSTRACE_INDEPENDENT_READER_RECEIPT
        self.assertEqual(rec["previous_reader_source"],POSTRACE_PIN)
        self.assertNotEqual(rec["source"],POSTRACE_PRODUCER_PIN)
        ref="${{ env.TARGET_DAY == '20261129' && '"+rec["source"]+"' || '"+POSTRACE_PIN+"' }}"
        updated="          ref: "+ref+"\n          path: trusted-reader"
        self.assertEqual(expected.count(previous),1)
        self.assertIn("ref: '"+POSTRACE_RECEIPT['source']+"'\n          path: fixed-risk-source",expected)
        expected=expected.replace(previous,updated)
        anchor='          cd trusted-reader\n          PYTHONPATH="$PWD" timeout'
        self.assertEqual(expected.count(anchor),1)
        expected=expected.replace(anchor,'          cd trusted-reader\n          test "$(git rev-parse HEAD)" = "'+ref+'"\n          PYTHONPATH="$PWD" timeout')
        # The new module is part of the existing closure workflow's test/run
        # path filter only. All other approved workflow text remains locked.
        path_filter="      - 'diagnostics/kyoto_weekend_closure_review.py'\n"
        self.assertEqual(expected.count(path_filter),2)
        expected=expected.replace(path_filter,path_filter+"      - 'diagnostics/kyoto_day_item_repair_worklist.py'\n")
        # Preserve the immutable 25-risk source across the trusted reader's
        # cwd change. A failed independent checkout must not erase good data.
        cushion_checkout="      - uses: actions/checkout@v4\n        with:\n          ref: '301916719e5bc0e3a8e392368434f952c16c05db'\n          path: trusted-cushion-reader\n          persist-credentials: false\n"
        risk_checkout="      - uses: actions/checkout@v4\n        continue-on-error: true\n        with:\n          ref: '5a16e23d0f2148581dbe0b965d4672b22735602e'\n          path: fixed-risk-source\n          persist-credentials: false\n"
        self.assertEqual(expected.count(cushion_checkout),1)
        expected=expected.replace(cushion_checkout,cushion_checkout+risk_checkout)
        cushion_env="          export KYOTO_CUSHION_READER=\"$GITHUB_WORKSPACE/trusted-cushion-reader\"\n"
        risk_env="          export KYOTO_FIXED_RISK_REGISTER=\"$GITHUB_WORKSPACE/fixed-risk-source/docs/diagnostics/KYOTO_REVERSE_FMEA_GAP_REGISTER_20261116.json\"\n"
        self.assertEqual(expected.count(cushion_env),1)
        expected=expected.replace(cushion_env,cushion_env+risk_env)
        # The day-specific official-report replay is an approved isolated
        # addition. All old collection pins and other text remain protected.
        old_day="(github.event_name == 'push' && '20261128')"
        new_day="(github.event_name == 'push' && (github.ref == 'refs/heads/main' && '20261129' || '20261128'))"
        self.assertEqual(expected.count(old_day),1)
        expected=expected.replace(old_day,new_day)
        old_trigger="  workflow_run:\n    workflows: ['Kyoto Nov28-29 postrace result and payout evidence']"
        new_trigger="  workflow_run:\n    workflows: ['Kyoto Nov28-29 postrace result and payout evidence', 'Kyoto official day report non-sale evidence']"
        self.assertEqual(expected.count(old_trigger),1)
        expected=expected.replace(old_trigger,new_trigger)
        old_date="startsWith(github.event.workflow_run.created_at, '2026-11-28') || startsWith(github.event.workflow_run.created_at, '2026-11-29')"
        new_date="(startsWith(github.event.workflow_run.created_at, '2026-11-28') || startsWith(github.event.workflow_run.created_at, '2026-11-29')) || (github.event.workflow_run.name == 'Kyoto official day report non-sale evidence' && startsWith(github.event.workflow_run.created_at, '2026-11-30'))"
        self.assertEqual(expected.count(old_date),2)
        expected=expected.replace(old_date,new_date)
        old_target="(github.event_name == 'workflow_run' && startsWith(github.event.workflow_run.created_at, '2026-11-29') && '20261129')"
        new_target="(github.event_name == 'workflow_run' && (startsWith(github.event.workflow_run.created_at, '2026-11-29') || startsWith(github.event.workflow_run.created_at, '2026-11-30')) && '20261129')"
        self.assertEqual(expected.count(old_target),1)
        expected=expected.replace(old_target,new_target)
        marker="      - 'diagnostics/kyoto_day_item_repair_worklist.py'\n"
        self.assertEqual(expected.count(marker),2)
        expected=expected.replace(marker,marker+"      - 'diagnostics/kyoto_market_applicability.py'\n      - 'diagnostics/kyoto_official_market_sale_report.py'\n      - 'tests/test_kyoto_market_applicability.py'\n")
        self.assertEqual(expected.count("python -m unittest -v tests.test_kyoto_weekend_closure_review tests.test_kyoto_repair_control tests.test_kyoto_fixed_risk_worklist"),1)
        expected=expected.replace("python -m unittest -v tests.test_kyoto_weekend_closure_review tests.test_kyoto_repair_control tests.test_kyoto_fixed_risk_worklist","python -m unittest -v tests.test_kyoto_weekend_closure_review tests.test_kyoto_repair_control tests.test_kyoto_fixed_risk_worklist tests.test_kyoto_market_applicability")
        self.assertEqual(expected.count("      - name: Save independent metadata before original replay"),1)
        expected=expected.replace("      - name: Save independent metadata before original replay","      - name: Prepare independent official PDF replay without blocking other sources\n        continue-on-error: true\n        run: python -m pip install --no-deps pymupdf==1.26.5\n      - name: Save independent metadata before original replay")
        sp_filter="      - 'diagnostics/kyoto_market_applicability.py'\n"
        self.assertEqual(expected.count(sp_filter),2)
        expected=expected.replace(sp_filter,sp_filter+"      - 'diagnostics/kyoto_sp_weight_union.py'\n      - 'tests/test_kyoto_sp_weight_union.py'\n")
        self.assertEqual(expected.count("tests.test_kyoto_fixed_risk_worklist tests.test_kyoto_market_applicability"),1)
        expected=expected.replace("tests.test_kyoto_fixed_risk_worklist tests.test_kyoto_market_applicability","tests.test_kyoto_fixed_risk_worklist tests.test_kyoto_market_applicability tests.test_kyoto_sp_weight_union")
        weight=SP_CURRENT_WEIGHT_READER_RECEIPT
        self.assertEqual(weight["previous_reader_source"],rec["source"])
        self.assertEqual(weight["source"],"32c4824f6e7c96b2b39f67f01203a1a2988f9308")
        self.assertEqual(weight["preflight_run"],46228036279)
        self.assertEqual(weight["original_replay_run"],46228065299)
        self.assertEqual(expected.count(rec["source"]),2)
        expected=expected.replace(rec["source"],weight["source"])
        post=POSTRACE_ITEM_READER_RECEIPT
        self.assertEqual(post["previous_reader_source"],weight["source"])
        self.assertEqual(post["preflight_run"],46229165420)
        self.assertEqual(post["original_replay_run"],46229366408)
        self.assertEqual(expected.count(weight["source"]),2)
        expected=expected.replace(weight["source"],post["source"])
        # Moisture is an independent read-only historical/day overlay.
        from diagnostics.kyoto_impl30_collector_selection import MOISTURE_ORIGINAL_REVIEW_RECEIPT as moisture
        self.assertEqual(moisture["source"],"6c22a0e5914d43eef21280512a6b5b8f8b9fa743")
        self.assertEqual(moisture["prestart_credit"],0)
        moisture_filter="      - 'diagnostics/kyoto_sp_weight_union.py'\n"
        self.assertEqual(expected.count(moisture_filter),2)
        expected=expected.replace(moisture_filter,moisture_filter+"      - 'diagnostics/kyoto_moisture_day_union.py'\n      - 'tests/test_kyoto_moisture_day_union.py'\n      - '.github/workflows/kyoto-moisture-source.yml'\n")
        expected=expected.replace("tests.test_kyoto_market_applicability tests.test_kyoto_sp_weight_union\n","tests.test_kyoto_market_applicability tests.test_kyoto_sp_weight_union tests.test_kyoto_moisture_day_union\n")
        moisture_checkout="      - uses: actions/checkout@v4\n        if: ${{ env.TARGET_DAY == '20261129' }}\n        continue-on-error: true\n        with:\n          ref: '"+moisture["source"]+"'\n          path: trusted-moisture-reader\n          persist-credentials: false\n"
        self.assertEqual(expected.count(cushion_checkout),1)
        expected=expected.replace(cushion_checkout,cushion_checkout+moisture_checkout)
        self.assertEqual(expected.count(cushion_env),1)
        expected=expected.replace(cushion_env,cushion_env+'          export KYOTO_MOISTURE_READER="$GITHUB_WORKSPACE/trusted-moisture-reader"\n')
        semantic_filter="      - 'diagnostics/kyoto_moisture_day_union.py'\n"
        self.assertEqual(expected.count(semantic_filter),2)
        expected=expected.replace(semantic_filter,semantic_filter+"      - 'diagnostics/kyoto_semantic_data.py'\n      - 'diagnostics/kyoto_semantic_weight_replay.py'\n      - 'tests/test_kyoto_semantic_data.py'\n")
        expected=expected.replace("tests.test_kyoto_moisture_day_union\n","tests.test_kyoto_moisture_day_union tests.test_kyoto_semantic_data\n")
        # Only the two path triggers for the existing shared track overlay are added.
        common_filter="      - 'diagnostics/kyoto_day_item_repair_worklist.py'\n"
        self.assertEqual(expected.count(common_filter),2)
        expected=expected.replace(common_filter,common_filter+"      - 'diagnostics/kyoto_meeting_track_union.py'\n")
        # E46: only the independent read-only reader pins change; all prior
        # source collectors, timing and workflow content are still compared.
        from diagnostics.kyoto_impl30_collector_selection import CURRENT_CONDITION_READER_RECEIPTS as readers
        for day,previous in (("20261128",POSTRACE_PIN),("20261129",post["source"])):
            receipt=readers[day]
            self.assertEqual(receipt["previous_reader"],previous)
            self.assertEqual(receipt["actual_parser_proof_run"],46246836477)
            self.assertEqual(expected.count(previous),2)
            expected=expected.replace(previous,receipt["reader"])
        self.assertEqual((ROOT/path).read_text(),expected)
    def test_native_probe(self):
        d=doc("native-scheduler-diagnostic")
        self.assertEqual(set(d["on"]),{"schedule"})
        expected=[c for seq in SLOTS.values() for c in seq]
        self.assertEqual(diagnostic_crons(),expected)
        self.assertEqual(len(set(expected)),26)
        self.assertNotIn("concurrency",d)
        self.assertEqual(d["permissions"],{})
        self.assertEqual(set(d["jobs"]),{"record-only"})
        j=d["jobs"]["record-only"]
        self.assertEqual(j["timeout-minutes"],"1")
        self.assertEqual(set(j["env"]),{"NOMINAL_CRON"})
        self.assertEqual(len(j["steps"]),1)
        s=j["steps"][0]
        self.assertNotIn("uses",s)
        for forbidden in ("secrets.","GH_TOKEN","curl ","gh ","urllib","requests.","fetch(","checkout","dispatch --"):
            self.assertNotIn(forbidden,s["run"])
        self.assertIn("source_http_requests=0",s["run"])
        self.assertIn("source_success_certified=False",s["run"])
        self.assertNotIn(d["name"]," ".join(str(doc(n)["on"]) for n in NAMES))
    def test_external_slot_map_and_manual_inputs(self):
        # Existing v3 timer plan (#124); plan check, not provider proof.
        actual={}
        for n,crons in SLOTS.items():
            for c in crons:
                m,h,d,mo,_=c.split()
                t=datetime(2026,int(mo),int(d),int(h),int(m),tzinfo=timezone.utc)+timedelta(hours=9,minutes=2)
                actual[t.strftime("%m-%d %H:%M")]=n
        self.assertEqual(len(actual),26)
        expected={}
        for day,morning in ((28,("09:17","10:17","11:07","11:52")),(29,("09:17","10:17","11:12","11:57"))):
            for t in morning:expected[f"11-{day} "+t]="two-source-production-observer"
            for t in ("12:32","13:32","14:32","15:32"):expected[f"11-{day} "+t]="auxiliary-refresh"
            for t in ("19:02","22:02"):expected[f"11-{day} "+t]="postrace-evidence"
            expected[f"11-{day} 21:02"]="result-handoff"
            expected[f"11-{day} 07:32"]="workout-source"
            expected[f"11-{day-1} 20:32"]="workout-source"
        self.assertEqual(actual,expected)
        for n in NAMES:
            inputs=doc(n)["on"]["workflow_dispatch"]["inputs"]
            self.assertEqual(inputs["race_day"]["options"],["20261128","20261129"])
            self.assertEqual(inputs["confirmation"]["required"],"true")
            self.assertIn(CONFIRM[n],inputs["confirmation"]["description"])
    def test_legacy_event_and_lock_isolation(self):
        for n in ("two-source-production-observer","auxiliary-refresh","postrace-evidence"):
            d=doc(n)
            self.assertEqual(d["concurrency"]["group"],SOURCE_GROUP)
            self.assertEqual(d["concurrency"]["queue"],"max")
            self.assertEqual(d["concurrency"]["cancel-in-progress"],"false")
            for j in d["jobs"].values():
                self.assertNotIn("github.event_name == 'schedule'",j["if"])
                self.assertIn("github.event_name == 'workflow_dispatch'",j["if"])
        d=doc("workout-source")
        self.assertEqual(d["concurrency"]["group"],WORKOUT_GROUP)
        for n,j in (("workout-source","source-only"),("cushion-source","cushion-source-only")):
            cond=doc(n)["jobs"][j]["if"]
            self.assertNotIn("github.event_name == 'schedule'",cond)
            self.assertNotIn("github.event.workflow_run.event == 'schedule'",cond)
            self.assertIn("github.event.workflow_run.event == 'workflow_dispatch'",cond)
            self.assertIn("inputs.confirmation",cond)
            self.assertNotIn("conclusion == 'success'",cond)
        self.assertNotIn("github.event_name == 'schedule'",doc("result-handoff")["jobs"]["authenticated-handoff"]["if"])
if __name__=="__main__":unittest.main()
