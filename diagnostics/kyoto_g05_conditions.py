"""G05: source-bound pre-race ground, weather, body mass and workout evidence.

Observe only already saved G03 official originals. No new network, no assumed
publication. A lack of workout provenance is UNKNOWN, not zero workouts.
Every value includes original SHA/UTC and a missingness state. A racecard's
capture timestamp is distinct from the publication time (usually unproven).
"""
from __future__ import annotations
import hashlib,json,re,unicodedata
from datetime import datetime,timezone,timedelta
from pathlib import Path
from bs4 import BeautifulSoup
from diagnostics.kyoto_g03_proof_verify import verify as verify_g03
from diagnostics.kyoto_g04_all_horse_profiles import _utc

class G05Rejected(ValueError):pass
FIELDS=("weather","turf_going","dirt_going","horse_body_weight_kg",
        "horse_body_weight_change_kg","workout")
MISSING="NOT_OBSERVED_IN_ARCHIVED_OFFICIAL_SOURCE"
_DAY=re.compile(r"20[0-9]{6}\Z")
_MASS=re.compile(r"^([3-6][0-9]{2})\s*(?:kg)?\s*(?:[（(]\s*(?:([+-]?[0-9]{1,2})|初出走)\s*[）)])?$")
_WX=re.compile(r"天候\s*[:：]?\s*(晴|曇|雨|小雨|雪|小雪)(?![ぁ-んァ-ン一-龥])")
_GOING=re.compile(r"(芝|ダート|ダ)\s*(?:馬場|コース)?\s*[:：]\s*(良|稍重|重|不良)(?![ぁ-んァ-ン一-龥])")
_WORKOUT_SOURCE="SOURCE_NOT_INDEPENDENTLY_OBSERVED"

def _ev(value,reason,sha,captured,filename,*,published=None):
    return {"value":value,"state":"OBSERVED" if value is not None else "MISSING",
            "missing_reason":None if value is not None else reason,
            "source_sha256":sha,"captured_at_utc":captured,
            "source_original":filename,
            "official_publication_at_utc":published,
            "publication_time_independently_verified":published is not None}

_CONDITION_LABELS={"天候":"weather","芝":"turf_going","芝馬場":"turf_going","芝コース":"turf_going",
                   "ダート":"dirt_going","ダ":"dirt_going","ダート馬場":"dirt_going","ダートコース":"dirt_going"}
_CONDITION_VALUES={"weather":{"晴","曇","雨","小雨","雪","小雪"},
                   "turf_going":{"良","稍重","重","不良"},
                   "dirt_going":{"良","稍重","重","不良"}}

def _race_fields(raw):
    """Read current labeled condition cells, not historical race text.

    PC uses a list of independent caption/value nodes inside the current
    condition block. SP/older markup can express the same fields in a
    dedicated text block. Multiple conflicting or malformed claims for one
    field do not prevent valid evidence for any other field.
    The caller independently verifies race identity and capture time.
    """
    extracted={f:None for f in _CONDITION_VALUES}
    for encoding in ("utf-8-sig","cp932"):
        try:decoded=raw.decode(encoding,errors="strict");break
        except UnicodeError:continue
    else:return extracted
    soup=BeautifulSoup(decoded,"html.parser")
    def current(node):
        # Scope by semantic role, not the mere presence of a table.
        # The authenticated PC race header is a direct table caption;
        # horse/previous-race rows are not current conditions.
        ancestry=[node,*node.parents]
        for p in ancestry:
            if getattr(p,"name",None) in ("td","th","tr","tbody","thead","tfoot","script","style"):return False
            classes=set(p.get("class",[]))
            if classes&{"record_unit","past","past_race","past-performance"}:return False
        tables=[p for p in ancestry if getattr(p,"name",None)=="table"]
        if not tables:return True
        if len(tables)!=1:return False
        captions=[p for p in ancestry if getattr(p,"name",None)=="caption"]
        if len(captions)!=1 or captions[0].parent is not tables[0]:return False
        return any("race_header" in p.get("class",[]) for p in ancestry[:ancestry.index(captions[0])])
    structured={f:set() for f in extracted}
    bad=set();handled=set()
    # The observed official DOM: current condition block, list item, caption
    # and value siblings. Resolve by the caption, not CSS spelling, colon,
    # order, or presence of another field.
    for block in soup.select(".cell.baba, .track-condition, .race-condition, #baba, #raceCondition, #raceTitle .kyosoJoken"):
        if not current(block):continue
        for item in block.select("li"):
            if not current(item):continue
            caps=item.select("span.cap");vals=item.select("span.txt")
            labels=[_CONDITION_LABELS.get(re.sub(r"[\s:：]+","",c.get_text(" ",strip=True))) for c in caps]
            fields={f for f in labels if f is not None}
            if not fields:continue
            handled.update(fields)
            if len(caps)!=1 or len(fields)!=1 or len(vals)!=1 or caps[0].parent is not vals[0].parent:
                bad.update(fields);continue
            f=next(iter(fields));v=vals[0].get_text(" ",strip=True)
            if v in _CONDITION_VALUES[f]:structured[f].add(v)
            else:bad.add(f)
    # Backward-compatible current text sources, excluding the structured
    # blocks (which have already been interpreted independently).
    sections=soup.select(".weather, .tenkou, .track-condition, .baba, .race-condition, #weather, #baba, #raceCondition, #raceTitle .kyosoJoken")
    strings=[x.get_text(" ",strip=True) for x in sections if current(x)
             and x.get_text(" ",strip=True) and x.select_one(".record_unit, table") is None
             and not x.select_one("span.cap, span.txt")
             and not any(p.select_one("span.cap, span.txt") is not None for p in x.parents
                         if getattr(p,"name",None) and p.name not in ("html","body","[document]")
                         and set(p.get("class",[]))&{"baba","track-condition","race-condition"})]
    text_values={"weather":set(),"turf_going":set(),"dirt_going":set()}
    for chunk in strings:
        text_values["weather"].update(m.group(1) for m in _WX.finditer(chunk))
        for m in _GOING.finditer(chunk):text_values["turf_going" if m.group(1)=="芝" else "dirt_going"].add(m.group(2))
    for f in extracted:
        values=structured[f]|text_values[f]
        if f not in bad and len(values)==1 and (f not in handled or structured[f]):
            extracted[f]=next(iter(values))
    return extracted

def parse_current_weight(text):
    """Parse only a scoped current-weight field. Preserve printed mass when
    the *transition* is explicitly unavailable; do not infer a delta."""
    if not isinstance(text,str):return None,None
    text=unicodedata.normalize("NFKC",text).replace("−","-").strip()
    match=_MASS.fullmatch(text)
    if match:return int(match[1]),int(match[2]) if match[2] is not None else None
    missing_delta=re.fullmatch(r"([3-6][0-9]{2})\s*(?:kg)?\s*\(\s*(?:未発表|不明)\s*\)",text)
    if missing_delta:return int(missing_delta[1]),None
    return None,None

def first_start_weight(text):
    """Only an explicit initial-start label is a non-applicable transition."""
    if not isinstance(text,str):return False
    text=unicodedata.normalize("NFKC",text).replace("−","-").strip()
    return bool(_MASS.fullmatch(text) and re.search(r"\(\s*初出走\s*\)$",text))

def _body_weights(raw,expected_numbers,*,expected_cancelled=(),first_starts=None):
    soup=BeautifulSoup(raw.decode("cp932",errors="replace"),"html.parser")
    tables=[t for t in soup.select("table") if
            all(t.select_one("th."+key) for key in ("horse","num","waku"))]
    if len(tables)!=1:raise G05Rejected("unverified_racecard_table")
    table=tables[0]
    headings=[th.get_text(" ",strip=True) for th in table.select("tr")[0].find_all("th",recursive=False)]
    indices=[i for i,value in enumerate(headings) if "馬体重" in value]
    horse_heading=table.select_one("th.horse")
    composite_weight=horse_heading is not None and "馬体重" in horse_heading.get_text(" ",strip=True)
    result={};markers={}
    cancelled=set(expected_cancelled)
    expected=list(expected_numbers)
    if not cancelled.issubset(expected):raise G05Rejected("cancelled_weight_identity_mismatch")
    ordinal=0;numeric=0
    for tr in table.select("tr"):
        number=tr.select_one("td.num")
        horse=tr.select_one("td.horse")
        if number is None and horse is None:continue
        if number is None or horse is None:raise G05Rejected("incomplete_weight_roster_row")
        ordinal+=1
        label=number.get_text(" ",strip=True)
        if label.isascii() and label.isdigit():
            num=int(label);numeric+=1
            if num in cancelled or (cancelled and num!=ordinal):
                raise G05Rejected("cancelled_weight_position_mismatch")
        elif (ordinal in cancelled and label in ("取消","出走取消","除外","競走除外")
              and number.select_one("span.cap") is not None
              and number.select_one("span.cap").get_text(strip=True)==label):
            # G03 independently reparsed this exact ordered cancelled row.
            # A cancelled horse is registered, but no unprinted mass is inferred.
            if ordinal in result:raise G05Rejected("duplicate_weight_row")
            result[ordinal]=(None,None)
            continue
        else:raise G05Rejected("unverified_weight_number")
        value=None;change=None
        cells=tr.find_all("td",recursive=False)
        direct=tr.select("td.bodyweight, td.body-weight, td.batai, td.horse-weight")
        # The current card puts today's mass in a dedicated child of the
        # horse-name cell. Never use the rest of the composite cell, odds,
        # previous-race cells, or jockey assigned weight as today's mass.
        nested=horse.select(":scope > div.result_line > div.cell.weight") if composite_weight else []
        candidates=direct+nested
        candidate=candidates[0] if len(candidates)==1 else None
        if not candidates and len(indices)==1 and len(cells)==len(headings) and cells[indices[0]] is not horse:
            candidate=cells[indices[0]]
        # Multiple candidate nodes are ambiguous; keep this horse missing
        # instead of silently choosing one or erasing other horses.
        if candidate is not None:
            text=candidate.get_text(" ",strip=True)
            value,change=parse_current_weight(text)
            if value is not None and first_start_weight(text):markers[num]=value
        if num in result:raise G05Rejected("duplicate_weight_row")
        result[num]=(value,change)
    if set(result)!=set(expected) or (cancelled and (ordinal!=len(expected) or numeric<2)):
        raise G05Rejected("body_weight_roster_mismatch")
    if first_starts is not None:first_starts.update(markers)
    return result

def compile_saved(root,*,day,expected_cutoff_utc=None,allow_partial=False):
    root=Path(root)
    if type(day) is not str or not _DAY.fullmatch(day):
        raise G05Rejected("day_invalid")
    if root.is_symlink() or not root.is_dir():
        raise G05Rejected("source_root_invalid")
    if allow_partial:
        from diagnostics.kyoto_g03_independent_partial import verify_partial
        proof=verify_partial(root,expected_day=day)
        selected=proof["verified_race_numbers"]
        if not selected:raise G05Rejected("no_independently_verified_races")
    else:
        proof=verify_g03(root,expected_day=day)
        if proof["races_verified"]!=12:raise G05Rejected("not_all_12r_proven")
        selected=list(range(1,13))
    receipt=json.loads((root/"g03_receipt.json").read_text(encoding="utf8"))
    if (root/"g05_receipt.json").exists():raise G05Rejected("g05_receipt_already_exists")
    results={};verified_values=0;body_weight_errors={}
    for race in selected:
        info=receipt["races"][str(race)]
        path=root/f"g03_official_racecard_{race:02d}.html"
        raw=path.read_bytes()
        sha=hashlib.sha256(raw).hexdigest()
        if sha!=info["original_sha256"]:raise G05Rejected("g05_original_sha_conflict")
        captured=_utc(info["captured_at_utc"])
        start=datetime.fromisoformat(
            f"{day[:4]}-{day[4:6]}-{day[6:]}T{info['start_time_jst']}:00+09:00").astimezone(timezone.utc)
        if expected_cutoff_utc is not None and captured>_utc(expected_cutoff_utc):
            raise G05Rejected("source_after_requested_cutoff")
        if captured>=start:raise G05Rejected("post_start_source_cannot_be_promoted")
        values=_race_fields(raw)
        cancelled={x["number"] for x in info["runners"] if x.get("cancelled") is True}
        try:
            horses=_body_weights(raw,[x["number"] for x in info["runners"]],expected_cancelled=cancelled)
        except G05Rejected as exc:
            # An unrecognized weight layout cannot erase independently verified
            # track fields or the other races. No rejected row receives credit.
            body_weight_errors[str(race)]=str(exc)
            horses={x["number"]:(None,None) for x in info["runners"]}
        basename=path.name
        track={}
        for field in ("weather","turf_going","dirt_going"):
            value=values.get(field)
            track[field]=_ev(value,MISSING,sha,captured.isoformat(),basename)
            verified_values+=value is not None
        mass={}
        for horse in info["runners"]:
            number=horse["number"]
            val,delta=horses[number]
            weight_reason=("WEIGHT_LAYOUT_REJECTED" if str(race) in body_weight_errors else
                           "CANCELLED_RUNNER_WEIGHT_NOT_OBSERVED" if number in cancelled else MISSING)
            mass[str(number)]={
                "horse_name":horse["name"],"horse_number":number,
                "body_weight_kg":_ev(val,weight_reason,sha,captured.isoformat(),basename),
                "body_weight_change_kg":_ev(delta,weight_reason,sha,captured.isoformat(),basename),
                "workout":_ev(None,_WORKOUT_SOURCE,sha,captured.isoformat(),basename)}
            verified_values+=sum(v is not None for v in (val,delta))
        results[str(race)]={"race":race,"start_utc":start.isoformat(),
                            "original_sha256":sha,"observed_source_url":info["source_url"],
                            "track":track,"horses":mass}
    report={"schema":"kyoto_g05_source_evidence.v1","day":day,
            "g03_races_verified":len(selected),"selected_races":selected,
            "partial_g03_source":len(selected)!=12,"races":results,"observed_field_values":verified_values,
            "weather_going_bodyweight_path_prepared":True,
            "workout_external_source_discovered":False,
            "workout_status":"SOURCE_NOT_INDEPENDENTLY_OBSERVED",
            "unverified_publication_timestamps":True,
            "empty_is_not_zero":True,
            "future_jra_capture_claimed":False,"prediction_ready":False,
            "pre_event_source_contract_testable":True,
            "full_twelve_race_data_verified":len(selected)==12 and not body_weight_errors}
    if body_weight_errors:report["body_weight_extraction_errors"]=body_weight_errors
    (root/"g05_receipt.json").write_text(
        json.dumps(report,ensure_ascii=False,sort_keys=True,indent=2)+"\n",
        encoding="utf8")
    return report
