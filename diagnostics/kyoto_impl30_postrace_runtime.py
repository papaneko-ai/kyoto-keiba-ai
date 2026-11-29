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
from urllib.error import HTTPError,URLError
from http.cookiejar import CookieJar
from diagnostics.kyoto_impl25_c12_all_runs_handoff import _gh,_download,WEEKENDS,_date,run_name_matches
from diagnostics.kyoto_nov15_encrypted_evidence import decrypt_evidence,encrypt_evidence
from diagnostics.kyoto_g03_independent_partial import verify_partial
from diagnostics.kyoto_g03_to_g06_input_adapter import records_from_g03
from diagnostics.kyoto_impl30_postrace_day import collect_day,observed_actions,MENU
from diagnostics.jra_one_shot_market_capture import RequestPacer,NoRedirect
from diagnostics.kyoto_nov29_public_forms import PC_HOME

DAYS=('20261128','20261129')

def seed_evidence(raw,source_url,rid,race):
    # This URL is from a G03 receipt already independently verified against
    # the original meeting and racecard. Never synthesize an alternate host.
    u=urlsplit(source_url)
    if u.scheme!="https" or u.netloc not in ("jra.jp","www.jra.go.jp") or u.fragment or u.path!="/JRADB/accessD.html":return None
    origin="https://"+u.netloc
    if not all(any(a[0]==label for a in observed_actions(raw,path,origin=origin)) for path,label in MENU.values()):return None
    return {"origin":origin,"source_url":source_url,"sha256":sha256(raw).hexdigest(),"run_id":str(rid),"race":race}

def saved_seed_origin(seed,proof):
    if seed is None:return None
    try:
        evidence=proof["saved_seed"]
        return evidence["origin"] if seed_evidence(seed,evidence["source_url"],evidence["run_id"],evidence["race"])==evidence else None
    except (KeyError,ValueError,TypeError,AttributeError):return None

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
    rows=[];errors=[];seed=None;seed_proof=None;conflicts=set();found={}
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
                    verified=verify_partial(raw,expected_day=day)['verified_race_numbers']
                    records=records_from_g03(raw,day=day,skip_invalid_races=True)
                    g03=json.loads((raw/'g03_receipt.json').read_text(encoding='utf8'))
                    for race in verified:
                        item=records[race]
                        if item is None:continue
                        original=(raw/f'g03_official_racecard_{race:02d}.html').read_bytes()
                        named=item['expected_named_runners'];start=item['verified_start_utc']
                        if seed is None:
                            candidate=seed_evidence(original,g03['races'][str(race)]['source_url'],rid,race)
                            if candidate is not None:seed=original;seed_proof=candidate
                        if race in conflicts:continue
                        if race in found and (found[race]['named'],found[race]['start'])!=(named,start):
                            conflicts.add(race);found.pop(race);continue
                        if race not in found:found[race]={'named':named,'start':start,'run_id':rid,'sha256':sha256(original).hexdigest(),'source_lane':'auxiliary'}
                    rows.append(rid)
            except Exception as exc:errors.append({'run_id':rid,'error_class':type(exc).__name__})
            if monotonic()>=end:break
    except Exception as exc:errors.append({'error_class':type(exc).__name__})
    return found,seed,{'examined_runs':rows,'conflicting_races':sorted(conflicts),'errors':errors,'deadline_exhausted':monotonic()>=end,'saved_seed':seed_proof}
def sp_inputs(day,repo,key,runs,missing,*,deadline,monotonic=time.monotonic):
    """Recover missing same-day prestart names/frames from authenticated SP cards.
    Reuse the existing independent source validators; share auxiliary time.
    Never infer PC facts from SP, resolve conflicts, or perform source HTTP.
    """
    found={};conflicts=set();slots=[];attempts=[]
    if day!='20261129' or not missing:return found,slots,{'state':'NOT_APPLICABLE','conflicting_races':[],'attempts':[]}
    from diagnostics.kyoto_weekend_postflight import check_originals
    from diagnostics.kyoto_impl31_sp_saved_roster_audit import assess_checked,inspect_heading,utc
    from diagnostics.kyoto_impl39_sp_market_union import standalone_roster
    from diagnostics.kyoto_impl30_day_coverage import digest
    workflow,file,_=WEEKENDS[day]
    def remaining(cap):
        left=deadline-monotonic()
        if left<=0:raise TimeoutError('sp_postrace_shared_budget')
        return min(left,cap)
    eligible=[r for r in runs if type(r.get('id')) is int and r['id']>0
        and r.get('head_branch')=='main' and r.get('head_repository',{}).get('full_name')==repo
        and r.get('path','').split('@',1)[0]=='.github/workflows/'+file
        and r.get('status')=='completed' and r.get('event') in ('schedule','workflow_dispatch')
        and r.get('created_at','')[:10]==_date(day) and run_name_matches(r,workflow,file,day)]
    for run in sorted(eligible,key=lambda x:x['id'],reverse=True)[:8]:
        rid=run['id'];trace={'run_id':rid,'verified_races':[]};attempts.append(trace)
        try:
            index=json.loads(subprocess.check_output(['gh','api',f'repos/{repo}/actions/runs/{rid}/artifacts?per_page=100'],text=True,stderr=subprocess.DEVNULL,timeout=remaining(8)))
            name=f'kyoto-sp-{rid}-{day}'
            if index['total_count']!=len(index['artifacts']) or len([x for x in index['artifacts'] if x.get('name')==name and x.get('expired') is False])!=1:raise ValueError('sp_artifact_index')
            with tempfile.TemporaryDirectory(prefix='kyoto_postrace_sp_') as tmp:
                base=Path(tmp);cipher=base/'cipher';cipher.mkdir();raw=base/'raw'
                subprocess.run(['gh','run','download',str(rid),'--repo',repo,'--name',name,'--dir',str(cipher)],
                    stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,check=True,timeout=remaining(15))
                remaining(90)
                decrypt_evidence(cipher,raw,key_hex=key,repo=repo,run_id=str(rid))
                post=check_originals(raw,day=day,channel='SP')
                if post!=json.loads((raw/'source_verification.json').read_text(encoding='utf8')):raise ValueError('sp_postflight_mismatch')
                audit=assess_checked(raw,day,post)
                slot={'day':day,'run_id':str(rid),'races':{}}
                for n in sorted(missing):
                    if n in conflicts:continue
                    try:
                        remaining(90)
                        rec=audit['races'][str(n)]
                        if rec['state']!='SP_STRUCTURAL_ROSTER_OBSERVED':continue
                        if post['sp_race_integrity'][str(n)]['state']!='DIGEST_UTC_CHECKED_ONLY':continue
                        p=raw/f'r{n:02d}_official_sp_racecard.html'
                        if p.is_symlink() or not p.is_file() or not 0<p.stat().st_size<=1500000:continue
                        card=p.read_bytes();sha=sha256(card).hexdigest()
                        if sha!=rec['source_sha256']:continue
                        v=standalone_roster(card,day,n,utc(rec['captured_at_utc']),sha)
                        named=tuple(tuple(z) for z in inspect_heading(card,day,n))
                        if (digest(named)!=v['named_roster_digest'] or [z[0] for z in named]!=v['numbers']
                            or any(not 1<=z[1]<=8 or not isinstance(z[2],str) or not z[2].strip() for z in named)
                            or len({z[2] for z in named})!=len(named)):continue
                        item={'named':named,'start':v['start_utc'],'run_id':rid,'sha256':sha,'source_lane':'sp'}
                        slot['races'][str(n)]={**v,'markets':{},'paired_same_slot':False}
                        trace['verified_races'].append(n)
                        if n in found and (found[n]['named'],found[n]['start'])!=(named,v['start_utc']):
                            conflicts.add(n);found.pop(n)
                        elif n not in found:found[n]=item
                    except (ValueError,KeyError,TypeError,OSError,AttributeError,IndexError):continue
                if slot['races']:slots.append(slot)
        except Exception as exc:
            trace['error_class']=type(exc).__name__
            if isinstance(exc,TimeoutError):break
    # Conflicting origins can never receive a producer or coverage credit.
    for slot in slots:
        for n in conflicts:slot['races'].pop(str(n),None)
    return found,[x for x in slots if x['races']],{'state':'SP_PRERACE_ORIGINAL_REPLAY','attempts':attempts,
        'verified_races':sorted(found),'conflicting_races':sorted(conflicts),'new_source_http_requests':0,
        'deadline_exhausted':monotonic()>=deadline}

def recover_inputs(day,repo,key,*,include_coverage=False,allow_missing_seed=False,return_coverage_slots=False,recover_sp=False):
    if day not in DAYS or not re.fullmatch(r'[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+',repo):raise ValueError('bad_day_or_repository')
    workflow,file,_=WEEKENDS[day]
    roster={r:None for r in range(1,13)};starts={};seed=None;seed_proof=None;sources={};rejected=[];conflicts=set()
    try:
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
                verified=verify_partial(raw,expected_day=day)['verified_race_numbers']
                records=records_from_g03(raw,day=day,skip_invalid_races=True)
                g03=json.loads((raw/'g03_receipt.json').read_text(encoding='utf8'))
                for race in verified:
                    item=records[race]
                    if item is None:continue
                    named=item['expected_named_runners'];start=item['verified_start_utc']
                    if race in conflicts:continue
                    if roster[race] is not None and (roster[race]!=named or starts[race]!=start):
                        conflicts.add(race);roster[race]=None;starts.pop(race,None);sources.pop(str(race),None);continue
                    path=raw/f'g03_official_racecard_{race:02d}.html'
                    original=path.read_bytes()
                    if roster[race] is None:
                        roster[race]=named;starts[race]=start;sources[str(race)]={'run_id':rid,'sha256':sha256(original).hexdigest()}
                    if seed is None:
                        candidate=seed_evidence(original,g03['races'][str(race)]['source_url'],rid,race)
                        if candidate is not None:seed=original;seed_proof=candidate
        except Exception as exc:rejected.append({'run_id':rid,'error_class':type(exc).__name__})
    aux_proof={'attempted':False};sp_proof={'state':'NOT_APPLICABLE'};sp_slots=[]
    shared_deadline=time.monotonic()+90
    if seed is None or len(starts)<12:
        found,aux_seed,aux_proof=auxiliary_inputs(day,repo,key)
        aux_proof['attempted']=True
        if seed is None and saved_seed_origin(aux_seed,aux_proof) is not None:
            seed=aux_seed;seed_proof=aux_proof['saved_seed']
        for race,item in found.items():
            # Do not overwrite verified PC facts or silently resolve PC conflicts.
            if roster[race] is not None or race in conflicts:continue
            roster[race]=item['named'];starts[race]=item['start']
            sources[str(race)]={k:item[k] for k in ('run_id','sha256','source_lane')}
    if recover_sp and day=='20261129' and len(starts)<12:
        blocked=conflicts|set(aux_proof.get('conflicting_races',[]))
        missing={n for n in range(1,13) if roster[n] is None and n not in starts and n not in blocked}
        try:
            mobile,sp_slots,sp_proof=sp_inputs(day,repo,key,runs,missing,deadline=shared_deadline)
            for race,item in mobile.items():
                roster[race]=item['named'];starts[race]=item['start']
                sources[str(race)]={k:item[k] for k in ('run_id','sha256','source_lane')}
        except Exception as exc:sp_proof={'state':'SP_REPLAY_UNAVAILABLE','error_class':type(exc).__name__}
    if seed is None and not allow_missing_seed:raise ValueError('no_verified_observed_postrace_menu_seed')
    proof={'sources':sources,'rejected_runs':rejected,'conflicting_races':sorted(conflicts),'auxiliary_fallback':aux_proof,'sp_roster_fallback':sp_proof,'saved_seed':seed_proof}
    if include_coverage:
        # Day aggregation is not a hard prerequisite for official result GETs.
        # Preserve the already verified roster even when this diagnostic fails.
        try:
            from diagnostics.kyoto_impl30_day_coverage import combine
            from diagnostics.kyoto_impl30_auxiliary_refresh import saved_slots
            auxiliary,aux_errors=saved_slots(day,repo,key)
            proof["day_source_coverage"]=combine(day,coverage_slots+auxiliary,**({"sp_slots":sp_slots} if sp_slots else {}))
            proof["day_source_coverage"]["authenticated_pc_slots"]=len(coverage_slots)
            proof["day_source_coverage"]["authenticated_auxiliary_slots"]=len(auxiliary)
            proof["day_source_coverage"]["auxiliary_errors"]=aux_errors
            proof["day_source_coverage"]["slot_errors"]=coverage_errors
            if return_coverage_slots:proof["authenticated_coverage_slots"]=coverage_slots+auxiliary
        except Exception as exc:
            proof["day_source_coverage_error"]=type(exc).__name__
    return roster,starts,seed,proof

def official_fetcher(day,*,clock=None,opener=None,pacer=None):
    """Separate evening window. Global access refusal stops further HTTP."""
    clock=clock or (lambda:datetime.now(timezone.utc))
    client=opener or build_opener(NoRedirect(),HTTPCookieProcessor(CookieJar()))
    pacer=pacer or RequestPacer();refused=False;count=0;home_used=False
    def fetch(method,url,token):
        nonlocal refused,count,home_used
        if refused:raise ValueError('prior_access_refusal')
        now=clock()
        if now.strftime('%Y%m%d')!=day or not 10<=now.hour<15:raise ValueError('outside_postrace_window')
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
        if now.strftime('%Y%m%d')!=day or not 10<=now.hour<15:raise ValueError('outside_postrace_window')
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

def recover_prior_navigation(day,repo,key,current_run,root,*,monotonic=time.monotonic):
    """Bounded read-only previous-run feedback, no extra JRA requests.
    Try older exact captures only when newer evidence cannot be reopened.
    A valid empty latest report is authoritative for feedback, not a failure.
    Independent history replay still checks every eligible capture.
    """
    from diagnostics.kyoto_impl30_postrace_replay import WORKFLOW,NAME,saved_navigation_recovery
    end=monotonic()+25
    attempts=[]
    def remaining(cap):
        left=end-monotonic()
        if left<=0:raise TimeoutError('prior_navigation_budget')
        return min(left,cap)
    def api(endpoint):
        return json.loads(subprocess.check_output(['gh','api',endpoint],text=True,stderr=subprocess.DEVNULL,timeout=remaining(5)))
    try:
        idx=api(f'repos/{repo}/actions/workflows/{WORKFLOW}/runs?created={_date(day)}&per_page=100')
        rows=idx['workflow_runs']
        if idx['total_count']!=len(rows) or len(rows)>100 or len({r['id'] for r in rows})!=len(rows):raise ValueError('prior_navigation_index')
        eligible=[r for r in rows if type(r['id']) is int and r['id']>0 and str(r['id'])!=str(current_run) and r.get('head_branch')=='main' and r.get('head_repository',{}).get('full_name')==repo and r.get('path','').split('@',1)[0]=='.github/workflows/'+WORKFLOW and r.get('created_at','')[:10]==_date(day) and r.get('status')=='completed' and r.get('event') in ('schedule','workflow_dispatch') and run_name_matches(r,NAME,WORKFLOW,day)]
        if not eligible:return [],{}, {'state':'NO_PRIOR_COMPLETED_CAPTURE'}
        for run in sorted(eligible,key=lambda r:(r['created_at'],r['id']),reverse=True)[:4]:
            rid=run['id']
            try:
                arts=api(f'repos/{repo}/actions/runs/{rid}/artifacts?per_page=100')
                name=f'kyoto-postrace-{rid}-{day}'
                if arts['total_count']!=len(arts['artifacts']) or len([a for a in arts['artifacts'] if a['name']==name and a['expired'] is False])!=1:raise ValueError('prior_navigation_archive')
                attempt_root=Path(root)/f'prior_{rid}'
                cipher=attempt_root/'cipher';cipher.mkdir(parents=True);raw=attempt_root/'raw'
                subprocess.run(['gh','run','download',str(rid),'--repo',repo,'--name',name,'--dir',str(cipher)],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,check=True,timeout=remaining(15))
                remaining(25)
                decrypt_evidence(cipher,raw,key_hex=key,repo=repo,run_id=str(rid))
                report=saved_navigation_recovery(raw,day)
                attempts.append({'run_id':rid,'state':'AUTHENTICATED'})
                return report['recovery_candidates'],{str(rid):raw},{'state':'AUTHENTICATED_PRIOR_REPLAY','run_id':rid,**report,'attempts':attempts,'fallback_used':len(attempts)>1}
            except Exception as exc:
                attempts.append({'run_id':rid,'state':'REOPEN_FAILED','error_class':type(exc).__name__})
                if monotonic()>=end:break
        return [],{}, {'state':'PRIOR_REPLAY_UNAVAILABLE_FRESH_NAVIGATION_CONTINUES','attempts':attempts,'error_class':attempts[-1]['error_class'] if attempts else 'NoEligibleArchive'}
    except Exception as exc:
        return [],{}, {'state':'PRIOR_REPLAY_UNAVAILABLE_FRESH_NAVIGATION_CONTINUES','error_class':type(exc).__name__,'attempts':attempts}

def recover_inputs_for_capture(day,repo,key):
    """Prior archive lookup is an optional input to raw evening collection."""
    try:
        return recover_inputs(day,repo,key,include_coverage=True,allow_missing_seed=True,recover_sp=True)
    except Exception as exc:
        return ({r:None for r in range(1,13)},{},None,
                {'sources':{},'saved_seed':None,'input_recovery_failure':type(exc).__name__,
                 'state':'RAW_COLLECTION_CONTINUES_WITHOUT_REGISTERED_ROSTER',
                 'prediction_ready':False,'settlement_authorized':False})

def select_capture_seed(day,saved,proof,fetch):
    """Prefer fresh official navigation; a local transport failure must not
    erase an independently authenticated same-day canonical menu seed.
    Never retry a refusal, redirect, or Retry-After response; no extra home GET.
    """
    origin=saved_seed_origin(saved,proof)
    if origin is not None and day!='20261129':
        return saved,origin
    try:
        observed=fetch('GET',PC_HOME,None)
    except (HTTPError,URLError,TimeoutError) as exc:
        failure={'error_class':type(exc).__name__,'fallback_used':False}
        if isinstance(exc,HTTPError):
            failure['http_status']=exc.code
            transient=exc.code in (500,502,503,504) and not (exc.headers and exc.headers.get('Retry-After'))
        elif isinstance(exc,URLError):
            transient=isinstance(exc.reason,TimeoutError)
        else:
            transient=True
        proof['public_seed_failure']=failure
        # Only the same canonical origin, already authenticated by the
        # same-day archive recovery, can supply an alternative menu seed.
        if transient and origin=='https://www.jra.go.jp':
            failure['fallback_used']=True
            failure['selected_seed_sha256']=sha256(saved).hexdigest()
            return saved,origin
        raise
    seed=observed['raw']
    proof['public_seed']={k:observed[k] for k in ('captured_at_utc','requested_url','method')}
    proof['public_seed']['sha256']=sha256(seed).hexdigest()
    return seed,'https://www.jra.go.jp'

def preserve_capture_inputs(raw,seed,proof):
    """Keep the input originals even if later collection/replay fails."""
    if proof is not None and not (raw/'postrace_input_proof.json').exists():
        (raw/'postrace_input_proof.json').write_text(json.dumps(proof,sort_keys=True,ensure_ascii=False),encoding='utf8')
    if seed is not None and not (raw/'postrace_seed.html').exists():
        (raw/'postrace_seed.html').write_bytes(seed)

def main():
    p=argparse.ArgumentParser();p.add_argument('--day',choices=DAYS,required=True);p.add_argument('--out',type=Path,required=True);a=p.parse_args()
    day=a.day;repo=os.environ['GITHUB_REPOSITORY'];rid=os.environ['GITHUB_RUN_ID'];key=os.environ['ARCHIVE_KEY']
    if os.environ.get('KYOTO_TARGET_DAY')!=day or os.environ.get('KYOTO_POSTRACE_HTTP_APPROVED')!='YES' or os.environ.get('GITHUB_EVENT_NAME') not in ('schedule','workflow_dispatch'):raise ValueError('live_postrace_not_authorized')
    now=datetime.now(timezone.utc)
    if now.strftime('%Y%m%d')!=day or not 10<=now.hour<15 or not re.fullmatch(r'[a-fA-F0-9]{64}',key):raise ValueError('postrace_window_or_key_invalid')
    a.out.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='kyoto_postrace_runtime_') as tmp:
        raw=Path(tmp)/'raw'
        seed=None;proof=None;selected_seed=None
        try:
            roster,starts,seed,proof=recover_inputs_for_capture(day,repo,key)
            cutoff=datetime.fromisoformat(_date(day)+'T10:00:00+00:00')
            fetch=official_fetcher(day)
            # Nov28 failures may leave no pre-race seed; retain post-race source
            # independently without certifying missing registered rosters.
            # Sunday uses the actual public www origin verified by incident #141.
            seed,seed_origin=select_capture_seed(day,seed,proof,fetch)
            selected_seed=seed
            navigation,cached,feedback=recover_prior_navigation(day,repo,key,rid,Path(tmp))
            proof['prior_postrace_navigation_feedback']=feedback
            report=collect_day(raw,day=day,seed_raw=seed,seed_sha256=sha256(seed).hexdigest(),
                registered=roster,verified_starts=starts,fetch=fetch,seed_origin=seed_origin,
                clock=lambda:datetime.now(timezone.utc).isoformat(),not_before_utc=cutoff.isoformat(),prior_navigation=navigation)
            preserve_capture_inputs(raw,selected_seed,proof)
            # Re-open current and previous authenticated pages; only the
            # independently reconstructed chain, not earlier PASS flags, is retained.
            from diagnostics.kyoto_impl30_postrace_replay import replay_history
            revisions=replay_history(raw,day=day,repo=repo,key=key,current_run=rid,roster=roster,starts=starts,cached_prior=cached)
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
            # Preserve input evidence even when a later collector step fails.
            # Always attempt encryption of whatever was already saved.
            try:
                preserve_capture_inputs(raw,selected_seed,proof)
            finally:
                encrypt_evidence(raw,a.out,key_hex=key,repo=repo,run_id=rid)
    print('POSTRACE_ENCRYPTED_SOURCE_ONLY=TRUE')
if __name__=='__main__':main()
