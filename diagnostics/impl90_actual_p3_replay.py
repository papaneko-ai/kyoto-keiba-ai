"""Actual E89 -> P3 retrospective research, not a live forecast or betting signal."""
import hashlib,io,json,math,os,re,socket,zipfile,subprocess
from datetime import datetime,timedelta
from itertools import combinations
from pathlib import Path
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from diagnostics.p3_p6_research_no_bet import quinella_from_strength,bracket_from_quinella

REPO="papaneko-ai/kyoto-keiba-ai"
DAY="20261129"
PIN="8f21bd23e68968aa683171712a3deeb649a20d7f"
P2=(46564463783,15447118093,"a9db3a4575bb89ef888f070ba752a71dc9ec503e","025ef326c4b1f13f53bfef25e7b3a202d81e40e4a4f8c5a0b04fba5d584bf2b1")
P2_DATA="0937b12ce16d5b1c6f1302f403ae5dadb0b6609101d3db5221660e97c736eee4"
LABEL=(46548491114,15439467567,"8ca3e5c39a8d198f0bb21a87049ed093b7de718a","217be7444964f891b82741d507516556c18d17059bfb93408ca0b2b61f7a220c")
PDF="63ae27e87bab696dd9ea7e57c0f369c0dd6eda1e0efa8ea7c9c6312ce6b3bc7e"
MODELS=("UNIFORM_PL","FORM_PL","FORM_SHARP_PL","FORM_FLAT_PL","FORM_PRODUCT","FORM_BLEND")
FORM="recent_three_mean_finish_percentile"

def sha(b):return hashlib.sha256(b).hexdigest()
def canonical(x):return json.dumps(x,sort_keys=True,ensure_ascii=False,separators=(",",":"),allow_nan=False).encode()
def gh(path):
    return subprocess.check_output(["gh","api",f"repos/{REPO}/{path}"],timeout=45,stderr=subprocess.DEVNULL)
def require(ok,why):
    if not ok:raise ValueError(why)
def utc(s):
    t=datetime.fromisoformat(s.replace("Z","+00:00"))
    require(t.utcoffset()==timedelta(0),"utc")
    return t
def archive(ref):
    rid,aid,head,digest=ref
    run=json.loads(gh(f"actions/runs/{rid}"));a=json.loads(gh(f"actions/artifacts/{aid}"))
    require(run["id"]==rid and run["head_sha"]==head and run["head_repository"]["full_name"]==REPO and run["status"]=="completed" and run["conclusion"]=="success","run identity")
    require(a["id"]==aid and a["workflow_run"]["id"]==rid and not a["expired"] and a["digest"]=="sha256:"+digest,"artifact identity")
    raw=gh(f"actions/artifacts/{aid}/zip")
    require(len(raw)==a["size_in_bytes"] and sha(raw)==digest,"archive bytes")
    return raw
def read(raw,name):
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        names=[n for n in z.namelist() if Path(n).name==name and not n.endswith("/")]
        require(len(names)==1,"member identity")
        return z.read(names[0])
def load_features(key):
    raw=archive(P2)
    m=json.loads(read(raw,"manifest.json"));cipher=read(raw,"feature_dataset.json.aesgcm")
    aad=f"{REPO}|P2_DERIVED|{DAY}|{P2[0]}"
    require(m["schema"]=="kyoto_p2_derived_aesgcm.v1" and m["aad"]==aad and m["dataset_sha256"]==P2_DATA and m["ciphertext_sha256"]==sha(cipher),"manifest")
    plain=AESGCM(bytes.fromhex(key)).decrypt(bytes.fromhex(m["nonce_hex"]),cipher,aad.encode())
    require(sha(plain)==P2_DATA,"plaintext digest")
    return json.loads(plain)
def forecasts(data):
    require(data["schema"]=="kyoto_p2_actual_prestart_features.v1" and data["day"]==DAY and data["scope"]=="RETROSPECTIVE_PRESTART_RESEARCH_ONLY" and data["outcomes_included"] is False and data["production_model_eligible"] is False and data["actual_prediction_freeze_proved"] is False,"feature scope")
    require(not data["roster_conflicts"] and not data.get("archive_errors"),"source conflict")
    grouped={}
    for row in data["rows"]:
        n=row["race"];h=row["number"];f=row["frame"];start=utc(row["start_utc"])
        require(row["day"]==DAY and type(n) is int and 1<=n<=12 and type(h) is int and 1<=h<=18 and type(f) is int and 1<=f<=8,"runner identity")
        require(type(row["cancelled_at_selected_card"]) is bool and utc(row["racecard"]["captured_at_utc"])<start,"card timing")
        for v in row["fields"].values():
            if v["value"] is not None:
                require(utc(v["source"]["captured_at_utc"])<start and re.fullmatch(r"[0-9a-f]{64}",v["source"]["source_sha256"]) is not None,"feature timing")
        g=grouped.setdefault(n,{})
        require(h not in g,"duplicate runner")
        g[h]=row
    output={}
    for n,g in sorted(grouped.items()):
        require(len({(v["roster_digest"],v["start_utc"]) for v in g.values()})==1,"roster identity")
        active={h:v for h,v in g.items() if not v["cancelled_at_selected_card"]}
        frames={h:v["frame"] for h,v in active.items()}
        strength={}
        missing=0
        for h,v in sorted(active.items()):
            form=v["fields"][FORM]["value"]
            if form is None:
                # Neutral reference strength, not an imputed feature value.
                missing+=1;strength[h]=1.0
            else:
                require(type(form) in (float,int) and math.isfinite(form) and 0<=form<=1,"form domain")
                strength[h]=0.5+form
        base=quinella_from_strength(strength)
        products={p:strength[p[0]]*strength[p[1]] for p in base}
        total=math.fsum(products.values());product={p:v/total for p,v in products.items()}
        candidates={
            "UNIFORM_PL":quinella_from_strength({h:1.0 for h in active}),
            "FORM_PL":base,
            "FORM_SHARP_PL":quinella_from_strength({h:w**1.5 for h,w in strength.items()}),
            "FORM_FLAT_PL":quinella_from_strength({h:w**0.75 for h,w in strength.items()}),
            "FORM_PRODUCT":product,
            "FORM_BLEND":{p:(base[p]+product[p])/2 for p in base}}
        models={}
        for name,q in candidates.items():
            require(set(q)==set(combinations(sorted(active),2)) and math.isclose(math.fsum(q.values()),1,abs_tol=1e-12),"pair universe")
            b=bracket_from_quinella(q,frames)
            models[name]={"quinella":[[list(p),v] for p,v in sorted(q.items())],"bracket":[[list(p),v] for p,v in sorted(b.items())]}
        output[str(n)]={"registered":len(g),"active":len(active),"missing_form":missing,"models":models}
    return output

def score(pred,labels):
    require(labels["schema"]=="kyoto_official_winning_payout_reconciliation.v1" and labels["day"]==DAY and labels["pdf_sha256"]==PDF,"label scope")
    losses={m:[] for m in MODELS};briers={m:[] for m in MODELS};skips={}
    for n,r in sorted(pred.items(),key=lambda x:int(x[0])):
        l=labels["races"].get(n,{})
        if l.get("state")!="NEXT_DAY_OFFICIAL_WINNING_PAYOUT_MATCH":
            skips[n]="UNRECONCILED_LABEL";continue
        pairs=l.get("payout_per_100",{})
        if not isinstance(pairs,dict) or len(pairs)!=1:
            skips[n]="MULTIPLE_OR_MISSING_WINNING_PAIR";continue
        k=next(iter(pairs))
        if not re.fullmatch(r"[1-9][0-9]?-[1-9][0-9]?",k):
            skips[n]="INVALID_PAIR";continue
        winner=tuple(map(int,k.split("-")))
        if winner!=tuple(sorted(set(winner))) or type(pairs[k]) is not int or pairs[k]<=0:
            skips[n]="INVALID_PAIR";continue
        qs={m:{tuple(p):v for p,v in r["models"][m]["quinella"]} for m in MODELS}
        if any(winner not in q for q in qs.values()):
            skips[n]="LABEL_OUTSIDE_PRESTART_ROSTER";continue
        for m,q in qs.items():
            losses[m].append(-math.log(max(q[winner],1e-15)))
            briers[m].append(math.fsum((v-int(p==winner))**2 for p,v in q.items()))
    return {"scored_races":len(losses[MODELS[0]]),"skips":skips,"metrics":{m:{"mean_log_loss":math.fsum(losses[m])/len(losses[m]),"mean_brier":math.fsum(briers[m])/len(briers[m])} if losses[m] else None for m in MODELS}}
def denied(*args,**kwargs):raise RuntimeError("source_network_forbidden")
def main():
    require(os.environ["GITHUB_REPOSITORY"]==REPO,"repo")
    require(subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip()==PIN,"math pin")
    socket.socket.connect=denied;socket.create_connection=denied
    data=load_features(os.environ["ARCHIVE_KEY"])
    p=forecasts(data)
    require(len(p)==12 and sum(v["registered"] for v in p.values())==151,"actual roster")
    digest=sha(canonical(p))
    require(sha(canonical(forecasts({**data,"rows":list(reversed(data["rows"]))})))==digest,"determinism")
    # No postrace labels enter the feature-to-probability function.
    labels=json.loads(read(archive(LABEL),"recovery.json"))
    require(labels["winning_payout_matches"]==12,"label evidence")
    metrics=score(p,labels)
    require(sha(canonical(p))==digest,"score mutation")
    require(metrics["scored_races"]>0,"no actual scoring")
    report={"schema":"kyoto_e90_actual_p3_replay.v1","day":DAY,"scope":"RETROSPECTIVE_RESEARCH_ONLY","feature_dataset_sha256":P2_DATA,"feature_artifact":P2[1],"label_artifact":LABEL[1],"label_archive_sha256":LABEL[3],"calculation_pin":PIN,"forecast_sha256":digest,"races":len(p),"runners":sum(v["registered"] for v in p.values()),"active_runners":sum(v["active"] for v in p.values()),"missing_form_runners":sum(v["missing_form"] for v in p.values()),"candidate_count":len(MODELS),"score":metrics,"model_training_performed":False,"model_selected":False,"actual_prediction_freeze_proved":False,"calibrated":False,"market_offer_certified":False,"strict_finality_credit":0,"source_http_requests":0,"new_fixed_item_credit":0,"production_eligible":False}
    out=Path(os.environ["GITHUB_WORKSPACE"])/"p3-actual-replay"
    out.mkdir(exist_ok=False)
    (out/"summary.json").write_bytes(canonical(report)+b"\n")
    print("P3_ACTUAL_REPLAY "+json.dumps(report,ensure_ascii=False,sort_keys=True))
if __name__=="__main__":main()
