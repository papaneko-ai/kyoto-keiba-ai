"""G03 official saved-original Kyoto 1-12R roster audit. Never guesses links."""
from __future__ import annotations
from diagnostics.kyoto_acquisition_context import valid_meeting_day,official_hosts
import hashlib, json, re, os, tempfile, copy
from datetime import datetime
from pathlib import Path
from bs4 import BeautifulSoup
from urllib.parse import urljoin, urlsplit, parse_qs
from diagnostics.jra_official_link_repair import observed_links

class G03Error(ValueError): pass
CoverageRejected=G03Error

def links(original, parent, day, *, rejections=None):
    """Only navigate real observed PC Kyoto racecard CNAMEs; never infer a checksum.

    JRA's race-selector anchors may have empty labels. Use its actual observed
    2026/11/07 PC navigation token structure, rather than anchor text.
    """
    if not valid_meeting_day(day): raise G03Error("invalid_day")
    parent_parts=urlsplit(parent)
    allowed_hosts=official_hosts("PC")
    if parent_parts.scheme!="https" or parent_parts.hostname not in allowed_hosts or parent_parts.path!="/JRADB/accessD.html" or parent_parts.port is not None or parent_parts.username or parent_parts.password or parent_parts.fragment:
        raise G03Error("untrusted_meeting")
    soup=BeautifulSoup(original.decode("cp932",errors="replace"),"html.parser")
    observed={race:set() for race in range(1,13)}
    conflicted=set()
    token_re=re.compile(
        r"pw01dde01(?P<venue>08)(?P<year>20\d{2})"
        r"(?P<meeting>\d{2})(?P<meeting_day>\d{2})"
        r"(?P<race>0[1-9]|1[0-2])(?P<day>20\d{6})"
        r"/(?P<signature>[A-Za-z0-9]{2})"
    )
    for a in soup.select("a[href]"):
        url=urljoin(parent,a["href"])
        parts=urlsplit(url)
        q=parse_qs(parts.query)
        if (parts.scheme!="https" or parts.hostname!=parent_parts.hostname or parts.port is not None or parts.username or parts.password or
            parts.path!="/JRADB/accessD.html" or parts.fragment or
            set(q)!={"CNAME"} or len(q["CNAME"])!=1):
            continue
        match=token_re.fullmatch(q["CNAME"][0])
        if not match or match["day"]!=day or match["year"]!=day[:4]:
            continue
        race=int(match["race"])
        label=a.get_text(" ",strip=True)
        if label:
            labelled=re.search(r"(?<!\d)(1[0-2]|0?[1-9])\s*(?:R|レース)(?!\d)",label,re.I)
            if labelled and int(labelled.group(1))!=race:
                conflicted.add(race)
                continue
        observed[race].add(url)
    # A bad link rejects only that race. Independent race links remain usable.
    if rejections is not None:
        for race,urls in observed.items():
            if race in conflicted:rejections[str(race)]="CONTRADICTORY_RACE_LABEL"
            elif len(urls)>1:rejections[str(race)]="AMBIGUOUS_RACE_LINK"
            elif not urls:rejections[str(race)]="LINK_NOT_OBSERVED"
    return {race:next(iter(urls)) for race,urls in observed.items() if len(urls)==1 and race not in conflicted}

def parse(raw, day, race, url, utc):
    stamp=datetime.fromisoformat(utc.replace("Z","+00:00"))
    if stamp.tzinfo is None or stamp.utcoffset().total_seconds()!=0: raise G03Error("timestamp_not_utc")
    if not 0<len(raw)<=1500000: raise G03Error("invalid_original")
    soup=BeautifulSoup(raw.decode("cp932",errors="replace"),"html.parser")
    # Reuse the existing validated historical PC racecard parser; its checks
    # bind the HTML's date, race number, horse numbers and frame order.
    from diagnostics.jra_multi_capture_20261106 import parse as pc_parse
    meeting_date=f"{day[:4]}-{day[4:6]}-{day[6:]}"
    rows,errors=pc_parse(raw,race,meeting_date=meeting_date)
    if errors:
        raise G03Error("official_roster_identity_invalid:"+",".join(sorted(set(errors))))
    if not 2<=len(rows)<=18:
        raise G03Error("incomplete_roster")
    # Current race jockey, not a horse's most recent *past* jockey.
    # Only a uniquely identifiable official racecard cell may populate it.
    tables=[table for table in soup.select("table")
            if all(table.select_one("th."+key) for key in ("horse","num","waku"))]
    if len(tables)!=1:
        raise G03Error("racecard_table_missing_or_ambiguous")
    header=tables[0].select_one("tr")
    header_cells=header.find_all("th",recursive=False) if header else []
    rider_columns=[i for i,th in enumerate(header_cells)
                   if "騎手" in th.get_text(" ",strip=True)]
    assigned={}
    for tr in tables[0].select("tr"):
        n=tr.select_one("td.num")
        if n is None or not n.get_text(strip=True).isdigit():continue
        rider_cell=tr.select_one("td.jockey,td.jockey_name,td.kisyu,td.jock")
        if rider_cell is None and len(rider_columns)==1:
            cells=tr.find_all("td",recursive=False)
            if len(cells)==len(header_cells):
                rider_cell=cells[rider_columns[0]]
        person=None;weight=None
        if rider_cell is not None:
            anchors=[a.get_text(" ",strip=True) for a in rider_cell.select("a")
                     if a.get_text(" ",strip=True)]
            if len(anchors)==1:
                person=anchors[0]
            cell_text=rider_cell.get_text(" ",strip=True)
            masses=re.findall(r"(?<![0-9])([4-6][0-9](?:\.[05])?)\s*kg",cell_text,re.I)
            if len(masses)==1:
                weight=float(masses[0])
            if not person:
                m=re.search(r"([☆▲△★◇]?[A-Za-zＡ-Ｚａ-ｚ一-龥ぁ-んァ-ン.・\\s]{2,35})\\s+(?:[45][0-9]|6[0-3])(?:\\.[05])?\\s*kg",cell_text)
                if m:person=m.group(1).strip()
            if person and (len(person)>40 or re.search(r"\\d",person)):
                person=None
        assigned[int(n.get_text(strip=True))]=(person,weight)
    horses=[{"number":row["horse_number"],
             "name":row["horse_name"],
             "frame":row["frame_number"],
             "profile_navigation":row["horse_profile_href"],
             "past_race_dates":row["past_race_dates"],
             "permanent_id":None,
             **({"cancelled":True,"number_evidence":row["number_evidence"]} if row.get("cancelled") else {}),
             "current_jockey":assigned.get(row["horse_number"],(None,None))[0],
             "current_jockey_source_verified":bool(assigned.get(row["horse_number"],(None,None))[0]),
             "assigned_weight_kg":assigned.get(row["horse_number"],(None,None))[1]} for row in rows]
    text=soup.get_text(" ",strip=True)
    if "京都" not in text:
        raise G03Error("kyoto_venue_not_in_original")
    # Today's actual official PC page uses 発走時刻：10時05分, while
    # older historical pages use 10:05. Both must independently bind
    # exactly ONE same-race start; do not accept ambiguity or inference.
    text=soup.get_text(" ",strip=True)
    colon=re.findall(r"発走(?:予定)?(?:時刻)?\s*[:：]?\s*([01]?\d|2[0-3]):([0-5]\d)",text)
    japanese=re.findall(r"発走(?:予定)?(?:時刻)?\s*[:：]?\s*([01]?\d|2[0-3])\s*時\s*([0-5]?\d)\s*分",text)
    times={(int(h),int(m)) for h,m in colon+japanese}
    if len(times)!=1: raise G03Error("start_time_not_proven")
    hh,mm=next(iter(times))
    return {"local_race_key":f"KYOTO:{day}:{race:02d}","official_race_id_verified":False,"race":race,
            "start_time_jst":f"{hh:02d}:{mm:02d}","runner_count":len(horses),"runners":horses,
            "url":url,"sha256":hashlib.sha256(raw).hexdigest(),"bytes":len(raw),"utc":utc}

def audit(day, meeting_original, meeting_url, fetch, utc, output):
    """fetch must implement existing bounded official-only/no-redirect/paced transport."""
    root=Path(output)
    if root.exists() or root.is_symlink() or not root.parent.is_dir(): raise G03Error("output_not_fresh")
    root.mkdir()
    (root/"official_meeting.html").write_bytes(meeting_original)
    link_rejections={}
    observed=links(meeting_original,meeting_url,day,rejections=link_rejections)
    report={"schema":"kyoto_g03_all_races.v1","day":day,"meeting_sha256":hashlib.sha256(meeting_original).hexdigest(),
            "observed_races":sorted(observed),"link_rejections":link_rejections,"races":{},"complete":False,"prediction_ready":False}
    for race in range(1,13):
        if race not in observed:
            report["races"][str(race)]={"state":"LINK_MISSING","reason":link_rejections.get(str(race))};continue
        try:
            raw=fetch(observed[race])
            if type(raw) is not bytes or not 0<len(raw)<=1500000: raise G03Error("invalid_http_original")
            file=f"official_racecard_{race:02d}.html"
            (root/file).write_bytes(raw)
            result=parse(raw,day,race,observed[race],utc())
            report["races"][str(race)]={"state":"ROSTER_START_VERIFIED_OFFLINE","file":file,**result}
        except Exception as error:
            report["races"][str(race)]={"state":"FAILED","reason":type(error).__name__,"message":str(error)[:120]}
    report["missing"]=[r for r in range(1,13) if report["races"][str(r)]["state"]!="ROSTER_START_VERIFIED_OFFLINE"]
    report["complete"]=not report["missing"]
    (root/"g03_receipt.json").write_text(json.dumps(report,ensure_ascii=False,sort_keys=True,indent=2)+"\n",encoding="utf8")
    return report


# Stable production adapter used by the pinned development capture workflow.
def write_checkpoint(target,report):
    """Publish a complete receipt atomically; never replace a source original."""
    target=Path(target)
    if target.is_symlink():raise CoverageRejected("unsafe_checkpoint_target")
    tmp=None
    try:
        with tempfile.NamedTemporaryFile(mode="w",encoding="utf8",dir=target.parent,
                prefix=".g03_receipt_",delete=False) as f:
            tmp=Path(f.name)
            json.dump(report,f,sort_keys=True,ensure_ascii=False,indent=2)
            f.write("\n");f.flush();os.fsync(f.fileno())
        os.replace(tmp,target)
    finally:
        if tmp is not None:tmp.unlink(missing_ok=True)

def iter_acquire_all(*,day,root,meeting_raw,meeting_url,fetch,captured_at_utc,allowed=False,race_order=None,checkpoint_sink=None):
    if allowed is not True: raise CoverageRejected("explicit_capture_authorization_required")
    root=Path(root)
    if root.exists() or root.is_symlink() or not root.parent.is_dir():
        raise CoverageRejected("fresh_output_directory_required")
    root.mkdir()
    (root/"official_meeting.html").write_bytes(meeting_raw)
    from diagnostics.kyoto_durable_raw_journal import preserve_saved_original
    preserve_saved_original(root/"official_meeting.html",meeting_raw,{"sha256":hashlib.sha256(meeting_raw).hexdigest(),"bytes":len(meeting_raw),"source_url":meeting_url})
    link_rejections={}
    found=links(meeting_raw,meeting_url,day,rejections=link_rejections)
    order_error=None
    try:
        order=list(range(1,13)) if race_order is None else list(race_order)
        if any(type(n) is not int for n in order) or sorted(order)!=list(range(1,13)):
            raise ValueError("invalid_optional_race_order")
    except (ValueError,TypeError):
        order=list(range(1,13))
        order_error="OPTIONAL_ORDER_REJECTED_DEFAULT_USED"
    report={"schema":"kyoto_g03_all_races.v1","day":day,"meeting_url":meeting_url,
            "meeting_sha256":hashlib.sha256(meeting_raw).hexdigest(),
            "observed_races":sorted(found),"link_rejections":link_rejections,"optional_order_error":order_error,
            "races":{str(n):{"state":"NOT_YET_ATTEMPTED"} for n in range(1,13)},
            "complete":False,"prediction_ready":False}
    def checkpoint():
        # Fixed inventory stays available to existing per-race readers.
        # Mirror failures are local; the staging receipt remains recoverable.
        try:
            write_checkpoint(root/"g03_receipt.json",report)
            if checkpoint_sink is not None:checkpoint_sink(copy.deepcopy(report))
        except (OSError,ValueError,TypeError) as exc:
            report["checkpoint_error_class"]=type(exc).__name__
    checkpoint()
    for race in order:
        if race not in found:
            report["races"][str(race)]={"state":"OFFICIAL_LINK_NOT_OBSERVED","reason":link_rejections.get(str(race))}
            checkpoint()
            yield race
            continue
        saved={}
        try:
            raw=fetch(found[race])
            if type(raw) is not bytes or not 0<len(raw)<=1500000:raise CoverageRejected("invalid_response")
            filename=f"official_racecard_{race:02d}.html"
            (root/filename).write_bytes(raw)
            saved={"original_file":filename,"source_url":found[race],"original_sha256":hashlib.sha256(raw).hexdigest(),"original_bytes":len(raw)}
            saved["captured_at_utc"]=captured_at_utc()
            preserve_saved_original(root/filename,raw,{"sha256":saved["original_sha256"],"bytes":saved["original_bytes"],"source_url":saved["source_url"],"captured_at_utc":saved["captured_at_utc"]})
            # Persist identity and original timestamp *before* parser work.
            report["races"][str(race)]={"state":"ORIGINAL_SAVED_PENDING_PARSE",**saved}
            checkpoint()
            details=parse(raw,day,race,found[race],saved["captured_at_utc"])
            report["races"][str(race)]={"state":"ROSTER_AND_START_VERIFIED_OFFLINE",
                    "original_file":filename,"source_url":found[race],"original_sha256":details["sha256"],
                    "runner_count":details["runner_count"],"start_time_jst":details["start_time_jst"],
                    "local_race_key":details["local_race_key"],"official_race_id_verified":False,
                    "runners":details["runners"],"captured_at_utc":details["utc"]}
        except Exception as exc:
            report["races"][str(race)]={"state":"SOURCE_OR_PARSE_FAILED",
                    "error":type(exc).__name__,"reason":str(exc)[:140],**saved}
        checkpoint()
        yield race
    report["missing_races"]=[r for r in range(1,13)
                            if report["races"][str(r)]["state"]!="ROSTER_AND_START_VERIFIED_OFFLINE"]
    report["complete"]=not report["missing_races"]
    write_checkpoint(root/"g03_receipt.json",report)
    if checkpoint_sink is not None:
        try:checkpoint_sink(copy.deepcopy(report))
        except (OSError,ValueError,TypeError):pass
    return report


def acquire_all(**kwargs):
    stream=iter_acquire_all(**kwargs)
    while True:
        try:next(stream)
        except StopIteration as done:return done.value


def recover_interrupted_checkpoint(root,day):
    """Rebuild the ordinary reader-compatible receipt from retained originals.
    The exact staging checkpoint remains separate and unmodified. No new
    time, URL or roster is inferred; failed races never invalidate peers.
    """
    root=Path(root)
    staged=root/"g03_g03_receipt.json";canonical=root/"g03_receipt.json"
    meeting=root/"official_meeting.html"
    if any(not p.is_file() or p.is_symlink() for p in (staged,meeting)):return []
    saved=staged.read_bytes()
    if len(saved)>1_500_000:return []
    report=json.loads(saved)
    if report.get("schema")!="kyoto_g03_all_races.v1" or report.get("day")!=day:return []
    if not isinstance(report.get("races"),dict) or set(report["races"])!={str(n) for n in range(1,13)}:return []
    raw_meeting=meeting.read_bytes()
    if hashlib.sha256(raw_meeting).hexdigest()!=report.get("meeting_sha256"):return []
    observed=links(raw_meeting,report.get("meeting_url",""),day)
    if canonical.exists():
        if canonical.is_symlink() or not canonical.is_file():return []
        previous=json.loads(canonical.read_text(encoding="utf8"))
        if previous.get("complete") is True:return []
        if any(previous.get(k)!=report.get(k) for k in ("schema","day","meeting_sha256","meeting_url")):return []
        old=previous.get("races")
        if not isinstance(old,dict) or not set(old)<=set(report["races"]):return []
        for n,item in old.items():
            new=report["races"][n]
            if item==new or item.get("state")=="NOT_YET_ATTEMPTED":continue
            if item.get("state")=="ORIGINAL_SAVED_PENDING_PARSE" and new.get("state")=="ROSTER_AND_START_VERIFIED_OFFLINE" and all(item.get(k)==new.get(k) for k in ("original_file","source_url","original_sha256","captured_at_utc")):continue
            return []
    recovered=[]
    for n,item in sorted(report["races"].items(),key=lambda v:int(v[0])):
        if not isinstance(item,dict) or item.get("state")!="ORIGINAL_SAVED_PENDING_PARSE":continue
        race=int(n)
        try:
            filename=f"official_racecard_{race:02d}.html"
            if item["original_file"]!=filename or item["source_url"]!=observed.get(race):continue
            p=root/("g03_"+filename)
            if p.is_symlink() or not p.is_file() or not 0<p.stat().st_size<=1_500_000:continue
            raw=p.read_bytes()
            if len(raw)!=item.get("original_bytes") or hashlib.sha256(raw).hexdigest()!=item["original_sha256"]:continue
            parsed=parse(raw,day,race,item["source_url"],item["captured_at_utc"])
            report["races"][n]={"state":"ROSTER_AND_START_VERIFIED_OFFLINE","original_file":filename,
                "source_url":item["source_url"],"original_sha256":parsed["sha256"],
                "runner_count":parsed["runner_count"],"start_time_jst":parsed["start_time_jst"],
                "local_race_key":parsed["local_race_key"],"official_race_id_verified":False,
                "runners":parsed["runners"],"captured_at_utc":parsed["utc"],
                "replayed_after_interruption":True}
            recovered.append(race)
        except (ValueError,KeyError,TypeError,OSError,AttributeError):continue
    report["recovered_checkpoint_sha256"]=hashlib.sha256(saved).hexdigest()
    report["interrupted_checkpoint_replayed_races"]=recovered
    report["complete"]=False
    report["prediction_ready"]=False
    write_checkpoint(canonical,report)
    return recovered
