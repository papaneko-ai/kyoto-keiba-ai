"""Validate repaired current-condition extraction on the exact authenticated cards.
Reuses the preceding failure diagnosis archive; no source HTTP or production writes.
"""
import collections,hashlib,io,json,os,subprocess,sys,tempfile,zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch
import importlib.util

DAY=os.environ["KYOTO_TARGET_DAY"]
ROOT=Path(os.environ["GITHUB_WORKSPACE"])
REPO=os.environ["GITHUB_REPOSITORY"]
sys.path.insert(0,str(ROOT/"trusted-reader"))
sys.path.insert(0,str(ROOT/"diagnostics"))
from kyoto_semantic_weight_replay import get_archive
from diagnostics.kyoto_g05_conditions import _race_fields as old_fields
from diagnostics.kyoto_g03_independent_partial import verify_partial
from diagnostics.kyoto_g03_to_g06_input_adapter import records_from_g03
from bs4 import BeautifulSoup
spec=importlib.util.spec_from_file_location("candidate_g05",ROOT/"candidate/diagnostics/kyoto_g05_conditions.py")
new=importlib.util.module_from_spec(spec);spec.loader.exec_module(new)
F=("weather","turf_going","dirt_going")
A={"20261128":(15302914824,"4b8c26f4a54fb32a4b68efdfbd2b69572f2569bee2ed9bd0d6f8f63435844d0d"),
   "20261129":(15303529905,"b67be78bb0c7e22d25563e9814a7c1684d0c6252672037eefef08354dc8f39af")}
def sha(b):return hashlib.sha256(b).hexdigest()
def canon(v):return json.dumps(v,sort_keys=True,ensure_ascii=False,separators=(",",":"),allow_nan=False).encode()
def gh(path):return subprocess.check_output(["gh","api",f"repos/{REPO}/{path}"],timeout=35,stderr=subprocess.DEVNULL)
def prior():
    aid,digest=A[DAY]
    meta=json.loads(gh(f"actions/artifacts/{aid}"));raw=gh(f"actions/artifacts/{aid}/zip")
    assert meta["id"]==aid and meta["workflow_run"]["id"]==46245886091 and meta["expired"] is False
    assert meta["size_in_bytes"]==len(raw) and meta["digest"]=="sha256:"+digest and sha(raw)==digest
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        names=[n for n in z.namelist() if Path(n).name=="source_diagnosis.json"]
        assert len(names)==1
        return json.loads(z.read(names[0]))
def deny(*a,**kw):raise RuntimeError("source_network_forbidden")
def independent_labels(raw):
    # Independent positive evidence from the actual PC list item role/class
    # and direct caption/value nodes, using the observed DOM shape.
    for enc in ("utf-8-sig","cp932"):
        try:s=raw.decode(enc);break
        except UnicodeError:continue
    else:return {}
    soup=BeautifulSoup(s,"html.parser")
    found={}
    for field,cls,label,values in (("weather","weather","天候",{"晴","曇","雨","小雨","雪","小雪"}),
        ("turf_going","turf","芝",{"良","稍重","重","不良"}),
        ("dirt_going","durt","ダート",{"良","稍重","重","不良"})):
        matches=[]
        for li in soup.select("div.cell.baba > ul > li."+cls):
            # Independent oracle: direct caption of a table, enclosing race
            # header and exact current condition roles. Exclude any horse row.
            if li.find_parent(class_="record_unit") or li.find_parent("tr"):continue
            if any(set(p.get("class",[]))&{"past","past_race","past-performance"} for p in li.parents):continue
            table=li.find_parent("table")
            if table is not None:
                cap=li.find_parent("caption")
                header=li.find_parent(class_="race_header")
                if cap is None or cap.parent is not table or header is None or header.find_parent("caption") is not cap:continue
                if table.find_parent("table") is not None:continue
            c=li.select(":scope > span.inner > span.cap");v=li.select(":scope > span.inner > span.txt")
            if len(c)==len(v)==1 and c[0].get_text(strip=True)==label:
                value=v[0].get_text(strip=True)
                if value in values:matches.append(value)
                else:matches.append(None)
        if matches and len(set(matches))==1 and matches[0] is not None:found[field]=matches[0]
    return found
def one(src):
    out={"run_id":src["run_id"],"lane":src["lane"],"artifact_id":src["artifact_id"],"cards":[]}
    try:
        with tempfile.TemporaryDirectory(prefix="track_archive_replay_") as td:
            raw,digest=get_archive(DAY,src["run_id"],src["lane"],src["artifact_id"],Path(td),os.environ["ARCHIVE_KEY"],limit=35)
            assert digest==src["archive_sha256"]
            out["archive_sha256"]=digest
            try:
                verified=set(verify_partial(raw,expected_day=DAY)["verified_race_numbers"])
                records=records_from_g03(raw,day=DAY,skip_invalid_races=True)
            except Exception:
                verified=set();records={}
            for old in src["cards"]:
                if not old["card_present"]:continue
                n=old["race"];data=(raw/f"g03_official_racecard_{n:02d}.html").read_bytes()
                assert sha(data)==old["card_sha256"]
                # Diagnose shared parser/oracle exclusions from full ancestry,
                # never treating an arbitrary table ancestor as historical.
                parsed=None
                for enc in ("utf-8-sig","cp932"):
                    try: parsed=BeautifulSoup(data.decode(enc),"html.parser");break
                    except UnicodeError:continue
                observed=[]
                if parsed is not None:
                    for item in parsed.select(".cell.baba > ul > li"):
                        cap=item.select("span.cap");val=item.select("span.txt")
                        if len(cap)!=1 or len(val)!=1:continue
                        label=cap[0].get_text(strip=True);value=val[0].get_text(strip=True)
                        if label not in ("天候","芝","ダート","ダ"):continue
                        if value not in ("晴","曇","雨","小雨","雪","小雪","良","稍重","重","不良"):continue
                        chain=[{"tag":p.name,"classes":list(p.get("class",[])),"id":p.get("id","")} for p in item.parents if p.name not in ("[document]","html","body")]
                        observed.append({"label":label,"value":value,"ancestor_path":chain,
                                         "any_table":item.find_parent("table") is not None,
                                         "historical":any(set(p.get("class",[]))&{"record_unit","past","past_race","past-performance"} for p in item.parents)})
                if observed:out.setdefault("condition_ancestry",[]).append({"race":n,"card_sha256":sha(data),"observed":observed})
                before=old_fields(data);after=new._race_fields(data);expected=independent_labels(data)
                assert sorted(f for f in F if before.get(f) is not None)==sorted(old.get("parsed_fields",[]))
                matched=all(after.get(f)==v for f,v in expected.items())
                no_loss=all(v is None or after.get(f)==v for f,v in before.items())
                card={"race":n,"sha256":sha(data),"verified_prestart":n in verified and records.get(n) is not None,
                      "before_fields":[f for f in F if before.get(f) is not None],
                      "after_fields":[f for f in F if after.get(f) is not None],
                      "independent_fields":list(expected),"independent_match":matched,"no_prior_loss":no_loss}
                if records.get(n) is not None:card["verified_start_utc"]=records[n]["verified_start_utc"]
                # Persist only a digest per actual field, not a value or HTML.
                card["field_digests"]={f:sha(canon(v)) for f,v in after.items() if v is not None}
                out["cards"].append(card)
    except Exception as e:out["error_class"]=type(e).__name__
    return out
def main():
    p=prior()
    targets=[s for s in p["sources"] if s.get("authenticated") is True and s["lane"]!="sp" and any(v.get("card_present") for v in s["cards"])]
    # Do not reopen failed archives here; preserve their separate diagnostics.
    with patch("socket.socket.connect",side_effect=deny),patch("socket.create_connection",side_effect=deny),ThreadPoolExecutor(max_workers=4) as pool:
        sources=list(pool.map(one,targets))
    cards=[c for s in sources for c in s["cards"]]
    valid=[c for c in cards if c["verified_prestart"]]
    # For the still missing odds, retain exact previous original / receipt states.
    # This is a diagnosis, not a new claim of actual acquisition.
    gaps=[]
    for row in p["repair_rows"]:
        if row["family"] not in ("quinella","bracket_quinella","paired_market_same_slot"):continue
        obs=[]
        for x in row["source_attempts"]:
            for o in x.get("observations",[]):
                obs.append({"run_id":x["run_id"],"lane":x["lane"],"family":x["family"],"channel":o.get("channel"),
                            "state":o.get("state"),"receipt_bound":o.get("original_receipt_bound"),
                            "original_present":o.get("original_present"),"step_count":o.get("step_count"),
                            "seconds_to_start":o.get("seconds_to_verified_start")})
            if x["lane"]=="sp" and "original_present" in x:
                obs.append({"run_id":x["run_id"],"lane":"sp","family":x["family"],"state":x.get("state"),"original_present":x["original_present"]})
        gaps.append({"race":row["race"],"family":row["family"],"observations":obs,
                     "saved_original_present":any(o.get("original_present") for o in obs),
                     "observed_states":dict(collections.Counter(str(o.get("state")) for o in obs))})
    summary={"day":DAY,"source_diagnosis_artifact":A[DAY][0],"sources_targeted":len(targets),"sources_reopened":sum("error_class" not in s for s in sources),
             "cards_replayed":len(cards),"before_cards":sum(bool(c["before_fields"]) for c in cards),
             "after_cards":sum(bool(c["after_fields"]) for c in cards),
             "verified_prestart_cards":len(valid),
             "before_prestart_cards":sum(bool(c["before_fields"]) for c in valid),
             "after_prestart_cards":sum(bool(c["after_fields"]) for c in valid),
             "direct_prestart_race_coverage":{f:len({c["race"] for c in valid if f in c["after_fields"]}) for f in F},
             "direct_prestart_observations":{f:sum(f in c["after_fields"] for c in valid) for f in F},
             "independent_expected_fields":sum(len(c["independent_fields"]) for c in cards),
             "independent_prestart_expected_fields":sum(len(c["independent_fields"]) for c in valid),
             "independent_field_matches":all(c["independent_match"] for c in cards),
             "prior_fields_retained":all(c["no_prior_loss"] for c in cards),
             "odds_gaps_with_saved_original":sum(g["saved_original_present"] for g in gaps),
             "odds_gap_cells":len(gaps),
             "odds_receipt_states":dict(collections.Counter(k for g in gaps for k in g["observed_states"])),
             "previous_archive_errors":[{"run_id":s["run_id"],"lane":s["lane"],"error_class":s.get("error_class")} for s in p["sources"] if s.get("authenticated") is not True],
             "new_source_http_requests":0,"new_acquisition_certified":False,"production_write":False}
    out=ROOT/"track-proof";out.mkdir()
    (out/"summary.json").write_bytes(canon(summary))
    (out/"details.json").write_bytes(canon({"summary":summary,"sources":sources,"odds_gaps":gaps}))
    groups={}
    for source in sources:
        for row in source.get("condition_ancestry",[]):
            for o in row["observed"]:
                key=sha(canon({"label":o["label"],"ancestor_path":o["ancestor_path"],"any_table":o["any_table"],"historical":o["historical"]}))
                entry=groups.setdefault(key,{"label":o["label"],"ancestor_path":o["ancestor_path"],"any_table":o["any_table"],"historical":o["historical"],"occurrences":0,"example":{"race":row["race"],"card_sha256":row["card_sha256"],"source":source["run_id"]}})
                entry["occurrences"]+=1
    print("CURRENT_CONDITION_FULL_ANCESTRY",json.dumps(list(groups.values()),ensure_ascii=False,sort_keys=True))
    print("TRACK_REPAIR_ACTUAL_ORIGINALS",json.dumps(summary,sort_keys=True))
    print("ODDS_GAP_DIAGNOSIS",json.dumps([{"race":g["race"],"family":g["family"],"original_present":g["saved_original_present"],"states":g["observed_states"]} for g in gaps],sort_keys=True))
    assert len(cards)==sum(sum(v.get("card_present") is True for v in s["cards"]) for s in targets)
    assert summary["sources_targeted"]==summary["sources_reopened"]
    assert summary["independent_field_matches"] and summary["prior_fields_retained"]
    assert summary["independent_expected_fields"]>0
    assert summary["after_cards"]>summary["before_cards"]
    if summary["independent_prestart_expected_fields"]>0:
        assert summary["after_prestart_cards"]>summary["before_prestart_cards"]
    else:
        print("PRESTART_POSITIVE_EVIDENCE_NOT_ESTABLISHED; physical extraction is not prestart credit")
if __name__=="__main__":main()
