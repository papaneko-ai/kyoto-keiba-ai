import json,shutil,tempfile,unittest
from pathlib import Path
from datetime import datetime,timezone
from unittest.mock import patch,Mock,MagicMock
from urllib.error import HTTPError
from diagnostics.kyoto_impl30_postrace_runtime import recover_inputs,official_fetcher,auxiliary_inputs,saved_seed_origin,seed_evidence
from diagnostics.kyoto_impl30_postrace_day import collect_day
from diagnostics.kyoto_nov15_encrypted_evidence import encrypt_evidence,decrypt_evidence
import diagnostics.kyoto_nov15_encrypted_evidence as crypto
from diagnostics.kyoto_g03_all_races import acquire_all
from tests.test_kyoto_g03_all_races import meeting,source_race,PARENT,card
from tests.test_kyoto_impl30_postrace_day import SEED,RESULT_MENU,PAYOUT_MENU,MEETING,result,h
from hashlib import sha256
DAY='20261128';STAMP='2026-11-28T12:00:00Z';KEY='a'*64;REPO='papaneko-ai/kyoto-keiba-ai'
def inputs(root,day,parent=PARENT):
    root.mkdir();raw=root/'g03';saved=root/'saved';saved.mkdir()
    def fetch(url):
        return card(count=3,race=source_race(url),day=day).replace(b'</html>',SEED.replace(b'<html>',b''))
    report=acquire_all(day=day,root=raw,meeting_raw=meeting().replace(b'20261121',day.encode()),
        meeting_url=parent,fetch=fetch,captured_at_utc=lambda:day[:4]+'-'+day[4:6]+'-'+day[6:]+'T00:00:00Z',allowed=True)
    assert report['complete'], report
    for f in raw.iterdir():f.rename(saved/('g03_'+f.name))
    shutil.copyfile(saved/'g03_official_meeting.html',saved/'official_meeting.html')
    (saved/'g03_receipt.json').write_text(json.dumps(report))
    (saved/'receipt.json').write_text(json.dumps({'day':day}))
    return saved
class RuntimeTests(unittest.TestCase):
    def test_local_home_failure_recovers_canonical_saved_seed_without_extra_get(self):
        from diagnostics.kyoto_impl30_postrace_runtime import select_capture_seed
        from diagnostics.kyoto_nov29_public_forms import PC_HOME
        from urllib.error import URLError
        day='20261129'
        evidence=seed_evidence(SEED,'https://www.jra.go.jp/JRADB/accessD.html','101',1)
        self.assertIsNotNone(evidence)
        for exc in (TimeoutError(),URLError(TimeoutError()),HTTPError(PC_HOME,503,'temporary',{},None)):
            with self.subTest(exc=type(exc).__name__):
                proof={'saved_seed':evidence}
                fetch=Mock(side_effect=exc)
                self.assertEqual(select_capture_seed(day,SEED,proof,fetch),(SEED,'https://www.jra.go.jp'))
                fetch.assert_called_once_with('GET',PC_HOME,None)
                self.assertTrue(proof['public_seed_failure']['fallback_used'])
                self.assertEqual(proof['public_seed_failure']['selected_seed_sha256'],sha256(SEED).hexdigest())
                self.assertNotIn('public_seed',proof)
        fresh={'raw':SEED,'captured_at_utc':'2026-11-29T10:02:00Z','requested_url':PC_HOME,'method':'GET'}
        proof={'saved_seed':evidence}
        self.assertEqual(select_capture_seed(day,SEED,proof,Mock(return_value=fresh)),(SEED,'https://www.jra.go.jp'))
        self.assertEqual(proof['public_seed']['sha256'],sha256(SEED).hexdigest())

    def test_home_fallback_does_not_bypass_refusal_retry_after_or_invalid_seed(self):
        from diagnostics.kyoto_impl30_postrace_runtime import select_capture_seed
        from diagnostics.kyoto_nov29_public_forms import PC_HOME
        canonical=seed_evidence(SEED,'https://www.jra.go.jp/JRADB/accessD.html','101',1)
        legacy=seed_evidence(SEED,'https://jra.jp/JRADB/accessD.html','101',1)
        cases=[(SEED,canonical,HTTPError(PC_HOME,c,'refused',{},None)) for c in (301,401,403,404,429)]
        cases.extend([(SEED,canonical,HTTPError(PC_HOME,503,'wait',{'Retry-After':'60'},None)),
                      (SEED,legacy,TimeoutError()),(SEED+b'x',canonical,TimeoutError()),
                      (None,None,TimeoutError()),(SEED,canonical,ValueError('redirect_forbidden'))])
        for seed,evidence,exc in cases:
            with self.subTest(exc=type(exc).__name__,seed=bool(seed)):
                fetch=Mock(side_effect=exc);proof={'saved_seed':evidence}
                with self.assertRaises(type(exc)):
                    select_capture_seed('20261129',seed,proof,fetch)
                fetch.assert_called_once_with('GET',PC_HOME,None)
                self.assertFalse(proof.get('public_seed_failure',{}).get('fallback_used',False))

    def test_optional_input_recovery_failure_and_collection_failure_keep_archive(self):
        import os
        from diagnostics.kyoto_impl30_postrace_runtime import main
        from diagnostics.kyoto_nov29_public_forms import PC_HOME
        import diagnostics.kyoto_impl30_postrace_runtime as runtime
        day='20261129';stamp=datetime(2026,11,29,10,2,tzinfo=timezone.utc)
        response={'raw':SEED,'captured_at_utc':stamp.isoformat(),'requested_url':PC_HOME,'method':'GET'}
        def interrupted(root,**kw):
            self.assertEqual(kw['registered'],{n:None for n in range(1,13)})
            self.assertEqual(kw['seed_raw'],SEED)
            root.mkdir()
            (root/'r01_result.html').write_bytes(b'source original before interruption')
            raise RuntimeError('injected collector interruption')
        env={'GITHUB_REPOSITORY':REPO,'GITHUB_RUN_ID':'123','ARCHIVE_KEY':KEY,'KYOTO_TARGET_DAY':day,
             'KYOTO_POSTRACE_HTTP_APPROVED':'YES','GITHUB_EVENT_NAME':'workflow_dispatch'}
        with tempfile.TemporaryDirectory() as d:
            out=Path(d)/'sealed';restored=Path(d)/'restored'
            fetch=Mock(return_value=response)
            with patch.dict(os.environ,env),patch('sys.argv',['postrace','--day',day,'--out',str(out)]),patch.object(crypto,'DAY',day),patch.object(runtime,'datetime') as dt,patch.object(runtime,'recover_inputs',side_effect=RuntimeError('archive lookup failed')),patch.object(runtime,'official_fetcher',return_value=fetch),patch.object(runtime,'recover_prior_navigation',return_value=([],{},{})),patch.object(runtime,'collect_day',side_effect=interrupted):
                dt.now.return_value=stamp;dt.fromisoformat.side_effect=datetime.fromisoformat
                main()
                decrypt_evidence(out,restored,key_hex=KEY,repo=REPO,run_id='123')
            fetch.assert_called_once_with('GET',PC_HOME,None)
            self.assertEqual((restored/'r01_result.html').read_bytes(),b'source original before interruption')
            self.assertEqual((restored/'postrace_seed.html').read_bytes(),SEED)
            proof=json.loads((restored/'postrace_input_proof.json').read_text())
            self.assertEqual(proof['input_recovery_failure'],'RuntimeError')
            self.assertEqual(proof['public_seed']['sha256'],sha256(SEED).hexdigest())
            self.assertFalse(proof['settlement_authorized'])
            self.assertEqual(json.loads((restored/'receipt.json').read_text())['state'],'POSTRACE_INCOMPLETE')

    def test_authenticated_seed_recovery_and_wrong_archive_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);saved=inputs(root/'fixture',DAY);cipher=root/'cipher'
            with patch.object(crypto,'DAY',DAY):
                encrypt_evidence(saved,cipher,key_hex=KEY,repo=REPO,run_id='101')
                run={'id':101,'name':'Kyoto Nov28-29 independent encrypted original collection','created_at':'2026-11-28T00:15:00Z','status':'completed','event':'schedule'}
                def api(endpoint):
                    if '/runs?' in endpoint:return {'total_count':1,'workflow_runs':[run]}
                    return {'total_count':1,'artifacts':[{'name':'kyoto-pc-101-20261128','expired':False}]}
                def download(rid,name,target,repo):
                    for f in cipher.iterdir():shutil.copyfile(f,target/f.name)
                with patch('diagnostics.kyoto_impl30_postrace_runtime._gh',side_effect=api),patch('diagnostics.kyoto_impl30_postrace_runtime._download',side_effect=download):
                    roster,starts,seed,proof=recover_inputs(DAY,REPO,KEY)
                    self.assertEqual(len(starts),12);self.assertEqual(len(roster[1]),3)
                    self.assertEqual(proof['sources']['1']['run_id'],101)
                    self.assertIn(b'doAction',seed)
                    self.assertEqual(saved_seed_origin(seed,proof),'https://jra.jp')
                    roster2,starts2,seed2,proof2=recover_inputs(DAY,REPO,KEY,include_coverage=True)
                    self.assertEqual((roster,starts,seed),(roster2,starts2,seed2))
                    self.assertEqual(proof2["day_source_coverage"]["totals"]["racecards"],12)
                    self.assertEqual(proof2["day_source_coverage"]["totals"]["registered_horses_known"],36)
                    self.assertEqual(proof2["day_source_coverage"]["authenticated_pc_slots"],1)
                    self.assertFalse(proof2["day_source_coverage"]["full_data_acquisition_certified"])
                    with patch("diagnostics.kyoto_impl30_day_coverage.combine",side_effect=ValueError("diagnostic unavailable")):
                        rr,ss,seed3,proof3=recover_inputs(DAY,REPO,KEY,include_coverage=True)
                    self.assertEqual((rr,ss,seed3),(roster,starts,seed))
                    self.assertEqual(proof3["day_source_coverage_error"],"ValueError")
                    with patch('diagnostics.kyoto_impl30_postrace_runtime.auxiliary_inputs',return_value=({},None,{})):
                        with self.assertRaisesRegex(ValueError,'no_verified'):recover_inputs(DAY,REPO,'b'*64)
    def test_auxiliary_authenticated_originals_recover_postrace_when_pc_unavailable(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);saved=inputs(root/'fixture',DAY,PARENT.replace('jra.jp','www.jra.go.jp'));cipher=root/'cipher'
            (saved/'receipt.json').write_text(json.dumps({'day':DAY,'schema':'kyoto_impl30_auxiliary_refresh.v1'}))
            with patch.object(crypto,'DAY',DAY):
                encrypt_evidence(saved,cipher,key_hex=KEY,repo=REPO,run_id='201')
                run={'id':201,'name':'Kyoto Nov28-29 afternoon auxiliary refresh','created_at':'2026-11-28T03:30:00Z','status':'completed','event':'workflow_dispatch','head_branch':'main','head_repository':{'full_name':REPO},'path':'.github/workflows/kyoto-20261128-29-auxiliary-refresh.yml'}
                def api(endpoint):
                    if '/runs?' in endpoint:return {'total_count':1,'workflow_runs':[run]}
                    return {'total_count':1,'artifacts':[{'name':'kyoto-auxiliary-201-20261128','expired':False}]}
                def download(rid,name,target,repo):
                    self.assertEqual((rid,name,repo),(201,'kyoto-auxiliary-201-20261128',REPO))
                    for f in cipher.iterdir():shutil.copyfile(f,target/f.name)
                found,seed,proof=auxiliary_inputs(DAY,REPO,KEY,api=api,download=download)
                self.assertEqual(len(found),12);self.assertIn(b'doAction',seed)
                self.assertEqual(found[1]['source_lane'],'auxiliary');self.assertEqual(proof['examined_runs'],[201])
                self.assertEqual(saved_seed_origin(seed,proof),'https://www.jra.go.jp')
                with patch('diagnostics.kyoto_impl30_postrace_runtime._gh',side_effect=TimeoutError),patch('diagnostics.kyoto_impl30_postrace_runtime.auxiliary_inputs',return_value=(found,seed,proof)):
                    roster,starts,actual,report=recover_inputs(DAY,REPO,KEY)
                    self.assertEqual(len(starts),12);self.assertEqual(actual,seed)
                    self.assertEqual(report['sources']['1']['source_lane'],'auxiliary')
                    self.assertTrue(report['auxiliary_fallback']['attempted'])
                    self.assertEqual(saved_seed_origin(actual,report),'https://www.jra.go.jp')
                    for field,value in [('origin','https://jra.jp'),('sha256','f'*64),('source_url','https://www.jra.go.jp.example.org/JRADB/accessD.html')]:
                        bad={**report,'saved_seed':{**report['saved_seed'],field:value}}
                        self.assertIsNone(saved_seed_origin(actual,bad))
                    self.assertIsNone(saved_seed_origin(actual+b'x',report))
                bad,none,_=auxiliary_inputs(DAY,REPO,'b'*64,api=api,download=download)
                self.assertEqual(bad,{});self.assertIsNone(none)
                for field,value in [('head_branch','not-main'),('created_at','2026-11-29T03:30:00Z'),('event','pull_request'),('head_repository',{'full_name':'other/repo'})]:
                    with self.subTest(field=field):
                        old=run[field];run[field]=value
                        mock=Mock();bad,none,_=auxiliary_inputs(DAY,REPO,KEY,api=api,download=mock)
                        self.assertEqual(bad,{});self.assertIsNone(none);mock.assert_not_called();run[field]=old
                bad,none,_=auxiliary_inputs(DAY,REPO,KEY,api=api,download=download,monotonic=Mock(side_effect=[0,91,91,91]))
                self.assertEqual(bad,{});self.assertIsNone(none)
    def test_auxiliary_fallback_never_overwrites_verified_pc(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);saved=inputs(root/'fixture',DAY);cipher=root/'cipher'
            receipt=json.loads((saved/'g03_receipt.json').read_text());receipt['races']['12']['state']='MISSING'
            (saved/'g03_receipt.json').write_text(json.dumps(receipt))
            with patch.object(crypto,'DAY',DAY):
                encrypt_evidence(saved,cipher,key_hex=KEY,repo=REPO,run_id='101')
                run={'id':101,'name':'Kyoto Nov28-29 independent encrypted original collection','created_at':'2026-11-28T00:15:00Z','status':'completed','event':'schedule'}
                def api(endpoint):
                    if '/runs?' in endpoint:return {'total_count':1,'workflow_runs':[run]}
                    return {'total_count':1,'artifacts':[{'name':'kyoto-pc-101-20261128','expired':False}]}
                def download(rid,name,target,repo):
                    for f in cipher.iterdir():shutil.copyfile(f,target/f.name)
                wrong={'named':((1,1,'WRONG'),),'start':'2026-11-28T04:00:00+00:00','run_id':201,'sha256':'a'*64,'source_lane':'auxiliary'}
                with patch('diagnostics.kyoto_impl30_postrace_runtime._gh',side_effect=api),patch('diagnostics.kyoto_impl30_postrace_runtime._download',side_effect=download),patch('diagnostics.kyoto_impl30_postrace_runtime.auxiliary_inputs',return_value=({1:wrong,12:wrong},b'aux seed',{})):
                    roster,starts,seed,proof=recover_inputs(DAY,REPO,KEY)
                    self.assertNotEqual(roster[1],wrong['named']);self.assertEqual(proof['sources']['1']['run_id'],101)
                    self.assertEqual(proof['sources']['12']['source_lane'],'auxiliary');self.assertIn(b'doAction',seed)
    def test_missing_prestart_roster_no_longer_vetoes_postrace_originals(self):
        with patch('diagnostics.kyoto_impl30_postrace_runtime._gh',side_effect=TimeoutError),patch('diagnostics.kyoto_impl30_postrace_runtime.auxiliary_inputs',return_value=({},None,{})):
            roster,starts,seed,proof=recover_inputs(DAY,REPO,KEY,allow_missing_seed=True)
        self.assertEqual(roster,{n:None for n in range(1,13)})
        self.assertEqual(starts,{})
        self.assertIsNone(seed)
        self.assertTrue(proof['auxiliary_fallback']['attempted'])
    def test_actual_run_name_recovers_existing_authenticated_artifact(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);saved=inputs(root/'fixture',DAY);cipher=root/'cipher'
            with patch.object(crypto,'DAY',DAY):
                encrypt_evidence(saved,cipher,key_hex=KEY,repo=REPO,run_id='101')
                run={'id':101,'name':'workflow_dispatch','created_at':'2026-11-28T00:15:00Z','status':'completed','event':'workflow_dispatch','head_branch':'main','head_repository':{'full_name':REPO},'path':'.github/workflows/kyoto-20261128-29-two-source-production-observer.yml'}
                def api(endpoint):
                    if '/runs?' in endpoint:return {'total_count':1,'workflow_runs':[run]}
                    return {'total_count':1,'artifacts':[{'name':'kyoto-pc-101-20261128','expired':False}]}
                def download(rid,name,target,repo):
                    for f in cipher.iterdir():shutil.copyfile(f,target/f.name)
                with patch('diagnostics.kyoto_impl30_postrace_runtime._gh',side_effect=api),patch('diagnostics.kyoto_impl30_postrace_runtime._download',side_effect=download):
                    roster,starts,seed,proof=recover_inputs(DAY,REPO,KEY)
                    self.assertEqual(len(starts),12);self.assertEqual(proof['sources']['1']['run_id'],101)
    def test_public_home_single_get_and_refusal_boundary(self):
        from diagnostics.kyoto_nov29_public_forms import PC_HOME
        from diagnostics.kyoto_impl30_postrace_day import observed_actions,MENU
        opener=MagicMock();pacer=Mock()
        response=opener.open.return_value.__enter__.return_value
        response.geturl.return_value=PC_HOME;response.read.return_value=SEED
        response.status=200;response.headers={'Content-Type':'text/html'}
        fetch=official_fetcher(DAY,clock=lambda:datetime.fromisoformat(STAMP.replace('Z','+00:00')),opener=opener,pacer=pacer)
        page=fetch('GET',PC_HOME,None)
        self.assertEqual(page['raw'],SEED)
        for path,label in MENU.values():
            options=[a for a in observed_actions(page['raw'],path,origin='https://www.jra.go.jp') if a[0]==label]
            self.assertEqual(len(options),1)
            self.assertEqual(options[0][3],'https://www.jra.go.jp'+path)
        with self.assertRaises(ValueError):fetch('GET',PC_HOME,None)
        self.assertEqual(opener.open.call_count,1)
    def test_transport_refusal_stops_next_request_and_bad_targets_never_called(self):
        opener=Mock();pacer=Mock()
        fetch=official_fetcher(DAY,clock=lambda:datetime.fromisoformat(STAMP.replace('Z','+00:00')),opener=opener,pacer=pacer)
        with self.assertRaises(ValueError):fetch('POST','https://example.org/JRADB/accessS.html','pw01sli00/AF')
        opener.open.assert_not_called()
        opener.open.side_effect=HTTPError('https://jra.jp/JRADB/accessS.html',429,'refused',{},None)
        with self.assertRaises(HTTPError):fetch('POST','https://jra.jp/JRADB/accessS.html','pw01sli00/AF')
        with self.assertRaisesRegex(ValueError,'prior_access_refusal'):fetch('POST','https://jra.jp/JRADB/accessH.html','pw01hli00/03')
        self.assertEqual(opener.open.call_count,1)
    def test_prior_navigation_falls_back_only_after_failed_reopen(self):
        from diagnostics.kyoto_impl30_postrace_runtime import recover_prior_navigation
        from diagnostics.kyoto_impl30_postrace_replay import WORKFLOW
        rows=[{'id':rid,'name':'workflow_dispatch','created_at':f'2026-11-28T{hour}:02:00Z',
               'status':'completed','event':'workflow_dispatch','head_branch':'main',
               'head_repository':{'full_name':REPO},'path':'.github/workflows/'+WORKFLOW}
              for rid,hour in [(101,'10'),(102,'13')]]
        def api(args,**kwargs):
            endpoint=args[-1]
            if '/runs?' in endpoint:return json.dumps({'total_count':2,'workflow_runs':rows})
            rid=int(endpoint.split('/runs/')[1].split('/')[0])
            return json.dumps({'total_count':1,'artifacts':[{'name':f'kyoto-postrace-{rid}-{DAY}','expired':False}]})
        report={'recovery_candidates':[{'rule':'OBSERVED_MODE_01_RECOVERY'}],'missing_originals':[]}
        with tempfile.TemporaryDirectory() as tmp, patch('diagnostics.kyoto_impl30_postrace_runtime.subprocess.check_output',side_effect=api), patch('diagnostics.kyoto_impl30_postrace_runtime.subprocess.run') as download, patch('diagnostics.kyoto_impl30_postrace_runtime.decrypt_evidence',side_effect=[ValueError('bad key or archive'),None]), patch('diagnostics.kyoto_impl30_postrace_replay.saved_navigation_recovery',return_value=report) as replay:
            candidates,cached,proof=recover_prior_navigation(DAY,REPO,KEY,103,tmp,monotonic=lambda:0)
            self.assertEqual(candidates,report['recovery_candidates']);self.assertEqual(list(cached),['101'])
            self.assertEqual([x['run_id'] for x in proof['attempts']],[102,101])
            self.assertEqual(proof['attempts'][0]['state'],'REOPEN_FAILED')
            self.assertTrue(proof['fallback_used']);self.assertEqual(download.call_count,2);replay.assert_called_once()
            self.assertTrue(all(c.kwargs['timeout']<=15 for c in download.call_args_list))
        with tempfile.TemporaryDirectory() as tmp, patch('diagnostics.kyoto_impl30_postrace_runtime.subprocess.check_output',side_effect=api), patch('diagnostics.kyoto_impl30_postrace_runtime.subprocess.run') as download, patch('diagnostics.kyoto_impl30_postrace_runtime.decrypt_evidence'), patch('diagnostics.kyoto_impl30_postrace_replay.saved_navigation_recovery',return_value={'recovery_candidates':[],'missing_originals':[]}):
            candidates,cached,proof=recover_prior_navigation(DAY,REPO,KEY,103,tmp,monotonic=lambda:0)
            self.assertEqual(candidates,[]);self.assertEqual(list(cached),['102'])
            self.assertFalse(proof['fallback_used']);download.assert_called_once()
        with tempfile.TemporaryDirectory() as tmp, patch('diagnostics.kyoto_impl30_postrace_runtime.subprocess.check_output',side_effect=api), patch('diagnostics.kyoto_impl30_postrace_runtime.subprocess.run',side_effect=TimeoutError) as download, patch('diagnostics.kyoto_impl30_postrace_runtime.decrypt_evidence') as decrypt:
            candidates,cached,proof=recover_prior_navigation(DAY,REPO,KEY,103,tmp,monotonic=lambda:0)
            self.assertEqual((candidates,cached),([],{}));self.assertEqual(len(proof['attempts']),2)
            self.assertEqual(proof['state'],'PRIOR_REPLAY_UNAVAILABLE_FRESH_NAVIGATION_CONTINUES')
            self.assertEqual(download.call_count,2);decrypt.assert_not_called()
    def test_sunday_postrace_recovers_authenticated_sp_roster_and_rejects_bad_key(self):
        from diagnostics.kyoto_weekend_postflight import check_originals
        day='20261129';stamp='2026-11-29T01:00:00Z';run_id=42
        run={'id':run_id,'name':'workflow_dispatch','created_at':'2026-11-29T00:17:00Z',
             'status':'completed','event':'workflow_dispatch','head_branch':'main',
             'head_repository':{'full_name':REPO},'path':'.github/workflows/kyoto-20261128-29-two-source-production-observer.yml'}
        url='https://sp.jra.jp/JRADB/accessD.html?CNAME=sw01dde01082026050601'+day+'%2FAA'
        nav=f'<a href="{url}">京都 1R</a>'.encode('cp932')
        card=('<html><h2>2026年11月29日 京都 1R 出馬表 2頭 発走時刻：11時45分</h2><table><tr><td class="wban">1</td><td class="uban">1</td><td><a href="/JRADB/accessU.html">馬A</a></td></tr><tr><td class="wban">2</td><td class="uban">2</td><td><a href="/JRADB/accessU.html">馬B</a></td></tr></table></html>').encode('cp932')
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);raw=root/'raw';raw.mkdir();cipher=root/'cipher'
            (raw/'official_sp_discovery_1.html').write_bytes(nav)
            (raw/'sp_discovery_receipt.json').write_text(json.dumps({'day':day,'not_pc_derived':True,'attempts':[{'file':'official_sp_discovery_1.html','url':'https://sp.jra.jp/','sha256':sha256(nav).hexdigest(),'captured_at_utc':stamp}]}))
            (raw/'r01_official_sp_racecard.html').write_bytes(card)
            (raw/'r01_sp_receipt.json').write_text(json.dumps({'day':day,'channel':'SP','race_number':1,'local_target_race_key':f'KYOTO:{day}:01','observed_sp_source_url':url,'racecard_fetched':True,'racecard_sha256':sha256(card).hexdigest(),'racecard_captured_at_utc':stamp}))
            (raw/'receipt.json').write_text(json.dumps({'day':day,'channel':'SP'}))
            (raw/'source_verification.json').write_text(json.dumps(check_originals(raw,day=day,channel='SP')))
            with patch.object(crypto,'DAY',day):
                encrypt_evidence(raw,cipher,key_hex=KEY,repo=REPO,run_id=str(run_id))
                def pc_api(endpoint):
                    if '/runs?' in endpoint:return {'total_count':1,'workflow_runs':[run]}
                    return {'total_count':1,'artifacts':[{'name':f'kyoto-sp-{run_id}-{day}','expired':False}]}
                def sp_api(args,**kw):return json.dumps(pc_api(args[-1]))
                def download(args,**kw):
                    self.assertEqual(args[3],str(run_id));self.assertLessEqual(kw['timeout'],15)
                    dest=Path(args[args.index('--dir')+1])
                    for f in cipher.iterdir():shutil.copyfile(f,dest/f.name)
                p='diagnostics.kyoto_impl30_postrace_runtime.'
                with patch(p+'_gh',side_effect=pc_api),patch(p+'auxiliary_inputs',return_value=({},None,{})),patch(p+'subprocess.check_output',side_effect=sp_api),patch(p+'subprocess.run',side_effect=download),patch('diagnostics.kyoto_impl30_auxiliary_refresh.saved_slots',return_value=([],[])):
                    rr,st,seed,proof=recover_inputs(day,REPO,KEY,include_coverage=True,allow_missing_seed=True,recover_sp=True)
                    self.assertEqual(rr[1],((1,1,'馬A'),(2,2,'馬B')))
                    self.assertEqual(st[1],'2026-11-29T02:45:00+00:00');self.assertIsNone(seed)
                    self.assertEqual(proof['sources']['1']['source_lane'],'sp')
                    self.assertEqual(proof['day_source_coverage']['races']['1']['roster_source_channel'],'SP')
                    self.assertEqual(proof['day_source_coverage']['totals']['racecards'],1)
                    self.assertNotIn('馬A',json.dumps(proof,ensure_ascii=False))
                    rr,st,_,proof=recover_inputs(day,REPO,'b'*64,allow_missing_seed=True,recover_sp=True)
                    self.assertIsNone(rr[1]);self.assertNotIn(1,st);self.assertEqual(proof['sp_roster_fallback']['verified_races'],[])
                    with patch(p+'auxiliary_inputs',return_value=({},None,{'conflicting_races':[1]})):
                        rr,st,_,proof=recover_inputs(day,REPO,KEY,allow_missing_seed=True,recover_sp=True)
                        self.assertIsNone(rr[1]);self.assertNotIn(1,st)
    def test_exact_postrace_allowlist_and_authentication(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);raw=root/'raw';raw.mkdir()
            for name in ('receipt.json','results_menu.html','results_meeting.html','payout_menu.html','payout_meeting.html','postrace_seed.html','postrace_input_proof.json','r01_result.html','r12_result.html'):
                (raw/name).write_bytes(name.encode())
            with patch.object(crypto,'DAY',DAY):
                encrypt_evidence(raw,root/'sealed',key_hex=KEY,repo=REPO,run_id='102')
                decrypt_evidence(root/'sealed',root/'restored',key_hex=KEY,repo=REPO,run_id='102')
                self.assertEqual({f.name:f.read_bytes() for f in raw.iterdir()},{f.name:f.read_bytes() for f in (root/'restored').iterdir()})
                self.assertEqual({f.name for f in (root/'sealed').iterdir()},{'manifest.json','originals.tar.gz.aesgcm'})
                (raw/'r13_result.html').write_bytes(b'bad')
                with self.assertRaises(ValueError):encrypt_evidence(raw,root/'bad',key_hex=KEY,repo=REPO,run_id='103')
if __name__=='__main__':unittest.main()
