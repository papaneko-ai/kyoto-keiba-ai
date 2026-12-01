"""E94 actual workout and course context connection to reusable research input.
Read exact independently reviewed original snapshots only for new clock values.
P1 acquisition, original retention and historical/live certification unchanged.
"""
import copy,io,json,math,os,re,socket,subprocess,sys,tempfile,zipfile
from datetime import date,timedelta
from pathlib import Path
from zoneinfo import ZoneInfo
from statistics import mean
from diagnostics.impl90_actual_p3_replay import archive,read,sha,canonical,gh
from diagnostics.impl91_multiday_research import roster
from diagnostics.impl92_actual_fit_and_weight import seal
from diagnostics.kyoto_pair_research_fit import require,utc,WORK_COUNT,WORK_REST,WORK_SPEED
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
REPO="papaneko-ai/kyoto-keiba-ai"
E93=(46568884632,15448959470,"e6969dca0449b595a6af5788ceea249626472b2f","d1e939d4827c2bd5bb489ab47ecbefbec000f0aaaba85bac90109b74975ef32a")
E93_DATA="54712bc3b9f64733e0542aa493511a15bffd4dd2eeb1d06f88364e08b9577487"
REVIEWS={"20261128":(46227384437,15296129743,"b19a23807d047794172886a548850586d80561d0","7f285ce1557609d6248ae2bfb29b3fe3986f4cecded119cda563fba0256e5c1f"),"20261129":(46566395230,15447574361,"dd3f110381feb47c87d03148865f9bbba2259b30","89bec1d12ab9980954b22bce3b6992addf0531a09f49ec29974c4f175b59bde4")}
WORK_PIN="bd800bc30db60919e274eadac419016c963e77de"
JST=ZoneInfo("Asia/Tokyo")
TRACK={"weather":("晴","曇","雨","小雨","雪","小雪"),"turf_going":("良","稍重","重","不良"),"dirt_going":("良","稍重","重","不良")}
WORK_FIELDS=(WORK_COUNT,WORK_REST,WORK_SPEED)
def day_date(day):return date.fromisoformat(day[:4]+"-"+day[4:6]+"-"+day[6:])
def valid_sha(s):return isinstance(s,str) and re.fullmatch(r"[a-f0-9]{64}",s) is not None
def unseal(key):
    raw=archive(E93);m=json.loads(read(raw,"manifest.json"));p=json.loads(read(raw,"summary.json"));cipher=read(raw,"research_inputs.aesgcm")
    aad=f"{REPO}|P3_RESEARCH_INPUT|{E93[0]}"
    require(m["schema"]=="kyoto_p3_research_input_aesgcm.v1" and m["run_id"]==str(E93[0]) and m["aad"]==aad and m["plaintext_uploaded"] is False,"manifest")
    require(m["ciphertext_sha256"]==sha(cipher) and m["dataset_sha256"]==p["inputs_sha256"]==E93_DATA,"input digest")
    plain=AESGCM(bytes.fromhex(key)).decrypt(bytes.fromhex(m["nonce_hex"]),cipher,aad.encode())
    require(sha(plain)==E93_DATA,"plaintext digest")
    d=json.loads(plain);require(d["schema"]=="kyoto_p3_reusable_research_inputs.v1" and p["after"]["fields"]["body_weight_kg"]==150,"input scope")
    return d,p
def exact_review(day):
    b=archive(REVIEWS[day]);v=json.loads(read(b,"review.json"))
    require(v["schema"]=="kyoto_weekend_closure_review.v1" and v["day"]==day and v["new_source_http_requests"]==0 and v["full_acquisition_certified"] is False,"review identity")
    w=v["workout_day_replay"]
    require(w["schema"]=="kyoto_independent_workout_day_replay.v1" and w["day"]==day and w["reader_sha"]==WORK_PIN and w["archive_index_complete"] is True,"workout proof")
    return v
def extract_workout_archives(review,day,folder):
    w=review["workout_day_replay"];known={int(x) for x in w["examined_archive_run_ids"]}
    candidates={r["id"]:r for r in review["workflows"]["workout-source.yml"]["runs"] if r["id"] in known}
    require(set(candidates)==known and 0<len(known)<=16,"archive inventory")
    out=[];refs=[]
    for rid,r in sorted(candidates.items()):
        a=r["artifacts"]["workout"];ident=a["archive_identity"]
        require(a["state"]=="PRESENT" and a["ids"]==[ident["id"]] and ident["name"]==f"kyoto-workout-{rid}-{day}" and ident["expired"] is False,"artifact identity")
        aid=ident["id"];meta=json.loads(gh(f"actions/artifacts/{aid}"))
        run=json.loads(gh(f"actions/runs/{rid}"))
        require(run["id"]==rid and run["head_sha"]==r["head_sha"] and run["head_branch"]=="main" and run["head_repository"]["full_name"]==REPO and run["status"]=="completed","run identity")
        require(meta["id"]==aid and meta["workflow_run"]["id"]==rid and not meta["expired"] and all(meta[k]==ident[k] for k in ("name","digest","size_in_bytes")),"artifact metadata")
        blob=gh(f"actions/artifacts/{aid}/zip");require(len(blob)==ident["size_in_bytes"] and "sha256:"+sha(blob)==ident["digest"],"archive digest")
        target=folder/str(rid);target.mkdir();names=set()
        with zipfile.ZipFile(io.BytesIO(blob)) as z:
            total=0
            for item in z.infolist():
                if item.is_dir():continue
                n=Path(item.filename).name
                if n!="receipt.json" and not re.fullmatch(r"source_[0-9]{3}\.aesgcm",n):continue
                require(n not in names and item.file_size<=4_000_032 and not item.flag_bits&1,"member identity")
                names.add(n);total+=item.file_size
                require(total<=120_000_000,"archive bounds")
                (target/n).write_bytes(z.read(item))
        require("receipt.json" in names,"receipt missing")
        out.append([rid,str(target)]);refs.append({"run_id":rid,"artifact_id":aid,"archive_sha256":sha(blob)})
    return out,refs
def before(p,day,start,*,prior=False):
    t=utc(p["utc"]);cutoff=utc(start)
    return t<cutoff and (cutoff-t<=timedelta(days=31) if prior else t.astimezone(JST).strftime("%Y%m%d")==day) and valid_sha(p["sha256"])
def worker(review,day,cards,key,folder):
    prior=review["workout_day_replay"]["races"];bound={}
    for n,c in cards.items():
        k=str(n);w=prior[k]
        require(w["named_roster_digest"]==sha(canonical(roster(c))) and utc(w["start"])==utc(c["start"]),"workout roster binding")
        bound[k]={"roster":{str(h["number"]):h["name"] for h in c["rows"]},"start":c["start"],"named_roster_digest":w["named_roster_digest"]}
    arcs,refs=extract_workout_archives(review,day,folder)
    config=folder/"config.json";config.write_bytes(canonical({"day":day,"rosters":bound,"archives":arcs}));out=folder/"result.json"
    reader=Path(os.environ["WORKOUT_READER"]).resolve()
    require(subprocess.check_output(["git","rev-parse","HEAD"],cwd=reader,text=True).strip()==WORK_PIN,"reader pin")
    env={"PATH":os.environ["PATH"],"PYTHONPATH":str(reader),"PYTHONUTF8":"1","ARCHIVE_KEY":key}
    subprocess.run([sys.executable,"-m","diagnostics.impl94_workout_feature_worker",str(config),str(out)],cwd=reader,env=env,check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=120)
    d=json.loads(out.read_text())
    require(d["proof"]["day"]==day and d["proof"]["source_http_requests"]==0 and not d["proof"]["errors"],"workout replay errors")
    return d,refs
def recent_records(rows,day,start,conflict_keys,number):
    target=day_date(day);end=utc(start).astimezone(JST).date();require(end==target,"date")
    selected=[];ambiguous=0
    for r in rows:
        dt=date.fromisoformat(r["training_date"])
        require(dt<=target,"future workout")
        key=[number,r["training_date"],r["course"],r["distance_m"]]
        if key in conflict_keys:ambiguous+=1;continue
        if 0<=(target-dt).days<=14:
            distance=r["distance_m"];clock=r["elapsed_s"]
            require(type(distance) is int and 0<distance<=4000 and type(clock) in (int,float) and math.isfinite(clock) and clock>0,"clock domain")
            selected.append(r)
    return selected,ambiguous
def features(rows,day,start,conflicts,number):
    recent,ambiguous=recent_records(rows,day,start,conflicts,number)
    if not recent:return {},None,ambiguous
    latest=max(x["training_date"] for x in recent);days=(day_date(day)-date.fromisoformat(latest)).days
    group=[r for r in recent if r["training_date"]==latest]
    # A latest day can have several courses or distances; avoid choosing a
    # physically incomparable session. Count and recency remain usable.
    keys={(r["course"],r["distance_m"]) for r in group}
    clock=None
    if len(keys)==1:
        course,distance=next(iter(keys));clock=(course,distance,mean(r["distance_m"]/r["elapsed_s"] for r in group))
    return {WORK_COUNT:len(recent),WORK_REST:days},clock,ambiguous
def attach_workouts(cards,review,decoded,day):
    out=copy.deepcopy(cards);counts=dict.fromkeys(WORK_FIELDS,0);matched=0;ambiguous=0;rejected=[]
    for n,c in sorted(out.items()):
        k=str(n);prior=review["workout_day_replay"]["races"][k]["horses"];fresh=decoded["records"].get(k,{})
        c["workout_provenance"]={};grouped={}
        for h in c["rows"]:
            number=h["number"];p=fresh.get(str(number));v=prior.get(str(number))
            if not p or not v or p["proof"]["value_digest"]!=v["value_digest"] or len(p["records"])!=v["record_count"]:
                rejected.append([n,number,"PRIOR_RECORD_DIGEST_UNMATCHED"]);continue
            proofs=p["proof"]["source_proofs"]
            require(bool(proofs) and all(before(x,day,c["start"],prior=True) for x in proofs),"workout timestamp")
            matched+=1
            fs,clock,amb=features(p["records"],day,c["start"],decoded["conflict_keys"].get(k,[]),number);ambiguous+=amb
            c["workout_provenance"][str(number)]={"value_digest":v["value_digest"],"source_proofs":proofs,"ambiguous_records_excluded":amb,"records":p["records"]}
            if h["cancelled"]:continue
            h["values"].update(fs)
            for f in fs:counts[f]+=1
            if clock:
                course,distance,speed=clock;grouped.setdefault((course,distance),[]).append((h,speed))
        for key,group in grouped.items():
            if len(group)<2:continue
            avg=mean(s for _,s in group)
            for h,s in group:
                value=(s-avg)/avg
                require(-1<=value<=1,"relative speed")
                h["values"][WORK_SPEED]=value;counts[WORK_SPEED]+=1
                c["workout_provenance"][str(h["number"])]["speed_comparison_group"]={"course":key[0],"distance_m":key[1],"group_size":len(group)}
    return out,{"matched_registered":matched,"active_feature_counts":counts,"ambiguous_records_excluded":ambiguous,"rejected":rejected}
def attach_conditions(cards,review,day):
    out=copy.deepcopy(cards);counts=dict.fromkeys((*TRACK,"cushion_value"),0);errors=[]
    # Previously verified meeting-scope track proofs contain only a digest.
    # Match it against the finite, existing parser's allowed semantic domain;
    # retain the exact original proof and target cutoff, not a fabricated value.
    led=review.get("meeting_track_union",{});added=led.get("added",[]) if led.get("day")==day else []
    cproof=review["independent_cushion_day_replay"]
    require(cproof["schema"]=="kyoto_impl36_cushion_day.v1" and cproof["day"]==day,"cushion review")
    for n,c in sorted(out.items()):
        obs=c["condition_observations"]
        for f,domain in TRACK.items():
            if f in obs:continue
            options=[p for p in added if p["race"]==n and p["family"]==f]
            if len(options)!=1:continue
            p=options[0];matched=[v for v in domain if sha(canonical(v))==p["value_digest"]]
            if len(matched)!=1 or not before(p,day,c["start"]) or utc(p["target_start_utc"])!=utc(c["start"]) or p["source_scope"]!="KYOTO_SAME_MEETING_PRESTART_OBSERVATION":
                errors.append([n,f,"TRACK_PROOF_MISMATCH"]);continue
            obs[f]={"value":matched[0],"source":p,"scope":"EARLIER_MEETING_OBSERVATION"}
        for f in TRACK:counts[f]+=int(f in obs)
        q=cproof["races"].get(str(n),{})
        if q.get("state")!="SOURCE_VERIFIED_PRESTART":continue
        p=q["observation"];cap=utc(p["captured_at_utc"]);meas=utc(p["measurement_utc"])
        require(p["day"]==day and p["venue"]=="京都" and utc(q["start_utc"])==utc(c["start"]) and valid_sha(p["source_sha256"]) and meas<=cap<utc(c["start"]) and p["official_publication_time_verified"] is False,"cushion identity")
        val=float(p["cushion_value"]);require(math.isfinite(val) and 0<val<=100,"cushion value")
        obs["cushion_value"]={"value":val,"source":p,"run_id":q["run_id"],"scope":"PRESTART_MEASUREMENT_OBSERVATION"};counts["cushion_value"]+=1
    return out,{"race_feature_counts":counts,"errors":errors}
def denied(*a,**k):raise RuntimeError("source network forbidden")
def main():
    require(os.environ["GITHUB_REPOSITORY"]==REPO,"repo")
    socket.socket.connect=denied;socket.create_connection=denied
    key=os.environ["ARCHIVE_KEY"];d,previous=unseal(key);old=copy.deepcopy(d);reports={}
    with tempfile.TemporaryDirectory() as tmp:
        for day,section in (("20261128","training"),("20261129","evaluation")):
            cards={int(k.split(":")[1]):c for k,c in d[section].items()};review=exact_review(day)
            folder=Path(tmp)/day;folder.mkdir()
            decoded,refs=worker(review,day,cards,key,folder)
            cards,wr=attach_workouts(cards,review,decoded,day)
            cards,co=attach_conditions(cards,review,day)
            d[section]={f"{day}:{n}":c for n,c in sorted(cards.items())}
            reports[day]={"workout":wr,"conditions":co,"archive_refs":refs,"review_artifact":REVIEWS[day][1]}
    require(d["training_labels"]==old["training_labels"] and d["evaluation_labels"]==old["evaluation_labels"],"label protection")
    require(reports["20261128"]["workout"]["matched_registered"]==26 and reports["20261129"]["workout"]["matched_registered"]==151,"workout coverage")
    require(reports["20261129"]["conditions"]["race_feature_counts"]["cushion_value"]==12,"cushion coverage")
    out=Path(os.environ["GITHUB_WORKSPACE"])/"p3-workout-conditions";out.mkdir(exist_ok=False)
    d["prior_input_sha256"]=E93_DATA;d["workout_condition_sources"]={k:{"review_artifact":v["review_artifact"],"archive_refs":v["archive_refs"]} for k,v in reports.items()}
    m=seal(d,out,key)
    report={"schema":"kyoto_e94_actual_workout_conditions.v1","days":reports,"input_sha256":m["dataset_sha256"],"prior_input_sha256":E93_DATA,"source_http_requests":0,"production_eligible":False,"new_fixed_item_credit":0}
    (out/"summary.json").write_bytes(canonical(report)+b"\n")
    print("E94_ACTUAL_CONTEXT "+json.dumps(report,sort_keys=True,ensure_ascii=False),flush=True)
if __name__=="__main__":main()
