"""Meeting-agnostic regularized pair likelihood, research-only.
Race-centering uses only each prestart roster. Missing observations contribute
neutral strength, not a fabricated value. Train labels never enter prediction.
"""
from math import fsum,log,log1p,exp,isfinite,sqrt
from itertools import combinations
from datetime import datetime,timedelta
from diagnostics.p3_p6_research_no_bet import bracket_from_quinella
from diagnostics.p3_r04_model_families_lab import _softmax
from hashlib import sha256
import json
ACT="recent_90day_date_count";REST="last_observed_prior_race_days_ago"
MASS="body_weight_kg";DELTA="body_weight_change_kg"
DATE=(ACT,REST);EXTENDED=(ACT,REST,MASS,DELTA)
WORK_COUNT="workout_observed_record_count_14d";WORK_REST="days_since_latest_workout";WORK_SPEED="workout_comparable_speed_relative"
WORKOUT=EXTENDED+(WORK_COUNT,WORK_REST,WORK_SPEED)
FORM="recent_three_mean_finish_percentile";AGE="age_years";ASSIGNED="assigned_weight_kg";WINS="recent_three_wins"
PROFILE=WORKOUT+(FORM,AGE,ASSIGNED,WINS)
def canonical(o):return json.dumps(o,sort_keys=True,ensure_ascii=False,separators=(",",":"),allow_nan=False).encode()
def digest(o):return sha256(canonical(o)).hexdigest()
def require(ok,why):
    if not ok:raise ValueError(why)
def utc(s):
    t=datetime.fromisoformat(s.replace("Z","+00:00"))
    require(t.utcoffset()==timedelta(0),"not UTC")
    return t
def transform(k,v):
    require(type(v) in (float,int) and isfinite(v),"invalid feature")
    if k==ACT:
        require(type(v) is int and 0<=v<=90,"activity range")
        return log1p(v)/log(10)
    if k==REST:
        require(type(v) is int and v>0,"recency range")
        return 30/(30+v)
    if k==MASS:
        require(type(v) is int and 300<=v<=699,"mass range")
        return (v-450)/100
    if k==DELTA:
        require(type(v) is int and -99<=v<=99,"mass change range")
        return v/20
    if k==WORK_COUNT:
        require(type(v) is int and 1<=v<=300,"workout count")
        return log1p(v)/log(10)
    if k==WORK_REST:
        require(type(v) is int and 0<=v<=14,"workout recency")
        return 7/(7+v)
    if k==WORK_SPEED:
        require(-1<=v<=1,"workout speed relative")
        return v*10
    if k==FORM:
        require(0<=v<=1,"prior form range")
        return v
    if k==AGE:
        require(type(v) is int and 2<=v<=30,"age range")
        return (v-4)/4
    if k==ASSIGNED:
        require(35<=v<=85,"assigned weight range")
        return (v-55)/10
    if k==WINS:
        require(type(v) is int and 0<=v<=3,"prior wins range")
        return v/3
    raise ValueError("unknown feature")
def matrix(card,features):
    require(tuple(features) in (DATE,EXTENDED,WORKOUT,PROFILE),"feature contract")
    rows=sorted((r for r in card["rows"] if not r["cancelled"]),key=lambda r:r["number"])
    nums=[r["number"] for r in rows];frames={r["number"]:r["frame"] for r in rows}
    require(2<=len(nums)<=18 and len(set(nums))==len(nums) and all(type(n) is int and 1<=n<=18 for n in nums),"runner identity")
    require(all(type(f) is int and 1<=f<=8 for f in frames.values()),"frame identity")
    columns=[]
    for k in features:
        vs=[None if r["values"].get(k) is None else transform(k,r["values"][k]) for r in rows]
        present=[x for x in vs if x is not None]
        avg=fsum(present)/len(present) if present else 0
        columns.append([0.0 if x is None else x-avg for x in vs])
    horse={n:tuple(col[i] for col in columns) for i,n in enumerate(nums)}
    return {p:tuple(a+b for a,b in zip(horse[p[0]],horse[p[1]])) for p in combinations(nums,2)},frames
def probs(x,beta):
    return _softmax({p:fsum(a*b for a,b in zip(v,beta)) for p,v in x.items()})
def objective(matrices,beta,penalty):
    val=0.;g=[0.]*len(beta)
    for x,w in matrices:
        require(w in x,"training winning pair outside roster")
        q=probs(x,beta)
        val-=log(q[w])
        for j in range(len(g)):
            g[j]+=fsum(q[p]*v[j] for p,v in x.items())-x[w][j]
    n=len(matrices)
    return val/n+penalty*fsum(b*b for b in beta)/2,tuple(v/n+penalty*b for v,b in zip(g,beta))
def fit(cards,labels,features,*,penalty=1.0):
    # Only caller's training races and labels are accepted.
    require(type(penalty) in (int,float) and isfinite(penalty) and penalty>0,"penalty")
    require(bool(cards) and set(cards)==set(labels),"training identity")
    mats=[]
    for key,c in sorted(cards.items()):
        require(c["day"]==key[0] and c["race"]==key[1],"training key")
        l=labels[key]
        require(l["day"]==key[0] and l["race"]==key[1] and utc(l["observed_utc"])>utc(c["start"]),"training observation time")
        x,_=matrix(c,features);mats.append((x,tuple(l["pair"])))
    beta=tuple(0. for _ in features);initial,_=objective(mats,beta,penalty)
    for i in range(500):
        obj,grad=objective(mats,beta,penalty)
        norm=fsum(x*x for x in grad)
        if sqrt(norm)<1e-8:break
        step=1.
        for _ in range(50):
            nxt=tuple(b-step*g for b,g in zip(beta,grad));v,_=objective(mats,nxt,penalty)
            if v<=obj-1e-4*step*norm:break
            step*=.5
        else:raise ValueError("optimizer step failed")
        beta=nxt
    final,g=objective(mats,beta,penalty)
    require(sqrt(fsum(x*x for x in g))<1e-6 and final<=initial+1e-12,"optimizer convergence")
    body={"schema":"kyoto_pair_research_fit.v1","features":list(features),"penalty":penalty,"coefficients":list(beta),"training_keys":[list(k) for k in sorted(cards)],"training_observed_through":max(utc(x["observed_utc"]) for x in labels.values()).isoformat(),"initial_objective":initial,"final_objective":final,"iterations":i,"research_only":True,"production_eligible":False}
    return {**body,"model_sha256":digest(body)}
def predict(card,model):
    require(model["schema"]=="kyoto_pair_research_fit.v1" and model["research_only"] is True and model["production_eligible"] is False,"model scope")
    require(model["model_sha256"]==digest({k:v for k,v in model.items() if k!="model_sha256"}),"model digest")
    require([card["day"],card["race"]] not in model["training_keys"],"training reuse")
    require(utc(card["first_feature_utc"])>utc(model["training_observed_through"]),"chronology")
    fs=tuple(model["features"]);beta=model["coefficients"]
    require(len(fs)==len(beta) and all(type(b) in (float,int) and isfinite(b) for b in beta),"coefficients")
    x,frames=matrix(card,fs);q=probs(x,beta);b=bracket_from_quinella(q,frames)
    return {"quinella":[[list(p),v] for p,v in sorted(q.items())],"bracket":[[list(p),v] for p,v in sorted(b.items())],"model_sha256":model["model_sha256"]}
def uniform(card):
    x,frames=matrix(card,DATE);q={p:1/len(x) for p in x};b=bracket_from_quinella(q,frames)
    return {"quinella":[[list(p),v] for p,v in sorted(q.items())],"bracket":[[list(p),v] for p,v in sorted(b.items())]}
def evaluate(pred,labels):
    ll=[];bs=[];skips=[]
    for k,p in sorted(pred.items()):
        w=labels.get(k)
        q={tuple(a):v for a,v in p["quinella"]}
        if w not in q:skips.append(list(k));continue
        ll.append(-log(q[w]));bs.append(fsum((v-int(a==w))**2 for a,v in q.items()))
    return {"scored_races":len(ll),"skips":skips,"mean_log_loss":fsum(ll)/len(ll) if ll else None,"mean_brier":fsum(bs)/len(bs) if bs else None}
