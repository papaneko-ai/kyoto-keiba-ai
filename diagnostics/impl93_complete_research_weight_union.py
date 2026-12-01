"""E93 incremental actual G05 research-value union, no repeat model fitting.
Reopen only the four previously unused acquisition slots. Preserve E92 input
and fit; no claim of full P1 or prospective forecast readiness.
"""
import copy,json,os,socket,tempfile
from pathlib import Path
from diagnostics.impl89_actual_prestart_features import open_source
from diagnostics.impl90_actual_p3_replay import archive,read,sha,canonical
from diagnostics.impl91_multiday_research import read_cards,roster
from diagnostics.impl92_actual_fit_and_weight import bind,select,counts,seal
from diagnostics.kyoto_pair_research_fit import predict,evaluate,require,utc,MASS,DELTA
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
REPO="papaneko-ai/kyoto-keiba-ai";DAY="20261129"
E92=(46568650240,15448434303,"87aeb30e3e86e9346082a8164cdba7d61e5ed893","5b7c93e2a663f08e5fdb080daa305cdd96280fd2112a17e9090bee680d2ee4d1")
E92_DATA="124f54ba80ff16b6bb5bf633df168525cda4e2056c687ef40906966af916cdd4"
EXTRA=[
(46210472820,15289746344,"pc","050d45af85ace7ea34c071fb9bf16d9bb176a1e1","732f0e641fccf6e7ecbe2a82639f1ee090f793177aaaa0220c36c51eb6d3e68e"),
(46214697481,15291810468,"pc","47d76d959eb156c200eae2f1889d24f25eeda9e0","1b70ef59db7de90258ae4636dcfbf3feeac71eb9a5425b5a66f25f5c949ad04d"),
(46225234013,15296110902,"auxiliary","7cab55225f7b9716561f692464318fa3eb2cf6e5","e86c05d7515b50835274b119faddee675314bf53e482326852c2dc7dc5a86bdb"),
(46229574824,15296769736,"auxiliary","6c24acde5c282ce75d501a3a8bb3857e8f4a5d4d","08ea5e33013c690bceb0ca12b27779ca27cd524e5b8eabe852520b1f7d950bd3")]
def unseal(key):
    raw=archive(E92);m=json.loads(read(raw,"manifest.json"))
    p=json.loads(read(raw,"summary.json"));cipher=read(raw,"research_inputs.aesgcm")
    aad=f"{REPO}|P3_RESEARCH_INPUT|{E92[0]}"
    require(m["schema"]=="kyoto_p3_research_input_aesgcm.v1" and m["run_id"]==str(E92[0]) and m["aad"]==aad and m["plaintext_uploaded"] is False,"prior manifest")
    require(m["ciphertext_sha256"]==sha(cipher) and m["dataset_sha256"]==E92_DATA==p["inputs_sha256"],"prior digest")
    plain=AESGCM(bytes.fromhex(key)).decrypt(bytes.fromhex(m["nonce_hex"]),cipher,aad.encode())
    require(sha(plain)==E92_DATA,"prior plaintext")
    d=json.loads(plain)
    require(d["schema"]=="kyoto_p3_reusable_research_inputs.v1" and p["fit_training_races"]==2 and p["later_evaluation_races"]==12,"prior data scope")
    return d,p
def merge(c,obs):
    out=copy.deepcopy(c);added=[];disagreements=[]
    for h in out["rows"]:
        if h["cancelled"]:continue
        n=h["number"];key=str(n)
        for field in (MASS,DELTA):
            candidates=[(o["horses"][n][field],o["source"]) for o in obs if field in o["horses"].get(n,{})]
            prior=h["values"].get(field)
            if prior is not None:
                # Do not replace a previously independently verified value
                # merely because an additional snapshot is now available.
                old=out["extra_provenance"][key][field]
                if any(v!=prior and utc(s["captured_at_utc"])==utc(old["captured_at_utc"]) for v,s in candidates):
                    disagreements.append([n,field,"SAME_TIME_CONFLICT"])
                    # Conflicting evidence remains in the ledger; reject only
                    # this value rather than silently picking an observation.
                    h["values"].pop(field);out["extra_provenance"][key].pop(field)
                continue
            selected=select(candidates)
            if selected is not None:
                v,p=selected;h["values"][field]=v
                out["extra_provenance"].setdefault(key,{})[field]=p;added.append([n,field])
            elif candidates:disagreements.append([n,field,"SAME_TIME_CONFLICT"])
    for field in ("weather","turf_going","dirt_going"):
        if field in out["condition_observations"]:continue
        selected=select([(o["condition"][field],o["source"]) for o in obs if field in o["condition"]])
        if selected is not None:
            v,p=selected;out["condition_observations"][field]={"value":v,"source":p}
            added.append([0,field])
    return out,added,disagreements
def parsekey(k):
    d,n=k.split(":");return d,int(n)
def denied(*a,**k):raise RuntimeError("source network forbidden")
def main():
    require(os.environ["GITHUB_REPOSITORY"]==REPO,"repo")
    socket.socket.connect=denied;socket.create_connection=denied
    key=os.environ["ARCHIVE_KEY"];data,previous=unseal(key)
    before=copy.deepcopy(data);cards={parsekey(k)[1]:c for k,c in data["evaluation"].items()}
    base=counts(cards);require(base==previous["days"][DAY],"prior feature counts")
    by={};errors=[];scopes={}
    with tempfile.TemporaryDirectory() as d:
        for ref in EXTRA:
            try:
                root=open_source(Path(d),ref,DAY,key)
                found,rejected=read_cards(root,ref,DAY)
                scopes[str(ref[0])]={"prestart_cards":len(found),"rejected":rejected}
                for n,c in found.items():
                    try:
                        basecard=cards[n]
                        require(roster(c)==roster(basecard) and c["start"]==basecard["start"],"named roster and start")
                        raw=(root/f"g03_official_racecard_{n:02d}.html").read_bytes()
                        by.setdefault(n,[]).append(bind(c,raw,c["source"],DAY))
                    except (ValueError,KeyError,TypeError,OSError,AttributeError) as e:errors.append({"run_id":ref[0],"race":n,"error":type(e).__name__})
            except (ValueError,KeyError,TypeError,OSError,AssertionError) as e:errors.append({"run_id":ref[0],"error":type(e).__name__})
    adds={};conflicts={}
    for n,c in cards.items():
        updated,a,b=merge(c,by.get(n,[]))
        require(merge(c,list(reversed(by.get(n,[]))))==(updated,a,b),"order determinism")
        data["evaluation"][f"{DAY}:{n}"]=updated
        if a:adds[str(n)]=a
        if b:conflicts[str(n)]=b
    require(data["training"]==before["training"] and data["training_labels"]==before["training_labels"] and data["evaluation_labels"]==before["evaluation_labels"],"protected inputs")
    after=counts({parsekey(k)[1]:c for k,c in data["evaluation"].items()})
    model=previous["models"]["DATE_WEIGHT_RIDGE"]
    forecasts={parsekey(k):predict(c,model) for k,c in data["evaluation"].items()}
    labels={parsekey(k):tuple(v) for k,v in data["evaluation_labels"].items()}
    result=evaluate(forecasts,labels);require(result["scored_races"]==12,"evaluation coverage")
    out=Path(os.environ["GITHUB_WORKSPACE"])/"p3-research-weight-union";out.mkdir(exist_ok=False)
    data.update(prior_input_sha256=E92_DATA,additional_weight_source_refs=[list(x) for x in EXTRA],
                additional_observations={str(n):obs for n,obs in sorted(by.items())},additional_conflicts=conflicts)
    m=seal(data,out,key)
    report={"schema":"kyoto_e93_research_weight_union.v1","day":DAY,"before":base,"after":after,"additional_values":sum(len(x) for x in adds.values()),"source_scopes":scopes,"source_errors":errors,"conflicts":conflicts,
        "prior_model_sha256":model["model_sha256"],"previous_metrics":previous["metrics"]["DATE_WEIGHT_RIDGE"],"new_metrics":result,"model_fit_reused":True,"inputs_sha256":m["dataset_sha256"],"source_http_requests":0,"new_fixed_item_credit":0,"untouched_holdout_proved":False,"production_eligible":False}
    (out/"summary.json").write_bytes(canonical(report)+b"\n")
    print("E93_RESEARCH_WEIGHT_UNION "+json.dumps(report,sort_keys=True,ensure_ascii=False),flush=True)
    require(not conflicts and after["fields"][MASS]>base["fields"][MASS] and after["fields"][DELTA]>=base["fields"][DELTA],"incremental weight proof")
if __name__=="__main__":main()
