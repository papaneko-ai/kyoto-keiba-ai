"""Fixed research model bank and prestart-only prediction packet.
No recommendation, monetary allocation, production promotion or result access.
Retrospective tests must never be relabelled as real-time frozen predictions.
"""
import copy,math
from datetime import datetime,timedelta
from zoneinfo import ZoneInfo
from diagnostics.kyoto_pair_research_fit import (
    DATE,EXTENDED,WORKOUT,PROFILE,FORM,AGE,ASSIGNED,WINS,
    fit,predict,uniform,digest,require,utc,transform)
from diagnostics.kyoto_research_feature_intake import same_day_proof
JST=ZoneInfo("Asia/Tokyo")
PROFILE_ADDITIONS=(FORM,AGE,ASSIGNED,WINS)
FAMILIES={"DATE_RIDGE":DATE,"DATE_WEIGHT_RIDGE":EXTENDED,"DATE_WEIGHT_WORKOUT_RIDGE":WORKOUT,"PROFILE_WORKOUT_RIDGE":PROFILE}
def profile_values(card):
    """Use only independently time-bound profile fields; do not infer history."""
    c=copy.deepcopy(card)
    for h in c["rows"]:
        for k in PROFILE_ADDITIONS:
            h["values"].pop(k,None)
            v=h.get("profile_feature_values",{}).get(k)
            p=h.get("profile_feature_sources",{}).get(k,{})
            if v is not None and same_day_proof(p,c["day"],c["start"]):
                h["values"][k]=v
    return c
def train_bank(cards,labels,*,source_digest,assembled_at):
    now=utc(assembled_at)
    require(len(cards)==len(labels)>0 and set(cards)==set(labels),"training coverage")
    require(all(utc(c["start"])<utc(labels[k]["observed_utc"])<=now for k,c in cards.items()),"training label availability")
    require(len(source_digest)==64 and all(ch in "0123456789abcdef" for ch in source_digest),"training data digest")
    admitted={k:profile_values(v) for k,v in cards.items()}
    models={name:fit(admitted,labels,features) for name,features in FAMILIES.items()}
    body={"schema":"kyoto_future_research_bank.v1","training_days":sorted({k[0] for k in cards}),
        "training_keys":[list(k) for k in sorted(cards)],"training_input_sha256":source_digest,
        "assembled_at_utc":now.isoformat(),"models":models,
        "model_selected":False,"research_only":True,"production_eligible":False}
    return {**body,"bank_sha256":digest(body)}
def validate_bank(bank):
    require(bank["schema"]=="kyoto_future_research_bank.v1" and bank["research_only"] is True and bank["production_eligible"] is False and bank["model_selected"] is False,"bank scope")
    require(bank["bank_sha256"]==digest({k:v for k,v in bank.items() if k!="bank_sha256"}),"bank integrity")
    require(set(bank["models"])==set(FAMILIES),"bank candidates")
    for name,m in bank["models"].items():
        require(tuple(m["features"])==FAMILIES[name] and m["training_keys"]==bank["training_keys"],"model scope")
        require(m["model_sha256"]==digest({k:v for k,v in m.items() if k!="model_sha256"}),"model digest")
        require(utc(m["training_observed_through"])<=utc(bank["assembled_at_utc"]),"bank label chronology")
    return True
def prediction_cells(card):
    """Reject only invalid numeric cells; never synthesize a value."""
    c=profile_values(card)
    rejected=[]
    for h in c["rows"]:
        for f in PROFILE:
            v=h["values"].get(f)
            if v is None:continue
            try:transform(f,v)
            except (ValueError,TypeError,ArithmeticError):
                h["values"].pop(f,None)
                rejected.append([h["number"],f])
    if rejected:c["rejected_model_cells"]=rejected
    return c

def packet(cards,bank,*,decision_utc,mode,bank_available_utc):
    """Pure computation. The caller must authenticate originals and the bank.
    Only a separately verified immutable artifact creation time can prove
    prospective freeze; the packet itself never asserts that status.
    """
    validate_bank(bank)
    require(mode in ("RETROSPECTIVE_CONTRACT_TEST","PROSPECTIVE_CANDIDATE"),"mode")
    now=utc(decision_utc);available=utc(bank_available_utc)
    require(utc(bank["assembled_at_utc"])<=available<=now,"bank availability")
    predictions={};skips={}
    for (day,race),c in sorted(cards.items()):
        key=f"{day}:{race}"
        try:
            require(c["day"]==day and c["race"]==race,"race key")
            require(day>max(bank["training_days"]) and now<utc(c["start"]),"later meeting and cutoff")
            require(utc(c["first_feature_utc"])<=now and utc(c["first_feature_utc"])>available,"source order")
            # The input contract carries the last admitted source timestamp
            # from authenticated original processing. Never use a later cell.
            require(utc(c["latest_feature_utc"])<=now,"feature after decision")
            require(c.get("outcomes_included") is False,"outcome boundary")
            admitted=prediction_cells(c)
            out={"UNIFORM":uniform(admitted)}
            for name,m in bank["models"].items():out[name]=predict(admitted,m)
            predictions[key]={"start_utc":c["start"],"input_sha256":digest(admitted),"candidates":out}
        except (KeyError,ValueError,TypeError,AttributeError,ArithmeticError) as e:skips[key]=str(e)
    body={"schema":"kyoto_future_research_packet.v1","mode":mode,"decision_utc":now.isoformat(),
        "bank_available_utc":available.isoformat(),"bank_sha256":bank["bank_sha256"],"predictions":predictions,"skips":skips,
        "candidate_count":len(FAMILIES)+1,"actual_prediction_freeze_proved":False,"production_eligible":False,
        "results_used":False,"market_recommendations":False}
    return {**body,"packet_sha256":digest(body)}
def verify_freeze(packet,*,artifact_created_utc,workflow_completed_utc,artifact_sha256):
    """Call with separately authenticated GitHub times and bytes, not self reports."""
    require(packet["packet_sha256"]==digest({k:v for k,v in packet.items() if k!="packet_sha256"}),"packet integrity")
    require(packet["mode"]=="PROSPECTIVE_CANDIDATE" and packet["results_used"] is False,"not prospective")
    require(len(artifact_sha256)==64 and all(x in "0123456789abcdef" for x in artifact_sha256),"archive identity")
    made=utc(artifact_created_utc);done=utc(workflow_completed_utc)
    require(utc(packet["decision_utc"])<=made<=done,"external evidence time")
    return {k:{"state":"PRESTART_ARTIFACT_TIME_VERIFIED" if made<utc(v["start_utc"]) else "ARTIFACT_TOO_LATE",
               "archive_sha256":artifact_sha256,"artifact_created_utc":made.isoformat()}
            for k,v in sorted(packet["predictions"].items())}
