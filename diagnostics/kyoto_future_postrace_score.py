"""E101 independent official result/payout research scoring. No settlement.
Only prestart artifact-verified predictions are eligible for future scoring.
Historical contract tests never contribute to the future evaluation inventory.
"""
import json,math,os,re,socket,tempfile,subprocess
from cryptography.exceptions import InvalidTag
from datetime import datetime,timedelta
from pathlib import Path
from zoneinfo import ZoneInfo
from diagnostics.impl90_actual_p3_replay import archive,read,canonical,sha,gh
from diagnostics.kyoto_future_packet_audit import decode,audit
from diagnostics.kyoto_future_source_bridge import load_bank,api,REPO
from diagnostics.kyoto_pair_research_fit import require,utc,uniform,digest
from diagnostics.kyoto_impl43_postrace_items import inspect_items,digest as label_digest
from diagnostics.kyoto_impl30_postrace_replay import reopen_navigation
from diagnostics.kyoto_final_odds_runtime import open_archive,run_identity
JST=ZoneInfo("Asia/Tokyo")
POST="kyoto-meeting-source.yml"
AUDIT="impl100-future-packet-audit.yml"
PACKET="impl99-future-source-bridge.yml"
MARKETS={"quinella":"quinella_payout","bracket":"bracket_quinella_payout"}
def single_label(item,market,start):
    if item.get("state") not in ("OFFICIAL_PUBLISHED","EXPLICIT_FINAL"):return None
    try:
        v=item["value"];require(label_digest(v)==item["value_digest"],"label digest")
        pairs=v["payout_per_100"]
        if len(pairs)!=1:return None
        k,amount=next(iter(pairs.items()));a,b=map(int,k.split("-"))
        require((1<=a<b<=18 if market=="quinella" else 1<=a<=b<=8) and type(amount) is int and amount>0,"label pair")
        require(max(utc(item["utc"]),utc(item["result_utc"]))>utc(start),"label time")
        return (a,b)
    except (KeyError,ValueError,TypeError,AttributeError):return None
def score_one(pred,win,market):
    rows=pred[market];q={tuple(k):v for k,v in rows}
    require(len(rows)==len(q)>0 and all(type(v) in (int,float) and math.isfinite(v) and 0<=v<=1 for v in q.values()),"probability domain")
    require(math.isclose(math.fsum(q.values()),1,rel_tol=0,abs_tol=1e-10),"probability mass")
    if win not in q or q[win]<=0:return None
    return {"log_loss":-math.log(q[win]),"brier":math.fsum((v-int(k==win))**2 for k,v in q.items())}
def select_packets(records,day):
    # Fixed policy, independent of outcomes: latest externally frozen packet
    # before each race's start. Equal times are not resolved by best score.
    selected={};conflicts={}
    for rec in records:
        p=rec["body"]["packet"];report=rec["audit"]
        require(report["packet_sha256"]==p["packet_sha256"] and report["bank_sha256"]==p["bank_sha256"],"audit binding")
        for k,row in report["races"].items():
            if not k.startswith(day+":") or row["state"]!="PRESTART_ARTIFACT_TIME_VERIFIED":continue
            pred=p["predictions"][k];card=rec["body"]["inputs"][k]
            require(utc(row["artifact_created_utc"])<utc(pred["start_utc"]) and card["start"]==pred["start_utc"],"prestart audit")
            v={"prediction":pred,"card":card,"artifact_created_utc":row["artifact_created_utc"],
               "packet_sha256":p["packet_sha256"],"packet_artifact":rec["packet_artifact"],"audit_artifact":rec["audit_artifact"]}
            prior=selected.get(k)
            if prior is None or utc(v["artifact_created_utc"])>utc(prior["artifact_created_utc"]):
                selected[k]=v;conflicts.pop(k,None)
            elif utc(v["artifact_created_utc"])==utc(prior["artifact_created_utc"]):
                if v["prediction"]!=prior["prediction"]:conflicts[k]="EQUAL_TIME_DIFFERENT_PREDICTIONS"
                elif (v["packet_artifact"],v["audit_artifact"])<(prior["packet_artifact"],prior["audit_artifact"]):selected[k]=v
    return {k:v for k,v in sorted(selected.items()) if k not in conflicts},conflicts
def original_items(root,day,selected):
    pages,_,_=reopen_navigation(root,day);out={};errors={}
    for k,v in selected.items():
        n=int(k.split(":")[1]);c=v["card"]
        try:
            raw,m=pages[f"r{n:02d}_result.html"];pay,pm=pages.get("payout_meeting.html",(None,{}))
            registered=sorted((x["number"],x["frame"],x["name"]) for x in c["rows"])
            out[k]=inspect_items(result_raw=raw,payout_raw=pay,day=day,race=n,registered=registered,
              result_url=m["source_url"],result_utc=m["captured_at_utc"],payout_utc=pm.get("captured_at_utc"),start_utc=c["start"])
        except (KeyError,ValueError,TypeError,AttributeError,OSError,AssertionError) as e:errors[k]=type(e).__name__
    return out,errors
def score_day(selected,items,*,mode):
    require(mode in ("PROSPECTIVE_RESEARCH","RETROSPECTIVE_CONTRACT_TEST"),"score scope")
    races={};totals={}
    for k,v in sorted(selected.items()):
        rows={}
        try:
            candidates=v["prediction"]["candidates"]
            fields=items.get(k,{}).get("fields",{})
            require(isinstance(candidates,dict) and bool(candidates),"candidate inventory")
            require(isinstance(fields,dict),"label inventory")
            start=v["card"]["start"]
        except (KeyError,ValueError,TypeError,AttributeError) as e:
            races[k]={"packet_sha256":v.get("packet_sha256") if isinstance(v,dict) else None,
                      "markets":{m:{"state":"RACE_INPUT_UNESTABLISHED","error_class":type(e).__name__} for m in MARKETS}}
            continue
        for market,family in MARKETS.items():
            try:
                f=fields.get(family,{})
                win=single_label(f,market,start)
                if win is None:
                    rows[market]={"state":"PUBLISHED_SINGLE_LABEL_UNESTABLISHED"};continue
                scores={}
                for name,p in sorted(candidates.items()):
                    try:s=score_one(p,win,market)
                    except (KeyError,ValueError,TypeError,ArithmeticError,AttributeError):s=None
                    if s is not None:scores[name]=s
                # Common cohort: compare every candidate on the same races.
                if set(scores)!=set(candidates):
                    rows[market]={"state":"CANDIDATE_OR_WINNING_PAIR_UNESTABLISHED"};continue
                row={"state":"RESEARCH_SCORED","label_state":f["state"],
                    "label_digest":f["value_digest"],"result_sha256":f["result_sha256"],"payout_sha256":f["sha256"],
                    "label_observed_utc":max(utc(f["utc"]),utc(f["result_utc"])).isoformat(),"correction":f["correction"],"scores":scores}
                for name in ("result_sha256","payout_sha256"):
                    d=row[name]
                    require(isinstance(d,str) and len(d)==64 and all(c in "0123456789abcdef" for c in d),"label source digest")
                require(type(row["correction"]) is bool,"label correction state")
            except (KeyError,ValueError,TypeError,AttributeError,ArithmeticError) as e:
                rows[market]={"state":"MARKET_EVIDENCE_UNESTABLISHED","error_class":type(e).__name__}
                continue
            rows[market]=row
            for name,s in scores.items():totals.setdefault(market,{}).setdefault(name,[]).append(s)
        races[k]={"packet_sha256":v.get("packet_sha256"),"markets":rows}
    metrics={m:{n:{"scored_races":len(v),"mean_log_loss":math.fsum(x["log_loss"] for x in v)/len(v),"mean_brier":math.fsum(x["brier"] for x in v)/len(v)} for n,v in sorted(names.items())} for m,names in sorted(totals.items())}
    return {"schema":"kyoto_future_postrace_research_score.v1","mode":mode,"races":races,"metrics":metrics,
        "prospective_scored_races":sum(any(x["state"]=="RESEARCH_SCORED" for x in v["markets"].values()) for v in races.values()) if mode=="PROSPECTIVE_RESEARCH" else 0,
        "official_finality_certified":False,"settlement_authorized":False,"model_selected":False,"production_eligible":False,"source_http_requests":0}
def trusted_run(run,path):
    require(run["head_repository"]["full_name"]==REPO and run["head_branch"]=="main" and run["event"]=="workflow_run" and run["status"]=="completed" and run["conclusion"]=="success" and run["path"].split("@",1)[0]==".github/workflows/"+path,"workflow run identity")
def exact_artifact(run,name):
    rid=run["id"];doc=api(f"repos/{REPO}/actions/runs/{rid}/artifacts?per_page=100")
    require(doc["total_count"]==len(doc["artifacts"]),"artifact listing")
    rows=[a for a in doc["artifacts"] if a["name"]==name and a["expired"] is False]
    require(len(rows)==1,"artifact identity")
    a=rows[0];require(a["digest"].startswith("sha256:"),"artifact digest")
    return a,archive((rid,a["id"],run["head_sha"],a["digest"][7:]))
def load_records(day,bank,available,key):
    d=datetime.strptime(day,"%Y%m%d").replace(tzinfo=JST)
    lo=d.astimezone(ZoneInfo("UTC")).date();hi=(d+timedelta(days=1)).astimezone(ZoneInfo("UTC")).date()
    index=api(f"repos/{REPO}/actions/workflows/{AUDIT}/runs?event=workflow_run&created={lo}..{hi}&per_page=100")
    require(index["total_count"]==len(index["workflow_runs"]),"audit inventory incomplete")
    records=[];errors=[]
    for run in index["workflow_runs"]:
        try:
            trusted_run(run,AUDIT)
            listing=api(f"repos/{REPO}/actions/runs/{run['id']}/artifacts?per_page=100")
            require(listing["total_count"]==len(listing["artifacts"]),"audit artifact inventory")
            names=[a["name"] for a in listing["artifacts"] if re.fullmatch(r"kyoto-future-packet-audit-[1-9][0-9]*",a["name"]) and not a["expired"]]
            require(len(names)==1,"audit artifact name")
            aid,raw=exact_artifact(run,names[0]);report=json.loads(read(raw,"summary.json"))
            require(report["schema"]=="kyoto_future_packet_audit.v1" and report["packet_run"]==int(names[0].rsplit("-",1)[1]),"audit scope")
            if not any(k.startswith(day+":") for k in report["races"]):continue
            pr=api(f"repos/{REPO}/actions/runs/{report['packet_run']}");trusted_run(pr,PACKET)
            a,blob=exact_artifact(pr,f"kyoto-future-packet-{report['source_run']}")
            require(a["id"]==report["packet_artifact"] and a["digest"]=="sha256:"+report["packet_archive_sha256"],"packet archive binding")
            body=decode(blob,key,pr["id"])
            require(body["source_run"]==report["source_run"],"source binding")
            checked=audit(body,bank,available,created=a["created_at"],completed=pr["updated_at"],zip_digest=a["digest"][7:])
            require(all(report[k]==v for k,v in checked.items()),"independent audit comparison")
            records.append({"body":body,"audit":report,"packet_artifact":a["id"],"audit_artifact":aid["id"]})
        except (ValueError,KeyError,TypeError,AttributeError,OSError,RuntimeError,AssertionError,InvalidTag,subprocess.SubprocessError) as e:errors.append({"run_id":run.get("id"),"error_class":type(e).__name__})
    return records,errors
def historical(key):
    from diagnostics.impl98_actual_future_bank import unseal
    from diagnostics.impl89_actual_prestart_features import open_source
    from diagnostics.impl91_multiday_research import POST as REF
    d,_=unseal(key);day="20261128"
    selected={k:{"card":c,"prediction":{"candidates":{"UNIFORM":uniform(c)}}} for k,c in d["training"].items()}
    with tempfile.TemporaryDirectory() as tmp:
        root=open_source(Path(tmp),REF,day,key);items,errors=original_items(root,day,selected)
    report=score_day(selected,items,mode="RETROSPECTIVE_CONTRACT_TEST")
    require(report["metrics"]["quinella"]["UNIFORM"]["scored_races"]==2,"actual quinella labels")
    require(report["prospective_scored_races"]==0 and not errors,"historical separation")
    print("E101_ACTUAL_LABELS "+json.dumps(report,sort_keys=True,ensure_ascii=False),flush=True)
def denied(*a,**k):raise RuntimeError("source network forbidden")
def main():
    require(os.environ["GITHUB_REPOSITORY"]==REPO,"repository")
    socket.socket.connect=denied;socket.create_connection=denied
    key=os.environ["ARCHIVE_KEY"]
    if os.environ.get("E101_MODE")=="historical-proof":historical(key);return
    rid=int(os.environ["POSTRACE_RUN_ID"]);r=api(f"repos/{REPO}/actions/runs/{rid}")
    match=re.fullmatch(r"kyoto-meeting:([0-9]{8}):postrace(?::[A-Za-z0-9_-]{1,64})?",r["display_title"])
    require(match is not None,"postrace title");day=match[1]
    run_identity(r,rid,day,POST)
    bank,available=load_bank();records,errors=load_records(day,bank,available,key)
    selected,conflicts=select_packets(records,day)
    with tempfile.TemporaryDirectory() as tmp:
        root,ref=open_archive(Path(tmp)/"postrace",day,rid,POST,key)
        items,original_errors=original_items(root,day,selected)
    report=score_day(selected,items,mode="PROSPECTIVE_RESEARCH")
    report.update(day=day,source_run=rid,postrace_archive=ref,packet_inventory_errors=errors,packet_conflicts=conflicts,original_errors=original_errors,
        latest_packet_selection_inventory_complete=not errors,selection_policy="LATEST_PRESTART_ARTIFACT",correction_policy="KEEP_EACH_POSTRACE_RUN_AS_SEPARATE_OBSERVATION")
    out=Path(os.environ["GITHUB_WORKSPACE"])/"p3-future-research-score";out.mkdir(exist_ok=False)
    (out/"summary.json").write_bytes(canonical(report)+b"\n")
    print("E101_RESEARCH_SCORE "+json.dumps(report,sort_keys=True),flush=True)
if __name__=="__main__":main()
