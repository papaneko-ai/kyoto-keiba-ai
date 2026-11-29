"""Original-bound independent result/payout entry and useful signed policy recovery."""
import json,tempfile,unittest
from pathlib import Path
from hashlib import sha256
from diagnostics.kyoto_impl30_postrace_day import collect_day
from diagnostics.kyoto_impl30_postrace_replay import reopen_navigation,saved_observations
from diagnostics.kyoto_impl30_postrace_runtime import retain_role_seeds
from diagnostics.kyoto_nov15_encrypted_evidence import encrypt_evidence,decrypt_evidence
from diagnostics.kyoto_impl30_nextday_adaptation import recover_signed_history
from tests.test_kyoto_impl30_postrace_day import a,h,S,H,RESULT_MENU,PAYOUT_MENU,MEETING,result,DAY,STAMP,ROSTER
from tests.test_kyoto_impl30_nextday_adaptation import MeetingIndependentAdaptation,sign,REPO,KEY,SHA
class IndependentRepair(unittest.TestCase):
    def test_complementary_roles_acquire_and_replay_with_no_extra_requests(self):
        result_seed=h(a(S,'pw01sli00/AF','レース結果'))
        payout_seed=h(a(H,'pw01hli00/03','払戻金'))
        roles={}
        retain_role_seeds(roles,result_seed,'https://jra.jp')
        retain_role_seeds(roles,payout_seed,'https://www.jra.go.jp',prefer=True)
        self.assertEqual(set(roles),{'results','payout'})
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)/'raw';calls=[]
            def fetch(method,url,token):
                calls.append((url,token))
                if token=='pw01sli00/AF':raw=RESULT_MENU
                elif token=='pw01hli00/03':raw=PAYOUT_MENU
                elif 'srl' in token:raw=MEETING
                elif 'hde' in token:raw=h('払戻金一覧')
                else:raw=result(int(token[-13:-11]))
                return dict(raw=raw,captured_at_utc=STAMP,requested_url=url,method=method,observed_action_token=token)
            out=collect_day(root,day=DAY,seed_raw=result_seed,seed_sha256=sha256(result_seed).hexdigest(),
                registered={r:ROSTER for r in range(1,13)},fetch=fetch,clock=lambda:STAMP,
                not_before_utc='2026-11-28T10:00:00Z',family_seeds=roles)
            (root/'postrace_seed.html').write_bytes(result_seed)
            self.assertEqual(len(calls),16)
            self.assertTrue(calls[0][0].startswith('https://jra.jp/'))
            self.assertTrue(calls[2][0].startswith('https://www.jra.go.jp/'))
            self.assertEqual(out['raw_result_races'],12);self.assertTrue(out['raw_payout_meeting_saved'])
            sealed=Path(d)/'sealed';restored=Path(d)/'restored'
            encrypt_evidence(root,sealed,key_hex=KEY,repo=REPO,run_id='101',day=DAY)
            decrypt_evidence(sealed,restored,key_hex=KEY,repo=REPO,run_id='101',day=DAY)
            pages,_,missing=reopen_navigation(restored,DAY)
            self.assertEqual(len(pages),16);self.assertEqual(missing,[])
            self.assertEqual(pages['payout_menu.html'][1]['source_url'],'https://www.jra.go.jp/JRADB/accessH.html')
            (restored/'postrace_payout_seed.html').write_bytes(payout_seed+b'x')
            with self.assertRaises(ValueError):reopen_navigation(restored,DAY)
            pages,_,_=reopen_navigation(restored,DAY,only_results=True)
            self.assertEqual(len(pages),14)
    def test_ambiguous_role_never_erases_independent_role(self):
        roles={}
        retain_role_seeds(roles,h(a(S,'pw01sli00/AF','レース結果')+a(S,'pw01sli00/AG','レース結果')+a(H,'pw01hli00/03','払戻金')),'https://jra.jp')
        self.assertEqual(set(roles),{'payout'})
    def test_available_signed_handoff_applied_before_inventory_scan(self):
        target='20270104';source='20261129';report=MeetingIndependentAdaptation.report(source,target,paired=2);doc=sign(report)
        calls=[]
        def api(path):
            calls.append(path)
            if 'page=2' in path:raise AssertionError('unnecessary history scan')
            if '/artifacts?' in path:
                return {'total_count':20000,'artifacts':[{'id':1,'name':'kyoto-handoff-101-'+source,'expired':False,'workflow_run':{'id':101}}]+[{'name':'other'}]*99}
            return {'id':101,'head_repository':{'full_name':REPO},'head_branch':'main','status':'completed',
                    'event':'workflow_dispatch','head_sha':SHA,'path':'.github/workflows/kyoto-meeting-handoff.yml'}
        def download(rid,name,tmp):
            root=Path(tmp);(root/'report.json').write_text(json.dumps(report));(root/'nextday_policy.json').write_text(json.dumps(doc))
        got=recover_signed_history(target,repo=REPO,collector_sha=SHA,key=KEY,api=api,download=download,deadline=118,monotonic=lambda:100)
        self.assertEqual(got,('MARKET_OR_ROSTER_RECOVERY','AUTHENTICATED_MEETING_HANDOFF_101'))
        self.assertEqual(len(calls),3)
        self.assertIn('/actions/workflows/kyoto-meeting-handoff.yml/runs?',calls[0])
        self.assertFalse(any('page=2' in s for s in calls))
