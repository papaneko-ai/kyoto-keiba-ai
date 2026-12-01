"""Meeting-scoped source handoff from authenticated stored originals.

Read-only GitHub metadata/artifact access. No JRA HTTP, no DB writes. The
meeting date is content identity, not the date an archive was uploaded.
PC/aux and independently observed SP evidence are combined by existing
original-byte readers. A bad artifact or incomplete index is local.
"""
from __future__ import annotations
import argparse,json,os,re,subprocess,tempfile,time,copy,hashlib
from pathlib import Path
from diagnostics.kyoto_acquisition_context import require_meeting_day
from diagnostics.kyoto_nov15_encrypted_evidence import decrypt_evidence
from diagnostics.kyoto_impl30_day_coverage import extract_slot,combine,digest
from diagnostics.kyoto_impl39_sp_market_union import context,assess
from diagnostics.kyoto_weekend_postflight import check_originals
from diagnostics.kyoto_impl31_sp_saved_roster_audit import assess_checked,inspect_heading
from diagnostics.kyoto_impl30_nextday_adaptation import make
from diagnostics.kyoto_meeting_condition_union import read as read_condition,combine as combine_conditions

# Previously verified isolated research original, not a future date allowlist.
MOISTURE_RESEARCH={"day":"20261129","run_id":46231227851,"artifact_id":15298355971,
    "head_sha":"fd75749dd1dab0331570c36184265294ed65792f",
    "source_sha256":"ad462a714b8602f1ff504ea8a3f01ff564385c9c2f2adaad06c7371c1eb99a7e"}
def fixed_moisture_research(day,rid,item,run,repo):
    f=MOISTURE_RESEARCH
    return (day==f["day"] and rid==f["run_id"] and item["id"]==f["artifact_id"]
        and run.get("id")==rid and run.get("head_sha")==f["head_sha"]
        and run.get("head_repository",{}).get("full_name")==repo
        and run.get("head_branch")=="proof/impl44-moisture-fragment-source"
        and run.get("event")=="push" and run.get("status")=="completed"
        and str(run.get("path","")).split("@",1)[0]==".github/workflows/impl44-moisture-source-proof.yml")

def write_stage_checkpoint(out,stage,payload):
    """Retain independently evaluated evidence before any later replay.
    Partial reports never carry a signed adaptation policy or release credit.
    """
    if stage not in ("daytime_condition","postrace","workout"):raise ValueError("handoff_checkpoint_stage")
    data=json.dumps(payload,ensure_ascii=False,sort_keys=True,separators=(",",":"),allow_nan=False).encode("utf8")
    doc={"schema":"kyoto_handoff_stage_checkpoint.v1","stage":stage,
         "payload_sha256":hashlib.sha256(data).hexdigest(),"payload":payload,
         "complete_handoff":False,"full_acquisition_certified":False,
         "adaptation_policy_signed":False}
    out=Path(out);out.mkdir(exist_ok=True)
    path=out/f"checkpoint_{stage}.json"
    temp=None
    try:
        with tempfile.NamedTemporaryFile(mode="w",encoding="utf8",dir=out,prefix=".checkpoint-",delete=False) as f:
            temp=Path(f.name);json.dump(doc,f,ensure_ascii=False,sort_keys=True,separators=(",",":"),allow_nan=False);f.flush();os.fsync(f.fileno())
        os.replace(temp,path)
    finally:
        if temp is not None and temp.exists():temp.unlink()
    return path

def gather(day,*,repo,key,api,download,next_day=None,clock=time.monotonic,deadline=None,postrace_loader=None,workout_loader=None,read_archive=None,prefer_producer_indexes=False,stage_checkpoint=None):
    require_meeting_day(day)
    if next_day is not None:
        require_meeting_day(next_day)
        if next_day<=day:raise ValueError("invalid_next_meeting")
    if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+",repo):raise ValueError("invalid_repository")
    if deadline is None:deadline=clock()+600
    errors=[];seen={};conflicts=set();page=1;index_complete=False
    # Reopen each discovered page before asking for another inventory page.
    # A slow, expanding repository-wide index must not starve actual replay.
    # Retain contributions by (run,lane) until duplicate identities are resolved.
    slot_entries={};sp_pending={};sp_entries={};condition_entries={};receipt_entries={};run_meta={};named_entries={};raw_entries={}
    embedded_sp_pending={};embedded_sp_entries={};embedded_named={}
    budget_exhausted=False
    def named_rows(raw,lane,slot):
        result={}
        for n,row in slot.get("races",{}).items():
            try:
                race=int(n)
                if lane=="sp":
                    named=inspect_heading((raw/f"r{race:02d}_official_sp_racecard.html").read_bytes(),day,race)
                else:
                    item=json.loads((raw/"g03_receipt.json").read_text(encoding="utf8"))["races"][n]
                    if item.get("state")=="ORIGINAL_SAVED_PENDING_PARSE":
                        from diagnostics.kyoto_g03_all_races import parse
                        original=(raw/f"g03_official_racecard_{race:02d}.html").read_bytes()
                        if sha256(original).hexdigest()!=item["original_sha256"]:continue
                        item=parse(original,day,race,item["source_url"],item["captured_at_utc"])
                    runners=item["runners"]
                    named=tuple((x["number"],x["frame"],x["name"]) for x in runners)
                if digest(named)==row.get("named_roster_digest"):result[race]=named
            except (ValueError,KeyError,TypeError,OSError,AttributeError):continue
        return result
    def mark_budget():
        nonlocal budget_exhausted
        if not budget_exhausted:
            errors.append({"stage":"ARCHIVE_READ_BUDGET_EXHAUSTED"})
            budget_exhausted=True
    def inventory_pages():
        if prefer_producer_indexes:
            from diagnostics.kyoto_meeting_source_index import preferred_artifact_pages
            try:
                for rows in preferred_artifact_pages(day,repo,api,errors):
                    if clock()>=deadline:return
                    yield True,{"artifacts":rows}
            except Exception as exc:errors.append({"stage":"PREFERRED_PRODUCER_INDEX","error_class":type(exc).__name__})
        # Retain the original compatibility path for legacy/isolated archives
        # and unavailable producer metadata; never download an identical ID twice.
        p=1
        while clock()<deadline:
            try:
                response=api(f"repos/{repo}/actions/artifacts?per_page=100&page={p}")
                rows=response["artifacts"]
                if not isinstance(rows,list):raise ValueError("artifact_index_shape")
            except Exception as exc:
                errors.append({"stage":"ARTIFACT_INDEX","error_class":type(exc).__name__});return
            yield False,response
            total=response.get("total_count")
            if len(rows)<100 or (type(total) is int and p*100>=total):return
            p+=1
    with tempfile.TemporaryDirectory(prefix="kyoto_generic_handoff_") as tmp:
        for preferred,response in inventory_pages():
            rows=response["artifacts"]
            batch=set()
            for a in rows:
                if not isinstance(a,dict) or a.get("expired") is not False:continue
                m=re.fullmatch(r"kyoto-(pc|sp|auxiliary|cushion|moisture|moisture-research)-([1-9][0-9]*)-([0-9]{8})",str(a.get("name","")))
                if not m or m[3]!=day:continue
                lane,rid=m[1],int(m[2]);wr=a.get("workflow_run")
                if not isinstance(wr,dict) or wr.get("id")!=rid:
                    errors.append({"lane":lane,"run_id":rid,"stage":"ARTIFACT_RUN_BINDING"});continue
                ident=(rid,lane)
                if type(a.get("id")) is not int or a["id"]<=0:
                    errors.append({"lane":lane,"run_id":rid,"stage":"ARTIFACT_ID"});continue
                if ident in seen:
                    if seen[ident]["id"]!=a["id"] and ident not in conflicts:
                        conflicts.add(ident)
                        errors.append({"run_id":rid,"lane":lane,"stage":"DUPLICATE_ARTIFACT_IDENTITY"})
                    continue
                seen[ident]={"id":a["id"],"name":a["name"]}
                batch.add(ident)
            if not preferred:
                total=response.get("total_count")
                if type(total) is int and page*100>=total:index_complete=True
                elif len(rows)<100:index_complete=(type(total) is int and total<=(page-1)*100+len(rows))
            # Each family retains its own originals. SP is decrypted now and
            # assessed once after the PC context has been assembled; no repeat
            # network downloads and no dependency on completion of the index.
            for ident in sorted(batch,key=lambda x:((0 if x[1] in ("pc","auxiliary") else 1 if x[1] in ("cushion","moisture","moisture-research") else 2),x[0],x[1])):
                rid,lane=ident
                if ident in conflicts:continue
                if clock()>=deadline:mark_budget();break
                try:
                    if rid not in run_meta:run_meta[rid]=api(f"repos/{repo}/actions/runs/{rid}")
                    run=run_meta[rid];item=seen[ident]
                    historical=lane=="moisture-research" and fixed_moisture_research(day,rid,item,run,repo)
                    if not historical and (lane=="moisture-research" or run.get("id")!=rid or run.get("head_repository",{}).get("full_name")!=repo
                        or run.get("head_branch")!="main" or run.get("event") not in (("schedule","workflow_dispatch","workflow_run") if lane in ("cushion","moisture") else ("schedule","workflow_dispatch"))
                        or not str(run.get("path","")).split("@",1)[0].startswith(".github/workflows/")):
                        raise ValueError("run_provenance")
                    folder=Path(tmp)/f"{rid}-{lane}";folder.mkdir();cipher=folder/"cipher";cipher.mkdir();raw=folder/"raw"
                    archive_sha=None
                    if read_archive is not None and lane in ("pc","sp","auxiliary"):
                        # Reuse the canonical archive reader, retaining its
                        # verified ZIP digest and already authenticated bytes.
                        try:
                            verified_folder=folder/"verified";verified_folder.mkdir()
                            raw,archive_sha=read_archive(day,str(rid),lane,item["id"],verified_folder,key)
                        except Exception as exc:
                            errors.append({"run_id":rid,"lane":lane,"stage":"SEMANTIC_ARCHIVE_READER_FALLBACK","error_class":type(exc).__name__})
                            raw=folder/"raw"
                    if archive_sha is None:
                        download(rid,item["name"],cipher)
                        decrypt_evidence(cipher,raw,key_hex=key,repo=repo,run_id=str(rid),day=day)
                    receipt=json.loads((raw/"receipt.json").read_text(encoding="utf8"))
                    if receipt.get("day")!=day:raise ValueError("source_receipt_meeting")
                    info={"run_id":rid,"lane":lane,"artifact_id":item["id"],"run_conclusion":run.get("conclusion"),"authenticated_originals":True}
                    if archive_sha is not None:info["archive_sha256"]=archive_sha
                    if lane in ("cushion","moisture","moisture-research"):
                        workflow=str(run.get("path","")).split("@",1)[0]
                        allowed={".github/workflows/kyoto-meeting-condition-source.yml", ".github/workflows/kyoto-20261128-29-cushion-source.yml" if lane=="cushion" else ".github/workflows/kyoto-moisture-source.yml"}
                        if not historical and workflow not in allowed:raise ValueError("condition_workflow_identity")
                        family="moisture" if historical else lane
                        obs=read_condition(family,raw,day)
                        if historical and (receipt.get("research_only") is not True or obs["source_sha256"]!=MOISTURE_RESEARCH["source_sha256"]):raise ValueError("historical_original_identity")
                        condition_entries[ident]={"run_id":rid,"artifact_id":item["id"],"lane":family,"observation":obs,"source_kind":"HISTORICAL_RESEARCH" if historical else "AUTHENTICATED_CAPTURE"}
                        receipt_entries[ident]={**info,"replayed_condition":True}
                    elif lane=="sp":
                        if receipt.get("channel")!="SP":raise ValueError("source_receipt_channel")
                        sp_pending[ident]=(raw,info)
                    else:
                        if lane=="pc" and receipt.get("channel") not in ("PC",None):raise ValueError("source_receipt_channel")
                        if lane=="auxiliary" and receipt.get("schema")!="kyoto_impl30_auxiliary_refresh.v1":raise ValueError("source_receipt_channel")
                        if lane=="pc" and str(run.get("path","")).split("@",1)[0]==".github/workflows/kyoto-meeting-source.yml" and (raw/"sp_discovery_receipt.json").is_file() and any(raw.glob("r*_sp_receipt.json")):
                            embedded_sp_pending[ident]=(raw,info)
                        slot=extract_slot(raw,day,rid)
                        slot_entries[ident]=slot
                        receipt_entries[ident]={**info,"replayed_races":len(slot.get("races",{}))}
                        named_entries[ident]=named_rows(raw,lane,slot)
                        raw_entries[ident]=(raw,info)
                except Exception as exc:
                    errors.append({"run_id":rid,"lane":lane,"stage":"ARCHIVE_REPLAY","error_class":type(exc).__name__})
            if budget_exhausted:break
            if not preferred:
                if index_complete or len(rows)<100:break
                page+=1
        if not index_complete and clock()>=deadline:mark_budget()
        slots=[slot_entries[k] for k in sorted(slot_entries) if k not in conflicts]
        pc_context=context(slots,day)
        # Local replay of already authenticated SP bytes is independent of the
        # network discovery deadline. An incomplete index is not a data veto.
        for ident,(raw,info) in sorted(sp_pending.items()):
            if ident in conflicts:continue
            rid,lane=ident
            try:
                post=check_originals(raw,day=day,channel="SP")
                if post.get("state")=="SP_PROVENANCE_REJECTED":raise ValueError("sp_provenance")
                slot=assess(raw,day,rid,post,assess_checked(raw,day,post),pc_context)
                if slot.get("races") or slot.get("sp_card_weight_observations") or slot.get("market_original_observations"):sp_entries[ident]=slot
                raw_entries[ident]=(raw,info)
                receipt_entries[ident]={**info,"replayed_races":len(slot.get("races",{}))}
                named_entries[ident]=named_rows(raw,lane,slot)
            except Exception as exc:
                errors.append({"run_id":rid,"lane":lane,"stage":"ARCHIVE_REPLAY","error_class":type(exc).__name__})
        # A PC archive can contain independently observed SP fallback bytes.
        # Use the same SP original reader with the authenticated parent run;
        # do not manufacture a second artifact identity or replace PC proof.
        for ident,(raw,info) in sorted(embedded_sp_pending.items()):
            if ident in conflicts:continue
            rid,lane=ident
            try:
                post=check_originals(raw,day=day,channel="SP")
                if post.get("state")=="SP_PROVENANCE_REJECTED":raise ValueError("embedded_sp_provenance")
                slot=assess(raw,day,rid,post,assess_checked(raw,day,post),pc_context)
                if slot.get("races") or slot.get("sp_card_weight_observations") or slot.get("market_original_observations"):
                    embedded_sp_entries[ident]=slot
                    embedded_named[ident]=named_rows(raw,"sp",slot)
                    if ident not in receipt_entries:
                        receipt_entries[ident]={**info,"replayed_races":0,"pc_replay_unestablished":True}
                        raw_entries[ident]=(raw,info)
                    receipt_entries[ident]["embedded_sp_replayed_races"]=len(slot.get("races",{}))
                    receipt_entries[ident]["embedded_sp_market_originals"]=len(slot.get("market_original_observations",[]))
            except Exception as exc:
                errors.append({"run_id":rid,"lane":lane,"stage":"EMBEDDED_SP_REPLAY","error_class":type(exc).__name__})
        sp_slots=[sp_entries[k] for k in sorted(sp_entries) if k not in conflicts]+[embedded_sp_entries[k] for k in sorted(embedded_sp_entries) if k not in conflicts]
        conditions=[condition_entries[k] for k in sorted(condition_entries) if k not in conflicts]
        receipts=[receipt_entries[k] for k in sorted(receipt_entries,key=lambda x:((0 if x[1] in ("pc","auxiliary") else 1 if x[1]=="sp" else 2),x[0],x[1])) if k not in conflicts]
        named_candidates={}
        for ident,rows in sorted(named_entries.items()):
            if ident not in conflicts:
                for race,named in rows.items():named_candidates.setdefault(race,[]).append(named)
        for ident,rows in sorted(embedded_named.items()):
            if ident not in conflicts:
                for race,named in rows.items():named_candidates.setdefault(race,[]).append(named)
        coverage=combine(day,slots,sp_slots=sp_slots)
        # Condition observations need a race start, not a horse denominator.
        # Reopen authenticated PC headers for missing roster cases only.
        try:
            from diagnostics.kyoto_condition_cutoff_replay import attach_cutoffs
            coverage=attach_cutoffs(day,coverage,{k:v for k,v in raw_entries.items() if k not in conflicts})
        except Exception as exc:
            errors.append({"stage":"INDEPENDENT_CONDITION_CUTOFF","error_class":type(exc).__name__})
        semantic_weight={"state":"NOT_EVALUATED","full_acquisition_certified":False}
        try:
            from diagnostics.kyoto_meeting_weight_adapter import overlay
            coverage,semantic_weight=overlay(day,coverage,sp_slots,{k:v for k,v in raw_entries.items() if k not in conflicts},named_candidates,key)
        except Exception as exc:
            semantic_weight={"state":"LOCAL_SEMANTIC_ADAPTER_FAILURE","error_class":type(exc).__name__,"full_acquisition_certified":False}
    coverage["authenticated_sp_slots"]=len(sp_slots)
    # Keep independent condition evidence even if not usable at prediction time.
    # Condition aggregation failure cannot erase the core source coverage.
    try:condition_union=combine_conditions(day,coverage,conditions)
    except Exception as exc:condition_union={"day":day,"error_class":type(exc).__name__,"observations":[],"full_data_acquisition_certified":False}
    def preserve(stage,**extra):
        if stage_checkpoint is None:return
        payload={"day":day,"source_only":True,"source_network_requests":0,
            "archive_receipts":receipts,"archive_errors":errors,
            "day_source_coverage":coverage,"weight_semantic_union":semantic_weight,
            "condition_sources":conditions,"condition_union":condition_union,
            "market_original_observations":[v for slot in [*slots,*sp_slots] for v in slot.get("market_original_observations",[])],
            **extra}
        try:stage_checkpoint(stage,copy.deepcopy(payload))
        except Exception as exc:errors.append({"stage":"STAGE_CHECKPOINT","checkpoint":stage,"error_class":type(exc).__name__})
    preserve("daytime_condition")
    postrace_union={"state":"NOT_REQUESTED","full_data_acquisition_certified":False}
    if postrace_loader is not None:
        try:coverage,postrace_union=postrace_loader(day,copy.deepcopy(coverage),named_candidates)
        except Exception as exc:postrace_union={"state":"LOCAL_REPLAY_FAILURE","error_class":type(exc).__name__,"full_data_acquisition_certified":False}
    preserve("postrace",postrace_union=postrace_union)
    workout_union={"state":"NOT_REQUESTED","full_data_acquisition_certified":False}
    if workout_loader is not None:
        try:workout_union=workout_loader(day,coverage,named_candidates)
        except Exception as exc:workout_union={"state":"LOCAL_REPLAY_FAILURE","error_class":type(exc).__name__,"full_data_acquisition_certified":False}
    preserve("workout",postrace_union=postrace_union,workout_union=workout_union)
    return {"schema":"kyoto_meeting_handoff.v1","day":day,"next_day":next_day,
        "recovery_basis":"INDEPENDENT_MARKET_FAMILIES_V1",
        "github_run_listing_complete":index_complete,
        "producer_index_preferred":prefer_producer_indexes,
        "all_run_metadata_screened":index_complete and not errors,
        "archive_receipts":receipts,"archive_errors":errors,
        "day_source_coverage":coverage,"weight_semantic_union":semantic_weight,
        "market_original_observations":[v for slot in [*slots,*sp_slots] for v in slot.get("market_original_observations",[])],
        "condition_sources":conditions,"condition_union":condition_union,"postrace_union":postrace_union,"workout_union":workout_union,
        "source_only":True,"source_network_requests":0,"full_data_acquisition_certified":False}

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--day",required=True,type=require_meeting_day)
    p.add_argument("--next-day",type=require_meeting_day)
    p.add_argument("--out",type=Path,required=True)
    a=p.parse_args()
    repo=os.environ["GITHUB_REPOSITORY"];key=os.environ["ARCHIVE_KEY"]
    deadline=time.monotonic()+600
    def timeout(maximum):
        remaining=deadline-time.monotonic()
        if remaining<=0:raise TimeoutError("handoff_deadline")
        return min(maximum,remaining)
    def api(path):
        return json.loads(subprocess.check_output(["gh","api",path],text=True,stderr=subprocess.DEVNULL,timeout=timeout(15)))
    def download(rid,name,folder):
        subprocess.run(["gh","run","download",str(rid),"--repo",repo,"--name",name,"--dir",str(folder)],check=True,
            stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=timeout(90))
    def postrace_loader(day,coverage,candidates):
        # A fresh archive-replay allowance is independent of the daytime
        # history reader. Source errors remain local to the postrace report.
        from diagnostics.kyoto_meeting_postrace_union import build
        end=time.monotonic()+360
        def gh(path,binary=False):
            remaining=end-time.monotonic()
            if remaining<=0:raise TimeoutError("postrace_union_deadline")
            raw=subprocess.check_output(["gh","api",f"repos/{repo}/{path}"],stderr=subprocess.DEVNULL,timeout=min(35,remaining))
            return raw if binary else json.loads(raw)
        def sale_report_loader(day):
            from diagnostics.kyoto_sale_report_union import build as sale_report
            # Use an independent small replay allowance so unavailable PDF
            # metadata cannot erase the already built postrace union.
            report_end=time.monotonic()+75
            def report_gh(path,binary=False):
                remaining=report_end-time.monotonic()
                if remaining<=0:raise TimeoutError("sale_report_deadline")
                raw=subprocess.check_output(["gh","api",f"repos/{repo}/{path}"],stderr=subprocess.DEVNULL,timeout=min(25,remaining))
                return raw if binary else json.loads(raw)
            return sale_report(day,repo=repo,key=key,get=report_gh,fetch_zip=lambda aid:report_gh(f"actions/artifacts/{aid}/zip",True))
        return build(day,coverage,candidates,repo=repo,key=key,get=gh,fetch_zip=lambda aid:gh(f"actions/artifacts/{aid}/zip",True),sale_report_loader=sale_report_loader)
    def workout_loader(day,coverage,candidates):
        from diagnostics.kyoto_meeting_workout_union import build
        end=time.monotonic()+180
        def gh(path,binary=False):
            remaining=end-time.monotonic()
            if remaining<=0:raise TimeoutError("workout_union_deadline")
            raw=subprocess.check_output(["gh","api",f"repos/{repo}/{path}"],stderr=subprocess.DEVNULL,timeout=min(35,remaining))
            return raw if binary else json.loads(raw)
        return build(day,coverage,candidates,repo=repo,key=key,get=gh,fetch_zip=lambda aid:gh(f"actions/artifacts/{aid}/zip",True))
    from diagnostics.kyoto_semantic_weight_replay import get_archive
    def read_archive(day,rid,lane,aid,folder,key):
        return get_archive(day,rid,lane,aid,folder,key,limit=timeout(35))
    a.out.mkdir()
    report=gather(a.day,repo=repo,key=key,api=api,download=download,next_day=a.next_day,deadline=deadline,postrace_loader=postrace_loader,workout_loader=workout_loader,read_archive=read_archive,prefer_producer_indexes=True,stage_checkpoint=lambda stage,payload:write_stage_checkpoint(a.out,stage,payload))
    with (a.out/"report.json").open("x",encoding="utf8") as f:json.dump(report,f,sort_keys=True,ensure_ascii=False)
    sha=subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip()
    doc=make(report,repo=repo,run_id=os.environ["GITHUB_RUN_ID"],collector_sha=sha,key=key)
    with (a.out/"nextday_policy.json").open("x",encoding="utf8") as f:json.dump(doc,f,sort_keys=True,ensure_ascii=False)
    print("MEETING_HANDOFF_REPLAYED_ARCHIVES="+str(len(report["archive_receipts"])))
if __name__=="__main__":main()
