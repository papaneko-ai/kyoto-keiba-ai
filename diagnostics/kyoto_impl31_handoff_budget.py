"""Weekend-only bounded evidence handoff. No JRA HTTP or source mutation.

Each metadata/artifact worker has a killable process group and a shared wall
clock deadline; a slow download or parser cannot block the Saturday policy.
Historical C12 behavior is kept for Nov21. Only verified decrypted evidence
is merged; authorized manual runs remain separate from scheduled counts.
"""
from __future__ import annotations
import json, os, signal, subprocess, sys, tempfile, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

BUDGET_SECONDS = 600
WORKERS = 6
METADATA_CAP = 65
ARTIFACT_CAP = 180

def _worker(kind, day, repo, rid, lane, sp_context=None,planning_checkpoint=None):
    from diagnostics.kyoto_impl25_c12_all_runs_handoff import _gh, _download, WEEKENDS, _date
    if kind in ('index','metadata','generic-index') and repo != 'papaneko-ai/kyoto-keiba-ai':raise ValueError('metadata_repo_mismatch')
    from diagnostics.kyoto_repair_control import recover_collection
    if kind == 'generic-index':
        # Same meeting identity is established from the generic run title.
        # Only a recent metadata page is needed for optional SP feedback.
        # No whole-history completeness is claimed or required for acquisition.
        from diagnostics.kyoto_meeting_source_index import GENERIC
        return _gh(f"repos/{repo}/actions/workflows/{GENERIC}/runs?branch=main&event=workflow_dispatch&per_page=100")
    if kind == 'index':
        if lane == 'aux':
            from diagnostics.kyoto_impl30_auxiliary_refresh import WORKFLOW
            filename = WORKFLOW
        else:
            filename = WEEKENDS[day][1]
        trace=[]
        doc=recover_collection(f'actions/workflows/{filename}/runs?created={_date(day)}&per_page=100','workflow_runs',trace=trace)
        doc['metadata_recovery']=trace
        return doc
    if kind == 'metadata':
        jt=[];at=[]
        j = recover_collection(f'actions/runs/{rid}/jobs?per_page=100','jobs',trace=jt)
        a = recover_collection(f'actions/runs/{rid}/artifacts?per_page=100','artifacts',trace=at)
        for doc, field in ((j, 'jobs'), (a, 'artifacts')):
            if not isinstance(doc[field], list) or doc['total_count'] != len(doc[field]) or any(not isinstance(x,dict) for x in doc[field]):
                raise ValueError('incomplete_metadata')
        return {'jobs': j['jobs'], 'artifacts': a['artifacts'],'metadata_recovery':{'jobs':jt,'artifacts':at}}
    with tempfile.TemporaryDirectory(prefix='kyoto_bounded_handoff_') as tmp:
        root = Path(tmp); cipher = root/'cipher'; cipher.mkdir()
        if kind in ('lane','plan-pc'):
            from diagnostics.kyoto_weekend_day21_artifact_triage import assess_lane
            _download(rid, f'kyoto-{lane.lower()}-{rid}-{day}', cipher, repo)
            return assess_lane(cipher, day=day, channel=lane, key=os.environ.get('ARCHIVE_KEY',''), repo=repo, run_id=str(rid),sp_context=sp_context,planning_only=kind=='plan-pc',planning_checkpoint=planning_checkpoint)
        if kind == 'aux':
            from diagnostics.kyoto_nov15_encrypted_evidence import decrypt_evidence
            from diagnostics.kyoto_impl30_day_coverage import extract_slot
            _download(rid, f'kyoto-auxiliary-{rid}-{day}', cipher, repo)
            raw = root/'raw'
            decrypt_evidence(cipher, raw, key_hex=os.environ.get('ARCHIVE_KEY',''), repo=repo, run_id=str(rid))
            receipt = json.loads((raw/'receipt.json').read_text())
            if receipt.get('day') != day or receipt.get('schema') != 'kyoto_impl30_auxiliary_refresh.v1':
                raise ValueError('auxiliary_identity')
            return extract_slot(raw, day, rid)
    raise ValueError('unknown_worker_kind')

def _planning_checkpoint(path,day,rid,lane):
    """Read only the atomic output of the current isolated PC worker."""
    if lane!="PC" or not path.is_file() or path.is_symlink():return None
    try:
        if path.stat().st_size>2_000_000:return None
        v=json.loads(path.read_text(encoding="utf8"));s=v.get("market_planning_slot",{})
        if (v.get("channel")!="PC" or v.get("day")!=day or
            v.get("state")!="RACE_START_PLANNING_ORIGINALS_RECHECKED_ONLY" or
            v.get("ciphertext_authenticated") is not True or v.get("source_original_sha_utc_checked") is not True or
            v.get("official_live_market_accepted") is not False or v.get("prediction_ready") is not False or
            s.get("day")!=day or s.get("run_id")!=str(rid) or s.get("market_planning_only") is not True or
            s.get("market_replay_complete") is not False or not isinstance(s.get("races"),dict) or not s["races"]):
            return None
        return v
    except (OSError,ValueError,TypeError,AttributeError):return None

def _invoke(task, end, clock=time.monotonic):
    kind, day, repo, rid, lane = task[:5]
    context=task[5] if len(task)==6 else None
    cap = METADATA_CAP if kind in ('index','metadata','generic-index') else ARTIFACT_CAP
    remaining = min(cap, end-clock())
    if remaining <= 0:
        return {'error_class':'HANDOFF_DEADLINE_EXHAUSTED'}
    # No secrets on command line. A killed worker and its gh children share an
    # isolated process group; no thread can wait indefinitely for a parser.
    try:
        with tempfile.TemporaryDirectory(prefix='kyoto_handoff_result_') as tmp:
            out = Path(tmp)/'result.json'
            def partial():
                return _planning_checkpoint(out.with_name("planning_checkpoint.json"),day,rid,lane) if kind=="plan-pc" else None
            cmd = [sys.executable,'-m','diagnostics.kyoto_impl31_handoff_budget',kind,day,repo,str(rid),lane,str(out)]
            if context is not None:
                p=Path(tmp)/'sp_context.json';p.write_text(json.dumps(context,allow_nan=False),encoding='utf8');cmd.append(str(p))
            # When imported normally __name__ is the stable module name.
            with subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True, env={**os.environ,"TMPDIR":tmp}) as proc:
                try:
                    proc.wait(timeout=max(0.001,min(remaining,end-clock())))
                except subprocess.TimeoutExpired:
                    try: os.killpg(proc.pid,signal.SIGKILL)
                    except ProcessLookupError: pass
                    proc.wait()
                    return partial() or {'error_class':'HANDOFF_WORKER_TIMEOUT'}
                if proc.returncode != 0 or not out.is_file():
                    return partial() or {'error_class':'HANDOFF_WORKER_FAILED'}
                value=json.loads(out.read_text())
                if kind=="plan-pc" and "market_planning_slot" not in value:
                    return partial() or value
                return value
    except Exception as exc:
        return {'error_class':type(exc).__name__}

def _index(response, day, repo, name, filename):
    from diagnostics.kyoto_impl25_c12_all_runs_handoff import _date,run_name_matches
    if not isinstance(response,dict): return [],False,None
    rows=response.get('workflow_runs',[])
    if not isinstance(rows,list): return [],False,None
    total=response.get('total_count')
    complete=type(total) is int and total==len(rows) and len(rows)<=400
    seen=set(); verified=[]
    for r in rows[:400]:
        if not isinstance(r,dict): complete=False; continue
        rid=r.get('id')
        if (type(rid) is not int or rid<=0 or rid in seen or not run_name_matches(r,name,filename,day)
            or str(r.get('created_at',''))[:10]!=_date(day)
            or not isinstance(r.get('head_repository'),dict) or r['head_repository'].get('full_name')!=repo
            or str(r.get('path','')).split('@',1)[0]!='.github/workflows/'+filename):
            complete=False; continue
        seen.add(rid); verified.append(r)
    return sorted(verified,key=lambda r:(r['created_at'],r['id'])),complete,total

def gather_bounded(day, repo, *, invoke=_invoke, clock=time.monotonic, budget=BUDGET_SECONDS):
    from diagnostics.kyoto_impl25_c12_all_runs_handoff import WEEKENDS,summarize
    from diagnostics.kyoto_impl30_auxiliary_refresh import NAME,WORKFLOW
    from diagnostics.kyoto_impl30_day_coverage import combine
    end=clock()+budget
    def batch(tasks):
        with ThreadPoolExecutor(max_workers=WORKERS) as pool:
            pending=[pool.submit(invoke,t,end) for t in tasks]
            return [f.result() for f in pending]
    def task(kind,rid=0,lane='main'): return kind,day,repo,rid,lane
    main,aux=batch([task('index'),task('index',lane='aux')])
    name,filename,_=WEEKENDS[day]
    runs,complete,total=_index(main,day,repo,name,filename)
    auxiliaries,aux_complete,_=_index(aux,day,repo,NAME,WORKFLOW)
    entries=[{'run':r} for r in runs]
    active=[e for e in entries if e['run'].get('status')=='completed' and e['run'].get('event') in ('schedule','workflow_dispatch')]
    metadata=batch([task('metadata',e['run']['id']) for e in active])
    work=[]; destinations=[]; aux_errors=[]; aux_slots=[]; sp_work=[];sp_dest=[]
    if not aux_complete: aux_errors.append({'error_class':'AUXILIARY_RUN_INDEX_INCOMPLETE'})
    for e,m in zip(active,metadata):
        if 'jobs' not in m or 'artifacts' not in m:
            e['metadata_error']=m.get('error_class','METADATA_UNAVAILABLE'); continue
        e.update(m,source_assessment={})
        for lane in ('PC','SP'):
            rid=e['run']['id']; expected=f'kyoto-{lane.lower()}-{rid}-{day}'
            found=[a for a in m['artifacts'] if a.get('name')==expected and a.get('expired') is False]
            if len(found)!=1:
                e['source_assessment'][lane]={'state':'EXACT_ARTIFACT_NOT_FOUND_OR_AMBIGUOUS'};continue
            if day=='20261129' and lane=='SP':sp_work.append(task('lane',rid,lane));sp_dest.append(e)
            else:work.append(task('lane',rid,lane));destinations.append((e,lane))
    for r in auxiliaries:
        if r.get('event') not in ('schedule','workflow_dispatch'):continue
        if r.get('status')!='completed':
            aux_errors.append({'run_id':r['id'],'error_class':'AUXILIARY_RUN_UNFINISHED'});continue
        work.append(task('aux',r['id']));destinations.append((r,None))
    for (dest,lane),value in zip(destinations,batch(work)):
        if lane is not None:
            if 'state' not in value: value={'state':'ARTIFACT_DOWNLOAD_FAILED','error_class':value.get('error_class','INVALID_WORKER_RESULT')}
            dest['source_assessment'][lane]=value
        elif value.get('day')==day and value.get('run_id')==str(dest['id']) and isinstance(value.get('races'),dict):
            aux_slots.append(value)
        else: aux_errors.append({'run_id':dest['id'],'error_class':value.get('error_class','AUXILIARY_WORKER_INVALID')})
    # Reuse the already reopened PC/auxiliary slots. SP originals are downloaded
    # exactly once, with an independent authenticated cutoff/roster context.
    if sp_work:
        from diagnostics.kyoto_impl39_sp_market_union import context
        pc_slots=[]
        for e in entries:
            v=e.get('source_assessment',{}).get('PC',{});s=v.get('day_coverage_slot')
            if v.get('ciphertext_authenticated') is True and v.get('source_original_sha_utc_checked') is True and isinstance(s,dict) and s.get('day')==day and s.get('run_id')==str(e['run']['id']):pc_slots.append(s)
        bound=context(pc_slots+aux_slots,day)
        for dest,v in zip(sp_dest,batch([t+(bound,) for t in sp_work])):
            dest['source_assessment']['SP']=v if 'state' in v else {'state':'ARTIFACT_DOWNLOAD_FAILED','error_class':v.get('error_class','INVALID_WORKER_RESULT')}
    report=summarize(day,entries,total_count=total,pagination_complete=complete)
    slots=[]; manual=[]
    for e in entries:
        source=e.get('source_assessment',{}).get('PC',{})
        slot=source.get('day_coverage_slot')
        verified=(source.get('ciphertext_authenticated') is True and source.get('source_original_sha_utc_checked') is True and isinstance(slot,dict) and slot.get('day')==day and slot.get('run_id')==str(e['run']['id']))
        if verified: slots.append(slot)
        if e['run'].get('event')=='workflow_dispatch':
            manual.append({'run_id':e['run']['id'],'authenticated_pc_slot':verified,'state':e.get('metadata_error',source.get('state','NO_SOURCE_ASSESSMENT'))})
    report['manual_source_assessment']=manual
    from diagnostics.kyoto_impl39_dispatch_slots import observe
    report['external_dispatch_slot_ledger']={'morning':observe(day,entries,complete=complete),'afternoon':observe(day,[{'run':r} for r in auxiliaries],complete=aux_complete,family='afternoon',aux_ids={int(s['run_id']) for s in aux_slots})}
    from diagnostics.kyoto_impl30_nextday_adaptation import confirmed_failure_lanes
    report['manual_failure_assessment']=[{**failure,'event':'workflow_dispatch','head_branch':'main','created_at':e['run']['created_at']}
        for e in active if e['run'].get('event')=='workflow_dispatch' and e['run'].get('head_branch')=='main'
        for failure in confirmed_failure_lanes(e['run'],e.get('jobs',[]))]
    # Preserve the separate independently authenticated SP evidence; never
    # promote structural roster observations into the PC/model denominator.
    from diagnostics.kyoto_impl32_sp_handoff import aggregate
    try:
        report['independent_sp_source_coverage']=aggregate(day,entries)
    except (ValueError,TypeError,KeyError,AttributeError) as exc:
        report['independent_sp_source_coverage_error']=type(exc).__name__
    report['authenticated_applied_policies']=[{'run_id':e['run']['id'],'event':e['run']['event'],'channel':lane,'policy':v['applied_policy']} for e in entries for lane,v in e.get('source_assessment',{}).items() if v.get('ciphertext_authenticated') is True and v.get('source_original_sha_utc_checked') is True and isinstance(v.get('applied_policy'),dict)]
    report['metadata_recovery']={'main':main.get('metadata_recovery',[]) if isinstance(main,dict) else [],'auxiliary':aux.get('metadata_recovery',[]) if isinstance(aux,dict) else [],'runs':[{'run_id':e['run']['id'],'trace':e.get('metadata_recovery')} for e in entries if e.get('metadata_recovery')]}
    report['handoff_budget']={'limit_seconds':budget,'worker_limit':WORKERS,'source_tasks':len(work)+len(sp_work),'main_index_complete':complete,'auxiliary_index_complete':aux_complete,'deadline_exhausted':clock()>=end}
    try:
        sp_slots=[]
        for e in entries:
            v=e.get('source_assessment',{}).get('SP',{});s=v.get('sp_market_slot')
            if v.get('ciphertext_authenticated') is True and v.get('source_original_sha_utc_checked') is True and isinstance(s,dict) and s.get('day')==day and s.get('run_id')==str(e['run']['id']):sp_slots.append(s)
        coverage=combine(day,slots+aux_slots,sp_slots=sp_slots)
        if day=='20261129':report['sp_market_replay_slots']=len(sp_slots)
        coverage.update(authenticated_pc_slots=len(slots),authenticated_auxiliary_slots=len(aux_slots),auxiliary_errors=aux_errors,all_scheduled_run_metadata_screened=report['all_run_metadata_screened'],expected_scheduled_slots=report['expected_schedule_count'],unassessed_pc_slots=max(0,report['observed_schedule_count']-sum(1 for e in entries if e['run'].get('event')=='schedule' and any(s['run_id']==str(e['run']['id']) for s in slots))))
        report['day_source_coverage']=coverage
    except Exception as exc: report['day_source_coverage_error']=type(exc).__name__
    return report

if __name__=='__main__':
    kind,day,repo,rid,lane,out=sys.argv[1:7]
    try:
        ctx=json.loads(Path(sys.argv[7]).read_text(encoding='utf8')) if len(sys.argv)==8 else None
        def checkpoint(value):
            path=Path(out).with_name("planning_checkpoint.json")
            staging=path.with_suffix(".tmp")
            staging.write_text(json.dumps(value,sort_keys=True,allow_nan=False),encoding="utf8")
            staging.replace(path)
        result=_worker(kind,day,repo,int(rid),lane,ctx,
            planning_checkpoint=checkpoint if kind=="plan-pc" else None)
    except Exception as exc: result={'error_class':type(exc).__name__}
    Path(out).write_text(json.dumps(result,sort_keys=True,allow_nan=False),encoding='utf8')
