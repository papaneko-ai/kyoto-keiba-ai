"""E95 complete research intake and train workout-expanded pair model.
Use encrypted E94 dataset, prior E89 exact feature values, existing first-start
evidence, and one initial actual card archive for a new publication-gap proof.
No current HTTP, no prospective evaluation or model promotion.
"""
import copy,json,os,socket,tempfile
from pathlib import Path
from diagnostics.impl90_actual_p3_replay import archive,read,canonical,sha,load_features
from diagnostics.impl94_research_conditions_workouts import exact_review
from diagnostics.impl89_actual_prestart_features import REFS,open_source
from diagnostics.impl91_multiday_research import read_cards,roster
from diagnostics.impl92_actual_fit_and_weight import bind,seal
from diagnostics.impl93_complete_research_weight_union import E92
from diagnostics.kyoto_pair_research_fit import fit,predict,uniform,evaluate,DATE,EXTENDED,WORKOUT,MASS,DELTA,WORK_COUNT,WORK_REST,WORK_SPEED,require,utc
from diagnostics.kyoto_research_feature_intake import admit_profile,materialize,sum_counts,digest,same_day_proof
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
REPO="papaneko-ai/kyoto-keiba-ai"
E94=(46569466728,15450135489,"ce76b6fbe717aaff80828e7d9e644ab6045a9219","da3c7099cdfa779b876e066ca52ea108f8f8046d425f060e1755ffb44f86054e")
DATA="9d01997683ad10538da422f7061ff13eb813494487c76342a5c7421dae0a566b"
def unseal(key):
    b=archive(E94);m=json.loads(read(b,"manifest.json"));p=json.loads(read(b,"summary.json"));c=read(b,"research_inputs.aesgcm")
    aad=f"{REPO}|P3_RESEARCH_INPUT|{E94[0]}"
    require(m["schema"]=="kyoto_p3_research_input_aesgcm.v1" and m["run_id"]==str(E94[0]) and m["aad"]==aad and m["plaintext_uploaded"] is False,"manifest")
    require(m["dataset_sha256"]==p["input_sha256"]==DATA and m["ciphertext_sha256"]==sha(c),"archive digest")
    d=AESGCM(bytes.fromhex(key)).decrypt(bytes.fromhex(m["nonce_hex"]),c,aad.encode())
    require(sha(d)==DATA,"dataset digest")
    return json.loads(d),p
def parsekey(k):
    d,n=k.split(":");return d,int(n)
def keyed(d):return {f"{k[0]}:{k[1]}":v for k,v in sorted(d.items())}
def get_first(review,n):
    row=next(r for r in review["coverage"]["races"] if r["race"]==n)
    out={}
    for e in row.get("semantic_not_applicable",[]):
        if e["family"]==DELTA and e["reason"]=="OFFICIAL_FIRST_START" and e["numeric_credit"] is False:
            h=str(e["horse"]);require(h not in out,"duplicate first start");out[h]=e["evidence"]
    return out
def initial_gap(cards,key):
    # E93 proved final values; independently reopen just the first actual
    # slot to establish the previously missing publication observations.
    ref=REFS[0];rows=[];early_count=0;later_count=0
    with tempfile.TemporaryDirectory() as t:
        rawdir=open_source(Path(t),ref,"20261129",key)
        early,rejected=read_cards(rawdir,ref,"20261129")
        for n,c in sorted(early.items()):
            target=cards[("20261129",n)]
            require(roster(c)==roster(target) and utc(c["start"])==utc(target["start"]),"early roster")
            raw=(rawdir/f"g03_official_racecard_{n:02d}.html").read_bytes()
            obs=bind(c,raw,c["source"],"20261129")
            for h in target["rows"]:
                if h["cancelled"]:continue
                number=h["number"];initial=obs["horses"].get(number,{}).get(MASS);later=h["values"].get(MASS)
                if initial is not None:early_count+=1;continue
                if later is None:continue
                p=target["extra_provenance"][str(number)][MASS]
                if utc(c["source"]["captured_at_utc"])<utc(p["captured_at_utc"])<utc(target["start"]):
                    rows.append({"race":n,"horse":number,"earliest_card_sha":c["source"]["source_sha256"],"earliest_observed_utc":c["source"]["captured_at_utc"],"later_source_sha":p["source_sha256"],"later_observed_utc":p["captured_at_utc"],"cutoff_utc":target["start"]});later_count+=1
    return {"schema":"kyoto_e95_actual_weight_refresh_observation.v1","early_slot":list(ref),"early_card_races":len(early),"early_numeric_values":early_count,"newly_observed_later_prestart":later_count,"rows":rows,"publication_instant_proved":False,"new_source_requests":0}
def negative(cards):
    # Inject only a source-time fault into an actual already accepted horse
    # and check the affected cell, its peers and source object remain isolated.
    c=next(c for c in cards.values() if any(h["values"].get(MASS) is not None for h in c["rows"]))
    n=next(h["number"] for h in c["rows"] if h["values"].get(MASS) is not None);base=copy.deepcopy(c)
    bad=copy.deepcopy(c);bad["extra_provenance"][str(n)][MASS]["captured_at_utc"]=bad["start"]
    changed,counts,errors=materialize(bad,{})
    h=next(h for h in changed["rows"] if h["number"]==n)
    require(MASS not in h["values"] and h["feature_states"][MASS]["state"]=="REJECTED","bad cell not rejected")
    require(c==base and all(a["values"]==b["values"] for a,b in zip(c["rows"],changed["rows"]) if a["number"]!=n),"peer mutation")
    return {"actual_late_weight_cell_rejected":True,"unaffected_peers":len(c["rows"])-1,"original_preserved":True}
def denied(*a,**k):raise RuntimeError("source network forbidden")
def main():
    require(os.environ["GITHUB_REPOSITORY"]==REPO,"repo");socket.socket.connect=denied;socket.create_connection=denied
    key=os.environ["ARCHIVE_KEY"];d,prev=unseal(key);old=copy.deepcopy(d)
    profiles=load_features(key);require(profiles["day"]=="20261129" and profiles["outcomes_included"] is False,"profile scope")
    prof_counts={};profile_errors=[];semantic_errors=[];semantics={}
    for day,section in (("20261128","training"),("20261129","evaluation")):
        review=exact_review(day);results=[]
        for k,c in sorted(d[section].items()):
            n=parsekey(k)[1];require(c["day"]==day and c["race"]==n,"race identity")
            if day=="20261129":
                c,counts,errs=admit_profile(c,[r for r in profiles["rows"] if r["race"]==n])
                for f,v in counts.items():prof_counts[f]=prof_counts.get(f,0)+v
                profile_errors.extend([[n,*e] for e in errs])
            c,counts,errs=materialize(c,get_first(review,n));results.append(counts);semantic_errors.extend([[day,n,*e] for e in errs]);d[section][k]=c
        semantics[day]=sum_counts(results)
    require(not profile_errors and not semantic_errors,"unexpected rejected input")
    require(sum(prof_counts.values())==2446 and len(prof_counts)==18,"profile coverage")
    s=semantics["20261129"]
    require(s[MASS]["VALUE"]==150 and s[MASS]["NOT_APPLICABLE"]==1 and s[DELTA]["VALUE"]==123 and s[DELTA]["NOT_APPLICABLE"]==28 and s[DELTA]["MISSING"]==0,"weight semantic closure")
    require(s[WORK_COUNT]["VALUE"]==150 and s[WORK_REST]["VALUE"]==150 and s[WORK_SPEED]["VALUE"]==138,"workout features")
    train={parsekey(k):v for k,v in d["training"].items()};test={parsekey(k):v for k,v in d["evaluation"].items()}
    labels={parsekey(k):v for k,v in d["training_labels"].items()}
    require(d["training_labels"]==old["training_labels"] and d["evaluation_labels"]==old["evaluation_labels"] and set(train).isdisjoint(test),"label isolation")
    oldfit=json.loads(read(archive(E92),"summary.json"))["models"]
    model=fit(train,labels,WORKOUT)
    require(model==fit(dict(reversed(list(train.items()))),labels,WORKOUT),"fit determinism")
    models={"DATE_RIDGE":oldfit["DATE_RIDGE"],"DATE_WEIGHT_RIDGE":oldfit["DATE_WEIGHT_RIDGE"],"DATE_WEIGHT_WORKOUT_RIDGE":model}
    predictions={"UNIFORM":{k:uniform(c) for k,c in test.items()},**{name:{k:predict(c,m) for k,c in test.items()} for name,m in models.items()}}
    pred_sha=sha(canonical({k:keyed(v) for k,v in predictions.items()}))
    truth={parsekey(k):tuple(v) for k,v in d["evaluation_labels"].items()}
    metrics={k:evaluate(v,truth) for k,v in predictions.items()}
    require(all(v["scored_races"]==12 for v in metrics.values()) and pred_sha==sha(canonical({k:keyed(v) for k,v in predictions.items()})),"actual scoring")
    gap=initial_gap(test,key);require(gap["newly_observed_later_prestart"]>0,"weight refresh real proof")
    neg=negative(test)
    out=Path(os.environ["GITHUB_WORKSPACE"])/"p3-integrated-research";out.mkdir(exist_ok=False)
    d["prior_input_sha256"]=DATA;d["first_start_source_proofs_in_cells"]=True;d["weight_refresh_proof"]=gap
    m=seal(d,out,key)
    report={"schema":"kyoto_e95_actual_integrated_research.v1","profile_feature_values":prof_counts,"profile_total_values":sum(prof_counts.values()),"feature_states":semantics,"workout_context":{k:{"conditions":v["conditions"],"workout":v["workout"]} for k,v in prev["days"].items()},"models":models,"metrics":metrics,"fit_training_races":len(train),"later_evaluation_races":len(test),"forecast_sha256":pred_sha,"input_sha256":m["dataset_sha256"],"weight_refresh_observation":{k:v for k,v in gap.items() if k!="rows"},"negative":neg,"old_fit_reused":True,"evaluation_previously_seen":True,"untouched_holdout_proved":False,"live_freeze_proved":False,"production_eligible":False,"new_fixed_item_credit":0,"source_http_requests":0}
    (out/"summary.json").write_bytes(canonical(report)+b"\n")
    print("E95_ACTUAL_INTEGRATED "+json.dumps(report,sort_keys=True,ensure_ascii=False),flush=True)
if __name__=="__main__":main()
