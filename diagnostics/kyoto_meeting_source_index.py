"""Read-only, paginated meeting source discovery shared by recovery paths.

Historical filenames describe archived data, never future acquisition permission.
Generic runs bind the explicit meeting input in their run title, not created_at.
Return candidates, not acquisition certification; callers still authenticate
AES evidence and revalidate original content. Process each page independently.
"""
import re
from diagnostics.kyoto_acquisition_context import require_meeting_day
from diagnostics.kyoto_impl25_c12_all_runs_handoff import WEEKENDS,_date,run_name_matches

GENERIC="kyoto-meeting-source.yml"
PHASES={"daytime":("pc","sp"),"PC":("pc",),"SP":("sp",),"auxiliary":("auxiliary",),"postrace":("postrace",)}
AUX="kyoto-20261128-29-auxiliary-refresh.yml"

def legacy_observer(day,*,strict=False):
    entry=WEEKENDS.get(day)
    return [(entry[0],entry[1],("pc","sp"),strict)] if entry else []

def legacy_auxiliary(day):
    # This workflow was deployed for these two historical meetings only.
    return [("Kyoto Nov28-29 afternoon auxiliary refresh",AUX,("auxiliary",),True)] if day in ("20261128","20261129") else []

def legacy_postrace(day):
    return [("Kyoto Nov28-29 postrace result and payout evidence","kyoto-20261128-29-postrace-evidence.yml",("postrace",),True)] if day in ("20261128","20261129") else []

def _repo_run(row,repo,file):
    head=row.get("head_repository")
    return (isinstance(head,dict) and head.get("full_name")==repo and
        row.get("head_branch")=="main" and
        str(row.get("path","")).split("@",1)[0]==".github/workflows/"+file)

def _generic_lanes(row,day,repo):
    if not _repo_run(row,repo,GENERIC) or row.get("event")!="workflow_dispatch":return ()
    title=row.get("display_title") or row.get("name","")
    parts=title.split(":") if isinstance(title,str) else []
    if len(parts) not in (3,4) or parts[:2]!=["kyoto-meeting",day]:return ()
    return PHASES.get(parts[2],())

CONDITION="kyoto-meeting-condition-source.yml"
LEGACY_CUSHION="kyoto-20261128-29-cushion-source.yml"
LEGACY_MOISTURE="kyoto-moisture-source.yml"
# Existing authenticated research archive; not a live-capture candidate.
MOISTURE_RESEARCH_RUN=46231227851
MOISTURE_RESEARCH_ARTIFACT=15298355971

def historical_condition_batches(day,repo,api,errors):
    """Read exact historical producer indexes without scanning the repository.
    Artifact name and authenticated receipt still establish the target day.
    An unrelated, skipped or failed source never blocks another producer.
    """
    if day=="20261129":
        yield [(MOISTURE_RESEARCH_RUN,"moisture-research")]
    entries=[]
    if day in ("20261128","20261129"):entries.append((LEGACY_CUSHION,"cushion"))
    if day in ("20270104","20270105"):entries.append((LEGACY_MOISTURE,"moisture"))
    for file,lane in entries:
        page=1;seen=set()
        while True:
            # Do not infer meeting identity from the UTC run date. Legacy
            # producers may execute across midnight or be manually recovered.
            try:
                endpoint=f"repos/{repo}/actions/workflows/{file}/runs?per_page=100"+(f"&page={page}" if page>1 else "")
                index=api(endpoint);rows=index["workflow_runs"];total=index["total_count"]
                if not isinstance(rows,list) or type(total) is not int or total<0:raise ValueError("condition_index_schema")
            except Exception as exc:
                errors.append({"workflow":file,"page":page,"error_class":type(exc).__name__});break
            batch=[];new=set()
            for row in rows:
                if not isinstance(row,dict) or type(row.get("id")) is not int or row["id"]<=0:continue
                rid=row["id"]
                if rid in seen or rid in new:continue
                new.add(rid)
                if (_repo_run(row,repo,file) and row.get("status")=="completed" and row.get("event") in ("workflow_dispatch","workflow_run","schedule")):
                    batch.append((rid,lane))
            seen.update(new)
            yield sorted(batch,reverse=True)
            if page*100>=total:break
            if not rows or not new or len(rows)<100:
                errors.append({"workflow":file,"page":page,"error_class":"SOURCE_INDEX_INCOMPLETE"});break
            page+=1
def _condition_lanes(row,day,repo):
    if not _repo_run(row,repo,CONDITION) or row.get("event")!="workflow_dispatch":return ()
    title=row.get("display_title") or row.get("name","")
    if not isinstance(title,str) or not re.fullmatch(r"kyoto-condition:"+day+r"(?::[A-Za-z0-9_-]{1,64})?",title):return ()
    return ("moisture","cushion")

def source_run_batches(day,repo,api,lanes,errors,*,legacy=(),exclude_run_id=None,
                       generic_file=GENERIC,decode_lanes=_generic_lanes,yield_empty_pages=False):
    require_meeting_day(day)
    if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+",repo):raise ValueError("source_index_repo")
    wanted=set(lanes);seen=set()
    # Known historical indexes are efficient for historical dates. Their
    # absence is not an error, and generic archives remain independently usable.
    entries=[*legacy,(None,generic_file,(),True)]
    for name,file,old_lanes,strict in entries:
        page=1;page_ids=set()
        while True:
            endpoint=f"repos/{repo}/actions/workflows/{file}/runs?"
            if name is not None:endpoint+=f"created={_date(day)}&"
            endpoint+="per_page=100"+(f"&page={page}" if page>1 else "")
            try:
                index=api(endpoint);rows=index["workflow_runs"]
                total=index["total_count"]
                if not isinstance(rows,list) or type(total) is not int or total<0:raise ValueError("source_index_schema")
            except Exception as exc:
                errors.append({"workflow":file,"page":page,"error_class":type(exc).__name__})
                break
            batch=[];new_ids=set()
            for row in rows:
                if not isinstance(row,dict) or type(row.get("id")) is not int or row["id"]<=0:
                    errors.append({"workflow":file,"page":page,"error_class":"INVALID_RUN_ID"});continue
                rid=row["id"]
                if rid in page_ids:continue
                new_ids.add(rid)
                if str(rid)==str(exclude_run_id) or row.get("status")!="completed":continue
                if name is None:
                    available=decode_lanes(row,day,repo)
                else:
                    if (not run_name_matches(row,name,file,day) or str(row.get("created_at",""))[:10]!=_date(day)
                        or row.get("event") not in ("schedule","workflow_dispatch")):continue
                    if strict and not _repo_run(row,repo,file):continue
                    # Older readers also accept metadata omitting these fields;
                    # reject explicit contradictory provenance even there.
                    if row.get("head_branch") not in (None,"main"):continue
                    head=row.get("head_repository")
                    if head is not None and (not isinstance(head,dict) or head.get("full_name")!=repo):continue
                    if row.get("path") and str(row["path"]).split("@",1)[0]!=".github/workflows/"+file:continue
                    available=old_lanes
                for lane in available:
                    pair=(rid,lane)
                    if lane in wanted and pair not in seen:
                        seen.add(pair);batch.append(pair)
            page_ids.update(new_ids)
            if batch or yield_empty_pages:yield sorted(batch,key=lambda pair:pair[0],reverse=True)
            if page*100>=total:break
            if not rows or not new_ids or len(rows)<100:
                errors.append({"workflow":file,"page":page,"error_class":"SOURCE_INDEX_INCOMPLETE"});break
            page+=1

def source_runs(day,repo,api,lane,errors,*,legacy=(),exclude_run_id=None):
    for batch in source_run_batches(day,repo,api,(lane,),errors,legacy=legacy,exclude_run_id=exclude_run_id):
        for rid,_ in batch:yield rid


def condition_run_batches(day,repo,api,errors,*,yield_empty_pages=False):
    return source_run_batches(day,repo,api,("moisture","cushion"),errors,
        generic_file=CONDITION,decode_lanes=_condition_lanes,yield_empty_pages=yield_empty_pages)

def preferred_artifact_pages(day,repo,api,errors):
    """Reuse the established producer indexes. Round-robin pages of core
    and condition histories; each exact run inventory is consumed before
    unrelated discovery. The caller retains its legacy repository fallback.
    """
    streams=[iter(historical_condition_batches(day,repo,api,errors)),
             iter(condition_run_batches(day,repo,api,errors,yield_empty_pages=True)),
             iter(source_run_batches(day,repo,api,("pc","sp","auxiliary"),errors,
                 legacy=legacy_observer(day)+legacy_auxiliary(day),yield_empty_pages=True))]
    while streams:
        remaining=[]
        for stream in streams:
            try:pairs=next(stream)
            except StopIteration:continue
            remaining.append(stream)
            # Read each exact run only once per batch, including both PC/SP.
            by={}
            for rid,lane in pairs:by.setdefault(rid,set()).add(lane)
            for rid,lanes in by.items():
                try:
                    listing=api(f"repos/{repo}/actions/runs/{rid}/artifacts?per_page=100")
                    rows=listing["artifacts"]
                    if not isinstance(rows,list) or type(listing["total_count"]) is not int or len(rows)!=listing["total_count"] or len(rows)>100:
                        raise ValueError("preferred_artifact_index_incomplete")
                    wanted={f"kyoto-{lane}-{rid}-{day}" for lane in lanes}
                    found=[]
                    for item in rows:
                        if not isinstance(item,dict) or item.get("name") not in wanted or item.get("expired") is not False:continue
                        if "moisture-research" in lanes and rid==MOISTURE_RESEARCH_RUN and item.get("name")==f"kyoto-moisture-research-{rid}-{day}" and item.get("id")!=MOISTURE_RESEARCH_ARTIFACT:continue
                        binding=item.get("workflow_run")
                        if binding is not None and (not isinstance(binding,dict) or binding.get("id")!=rid):
                            errors.append({"stage":"PREFERRED_ARTIFACT_RUN_BINDING","run_id":rid});continue
                        found.append({**item,"workflow_run":{"id":rid}})
                    if found:yield found
                except Exception as exc:
                    errors.append({"stage":"PREFERRED_ARTIFACT_INDEX","run_id":rid,"error_class":type(exc).__name__})
        streams=remaining
