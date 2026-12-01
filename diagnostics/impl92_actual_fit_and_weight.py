"""E92: actual weight enrichment, two-date exploratory model fitting.
Reuse known encrypted artifacts; no live HTTP or fabricated timing/labels.
"""
import copy,json,os,socket,tempfile,re
from pathlib import Path
from datetime import datetime
from diagnostics.impl89_actual_prestart_features import REFS,open_source,eligible
from diagnostics.impl90_actual_p3_replay import archive,read,load_features,canonical,sha,LABEL,PDF
from diagnostics.impl91_multiday_research import CARD_REFS,POST,DAY,read_cards,merge_cards,roster,features29,published_pairs,one_pair
from diagnostics.kyoto_g05_conditions import _body_weights,_race_fields
from diagnostics.kyoto_impl30_postrace_replay import reopen_navigation
from diagnostics.kyoto_impl43_postrace_items import inspect_items
from diagnostics.kyoto_pair_research_fit import fit,predict,uniform,evaluate,DATE,EXTENDED,MASS,DELTA,require,utc
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
REPO="papaneko-ai/kyoto-keiba-ai"
E91=(46568211381,15449003150,"42ae7879db2c67899afac6609f4295797bc7d963","140c9d5987853eff28df93edbf7366595999c8dc7fda3b08d71890167d204cc8")
def bind(c,raw,src,day):
    require(sha(raw)==src["source_sha256"] and eligible(src,day,c["start"]),"weight source")
    hs=c["rows"];nums=[h["number"] for h in hs];cancel=[h["number"] for h in hs if h["cancelled"]]
    fields={}
    try:
        for n,(mass,change) in _body_weights(raw,nums,expected_cancelled=cancel).items():
            fields[n]={k:v for k,v in ((MASS,mass),(DELTA,change)) if v is not None}
    except (ValueError,KeyError,TypeError,AttributeError):pass
    condition={k:v for k,v in _race_fields(raw).items() if v is not None}
    return {"source":src,"horses":fields,"condition":condition}
def select(observations):
    if not observations:return None
    time=max(utc(o[1]["captured_at_utc"]) for o in observations)
    latest=[(v,p) for v,p in observations if utc(p["captured_at_utc"])==time]
    if len({sha(canonical(v)) for v,p in latest})!=1:return None
    return min(latest,key=lambda z:(z[1]["run_id"],z[1]["source_sha256"]))
def apply(cards,by):
    for n,c in cards.items():
        obs=by.get(n,[]);c["extra_provenance"]={};c["condition_observations"]={}
        for h in c["rows"]:
            for f in (MASS,DELTA):
                selected=select([(o["horses"][h["number"]][f],o["source"]) for o in obs if f in o["horses"].get(h["number"],{})])
                if selected is not None and not h["cancelled"]:
                    val,src=selected;h["values"][f]=val
                    c["extra_provenance"].setdefault(str(h["number"]),{})[f]=src
        for k in ("weather","turf_going","dirt_going"):
            selected=select([(o["condition"][k],o["source"]) for o in obs if k in o["condition"]])
            if selected is not None:
                v,p=selected;c["condition_observations"][k]={"value":v,"source":p}
def labels28(root,cards):
    pages,_,_=reopen_navigation(root,DAY)
    labels={}
    for n,c in sorted(cards.items()):
        raw,m=pages[f"r{n:02d}_result.html"];pay,pm=pages["payout_meeting.html"]
        p=inspect_items(result_raw=raw,payout_raw=pay,day=DAY,race=n,registered=roster(c),result_url=m["source_url"],result_utc=m["captured_at_utc"],payout_utc=pm["captured_at_utc"],start_utc=c["start"])
        f=p["fields"].get("quinella_payout",{});pair=published_pairs(f)
        if pair is None:continue
        labels[(DAY,n)]={"day":DAY,"race":n,"pair":list(pair),"observed_utc":max(utc(f["utc"]),utc(f["result_utc"])).isoformat(),"result_sha256":f["result_sha256"],"payout_sha256":f["sha256"]}
    return labels
def keys(cards,day):
    return {(day,n):{**c,"day":day,"race":n} for n,c in cards.items()}
def counts(cards):
    rows=[h for c in cards.values() for h in c["rows"] if not h["cancelled"]]
    return {"races":len(cards),"active":len(rows),"fields":{k:sum(h["values"].get(k) is not None for h in rows) for k in EXTENDED},"race_conditions":{k:sum(k in c["condition_observations"] for c in cards.values()) for k in ("weather","turf_going","dirt_going")}}
def seal(body,out,key):
    raw=canonical(body);nonce=os.urandom(12);rid=os.environ["GITHUB_RUN_ID"]
    aad=f"{REPO}|P3_RESEARCH_INPUT|{rid}".encode();cipher=AESGCM(bytes.fromhex(key)).encrypt(nonce,raw,aad)
    require(AESGCM(bytes.fromhex(key)).decrypt(nonce,cipher,aad)==raw,"archive roundtrip")
    (out/"research_inputs.aesgcm").write_bytes(cipher)
    m={"schema":"kyoto_p3_research_input_aesgcm.v1","run_id":rid,"aad":aad.decode(),"nonce_hex":nonce.hex(),"ciphertext_sha256":sha(cipher),"dataset_sha256":sha(raw),"plaintext_uploaded":False}
    (out/"manifest.json").write_bytes(canonical(m)+b"\n")
    return m
def denied(*a,**k):raise RuntimeError("source network forbidden")
def main():
    require(os.environ["GITHUB_REPOSITORY"]==REPO,"repo")
    socket.socket.connect=denied;socket.create_connection=denied
    key=os.environ["ARCHIVE_KEY"]
    prev=json.loads(read(archive(E91),"summary.json"))
    require(prev["scored_total"]==14 and prev["days"][DAY]["registered"]==26 and prev["days"]["20261129"]["registered"]==151,"prior proof")
    data=load_features(key);c29=features29(data);errors=[];by28={};by29={}
    with tempfile.TemporaryDirectory() as d:
        root=Path(d);slots=[];slotobs=[]
        for ref in CARD_REFS:
            try:
                rawdir=open_source(root,ref,DAY,key);cards,e=read_cards(rawdir,ref,DAY);slots.append(cards)
                for n,c in cards.items():
                    raw=(rawdir/f"g03_official_racecard_{n:02d}.html").read_bytes()
                    slotobs.append((n,c,bind(c,raw,c["source"],DAY)))
            except (ValueError,KeyError,TypeError,OSError,AssertionError) as e:errors.append({"run_id":ref[0],"error":type(e).__name__})
        c28,conflicts=merge_cards(slots)
        for n,c,o in slotobs:
            if n in c28 and roster(c)==roster(c28[n]) and c["start"]==c28[n]["start"]:by28.setdefault(n,[]).append(o)
        apply(c28,by28)
        for c in c28.values():c["first_feature_utc"]=c["source"]["captured_at_utc"]
        trainlabels=labels28(open_source(root,POST,DAY,key),c28)
        # For 11/29, reuse the already verified E89 named roster + source
        # digest. Reopen only the original bytes needed for new G05 values.
        slots_by_ref={s["ref"][0]:s for s in data["source_observations"]}
        for ref in REFS:
            try:
                rawdir=open_source(root,ref,"20261129",key)
                slot=slots_by_ref[ref[0]];require(slot["ref"]==list(ref),"slot ref")
                for sn,old in slot["races"].items():
                    n=int(sn);c=c29[n]
                    identity=sorted((h["number"],h["frame"],h["name"]) for h in old["horses"].values())
                    require(identity==roster(c) and old["start_utc"]==c["start"],"roster binding")
                    oldcard={"start":old["start_utc"],"rows":[{"number":h["number"],"frame":h["frame"],"name":h["name"],"cancelled":h["cancelled"]} for h in old["horses"].values()]}
                    raw=(rawdir/f"g03_official_racecard_{n:02d}.html").read_bytes()
                    try:by29.setdefault(n,[]).append(bind(oldcard,raw,old["card"],"20261129"))
                    except (ValueError,KeyError,TypeError,AttributeError) as e:errors.append({"run_id":ref[0],"race":n,"error":type(e).__name__})
            except (ValueError,KeyError,TypeError,OSError,AssertionError) as e:errors.append({"run_id":ref[0],"error":type(e).__name__})
    apply(c29,by29)
    for n,c in c29.items():
        rows=[r for r in data["rows"] if r["race"]==n];ts=[]
        for r in rows:
            ts.append(utc(r["racecard"]["captured_at_utc"]))
            for f in r["fields"].values():
                if f["value"] is not None:ts.append(utc(f["source"]["captured_at_utc"]))
        ts.extend(utc(o["source"]["captured_at_utc"]) for o in by29.get(n,[]))
        c["first_feature_utc"]=min(ts).isoformat()
    train=keys(c28,DAY);test=keys(c29,"20261129")
    require(len(train)==2 and set(train)==set(trainlabels) and len(test)==12 and not conflicts,"race count")
    require(set(train).isdisjoint(test) and max(utc(l["observed_utc"]) for l in trainlabels.values())<min(utc(c["first_feature_utc"]) for c in test.values()),"chronological source order")
    fits={name:fit(train,trainlabels,fs) for name,fs in (("DATE_RIDGE",DATE),("DATE_WEIGHT_RIDGE",EXTENDED))}
    require(fits=={name:fit(dict(reversed(list(train.items()))),trainlabels,fs) for name,fs in (("DATE_RIDGE",DATE),("DATE_WEIGHT_RIDGE",EXTENDED))},"fit determinism")
    predictions={"UNIFORM":{k:uniform(c) for k,c in test.items()},**{name:{k:predict(c,model) for k,c in test.items()} for name,model in fits.items()}}
    # Freeze the computed retrospective prediction objects in memory before
    # the evaluation labels are read. This is NOT an actual November freeze.
    def keyed(d):return {f"{k[0]}:{k[1]}":v for k,v in sorted(d.items())}
    prediction_digest=sha(canonical({k:keyed(v) for k,v in predictions.items()}))
    labels=json.loads(read(archive(LABEL),"recovery.json"))
    require(labels["day"]=="20261129" and labels["pdf_sha256"]==PDF and labels["winning_payout_matches"]==12,"evaluation label evidence")
    truth={("20261129",int(n)):one_pair(v["payout_per_100"]) for n,v in labels["races"].items() if v["state"]=="NEXT_DAY_OFFICIAL_WINNING_PAYOUT_MATCH"}
    results={k:evaluate(v,truth) for k,v in predictions.items()}
    require(all(v["scored_races"]==12 for v in results.values()),"score coverage")
    require(prediction_digest==sha(canonical({k:keyed(v) for k,v in predictions.items()})),"label mutation")
    a,b=counts(c28),counts(c29)
    require(a["fields"][MASS]>0 and b["fields"][MASS]>0,"weight enrichment")
    out=Path(os.environ["GITHUB_WORKSPACE"])/"p3-actual-fit";out.mkdir(exist_ok=False)
    # Persist encrypted reusable research inputs; keep raw source originals
    # separate. Source observations and roster identity remain auditable.
    m=seal({"schema":"kyoto_p3_reusable_research_inputs.v1","training":keyed(train),"training_labels":keyed(trainlabels),"evaluation":keyed(test),"evaluation_labels":{f"{k[0]}:{k[1]}":list(v) for k,v in truth.items()},"p2_source_observations":data["source_observations"],"weight_source_refs":[list(x) for x in CARD_REFS+REFS],"evaluation_label_archive":list(LABEL),"prior_e91":list(E91)},out,key)
    report={"schema":"kyoto_e92_actual_fit.v1","days":{DAY:a,"20261129":b},"fit_training_races":len(train),"later_evaluation_races":len(test),"models":fits,"metrics":results,"forecast_sha256":prediction_digest,"inputs_sha256":m["dataset_sha256"],"source_errors":errors,"model_training_performed":True,"chronological_source_order_proved":True,"evaluation_labels_previously_seen_in_research":True,"untouched_holdout_proved":False,"actual_prediction_freeze_proved":False,"calibration_certified":False,"production_eligible":False,"model_selected":False,"new_fixed_item_credit":0,"source_http_requests":0}
    (out/"summary.json").write_bytes(canonical(report)+b"\n")
    print("E92_ACTUAL_FIT "+json.dumps(report,sort_keys=True,ensure_ascii=False),flush=True)
if __name__=="__main__":main()
