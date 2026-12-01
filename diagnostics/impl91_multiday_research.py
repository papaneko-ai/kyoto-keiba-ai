"""E91: extend actual retrospective evaluation across archived meeting days.
No current data acquisition, learned model, market recommendation or live freeze.
"""
import json,math,os,socket,tempfile
from datetime import datetime,timezone
from pathlib import Path
from zoneinfo import ZoneInfo
from diagnostics.impl89_actual_prestart_features import open_source,proof,date_values,eligible,day_date
from diagnostics.impl90_actual_p3_replay import archive,read,load_features,canonical,sha,require,LABEL,PDF
from diagnostics.kyoto_g03_all_races import links,parse
from diagnostics.kyoto_impl30_postrace_replay import reopen_navigation
from diagnostics.kyoto_impl43_postrace_items import inspect_items,digest
from diagnostics.p3_p6_research_no_bet import quinella_from_strength,bracket_from_quinella
DAY="20261128";REPO="papaneko-ai/kyoto-keiba-ai"
CARD_REFS=[
(46112551733,15250785307,"auxiliary","f0da276dabd197e5f12b00fed06300e7ea5c60ed","444a678b0c8a98f475b369bd3acd858b3be96e1adf64527bc8ca5f4adf780b2c"),
(46117060392,15252141771,"auxiliary","1fed7e79796d91de76d2c5f85486f6625d69ef3f","e1d2c29a26b62adde8d743b9aee77aeae8cc071830f4fb586976fba0ebc44e1f")]
POST=(46147649499,15264212507,"postrace","358f383856608b73587e3d949a8eef08f7017b5a","d8daff4d184e08a9df9772bd5dd61619627bb63661b37c474eabc4394ae69dc2")
E90=(46567214324,15448911710,"74c6aa5670fd30f15feaa52b813f6585a4377407","e05316c180c272fb78cb414db2e6b46dd464bc9287eb73b93150b890f4f862b8")
FORM="recent_three_mean_finish_percentile";ACT="recent_90day_date_count";REST="last_observed_prior_race_days_ago"
MODELS=("UNIFORM","FORM","ACTIVITY","RECENCY","COMBINED")
def read_cards(root,ref,day):
    receipt=json.loads((root/"g03_receipt.json").read_text())
    require(receipt["day"]==day and receipt["schema"]=="kyoto_g03_all_races.v1","receipt day")
    originals=[p.read_bytes() for p in (root/"official_meeting.html",root/"g03_official_meeting.html") if p.is_file()]
    matched=[b for b in originals if sha(b)==receipt["meeting_sha256"]]
    require(bool(matched),"meeting bytes")
    nav=links(matched[0],receipt["meeting_url"],day)
    result={};errors={}
    for n in range(1,13):
        row=receipt["races"].get(str(n),{})
        path=root/f"g03_official_racecard_{n:02d}.html"
        if not path.is_file():continue
        try:
            raw=path.read_bytes();stamp=row["captured_at_utc"]
            require(row["original_sha256"]==sha(raw) and row["source_url"]==nav[n],"card binding")
            item=parse(raw,day,n,nav[n],stamp)
            start=datetime.combine(day_date(day),datetime.strptime(item["start_time_jst"],"%H:%M").time(),ZoneInfo("Asia/Tokyo")).astimezone(timezone.utc).isoformat()
            src=proof(ref,sha(raw),stamp)
            require(eligible(src,day,start),"not prestart")
            rows=[]
            for h in item["runners"]:
                fields={}
                try:fields=date_values(h.get("past_race_dates",[]),day)
                except (ValueError,TypeError):pass
                rows.append({"number":h["number"],"frame":h["frame"],"name":h["name"],"cancelled":h.get("cancelled") is True,"values":fields})
            result[n]={"start":start,"source":src,"rows":rows}
        except (ValueError,KeyError,TypeError,OSError,AttributeError) as e:errors[str(n)]=type(e).__name__
    return result,errors
def roster(c):
    return sorted((h["number"],h["frame"],h["name"]) for h in c["rows"])
def merge_cards(cards):
    out={};conflicts=[]
    for n in sorted({n for c in cards for n in c}):
        v=[c[n] for c in cards if n in c]
        if len({(tuple(roster(c)),c["start"]) for c in v})!=1:
            conflicts.append(n);continue
        v.sort(key=lambda c:c["source"]["captured_at_utc"])
        if len(v)>1 and v[-1]["source"]["captured_at_utc"]==v[-2]["source"]["captured_at_utc"] and v[-1]["rows"]!=v[-2]["rows"]:
            conflicts.append(n);continue
        out[n]=v[-1]
    return out,conflicts
def features29(data):
    out={}
    require(data["day"]=="20261129" and data["outcomes_included"] is False and not data["roster_conflicts"],"P2 scope")
    for h in data["rows"]:
        n=h["race"];start=h["start_utc"]
        require(eligible(h["racecard"],data["day"],start),"card timing")
        row=out.setdefault(n,{"start":start,"rows":[]})
        require(row["start"]==start,"race start")
        values={}
        for k in (FORM,ACT,REST):
            f=h["fields"][k]
            if f["value"] is not None:
                require(eligible(f["source"],data["day"],start),"feature timing")
                values[k]=f["value"]
        row["rows"].append({"number":h["number"],"frame":h["frame"],"name":h["horse_name"],"cancelled":h["cancelled_at_selected_card"],"values":values})
    return out
def calc(cards):
    out={}
    for n,c in sorted(cards.items()):
        rows=sorted((h for h in c["rows"] if not h["cancelled"]),key=lambda h:h["number"])
        frames={h["number"]:h["frame"] for h in rows}
        require(len(frames)==len(rows),"duplicate active runner")
        counts={k:0 for k in (FORM,ACT,REST)}
        strengths={m:{} for m in MODELS}
        for h in rows:
            f=h["values"];v=f.get(FORM);a=f.get(ACT);d=f.get(REST)
            for k,x in ((FORM,v),(ACT,a),(REST,d)):
                if x is not None:
                    require(type(x) in (int,float) and math.isfinite(x) and x>=0,"feature value")
                    counts[k]+=1
            require(v is None or v<=1,"form range")
            w=1 if v is None else .5+v
            # Fixed descriptive hypotheses, not learned racing coefficients.
            x=1 if a is None else .75+.5*min(a,6)/6
            y=1 if d is None else .75+.5/(1+d/30)
            vals=(1,w,x,y,(w*x*y)**(1/3))
            for m,z in zip(MODELS,vals):strengths[m][h["number"]]=z
        models={}
        for m in MODELS:
            q=quinella_from_strength(strengths[m]);b=bracket_from_quinella(q,frames)
            models[m]={"q":[[list(p),v] for p,v in sorted(q.items())],"b":[[list(p),v] for p,v in sorted(b.items())]}
        out[n]={"registered":len(c["rows"]),"active":len(rows),"available":counts,"models":models}
    return out
def published_pairs(p):
    if p.get("state") not in ("OFFICIAL_PUBLISHED","EXPLICIT_FINAL"):return None
    v=p.get("value")
    if not isinstance(v,dict) or digest(v)!=p.get("value_digest"):return None
    return one_pair(v.get("payout_per_100",{}))
def one_pair(v):
    if not isinstance(v,dict) or len(v)!=1:return None
    k,y=next(iter(v.items()))
    try:a,b=map(int,k.split("-"))
    except (ValueError,AttributeError):return None
    return (a,b) if 1<=a<b<=18 and type(y) is int and y>0 else None
def labels28(root,cards):
    pages,_,_=reopen_navigation(root,DAY)
    out={};errors={}
    for n,c in cards.items():
        try:
            raw,m=pages[f"r{n:02d}_result.html"];pay,pm=pages["payout_meeting.html"]
            p=inspect_items(result_raw=raw,payout_raw=pay,day=DAY,race=n,registered=roster(c),result_url=m["source_url"],result_utc=m["captured_at_utc"],payout_utc=pm["captured_at_utc"],start_utc=c["start"])
            pair=published_pairs(p["fields"].get("quinella_payout",{}))
            if pair is None:errors[str(n)]="PUBLISHED_PAIR_UNESTABLISHED"
            else:out[n]=pair
        except (ValueError,KeyError,TypeError,OSError,AttributeError) as e:errors[str(n)]=type(e).__name__
    return out,errors
def evaluate(pred,pairs):
    metrics={m:[] for m in MODELS};skips={}
    for n,r in pred.items():
        winner=pairs.get(n)
        qs={m:{tuple(p):v for p,v in r["models"][m]["q"]} for m in MODELS}
        if winner is None or any(winner not in q for q in qs.values()):
            skips[str(n)]="NO_MATCHED_SINGLE_LABEL";continue
        for m,q in qs.items():metrics[m].append((-math.log(max(q[winner],1e-15)),math.fsum((v-int(p==winner))**2 for p,v in q.items())))
    return {"scored":len(metrics[MODELS[0]]),"skips":skips,"metrics":{m:{"log_loss":math.fsum(x[0] for x in v)/len(v),"brier":math.fsum(x[1] for x in v)/len(v)} if v else None for m,v in metrics.items()}}
def summary(pred,pairs):
    return {"races":len(pred),"registered":sum(r["registered"] for r in pred.values()),"active":sum(r["active"] for r in pred.values()),"feature_availability":{k:sum(r["available"][k] for r in pred.values()) for k in (FORM,ACT,REST)},"forecast_sha256":sha(canonical(pred)),**evaluate(pred,pairs)}
def denied(*a,**k):raise RuntimeError("source_network_forbidden")
def main():
    require(os.environ["GITHUB_REPOSITORY"]==REPO,"repo")
    socket.socket.connect=denied;socket.create_connection=denied
    key=os.environ["ARCHIVE_KEY"]
    old=json.loads(read(archive(E90),"summary.json"))
    require(old["score"]["scored_races"]==12 and old["candidate_count"]==6 and old["actual_prediction_freeze_proved"] is False,"prior proof")
    with tempfile.TemporaryDirectory() as d:
        root=Path(d);slots=[];errors={}
        for ref in CARD_REFS:
            try:
                c,e=read_cards(open_source(root,ref,DAY,key),ref,DAY);slots.append(c);errors[str(ref[0])]=e
            except (ValueError,KeyError,TypeError,OSError,AssertionError) as e:errors[str(ref[0])]=type(e).__name__
        c28,conflicts=merge_cards(slots)
        pred28=calc(c28)
        try:p28,le=labels28(open_source(root,POST,DAY,key),c28)
        except (ValueError,KeyError,TypeError,OSError,AssertionError) as e:p28={};le={"archive":type(e).__name__}
        s28=summary(pred28,p28)
    c29=features29(load_features(key));pred29=calc(c29)
    labels=json.loads(read(archive(LABEL),"recovery.json"))
    require(labels["day"]=="20261129" and labels["pdf_sha256"]==PDF and labels["winning_payout_matches"]==12,"label proof")
    p29={int(n):one_pair(x["payout_per_100"]) for n,x in labels["races"].items() if x["state"]=="NEXT_DAY_OFFICIAL_WINNING_PAYOUT_MATCH"}
    s29=summary(pred29,p29)
    report={"schema":"kyoto_e91_multiday_research.v1","days":{DAY:s28,"20261129":s29},"card_errors":errors,"card_conflicts":conflicts,"label_errors_28":le,"prior_e90_proof":E90[1],"candidate_count":len(MODELS),"scored_total":s28["scored"]+s29["scored"],"model_training_performed":False,"holdout_independence_proved":False,"actual_prediction_freeze_proved":False,"production_eligible":False,"source_http_requests":0,"new_fixed_item_credit":0}
    out=Path(os.environ["GITHUB_WORKSPACE"])/"p3-multiday";out.mkdir(exist_ok=False)
    (out/"summary.json").write_bytes(canonical(report)+b"\n")
    print("P3_MULTIDAY "+json.dumps(report,sort_keys=True,ensure_ascii=False),flush=True)
    require(s28["races"]>0 and s28["scored"]>0 and s29["scored"]==12,"actual second day not connected")
if __name__=="__main__":main()
