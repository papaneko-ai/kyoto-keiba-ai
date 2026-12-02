"""P2 actual archived prestart feature materialization, research-only.
Reuse G03/G04 original verification and the existing historical P2 feature
names. Retain per-field time, source, identity and missingness. No labels,
odds, model fitting, live HTTP, settlement, or production prediction.
"""
import copy,hashlib,io,json,os,re,socket,subprocess,tempfile,zipfile
from datetime import date,datetime,timezone,timedelta
from pathlib import Path
from statistics import mean
from zoneinfo import ZoneInfo
from diagnostics.kyoto_g03_independent_partial import verify_partial
from diagnostics.kyoto_g03_all_races import parse
from diagnostics.kyoto_impl30_profile_resume import candidates
from diagnostics.jra_prior_form_offline import parse_horse_history
from diagnostics.kyoto_g04_all_horse_profiles import _metadata,_utc
from diagnostics.kyoto_semantic_data import digest,status,Interpretation
from diagnostics.kyoto_nov15_encrypted_evidence import decrypt_evidence
from diagnostics.kyoto_acquisition_context import observed_meeting_day,valid_meeting_day
from diagnostics.p2_historical_feature_matrix import FEATURES
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
REPO="papaneko-ai/kyoto-keiba-ai"
DAY="20261129"
PIN="8f21bd23e68968aa683171712a3deeb649a20d7f"
REFS=[
 (46205662799,15288175085,"pc","050d45af85ace7ea34c071fb9bf16d9bb176a1e1","43b70abc77543b28eeecfb67758b314db92dd123930e744783647afb6997954f"),
 (46218138450,15293191028,"pc","0f2f5d38ca020f7a2b7942abb2860515ce9f08a0","43639b09126e5b41dbd5dc570960d549719bc71c7324a48b87808e6fae0691b6"),
 (46220809699,15293907230,"auxiliary","7cab55225f7b9716561f692464318fa3eb2cf6e5","12eb4c2a700b4721d7bc19c333490b49d0c15003bdc8884208eed618f93e0282"),
 (46233921159,15299436164,"auxiliary","3cd78e1ae2cc43869c78a59186c4f41541c3828f","fd18ed9b3a9acbd37d5bff60336f484158b59b67d3664878eb870acacc742652")]
PROFILE_FIELDS=tuple(FEATURES[:8])
DATE_FIELDS=tuple(FEATURES[8:])
CURRENT_FIELDS=("current_jockey","assigned_weight_kg","sex","age_years","trainer","sire","dam","damsire")
ALL_FIELDS=tuple(FEATURES)+CURRENT_FIELDS
def sha(raw):return hashlib.sha256(raw).hexdigest()
def canonical(obj):return json.dumps(obj,ensure_ascii=False,sort_keys=True,separators=(",",":"),allow_nan=False).encode()
def gh(path,binary=False):
    raw=subprocess.check_output(["gh","api",f"repos/{REPO}/{path}"],stderr=subprocess.DEVNULL,timeout=45)
    return raw if binary else json.loads(raw)
def deny(*a,**kw):raise RuntimeError("source_network_forbidden")
def day_date(day):
    if not valid_meeting_day(day):raise ValueError("invalid_day")
    return date(int(day[:4]),int(day[4:6]),int(day[6:]))
def proof(ref,raw_sha,stamp):
    rid,aid,lane,head,archive_sha=ref
    if not re.fullmatch(r"[0-9a-f]{64}",raw_sha):raise ValueError("source_sha")
    _utc(stamp)
    return {"run_id":rid,"artifact_id":aid,"lane":lane,"source_head":head,"archive_sha256":archive_sha,"source_sha256":raw_sha,"captured_at_utc":_utc(stamp).isoformat()}
def observed(value,source):
    if value is None:raise ValueError("null_value_not_observed")
    return {"value":value,**status(Interpretation.VERIFIED_VALUE),"source":copy.deepcopy(source)}
def missing(reason="SOURCE_NOT_ESTABLISHED",source=None):
    return {"value":None,**status(Interpretation.UNKNOWN),"reason":reason,"source":copy.deepcopy(source)}
def eligible(source,day,start):
    stamp=_utc(source["captured_at_utc"])
    return observed_meeting_day(stamp)==day and stamp<_utc(start)
def date_values(dates,day):
    target=day_date(day);parsed={date.fromisoformat(x) for x in dates}
    if any(d>=target for d in parsed):raise ValueError("future_history_date")
    if not parsed:return {}
    return {"recent_90day_date_count":sum(0<(target-d).days<=90 for d in parsed),
            "last_observed_prior_race_days_ago":(target-max(parsed)).days}
def profile_values(parsed,day):
    """Existing P2 eight performance features, computed from prior finishes.
    Nonfinishes/transfers are not finishes. Empty/unknown is not zero form."""
    if parsed.get("invalid_rows") or parsed.get("profile_captured_before_cutoff") is not True:
        raise ValueError("profile_history_unverified")
    rows=parsed["prior_rows"];target=day_date(day)
    if any(date.fromisoformat(x["date"])>=target for x in rows):raise ValueError("future_history")
    if not rows:return {}
    recent=sorted(rows,key=lambda x:x["date"],reverse=True)[:3]
    for x in rows:
        n,rank=x["field_size"],x["finish_position"]
        if type(n) is not int or type(rank) is not int or not 2<=n or not 1<=rank<=n:raise ValueError("finish_identity")
        if x["surface"] not in ("芝","ダ","ダート","芝ダ","障") or type(x["distance_m"]) is not int or x["distance_m"]<=0:raise ValueError("history_course")
    return {"prior_valid_finishes":len(rows),"recent_three_mean_distance_m":mean(x["distance_m"] for x in recent),
            "recent_three_mean_finish_percentile":mean((x["field_size"]-x["finish_position"])/(x["field_size"]-1) for x in recent),
            "recent_three_wins":sum(x["finish_position"]==1 for x in recent),
            "recent_three_turf_count":sum(x["surface"]=="芝" for x in recent),
            "recent_three_dirt_count":sum(x["surface"] in ("ダ","ダート") for x in recent),
            "recent_three_mixed_turf_dirt_count":sum(x["surface"]=="芝ダ" for x in recent),
            "recent_three_jump_count":sum(x["surface"]=="障" for x in recent)}
def open_source(root,ref,day,key):
    rid,aid,lane,head,expected=ref
    run=gh(f"actions/runs/{rid}");a=gh(f"actions/artifacts/{aid}")
    assert run["id"]==rid and run["head_sha"]==head and run["head_branch"]=="main" and run["conclusion"]=="success"
    assert run["head_repository"]["full_name"]==REPO
    assert a["id"]==aid and a["workflow_run"]["id"]==rid and a["expired"] is False and a["digest"]=="sha256:"+expected
    assert a["name"]==f"kyoto-{lane}-{rid}-{day}"
    blob=gh(f"actions/artifacts/{aid}/zip",True)
    assert sha(blob)==expected and len(blob)==a["size_in_bytes"]
    cipher=root/(str(rid)+"-cipher");cipher.mkdir()
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        for n in ("manifest.json","originals.tar.gz.aesgcm"):
            names=[v for v in z.namelist() if Path(v).name==n];assert len(names)==1
            (cipher/n).write_bytes(z.read(names[0]))
    raw=root/str(rid);decrypt_evidence(cipher,raw,key_hex=key,repo=REPO,run_id=str(rid),day=day)
    return raw
def read_slot(root,ref,day):
    report=verify_partial(root,expected_day=day)
    g03=json.loads((root/"g03_receipt.json").read_text())
    errors=[];out={}
    try:profiles=candidates(root,day,ref[0],include_partial=True)
    except (ValueError,KeyError,OSError,TypeError) as exc:
        profiles={};errors.append({"stage":"PROFILE_INDEX","error_class":type(exc).__name__})
    for n in report["verified_race_numbers"]:
        try:
            item=g03["races"][str(n)];raw=(root/f"g03_official_racecard_{n:02d}.html").read_bytes()
            assert sha(raw)==item["original_sha256"]
            if item["state"]=="ORIGINAL_SAVED_PENDING_PARSE":
                item={**item,**parse(raw,day,n,item["source_url"],item["captured_at_utc"])}
            start=datetime.combine(day_date(day),datetime.strptime(item["start_time_jst"],"%H:%M").time(),ZoneInfo("Asia/Tokyo")).astimezone(timezone.utc).isoformat()
            src=proof(ref,sha(raw),item["captured_at_utc"])
            if not eligible(src,day,start):continue
            roster=tuple((h["number"],h["frame"],h["name"],h["profile_navigation"]) for h in item["runners"])
            identity=digest(roster)
            race={"race":n,"start_utc":start,"roster_digest":identity,"card":src,"horses":{}}
            for h in item["runners"]:
                number=h["number"];fields={}
                row={"number":number,"frame":h["frame"],"name":h["name"],"cancelled":h.get("cancelled") is True,
                    "fields":fields,"profile_state":"SOURCE_NOT_ESTABLISHED"}
                race["horses"][str(number)]=row
                for k in ("current_jockey","assigned_weight_kg"):
                    value=h.get(k)
                    if value is not None and (k!="current_jockey" or h.get("current_jockey_source_verified") is True):
                        fields[k]=observed(value,src)
                try:
                    for k,v in date_values(h.get("past_race_dates",[]),day).items():fields[k]=observed(v,src)
                except (ValueError,TypeError,KeyError,AttributeError) as exc:
                    errors.append({"race":n,"horse":number,"stage":"PRIOR_DATE_FIELD","error_class":type(exc).__name__})
                profile=profiles.get((n,number))
                if profile is None:continue
                try:
                    ps=proof(ref,profile["sha256"],profile["captured_at_utc"])
                    if not eligible(ps,day,start) or profile["name"]!=h["name"] or sha(profile["raw"])!=profile["sha256"]:continue
                    # Existing history parser verifies the actual profile heading;
                    # independent metadata can survive history parser failure.
                    from bs4 import BeautifulSoup
                    soup=BeautifulSoup(profile["raw"].decode("cp932",errors="replace"),"html.parser")
                    names=set()
                    for node in soup.select("span.txt"):
                        role=node.select_one("span.opt")
                        if role is None or role.get_text(" ",strip=True)!="競走馬情報":continue
                        node=BeautifulSoup(str(node),"html.parser")
                        for child in node.select("span.opt,span.name_en"):child.decompose()
                        names.add(node.get_text(" ",strip=True))
                    if names!={h["name"]}:continue
                    row["profile_state"]="ORIGINAL_IDENTITY_VERIFIED"
                    row["profile_source"]=ps
                except (ValueError,TypeError,KeyError,AttributeError,OSError):continue
                try:
                    metadata=_metadata(profile["raw"],h["name"])
                    for k in CURRENT_FIELDS[2:]:
                        if metadata.get(k) is not None:fields[k]=observed(metadata[k],ps)
                except (ValueError,KeyError,TypeError,AttributeError):pass
                try:
                    parsed=parse_horse_history(profile["raw"],source_url=profile["url"],fetched_at_utc=_utc(profile["captured_at_utc"]),
                        prediction_cutoff_utc=_utc(start),target_date=day_date(day),expected_horse_name=h["name"],allow_verified_no_history=True)
                    values=profile_values(parsed,day)
                    row["profile_state"]="PRIOR_FINISHES_VERIFIED" if values else "NO_VALID_FINISH_OBSERVED"
                    row["history_status"]=parsed["history_status"]
                    for k,v in values.items():fields[k]=observed(v,ps)
                except (ValueError,TypeError,KeyError,AttributeError,OSError):
                    row["profile_state"]="HISTORY_PARSE_UNESTABLISHED"
            out[str(n)]=race
        except (ValueError,KeyError,TypeError,AttributeError,OSError,AssertionError,IndexError) as exc:
            errors.append({"race":n,"stage":"RACECARD_REPLAY_UNESTABLISHED","error_class":type(exc).__name__})
    return {"ref":list(ref),"races":out,"errors":errors}
def combine_slots(slots,day):
    # Preserve each original observation; feature view selects latest
    # prestart values only for matching identity. Same-time contradictions
    # remain missing and separate, never overwritten by a later run ID.
    rows=[];conflicts=[]
    for n in range(1,13):
        versions=[s["races"][str(n)] for s in slots if str(n) in s["races"]]
        if not versions:continue
        keys={(v["roster_digest"],v["start_utc"]) for v in versions}
        if len(keys)!=1:
            conflicts.append({"race":n,"reason":"ROSTER_OR_START_CONFLICT","observations":len(versions)})
            continue
        latest=max(versions,key=lambda v:(_utc(v["card"]["captured_at_utc"]),v["card"]["run_id"]))
        for h,horse in sorted(latest["horses"].items(),key=lambda kv:int(kv[0])):
            obs=[v["horses"][h] for v in versions]
            fields={}
            for f in ALL_FIELDS:
                options=[o["fields"][f] for o in obs if f in o["fields"] and eligible(o["fields"][f]["source"],day,latest["start_utc"])]
                if not options:
                    fields[f]=missing();continue
                t=max(_utc(x["source"]["captured_at_utc"]) for x in options)
                tied=[x for x in options if _utc(x["source"]["captured_at_utc"])==t]
                if len({digest(x["value"]) for x in tied})!=1:
                    fields[f]={**missing("SAME_TIME_CONFLICT"),**status(Interpretation.CONFLICT)};continue
                fields[f]=copy.deepcopy(min(tied,key=lambda x:(x["source"]["run_id"],x["source"]["source_sha256"])))
            profile_obs=[o for o in obs if "profile_source" in o and eligible(o["profile_source"],day,latest["start_utc"])]
            p=max(profile_obs,key=lambda x:(_utc(x["profile_source"]["captured_at_utc"]),x["profile_source"]["run_id"])) if profile_obs else None
            if p and p["profile_state"] in ("NO_VALID_FINISH_OBSERVED","HISTORY_PARSE_UNESTABLISHED"):
                for f in PROFILE_FIELDS:
                    if fields[f]["value"] is None and fields[f].get("reason")!="SAME_TIME_CONFLICT":
                        fields[f]=missing(p["profile_state"],p["profile_source"])
            rows.append({"day":day,"race":n,"number":horse["number"],"frame":horse["frame"],"horse_name":horse["name"],
                "start_utc":latest["start_utc"],"racecard":latest["card"],"roster_digest":latest["roster_digest"],
                "cancelled_at_selected_card":horse["cancelled"],"profile_state":p["profile_state"] if p else "SOURCE_NOT_ESTABLISHED",
                "fields":fields})
    return {"schema":"kyoto_p2_actual_prestart_features.v1","day":day,"scope":"RETROSPECTIVE_PRESTART_RESEARCH_ONLY",
        "rows":rows,"roster_conflicts":conflicts,"source_observations":copy.deepcopy(slots),
        "actual_prediction_freeze_proved":False,"outcomes_included":False,"production_model_eligible":False}
def summary(data):
    rows=data["rows"]
    if len({(r["race"],r["number"]) for r in rows})!=len(rows):raise ValueError("duplicate_runner")
    for row in rows:
        if not eligible(row["racecard"],data["day"],row["start_utc"]):raise ValueError("late_racecard")
        for f in row["fields"].values():
            if f["value"] is not None and not eligible(f["source"],data["day"],row["start_utc"]):raise ValueError("late_feature")
    return {"schema":"kyoto_p2_actual_prestart_feature_summary.v1","day":data["day"],"races":len({r["race"] for r in rows}),
        "runners":len(rows),"feature_fields":len(ALL_FIELDS),"numeric_or_categorical_values":sum(v["value"] is not None for r in rows for v in r["fields"].values()),
        "possible_cells":len(rows)*len(ALL_FIELDS),"feature_availability":{k:sum(r["fields"][k]["value"] is not None for r in rows) for k in ALL_FIELDS},
        "profile_states":{k:sum(r["profile_state"]==k for r in rows) for k in sorted({r["profile_state"] for r in rows})},
        "roster_conflicts":data["roster_conflicts"],"source_archive_count":len(data["source_observations"]),
        "outcomes_included":False,"source_http_requests":0,"model_training_performed":False,"new_fixed_item_credit":0}
def seal_dataset(data,out,key,run_id):
    # Dedicated research artifact namespace, not a fake original archive.
    raw=canonical(data);nonce=os.urandom(12);aad=f"{REPO}|P2_DERIVED|{data['day']}|{run_id}".encode()
    box=AESGCM(bytes.fromhex(key));cipher=box.encrypt(nonce,raw,aad)
    assert box.decrypt(nonce,cipher,aad)==raw
    out.mkdir(exist_ok=False)
    (out/"feature_dataset.json.aesgcm").write_bytes(cipher)
    manifest={"schema":"kyoto_p2_derived_aesgcm.v1","repository":REPO,"day":data["day"],"run_id":str(run_id),
              "aad":aad.decode(),"nonce_hex":nonce.hex(),"ciphertext_sha256":sha(cipher),"dataset_sha256":sha(raw),
              "plaintext_uploaded":False,"source_scope":"RETROSPECTIVE_PRESTART_RESEARCH_ONLY"}
    (out/"manifest.json").write_bytes(canonical(manifest)+b"\n")
    return manifest
# Resume exact prior derived work rather than repeating three authenticated
# original replays. This receipt is scoped to the single historical day.
PRIOR_RUN=46564141231
PRIOR_HEAD="ec129b09a9f3b8d21da6bebc53f1dba6e5de8434"
PRIOR_ARTIFACT=15447342688
PRIOR_ZIP_SHA="a824d4cfb83c6dc08666cc62c6513b4c997ae20086d15c70e474501fa7441a96"
PRIOR_DATA_SHA="ca6662233a9dae41baab64b80860a5668e9e2c5f740d00f3fbe676b8491f29f3"
def resume_prior(key):
    run=gh(f"actions/runs/{PRIOR_RUN}");a=gh(f"actions/artifacts/{PRIOR_ARTIFACT}")
    assert run["head_sha"]==PRIOR_HEAD and run["conclusion"]=="success" and run["status"]=="completed"
    assert run["head_repository"]["full_name"]==REPO
    assert a["workflow_run"]["id"]==PRIOR_RUN and a["digest"]=="sha256:"+PRIOR_ZIP_SHA and a["expired"] is False
    blob=gh(f"actions/artifacts/{PRIOR_ARTIFACT}/zip",True)
    assert sha(blob)==PRIOR_ZIP_SHA and len(blob)==a["size_in_bytes"]
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        def read(name):
            names=[x for x in z.namelist() if Path(x).name==name];assert len(names)==1
            return z.read(names[0])
        m=json.loads(read("manifest.json"));cipher=read("feature_dataset.json.aesgcm")
        report=json.loads(read("summary.json"))
    aad=f"{REPO}|P2_DERIVED|{DAY}|{PRIOR_RUN}".encode()
    assert m["schema"]=="kyoto_p2_derived_aesgcm.v1" and m["aad"]==aad.decode() and m["dataset_sha256"]==PRIOR_DATA_SHA
    assert sha(cipher)==m["ciphertext_sha256"]==report["ciphertext_sha256"]
    plain=AESGCM(bytes.fromhex(key)).decrypt(bytes.fromhex(m["nonce_hex"]),cipher,aad)
    assert sha(plain)==PRIOR_DATA_SHA==report["dataset_sha256"]
    previous=json.loads(plain)
    slots=previous["source_observations"]
    assert [s["ref"] for s in slots]==[list(ref) for ref in REFS[:3]]
    assert previous["rows"]==combine_slots(slots,DAY)["rows"]
    check=summary(previous)
    assert check["runners"]==151 and check["races"]==12 and check["numeric_or_categorical_values"]==2446
    assert previous["archive_errors"]==[{"run_id":46233921159,"artifact_id":15299436164,"error_class":"AssertionError"}]
    return slots,previous["rows"]

def main():
    assert os.environ["GITHUB_REPOSITORY"]==REPO
    assert subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip()==PIN
    socket.socket.connect=deny;socket.create_connection=deny
    key=os.environ["ARCHIVE_KEY"];errors=[]
    slots,prior_rows=resume_prior(key)
    with tempfile.TemporaryDirectory() as d:
        root=Path(d)
        for ref in REFS[3:]:
            try:
                raw=open_source(root,ref,DAY,key);slot=read_slot(raw,ref,DAY);slots.append(slot)
                print("P2_ARCHIVE_SCOPE",ref[0],len(slot["races"]),flush=True)
            except (ValueError,KeyError,TypeError,OSError,AssertionError,subprocess.SubprocessError) as exc:
                errors.append({"run_id":ref[0],"artifact_id":ref[1],"error_class":type(exc).__name__})
                print("P2_ARCHIVE_UNAVAILABLE",ref[0],type(exc).__name__,flush=True)
        data=combine_slots(slots,DAY);data["archive_errors"]=errors
        report=summary(data);report["archive_errors"]=errors
        assert len(slots)==4 and not errors,errors
        # Preserve every previous row and valid cell unless its identity or
        # timestamp has a demonstrated conflict; no silent regression.
        by={(x["race"],x["number"]):x for x in data["rows"]}
        assert len(by)==len(prior_rows)
        for old in prior_rows:
            new=by[(old["race"],old["number"])]
            assert new["roster_digest"]==old["roster_digest"]
            for name,value in old["fields"].items():
                if value["value"] is not None:
                    assert new["fields"][name]["value"] is not None or new["fields"][name].get("reason")=="SAME_TIME_CONFLICT"
        report["reused_derived_source_archives"]=3
        report["newly_reopened_source_archives"]=1
        report["prior_derived_artifact_id"]=PRIOR_ARTIFACT
        report["prior_derived_zip_sha256"]=PRIOR_ZIP_SHA
        report["prior_derived_data_sha256"]=PRIOR_DATA_SHA
        assert report["runners"]>0 and report["feature_availability"]["prior_valid_finishes"]>0
        assert combine_slots(list(reversed(slots)),DAY)["rows"]==data["rows"]
        out=Path(os.environ["GITHUB_WORKSPACE"])/"p2-actual-feature-output"
        manifest=seal_dataset(data,out,key,os.environ["GITHUB_RUN_ID"])
        report.update(dataset_sha256=manifest["dataset_sha256"],ciphertext_sha256=manifest["ciphertext_sha256"],roundtrip_verified=True)
        (out/"summary.json").write_bytes(canonical(report)+b"\n")
        print("P2_ACTUAL_FEATURES "+json.dumps(report,sort_keys=True,ensure_ascii=False),flush=True)
if __name__=="__main__":main()
