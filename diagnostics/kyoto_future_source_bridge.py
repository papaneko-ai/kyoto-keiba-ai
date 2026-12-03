"""E99: authenticated saved PC/aux and SP supplement -> research packet.
Never call JRA, never consult results, never block the source producer.
"""
import copy,json,math,os,socket,tempfile,subprocess,base64,hashlib,re,zipfile
from cryptography.exceptions import InvalidTag
from datetime import timedelta
from zoneinfo import ZoneInfo
from datetime import datetime,timezone
from pathlib import Path
from diagnostics.impl89_actual_prestart_features import read_slot,combine_slots,eligible,proof,sha,canonical,REFS,open_source
from diagnostics.impl90_actual_p3_replay import archive,read,gh
from diagnostics.kyoto_future_research_bank import validate_bank,packet
from diagnostics.kyoto_pair_research_fit import ACT,REST,MASS,DELTA,utc,require,digest
from diagnostics.kyoto_research_feature_intake import admit_profile
from diagnostics.kyoto_g05_conditions import _body_weights,_race_fields
from diagnostics.kyoto_generic_source_recovery import identity,source_inventory,exact_inventory,recover
from diagnostics.kyoto_impl39_sp_market_union import assess,card_weights
from diagnostics.kyoto_impl31_sp_saved_roster_audit import assess_checked
from diagnostics.kyoto_weekend_postflight import check_originals
from diagnostics.kyoto_semantic_data import weight_semantics
from diagnostics.kyoto_future_slot_union import merge_caches,validate_pc_slot,validate_sp_slot,sp_options,refkey,sp_condition_options,standalone_cards
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
REPO="papaneko-ai/kyoto-keiba-ai"
BANK=(46571817191,15449683812,"da5678a66dd08b12539b4461e1bc3e85aee497b0","96981793e59a0b3a5b8daf7701dcd9894c9dd706189860bbe88b9536bc7e7f48")
BANK_DIGEST="c232c0abaa327816369a5ee85238693795af51b83076259367fbaa0e6ce4abac"
PIN="e3a71dbee061fab57ec489aeaddddf7ea81bd410"
def load_bank():
    raw=archive(BANK);b=json.loads(read(raw,"bank.json"))
    require(b["bank_sha256"]==BANK_DIGEST and validate_bank(b),"exact bank")
    a=json.loads(gh(f"actions/artifacts/{BANK[1]}"))
    require(a["workflow_run"]["id"]==BANK[0] and a["digest"]=="sha256:"+BANK[3],"bank artifact")
    available=utc(a["created_at"]).isoformat()
    require(utc(b["assembled_at_utc"])<=utc(available),"bank time")
    return b,available
def pc_slot(root,ref,day):
    s=read_slot(root,ref,day)
    for n,c in list(s["races"].items()):
        try:
            raw=(Path(root)/f"g03_official_racecard_{int(n):02d}.html").read_bytes()
            require(sha(raw)==c["card"]["source_sha256"],"PC card identity")
        except (KeyError,ValueError,TypeError,AttributeError,OSError,AssertionError) as exc:
            s["errors"].append({"race":int(n),"stage":"PC_CARD_REOPEN_UNESTABLISHED","error_class":type(exc).__name__})
            del s["races"][n]
            continue
        c["weight_values"]={};c["conditions"]={}
        try:
            numbers=[h["number"] for h in c["horses"].values()]
            cancelled={h["number"] for h in c["horses"].values() if h["cancelled"]}
            c["weight_values"]={str(k):{f:v for f,v in ((MASS,x[0]),(DELTA,x[1])) if v is not None}
                 for k,x in _body_weights(raw,numbers,expected_cancelled=cancelled).items()}
        except (ValueError,KeyError,TypeError,AttributeError,OSError):
            s["errors"].append({"race":int(n),"stage":"WEIGHT_FIELDS_UNESTABLISHED"})
        try:c["conditions"]={k:v for k,v in _race_fields(raw).items() if v is not None}
        except (ValueError,KeyError,TypeError,AttributeError):pass
    return s
def choose(options):
    if not options:return None
    latest=max(utc(p["captured_at_utc"]) for v,p in options)
    choices=[(v,p) for v,p in options if utc(p["captured_at_utc"])==latest]
    if len({digest(v) for v,p in choices})!=1:return None
    return min(choices,key=lambda x:(x[1]["run_id"],x[1]["source_sha256"]))
def materialize(slots,day,sp_slots=()):
    p=combine_slots(slots,day);cards={}
    for r in p["rows"]:
        k=(day,r["race"]);c=cards.setdefault(k,{"day":day,"race":r["race"],"start":r["start_utc"],"rows":[],
            "racecard":r["racecard"],"roster_digest":r["roster_digest"],"outcomes_included":False,
            "extra_provenance":{},"condition_observations":{},"source_conflicts":[]})
        c["rows"].append({"number":r["number"],"frame":r["frame"],"name":r["horse_name"],"cancelled":r["cancelled_at_selected_card"],"values":{}})
    mobile,conflicts=standalone_cards(sp_slots,cards,{x["race"] for x in p["roster_conflicts"]},day)
    for x in conflicts:cards.pop((day,x["race"]),None)
    cards.update(mobile)
    for k,c in cards.items():
        n=str(k[1]);c,_,errors=admit_profile(c,[r for r in p["rows"] if r["race"]==k[1]])
        c["source_conflicts"].extend(errors)
        versions=[s["races"][n] for s in slots if n in s["races"] and s["races"][n]["roster_digest"]==c["roster_digest"] and s["races"][n]["start_utc"]==c["start"]]
        for h in c["rows"]:
            for f in (ACT,REST):
                if f in h["profile_feature_values"]:h["values"][f]=h["profile_feature_values"][f]
            if h["cancelled"]:continue
            for f in (MASS,DELTA):
                opts=[(v["weight_values"][str(h["number"])][f],v["card"]) for v in versions
                      if f in v.get("weight_values",{}).get(str(h["number"]),{}) and eligible(v["card"],day,c["start"])]
                opts.extend(sp_options(sp_slots,k[1],c,h["number"],f,day))
                selected=choose(opts)
                if selected:
                    val,src=selected
                    if type(val) is int and (300<=val<=699 if f==MASS else -99<=val<=99):
                        h["values"][f]=val;c["extra_provenance"].setdefault(str(h["number"]),{})[f]=src
                elif opts:c["source_conflicts"].append([h["number"],f,"SAME_TIME_CONFLICT"])
        for f in ("weather","turf_going","dirt_going"):
            opts=[(v["conditions"][f],v["card"]) for v in versions if f in v.get("conditions",{}) and eligible(v["card"],day,c["start"])]
            opts.extend(sp_condition_options(sp_slots,k[1],c,f,day))
            selected=choose(opts)
            if selected:c["condition_observations"][f]={"value":selected[0],"source":selected[1]}
        cards[k]=c
    return cards,p["roster_conflicts"]+conflicts
def source_times(c):
    ts=[utc(c["racecard"]["captured_at_utc"])]
    for h in c["rows"]:
        ts.extend(utc(p["captured_at_utc"]) for p in h["profile_feature_sources"].values())
    for values in c["extra_provenance"].values():ts.extend(utc(p["captured_at_utc"]) for p in values.values())
    for o in c["condition_observations"].values():ts.append(utc(o["source"]["captured_at_utc"]))
    return min(ts).isoformat(),max(ts).isoformat()
def sp_slot(cards,root,ref,day):
    """Collect source-bound SP cells, without selecting or overwriting PC cells."""
    from bs4 import BeautifulSoup
    from diagnostics.kyoto_impl30_day_coverage import digest as source_digest
    context={}
    for (_,n),c in cards.items():
        named=sorted((h["number"],h["frame"],h["name"]) for h in c["rows"])
        context[str(n)]={"roster_digest":c["roster_digest"],"named_roster_digest":source_digest(named),"numbers":[h[0] for h in named],"start_utc":c["start"]}
    post=check_originals(root,day=day,channel="SP")
    rosters=assess_checked(root,day,post)
    slot=assess(root,day,ref[0],post,rosters,context)
    out={"ref":list(ref),"races":{}};errors=[]
    for sn,p in slot["sp_card_weight_observations"].items():
        n=int(sn);c=cards.get((day,n))
        if not c:errors.append([n,"SP_ONLY_ROSTER_NEEDS_CANCELLATION_BINDING"]);continue
        try:
            require(p["named_roster_digest"]==context[sn]["named_roster_digest"] and p["roster_digest"]==c["roster_digest"] and utc(p["start_utc"])==utc(c["start"]),"SP identity")
            raw=(Path(root)/f"r{n:02d}_official_sp_racecard.html").read_bytes();require(sha(raw)==p["card_sha256"],"SP original")
            src=proof(ref,p["card_sha256"],p["card_utc"]);require(eligible(src,day,c["start"]),"SP time")
            try:txt=raw.decode("utf8")
            except UnicodeDecodeError:txt=raw.decode("cp932")
            table=BeautifulSoup(txt,"html.parser").find("table")
            weights={};by={h["number"]:h for h in c["rows"]}
            for tr in table.select("tr"):
                nums=[x for x in tr.find_all("td",recursive=False) if "uban" in x.get("class",[])]
                if len(nums)!=1:continue
                number=nums[0].get_text(" ",strip=True)
                if not number.isascii() or not number.isdigit():continue
                h=by.get(int(number))
                if not h:continue
                nodes=tr.select("span.batai")
                if len(nodes)!=1:continue
                v=weight_semantics(nodes[0].get_text(" ",strip=True))
                for f,value in ((MASS,v["mass"]),(DELTA,v["change"])):
                    prior=p["fields"].get(number,{}).get(f)
                    if not prior or value is None or source_digest(value)!=prior["value_digest"]:continue
                    if not (300<=value<=699 if f==MASS else -99<=value<=99):continue
                    weights.setdefault(number,{})[f]=value
            out["races"][sn]={"roster_digest":c["roster_digest"],"named_roster_digest":p["named_roster_digest"],
                "start_utc":c["start"],"card":src,"weights":weights}
        except (KeyError,ValueError,TypeError,AttributeError,OSError):errors.append([n,"SP_SUPPLEMENT_UNESTABLISHED"])
    # Reuse independent roster verification, including explicit count and clock.
    from diagnostics.kyoto_impl39_sp_market_union import standalone_roster,card_track
    from diagnostics.kyoto_impl31_sp_saved_roster_audit import inspect_heading
    for sn,observed in rosters["races"].items():
        if observed.get("state")!="SP_STRUCTURAL_ROSTER_OBSERVED":continue
        try:
            n=int(sn);raw=(Path(root)/f"r{n:02d}_official_sp_racecard.html").read_bytes()
            require(sha(raw)==observed["source_sha256"],"independent SP original")
            stamp=utc(observed["captured_at_utc"])
            independent=standalone_roster(raw,day,n,stamp,sha(raw))
            named=[list(x) for x in inspect_heading(raw,day,n)]
            src=proof(ref,sha(raw),stamp.isoformat())
            row={"roster_digest":independent["roster_digest"],"named_roster_digest":independent["named_roster_digest"],
                "start_utc":independent["start_utc"],"card":src,"weights":{},"conditions":{},"standalone_named":named}
            out["races"][sn]=row
        except (KeyError,ValueError,TypeError,AttributeError,OSError,IndexError):continue
        try:
            fields=card_weights(raw,named,sha(raw),stamp)
            try:txt=raw.decode("utf8")
            except UnicodeDecodeError:txt=raw.decode("cp932")
            table=BeautifulSoup(txt,"html.parser").find("table")
            for tr in table.select("tr"):
                nums=[x for x in tr.find_all("td",recursive=False) if "uban" in x.get("class",[])]
                if len(nums)!=1:continue
                number=nums[0].get_text(" ",strip=True);nodes=tr.select("span.batai")
                if number not in fields or len(nodes)!=1:continue
                v=weight_semantics(nodes[0].get_text(" ",strip=True))
                for f,value in ((MASS,v["mass"]),(DELTA,v["change"])):
                    prior=fields[number].get(f)
                    if prior and value is not None and source_digest(value)==prior["value_digest"] and (300<=value<=699 if f==MASS else -99<=value<=99):
                        row["weights"].setdefault(number,{})[f]=value
        except (KeyError,ValueError,TypeError,AttributeError,OSError,IndexError):errors.append([n,"SP_WEIGHT_UNESTABLISHED"])
        try:
            track=card_track(raw,sha(raw),stamp)
            for f,v in _race_fields(raw).items():
                p=track.get(f,{})
                if f in ("weather","turf_going","dirt_going") and v is not None and p.get("sha256")==sha(raw) and p.get("value_digest")==source_digest(v):
                    row["conditions"][f]=v
        except (KeyError,ValueError,TypeError,AttributeError,OSError,IndexError):errors.append([n,"SP_CONDITION_UNESTABLISHED"])
    return validate_sp_slot(out,day),errors
def cache_for(day,refs=(),pc=(),sp=()):
    return {"schema":"kyoto_future_slot_cache.v1","day":day,"archive_refs":[list(x) for x in refs],"pc_slots":list(pc),"sp_slots":list(sp)}
def cached_cards(cache,day):
    slots=[validate_pc_slot(s,day) for s in cache["pc_slots"]]
    sp=[validate_sp_slot(s,day) for s in cache["sp_slots"]]
    cards,conflicts=materialize(slots,day,sp)
    return finalize(cards),conflicts
def previous_caches(day,rid,key,bank_sha):
    """Reuse exact successful E99 encrypted derived receipts for the same meeting."""
    from diagnostics.kyoto_future_packet_audit import decode
    workflow="impl99-future-source-bridge.yml"
    local=(Path(os.environ["GITHUB_WORKSPACE"])/".github/workflows"/workflow).read_bytes()
    d=datetime.strptime(day,"%Y%m%d").replace(tzinfo=ZoneInfo("Asia/Tokyo"))
    lo=d.astimezone(timezone.utc).date();hi=(d+timedelta(days=1)).astimezone(timezone.utc).date()
    caches=[];errors=[];prior=[]
    try:
        index=api(f"repos/{REPO}/actions/workflows/{workflow}/runs?event=workflow_run&created={lo}..{hi}&per_page=100")
        if index["total_count"]!=len(index["workflow_runs"]):errors.append(["INDEX","INCOMPLETE"])
    except (ValueError,KeyError,TypeError,OSError,subprocess.SubprocessError) as e:return [],[["INDEX",type(e).__name__]],[]
    for run in sorted(index["workflow_runs"],key=lambda r:r["id"]):
        if run.get("status")!="completed" or run.get("conclusion")!="success":continue
        try:
            require(run["head_repository"]["full_name"]==REPO and run["head_branch"]=="main" and run["event"]=="workflow_run" and run["path"].split("@",1)[0]==".github/workflows/"+workflow,"previous bridge identity")
            w=api(f"repos/{REPO}/contents/.github/workflows/{workflow}?ref={run['head_sha']}")
            raw_workflow=base64.b64decode(w["content"])
            require(raw_workflow==local and hashlib.sha1(b"blob "+str(len(raw_workflow)).encode()+b"\0"+raw_workflow).hexdigest()==w["sha"],"previous workflow bytes")
            listing=api(f"repos/{REPO}/actions/runs/{run['id']}/artifacts?per_page=100")
            require(listing["total_count"]==len(listing["artifacts"]),"previous inventory")
            matches=[a for a in listing["artifacts"] if re.fullmatch(r"kyoto-future-packet-[1-9][0-9]*",a["name"]) and a["expired"] is False]
            require(len(matches)==1,"previous artifact")
            a=matches[0];source=int(a["name"].rsplit("-",1)[1])
            if source==rid:continue
            sr=api(f"repos/{REPO}/actions/runs/{source}")
            source_day,_=identity(sr,source)
            if source_day!=day:continue
            require(a["digest"].startswith("sha256:"),"previous archive digest")
            raw=archive((run["id"],a["id"],run["head_sha"],a["digest"][7:]))
            body=decode(raw,key,run["id"]);p=body["packet"]
            require(body["source_run"]==source and p["bank_sha256"]==bank_sha and p["results_used"] is False and p["packet_sha256"]==digest({k:v for k,v in p.items() if k!="packet_sha256"}),"previous packet binding")
            cache=body["slot_cache"];require(cache["day"]==day and cache["archive_refs"]==body["archive_refs"],"previous cache binding")
            for s in cache["pc_slots"]:validate_pc_slot(s,day)
            for s in cache["sp_slots"]:validate_sp_slot(s,day)
            caches.append(cache);prior.append({"run_id":run["id"],"artifact_id":a["id"],"archive_sha256":a["digest"][7:],"source_run":source})
        except (KeyError,ValueError,TypeError,AttributeError,OSError,subprocess.SubprocessError,AssertionError,InvalidTag,zipfile.BadZipFile) as e:errors.append([run["id"],type(e).__name__])
    return caches,errors,prior
def deferred_sp_candidates(cache,cards,day,excluded=()):
    """Only reopen exact prior SP archives for newly bindable races."""
    skipped={refkey(r) for r in excluded}
    bound={refkey(s["ref"]):set(s["races"]) for s in cache["sp_slots"]}
    rejected={(refkey(r),n) for r,n in cache.get("rejected_sp_races",[])}
    wanted={str(n) for d,n in cards if d==day}
    for ref in cache["archive_refs"]:
        k=refkey(ref)
        if k[2]!="sp" or k in skipped:continue
        missing=wanted-bound.get(k,set())-{n for r,n in rejected if r==k}
        if missing:yield k,missing

def reopen_deferred_sp(ref,day,cards,key,deadline):
    """Use the same authenticated recovery contract as a current slot."""
    rid,aid,lane,head,checksum=refkey(ref)
    require(lane=="sp","deferred source lane")
    run=api(f"repos/{REPO}/actions/runs/{rid}")
    observed_day,lanes=identity(run,rid)
    require(observed_day==day and "sp" in lanes and run["head_sha"]==head,"deferred run identity")
    listing,complete,errors=source_inventory(api,rid,day,lanes)
    found,_=exact_inventory(listing,rid,day,lanes)
    a=found.get("sp",{})
    require("sp" not in errors and a.get("id")==aid and a.get("digest")=="sha256:"+checksum,"deferred exact archive")
    result={}
    def gather(day,*,repo,key,api,download,deadline,prefer_producer_indexes,read_archive):
        with tempfile.TemporaryDirectory() as tmp:
            raw,actual=read_archive(day,rid,"sp",aid,Path(tmp),key)
            require(actual==checksum,"deferred archive identity")
            slot,errs=sp_slot(cards,raw,ref,day)
            result.update(slot=slot,errors=errs)
        return {"archive_receipts":[{"lane":"sp","authenticated_originals":True}]}
    recover(rid,run,listing,gather=gather,key=key,api=api,fetch_zip=fetch_zip,
            deadline=deadline,inventory_complete=complete,inventory_errors=errors)
    return result["slot"],result["errors"]

def resume_deferred_sp(cache,cards,day,key,deadline,excluded=()):
    import time
    mobile=[];errors=[]
    for ref,missing in deferred_sp_candidates(cache,cards,day,excluded):
        if time.monotonic()>=deadline:
            errors.append([ref[0],"SP_DEFERRED_BUDGET_EXHAUSTED"]);continue
        subset={k:v for k,v in cards.items() if k[0]==day and str(k[1]) in missing}
        try:
            slot,errs=reopen_deferred_sp(ref,day,subset,key,deadline)
            require(refkey(slot["ref"])==ref and set(slot["races"])<=missing,"deferred replay scope")
            mobile.append(validate_sp_slot(slot,day));errors.extend(errs)
        except (ValueError,TypeError,KeyError,AttributeError,OSError,AssertionError,subprocess.SubprocessError,InvalidTag,zipfile.BadZipFile) as exc:
            errors.append([ref[0],"SP_DEFERRED_"+type(exc).__name__])
    return mobile,errors

def finalize(cards):
    for c in cards.values():
        c["first_feature_utc"],c["latest_feature_utc"]=source_times(c)
    return cards
def api(path):return json.loads(subprocess.check_output(["gh","api",path],timeout=25,stderr=subprocess.DEVNULL))
def fetch_zip(aid):return subprocess.check_output(["gh","api",f"repos/{REPO}/actions/artifacts/{aid}/zip"],timeout=45,stderr=subprocess.DEVNULL)
def run_source(rid,key,bank_sha):
    import time
    run=api(f"repos/{REPO}/actions/runs/{rid}");day,lanes=identity(run,rid)
    require(run["path"].split("@",1)[0]==".github/workflows/kyoto-meeting-source.yml","race source only")
    # The existing recovery engine already handles failed producer runs,
    # exact lane fallback, authenticated archive decryption and per-lane errors.
    listing,complete,errors=source_inventory(api,rid,day,lanes)
    found,_=exact_inventory(listing,rid,day,lanes)
    prior,cache_errors,prior_receipts=previous_caches(day,rid,key,bank_sha)
    result={};deadline=time.monotonic()+210
    def gather(day,*,repo,key,api,download,deadline,prefer_producer_indexes,read_archive):
        slots=[];roots=[];receipts=[];local=[];refs=[]
        with tempfile.TemporaryDirectory() as d:
            for lane,a in sorted(found.items()):
                if lane in errors:continue
                try:
                    folder=Path(d)/lane;folder.mkdir()
                    raw,checksum=read_archive(day,rid,lane,a["id"],folder,key)
                    ref=(rid,a["id"],lane,run["head_sha"],checksum)
                    receipts.append({"lane":lane,"authenticated_originals":True});refs.append(list(ref))
                    if lane in ("pc","auxiliary"):
                        slot=validate_pc_slot(pc_slot(raw,ref,day),day);slots.append(slot);local.extend(slot["errors"])
                    elif lane=="sp":roots.append((raw,ref))
                except (KeyError,ValueError,TypeError,AttributeError,OSError,AssertionError,subprocess.SubprocessError,InvalidTag,zipfile.BadZipFile) as e:
                    local.append([lane,type(e).__name__])
            cache=merge_caches(prior+[cache_for(day,refs,slots)],day)
            cards,_=cached_cards(cache,day)
            mobile=[]
            for raw,ref in roots:
                try:
                    s,errs=sp_slot(cards,raw,ref,day);mobile.append(s);local.extend(errs)
                except (ValueError,TypeError,KeyError,AttributeError,OSError) as e:local.append(["sp",type(e).__name__])
            cache=merge_caches([cache,cache_for(day,refs,(),mobile)],day)
            cards,_=cached_cards(cache,day)
            deferred,deferred_errors=resume_deferred_sp(cache,cards,day,key,deadline,excluded=refs)
            local.extend(deferred_errors)
            cache=merge_caches([cache,cache_for(day,cache["archive_refs"],(),deferred)],day)
            cards,conflicts=cached_cards(cache,day)
            result.update(cards=cards,conflicts=conflicts,errors=local+cache_errors,archive_refs=cache["archive_refs"],slot_cache=cache,prior_receipts=prior_receipts)
        return {"archive_receipts":receipts}
    receipt=recover(rid,run,listing,gather=gather,key=key,api=api,fetch_zip=fetch_zip,deadline=deadline,inventory_complete=complete,inventory_errors=errors)
    return day,result,receipt["lane_status"]
def seal(out,body,key):
    raw=canonical(body);nonce=os.urandom(12);rid=os.environ["GITHUB_RUN_ID"]
    aad=f"{REPO}|P3_FUTURE_PACKET|{rid}".encode();box=AESGCM(bytes.fromhex(key));cipher=box.encrypt(nonce,raw,aad)
    require(box.decrypt(nonce,cipher,aad)==raw,"roundtrip")
    out.mkdir(exist_ok=False);(out/"research_packet.aesgcm").write_bytes(cipher)
    (out/"manifest.json").write_bytes(canonical({"schema":"kyoto_future_packet_aesgcm.v1","run_id":rid,"aad":aad.decode(),"nonce_hex":nonce.hex(),"plaintext_sha256":sha(raw),"ciphertext_sha256":sha(cipher),"plaintext_uploaded":False})+b"\n")
def denied(*a,**k):raise RuntimeError("source network forbidden")
def main():
    require(os.environ["GITHUB_REPOSITORY"]==REPO,"repo")
    require(subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip()==PIN,"reader pin")
    socket.socket.connect=denied;socket.create_connection=denied
    key=os.environ["ARCHIVE_KEY"];bank,available=load_bank()
    if os.environ.get("E99_MODE")=="historical-proof":
        # Exercise the NEW adapter on one exact saved original, never call
        # this a real prospective test or give historical P1 credit.
        ref=REFS[3]
        with tempfile.TemporaryDirectory() as d:
            raw=open_source(Path(d),ref,"20261129",key)
            slot=pc_slot(raw,ref,"20261129")
            cards,conflicts=materialize([slot],"20261129")
            cards=finalize(cards)
        require(cards and not conflicts,"historical adapter")
        require(any(h["values"].get(MASS) is not None for c in cards.values() for h in c["rows"]),"actual weight")
        now=datetime.now(timezone.utc).isoformat()
        p=packet(cards,bank,decision_utc=now,mode="RETROSPECTIVE_CONTRACT_TEST",bank_available_utc=available)
        require(not p["predictions"] and len(p["skips"])==len(cards),"historical data forbidden as future evaluation")
        print("E99_REAL_BRIDGE "+json.dumps({"races":len(cards),"registered":sum(len(c["rows"]) for c in cards.values()),"historical_reuse_rejected":len(p["skips"]),"weights":sum(MASS in h["values"] for c in cards.values() for h in c["rows"]),"source_http_requests":0,"future_freeze_proved":False},sort_keys=True))
        return
    rid=int(os.environ["SOURCE_RUN_ID"]);day,d,lanes=run_source(rid,key,bank["bank_sha256"])
    now=datetime.now(timezone.utc).isoformat()
    cards=d["cards"];p=packet(cards,bank,decision_utc=now,mode="PROSPECTIVE_CANDIDATE",bank_available_utc=available)
    out=Path(os.environ["GITHUB_WORKSPACE"])/"p3-future-packet"
    seal(out,{"packet":p,"inputs":{f"{k[0]}:{k[1]}":v for k,v in cards.items()},"source_run":rid,"archive_refs":d["archive_refs"],"lanes":lanes,"slot_cache":d["slot_cache"],"prior_receipts":d["prior_receipts"]},key)
    report={"schema":"kyoto_future_packet_summary.v1","day":day,"source_run":rid,"lane_status":lanes,"races_with_input":len(cards),
        "computed_candidate_races":len(p["predictions"]),"skips":p["skips"],"adapter_errors":d["errors"],"roster_conflicts":d["conflicts"],
        "prior_cache_count":len(d["prior_receipts"]),"cached_source_archives":len(d["archive_refs"]),"cache_conflicts":d["slot_cache"]["conflicts"],
        "packet_sha256":p["packet_sha256"],"bank_sha256":bank["bank_sha256"],"actual_prediction_freeze_proved":False,"production_eligible":False,"source_http_requests":0}
    (out/"summary.json").write_bytes(canonical(report)+b"\n")
    print("E99_CANDIDATE "+json.dumps(report,sort_keys=True))
if __name__=="__main__":main()
