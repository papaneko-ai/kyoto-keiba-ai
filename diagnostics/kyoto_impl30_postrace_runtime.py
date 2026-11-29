"""Scheduled source-only postrace entrypoint. Reuse authenticated PC evidence,
independent G03 reparsing, observed menu navigation and existing AES archive.
No synthetic URL, pre-race data promotion, settlement, or production DB write.
"""
import argparse,json,os,re,tempfile,subprocess,time
from pathlib import Path
from datetime import datetime,timezone,timedelta
from hashlib import sha256
from urllib.parse import urlsplit,parse_qs,urlencode
from urllib.request import Request,build_opener,HTTPCookieProcessor
from urllib.error import HTTPError
from http.cookiejar import CookieJar
from diagnostics.kyoto_impl25_c12_all_runs_handoff import _gh,_download,WEEKENDS,_date,run_name_matches
from diagnostics.kyoto_nov15_encrypted_evidence import decrypt_evidence,encrypt_evidence
from diagnostics.kyoto_g03_independent_partial import verify_partial
from diagnostics.kyoto_impl30_postrace_day import collect_day,observed_actions,MENU
from diagnostics.jra_one_shot_market_capture import RequestPacer,NoRedirect
from diagnostics.kyoto_nov29_public_forms import PC_HOME
from diagnostics.kyoto_acquisition_context import valid_meeting_day,require_meeting_day,official_hosts
from zoneinfo import ZoneInfo
from diagnostics.jra_market_integrity_gate import utc

def observed_menu_roles(raw,origin):
    # A malformed menu role is local; it cannot veto an independently
    # verified roster or another role in the same original.
    roles=set()
    if not isinstance(raw,bytes) or origin not in ('https://jra.jp','https://www.jra.go.jp'):return roles
    for family,(path,label) in MENU.items():
        try:
            if len([a for a in observed_actions(raw,path,origin=origin) if a[0]==label])==1:roles.add(family)
        except (ValueError,TypeError,KeyError,UnicodeError):continue
    return roles

def result_roster_sources(root,day):
    """Use the existing independent racecard proof, without G06 sales-time input."""
    root=Path(root)
    verified=verify_partial(root,expected_day=day)
    receipt=json.loads((root/'g03_receipt.json').read_text(encoding='utf8'))
    for race in verified['verified_race_numbers']:
        item=receipt['races'][str(race)]
        raw=(root/f'g03_official_racecard_{race:02d}.html').read_bytes()
        url=item['source_url'];u=urlsplit(url)
        if u.scheme!='https' or u.netloc not in official_hosts('PC'):continue
        start=datetime.fromisoformat(_date(day)+'T'+item['start_time_jst']+':00').replace(tzinfo=ZoneInfo('Asia/Tokyo')).astimezone(timezone.utc).isoformat()
        named=tuple((h['number'],h['frame'],h['name']) for h in item['runners'])
        yield race,named,start,raw,'https://'+u.netloc

def auxiliary_inputs(day,repo,key,*,api=None,download=None,monotonic=time.monotonic):
    """Re-use independently authenticated afternoon cards, without source HTTP.

    Only verified PRESTART G03 originals from the exact same-day auxiliary
    workflow can provide missing roster/start or observed menu seed. Preserve
    the existing evening transport and its 16-request limit. A single bounded
    auxiliary lookup cannot consume the evening capture window.
    """
    from diagnostics.kyoto_impl30_auxiliary_refresh import WORKFLOW,NAME
    end=monotonic()+90
    def remaining(cap):
        left=end-monotonic()
        if left<=0:raise TimeoutError('auxiliary_postrace_lookup_deadline')
        return min(cap,left)
    if api is None:
        def api(endpoint):
            return json.loads(subprocess.check_output(['gh','api',endpoint],text=True,
                stderr=subprocess.DEVNULL,timeout=remaining(8)))
    if download is None:
        def download(rid,name,target,repo):
            subprocess.run(['gh','run','download',str(rid),'--repo',repo,'--name',name,'--dir',str(target)],
                stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,check=True,timeout=remaining(20))
    rows=[];errors=[];seed=None;seed_origin=None;conflicts=set();found={}
    try:
        index=api(f'repos/{repo}/actions/workflows/{WORKFLOW}/runs?created={_date(day)}&per_page=100')
        runs=index['workflow_runs']
        if not isinstance(runs,list) or index['total_count']!=len(runs) or len(runs)>100 or len({r['id'] for r in runs})!=len(runs):raise ValueError('auxiliary_run_index_incomplete')
        for run in sorted(runs,key=lambda r:r['id'],reverse=True):
            rid=run['id']
            if (type(rid) is not int or rid<=0 or not run_name_matches(run,NAME,WORKFLOW,day) or run.get('created_at','')[:10]!=_date(day)
                or run.get('head_branch')!='main' or run.get('head_repository',{}).get('full_name')!=repo
                or run.get('path','').split('@',1)[0]!='.github/workflows/'+WORKFLOW
                or run.get('status')!='completed' or run.get('event') not in ('schedule','workflow_dispatch')):continue
            try:
                remaining(90)
                arts=api(f'repos/{repo}/actions/runs/{rid}/artifacts?per_page=100')
                if arts['total_count']!=len(arts['artifacts']):raise ValueError('auxiliary_artifact_index_incomplete')
                name=f'kyoto-auxiliary-{rid}-{day}'
                if len([a for a in arts['artifacts'] if a.get('name')==name and a.get('expired') is False])!=1:continue
                with tempfile.TemporaryDirectory(prefix='kyoto_postrace_aux_') as tmp:
                    base=Path(tmp);cipher=base/'cipher';cipher.mkdir();raw=base/'raw'
                    download(rid,name,cipher,repo)
                    decrypt_evidence(cipher,raw,key_hex=key,repo=repo,run_id=str(rid))
                    receipt=json.loads((raw/'receipt.json').read_text())
                    if receipt.get('day')!=day or receipt.get('schema')!='kyoto_impl30_auxiliary_refresh.v1':raise ValueError('auxiliary_identity')
                    for race,named,start,original,origin in result_roster_sources(raw,day):
                        if seed is None and observed_menu_roles(original,origin)==set(MENU):
                            seed=original;seed_origin=origin
                        if race in conflicts:continue
                        if race in found and (found[race]['named'],found[race]['start'])!=(named,start):
                            conflicts.add(race);found.pop(race);continue
                        if race not in found:found[race]={'named':named,'start':start,'run_id':rid,'sha256':sha256(original).hexdigest(),'source_lane':'auxiliary'}
                    rows.append(rid)
            except Exception as exc:errors.append({'run_id':rid,'error_class':type(exc).__name__})
            if monotonic()>=end:break
    except Exception as exc:errors.append({'error_class':type(exc).__name__})
    return found,seed,{'examined_runs':rows,'conflicting_races':sorted(conflicts),'errors':errors,'deadline_exhausted':monotonic()>=end,'seed_origin':seed_origin}
def recover_inputs(day,repo,key,*,include_coverage=False,allow_missing_seed=False,return_coverage_slots=False):
    if not valid_meeting_day(day) or not re.fullmatch(r'[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+',repo):raise ValueError('bad_day_or_repository')
    historical_workflow=WEEKENDS.get(day)
    roster={r:None for r in range(1,13)};starts={};seed=None;seed_origin=None;sources={};rejected=[];conflicts=set()
    try:
        if historical_workflow is None:
            # No archived legacy workflow mapping does not cancel acquisition.
            # Use the independently observed public navigation route below.
            raise LookupError('no_legacy_observer_index')
        workflow,file,_=historical_workflow
        index=_gh(f'repos/{repo}/actions/workflows/{file}/runs?created={_date(day)}&per_page=100')
        runs=index['workflow_runs']
        if index['total_count']!=len(runs) or len(runs)>100 or len({r['id'] for r in runs})!=len(runs):raise ValueError('run_listing_incomplete')
        if any(not run_name_matches(r,workflow,file,day) or r['created_at'][:10]!=_date(day) for r in runs):raise ValueError('wrong_run_identity')
    except Exception as exc:
        runs=[];rejected.append({'source_lane':'PC','error_class':type(exc).__name__})
    coverage_slots=[];coverage_errors=[]
    for run in sorted(runs,key=lambda r:r['id'],reverse=True):
        rid=run['id']
        if not run_name_matches(run,workflow,file,day) or run['created_at'][:10]!=_date(day):raise ValueError('wrong_run_identity')
        if run['status']!='completed' or run['event'] not in ('schedule','workflow_dispatch'):continue
        try:
            arts=_gh(f'repos/{repo}/actions/runs/{rid}/artifacts?per_page=100')
            if arts['total_count']!=len(arts['artifacts']):raise ValueError('artifact_listing_incomplete')
            name=f'kyoto-pc-{rid}-{day}'
            found=[a for a in arts['artifacts'] if a['name']==name and a['expired'] is False]
            if len(found)!=1:continue
            with tempfile.TemporaryDirectory(prefix='kyoto_postrace_') as tmp:
                base=Path(tmp);cipher=base/'cipher';cipher.mkdir();raw=base/'raw'
                _download(rid,name,cipher,repo)
                decrypt_evidence(cipher,raw,key_hex=key,repo=repo,run_id=str(rid))
                if include_coverage:
                    try:
                        from diagnostics.kyoto_impl30_day_coverage import extract_slot
                        coverage_slots.append(extract_slot(raw,day,rid))
                    except Exception as exc:
                        coverage_errors.append({"run_id":rid,"error_class":type(exc).__name__})
                for race,named,start,original,origin in result_roster_sources(raw,day):
                    if race in conflicts:continue
                    if roster[race] is not None and (roster[race]!=named or starts[race]!=start):
                        conflicts.add(race);roster[race]=None;starts.pop(race,None);sources.pop(str(race),None);continue
                    if roster[race] is None:
                        roster[race]=named;starts[race]=start;sources[str(race)]={'run_id':rid,'sha256':sha256(original).hexdigest()}
                    if seed is None and observed_menu_roles(original,origin)==set(MENU):
                        seed=original;seed_origin=origin
        except Exception as exc:rejected.append({'run_id':rid,'error_class':type(exc).__name__})
    aux_proof={'attempted':False}
    if seed is None or len(starts)<12:
        try:
            found,aux_seed,aux_proof=auxiliary_inputs(day,repo,key)
        except Exception as exc:
            found,aux_seed,aux_proof={},None,{'errors':[{'error_class':type(exc).__name__}]}
        aux_proof['attempted']=True
        if seed is None:seed=aux_seed;seed_origin=aux_proof.get('seed_origin')
        for race,item in found.items():
            # Do not overwrite verified PC facts or silently resolve PC conflicts.
            if roster[race] is not None or race in conflicts:continue
            roster[race]=item['named'];starts[race]=item['start']
            sources[str(race)]={k:item[k] for k in ('run_id','sha256','source_lane')}
    if seed is None and not allow_missing_seed:raise ValueError('no_verified_observed_postrace_menu_seed')
    proof={'sources':sources,'rejected_runs':rejected,'conflicting_races':sorted(conflicts),'auxiliary_fallback':aux_proof,'seed_origin':seed_origin}
    if include_coverage:
        # Day aggregation is not a hard prerequisite for official result GETs.
        # Preserve the already verified roster even when this diagnostic fails.
        try:
            from diagnostics.kyoto_impl30_day_coverage import combine
            from diagnostics.kyoto_impl30_auxiliary_refresh import saved_slots
            auxiliary,aux_errors=saved_slots(day,repo,key)
            proof["day_source_coverage"]=combine(day,coverage_slots+auxiliary)
            proof["day_source_coverage"]["authenticated_pc_slots"]=len(coverage_slots)
            proof["day_source_coverage"]["authenticated_auxiliary_slots"]=len(auxiliary)
            proof["day_source_coverage"]["auxiliary_errors"]=aux_errors
            proof["day_source_coverage"]["slot_errors"]=coverage_errors
            if return_coverage_slots:
                proof["authenticated_coverage_slots"]=coverage_slots+auxiliary
        except Exception as exc:
            proof["day_source_coverage_error"]=type(exc).__name__
    return roster,starts,seed,proof

def official_fetcher(day,*,clock=None,opener=None,pacer=None):
    """Time-independent official source reader; retain refusal and pacing boundaries."""
    require_meeting_day(day)
    clock=clock or (lambda:datetime.now(timezone.utc))
    client=opener or build_opener(NoRedirect(),HTTPCookieProcessor(CookieJar()))
    pacer=pacer or RequestPacer();refused=False;count=0;home_used=False
    def fetch(method,url,token):
        nonlocal refused,count,home_used
        if refused:raise ValueError('prior_access_refusal')
        now=clock()
        utc(now.isoformat())
        u=urlsplit(url)
        home=(url==PC_HOME and method=='GET' and token is None and not home_used and count==0)
        if home:
            body=None
        else:
            if u.scheme!='https' or u.netloc not in ('jra.jp','www.jra.go.jp') or u.path not in (x[0] for x in MENU.values()) or u.fragment or not isinstance(token,str) or not re.fullmatch(r'pw[A-Za-z0-9]+/[A-Za-z0-9]+',token):raise ValueError('invalid_official_target')
            if method=='POST' and not u.query:body=urlencode({'cname':token}).encode('ascii')
            elif method=='GET' and parse_qs(u.query)=={'CNAME':[token]}:body=None
            else:raise ValueError('invalid_observed_action')
        if count>=16+int(home_used):raise ValueError('postrace_request_cap')
        pacer.before_request()
        now=clock()
        utc(now.isoformat())
        if home:home_used=True
        count+=1
        req=Request(url,data=body,method=method,headers={'Accept':'text/html','User-Agent':'Mozilla/5.0','Content-Type':'application/x-www-form-urlencoded'})
        try:
            with client.open(req,timeout=20) as response:
                raw=response.read(1_500_001)
                if response.geturl()!=url:
                    refused=True
                    raise ValueError('response_url_mismatch')
                if response.status!=200 or 'html' not in response.headers.get('Content-Type','').lower() or not 0<len(raw)<=1_500_000:raise ValueError('response_rejected')
        except HTTPError as exc:
            if exc.code in (401,403,429):refused=True
            raise
        except ValueError as exc:
            if any(x in str(exc) for x in ('redirect_forbidden','any_redirect_disallowed')):refused=True
            raise
        return {'raw':raw,'captured_at_utc':clock().isoformat(),'requested_url':url,'method':method,'observed_action_token':token}
    return fetch

def main():
    p=argparse.ArgumentParser();p.add_argument('--day',type=require_meeting_day,required=True);p.add_argument('--out',type=Path,required=True);a=p.parse_args()
    day=a.day;repo=os.environ['GITHUB_REPOSITORY'];rid=os.environ['GITHUB_RUN_ID'];key=os.environ['ARCHIVE_KEY']
    if os.environ.get('KYOTO_TARGET_DAY')!=day or os.environ.get('KYOTO_POSTRACE_HTTP_APPROVED')!='YES' or os.environ.get('GITHUB_EVENT_NAME') not in ('schedule','workflow_dispatch'):raise ValueError('live_postrace_not_authorized')
    now=datetime.now(timezone.utc)
    if not re.fullmatch(r'[a-fA-F0-9]{64}',key):raise ValueError('postrace_archive_key_invalid')
    a.out.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='kyoto_postrace_runtime_') as tmp:
        raw=Path(tmp)/'raw'
        try:
            try:
                roster,starts,seed,proof=recover_inputs(day,repo,key,include_coverage=True,allow_missing_seed=True)
            except Exception as exc:
                roster,starts,seed={n:None for n in range(1,13)},{},None
                proof={'independent_input_recovery_error':type(exc).__name__}
            cutoff=datetime.fromisoformat(_date(day)+'T10:00:00+00:00')
            fetch=official_fetcher(day)
            # The public home and the saved independently verified seed
            # are alternate origins. Choose by observed navigation roles,
            # not meeting date or a guessed hostname.
            seed_origin=proof.get('seed_origin')
            archived_roles=observed_menu_roles(seed,seed_origin)
            public_original=None
            try:
                observed=fetch('GET',PC_HOME,None)
                public_original=observed['raw']
                public_origin='https://www.jra.go.jp'
                public_roles=observed_menu_roles(public_original,public_origin)
                proof['public_seed']={k:observed[k] for k in ('captured_at_utc','requested_url','method')}
                proof['public_seed']['sha256']=sha256(public_original).hexdigest()
                if seed is None or len(public_roles)>=len(archived_roles):
                    seed=public_original;seed_origin=public_origin
            except Exception as exc:
                proof['public_seed_error']=type(exc).__name__
                if not archived_roles:raise
            if seed_origin not in ('https://jra.jp','https://www.jra.go.jp'):
                raise ValueError('source_seed_origin_unestablished')
            report=collect_day(raw,day=day,seed_raw=seed,seed_sha256=sha256(seed).hexdigest(),
                registered=roster,verified_starts=starts,fetch=fetch,seed_origin=seed_origin,
                clock=lambda:datetime.now(timezone.utc).isoformat(),not_before_utc=cutoff.isoformat())
            (raw/'postrace_input_proof.json').write_text(json.dumps(proof,sort_keys=True,ensure_ascii=False),encoding='utf8')
            (raw/'postrace_seed.html').write_bytes(seed)
            if public_original is not None and public_original!=seed:
                (raw/'official_pc_navigation_home.html').write_bytes(public_original)
            # Re-open current and previous authenticated pages; only the
            # independently reconstructed chain, not earlier PASS flags, is retained.
            from diagnostics.kyoto_impl30_postrace_replay import replay_history
            revisions=replay_history(raw,day=day,repo=repo,key=key,current_run=rid,roster=roster,starts=starts)
            (raw/'postrace_revision_history.json').write_text(json.dumps(revisions,sort_keys=True,ensure_ascii=False),encoding='utf8')
            if "day_source_coverage" in proof:
                from diagnostics.kyoto_impl30_day_coverage import include_postrace
                proof["day_source_coverage"]=include_postrace(proof["day_source_coverage"],revisions,roster=roster,starts=starts)
                (raw/'postrace_input_proof.json').write_text(json.dumps(proof,sort_keys=True,ensure_ascii=False),encoding='utf8')
        except Exception as exc:
            raw.mkdir(exist_ok=True)
            if not (raw/'receipt.json').exists():
                (raw/'receipt.json').write_text(json.dumps({'day':day,'state':'POSTRACE_INCOMPLETE','error_class':type(exc).__name__,'settlement_authorized':False}),encoding='utf8')
        finally:
            # The shared encrypted archive has an explicit postrace allowlist.
            encrypt_evidence(raw,a.out,key_hex=key,repo=repo,run_id=rid)
    print('POSTRACE_ENCRYPTED_SOURCE_ONLY=TRUE')
if __name__=='__main__':main()
