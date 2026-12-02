"""Train once on all 14 previously observed races; future dates are evaluation only."""
import json,os,socket,copy
from datetime import datetime,timezone
from pathlib import Path
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from diagnostics.impl90_actual_p3_replay import archive,read,sha,canonical,gh,LABEL
from diagnostics.kyoto_future_research_bank import train_bank,validate_bank,packet,FAMILIES
from diagnostics.kyoto_pair_research_fit import require,utc
REPO="papaneko-ai/kyoto-keiba-ai"
E95=(46569834299,15448724328,"6dd40561b950df099c497dad91577c87ba0d715d","efcb9017bb25ca26ab431cd4af68a928db356ac0c4557f38f4b95e38a6fa116d")
DATA="5b67a296f63357ff2385c46df1c5aa260a44731782a43a9b01029ba1527fe5c9"
def unseal(key):
    raw=archive(E95);p=json.loads(read(raw,"summary.json"));m=json.loads(read(raw,"manifest.json"));cipher=read(raw,"research_inputs.aesgcm")
    aad=f"{REPO}|P3_RESEARCH_INPUT|{E95[0]}"
    require(m["schema"]=="kyoto_p3_research_input_aesgcm.v1" and m["aad"]==aad and m["run_id"]==str(E95[0]) and m["plaintext_uploaded"] is False,"manifest")
    require(m["dataset_sha256"]==DATA==p["input_sha256"] and m["ciphertext_sha256"]==sha(cipher),"dataset proof")
    plain=AESGCM(bytes.fromhex(key)).decrypt(bytes.fromhex(m["nonce_hex"]),cipher,aad.encode())
    require(sha(plain)==DATA,"plaintext")
    d=json.loads(plain);require(d["schema"]=="kyoto_p3_reusable_research_inputs.v1" and p["fit_training_races"]==2 and p["later_evaluation_races"]==12,"dataset scope")
    return d,p
def k(v):
    day,race=v.split(":");return day,int(race)
def denied(*a,**kw):raise RuntimeError("source network forbidden")
def main():
    require(os.environ["GITHUB_REPOSITORY"]==REPO,"repo")
    socket.socket.connect=denied;socket.create_connection=denied
    d,p=unseal(os.environ["ARCHIVE_KEY"])
    train={k(a):v for a,v in d["training"].items()};evaluation={k(a):v for a,v in d["evaluation"].items()}
    require(len(train)==2 and len(evaluation)==12 and not set(train)&set(evaluation),"day separation")
    labels={k(a):v for a,v in d["training_labels"].items()}
    # A conservative availability bound: the exact official label source
    # run had already completed by this API-recorded time. No invented
    # observation instant or prestart label access.
    run=json.loads(gh(f"actions/runs/{LABEL[0]}"))
    require(run["head_sha"]==LABEL[2] and run["status"]=="completed" and run["conclusion"]=="success","label run")
    observed=utc(run["updated_at"]).isoformat()
    for a,pair in d["evaluation_labels"].items():
        day,race=k(a)
        labels[(day,race)]={"day":day,"race":race,"pair":pair,"observed_utc":observed,"label_archive":LABEL[1]}
    cards={**train,**evaluation}
    require(len(labels)==len(cards)==14 and sum(len(v["rows"]) for v in cards.values())==177,"training inventory")
    now=datetime.now(timezone.utc).isoformat()
    bank=train_bank(cards,labels,source_digest=DATA,assembled_at=now)
    require(bank==train_bank(dict(reversed(list(cards.items()))),labels,source_digest=DATA,assembled_at=now),"determinism")
    validate_bank(bank)
    # Actual historical cards must be rejected as independent future
    # evaluation, even when replayed after training.
    bad=packet(cards,bank,decision_utc=now,bank_available_utc=now,mode="RETROSPECTIVE_CONTRACT_TEST")
    require(not bad["predictions"] and len(bad["skips"])==14,"training leakage")
    out=Path(os.environ["GITHUB_WORKSPACE"])/"p3-future-research-bank";out.mkdir(exist_ok=False)
    (out/"bank.json").write_bytes(canonical(bank)+b"\n")
    report={"schema":"kyoto_e98_actual_future_bank.v1","training_races":len(cards),"registered_horses":177,"active_horses":175,
        "training_days":bank["training_days"],"candidate_count":len(FAMILIES)+1,"learned_models":len(FAMILIES),
        "model_bank_sha256":bank["bank_sha256"],"training_input_sha256":DATA,
        "prior_training_races":2,"training_reuse_rejected":len(bad["skips"]),
        "feature_sets":{n:len(v) for n,v in FAMILIES.items()},
        "objective":{n:{"before":m["initial_objective"],"after":m["final_objective"]} for n,m in bank["models"].items()},
        "model_selected":False,"independent_future_races":0,"actual_prediction_freeze_proved":False,"production_eligible":False,
        "source_http_requests":0,"new_fixed_item_credit":0}
    (out/"summary.json").write_bytes(canonical(report)+b"\n")
    print("E98_ACTUAL_BANK "+json.dumps(report,sort_keys=True),flush=True)
if __name__=="__main__":main()
