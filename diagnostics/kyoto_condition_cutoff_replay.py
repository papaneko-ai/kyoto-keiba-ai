"""Independent course-condition cutoff from authenticated PC card headers.
Never certify a horse roster or infer a time from odds, race number or schedule.
Only exact observed meeting link, original SHA and prestart UTC may qualify.
"""
import copy,hashlib,json,re
from datetime import datetime,timezone,timedelta
from pathlib import Path
from bs4 import BeautifulSoup
from diagnostics.kyoto_g03_all_races import links
JST=timezone(timedelta(hours=9))
def utc(s):
    t=datetime.fromisoformat(s.replace("Z","+00:00"))
    if t.utcoffset()!=timedelta(0):raise ValueError("not_utc")
    return t
def sha(raw):return hashlib.sha256(raw).hexdigest()
def read(root,name):
    p=Path(root)/name
    if p.is_symlink() or not p.is_file() or not 0<p.stat().st_size<=1_500_000:raise ValueError("missing_original")
    return p.read_bytes()
def header_start(raw,day,race):
    text=raw.decode("cp932",errors="strict")
    soup=BeautifulSoup(text,"html.parser")
    tables=[t for t in soup.select("table") if all(t.select_one("th."+k) for k in ("horse","num","waku"))]
    if len(tables)!=1:raise ValueError("racecard_table_identity")
    # Only text before the current roster table; ignore navigation links.
    before=" ".join(str(t).strip() for t in reversed(list(tables[0].previous_elements))
        if isinstance(t,str) and str(t).strip() and getattr(t,"parent",None) is not None
        and t.parent.name not in ("script","style","title") and t.find_parent("a") is None)
    y,m,d=int(day[:4]),int(day[4:6]),int(day[6:])
    date=rf"{y}年\s*0?{m}月\s*0?{d}日"
    # Actual PC uses a current race_header in the roster table caption,
    # not an element preceding the table. Never traverse horse rows.
    captions=tables[0].find_all("caption",recursive=False)
    headers=[h for cap in captions for h in cap.select(".race_header")]
    if len(headers)>1:raise ValueError("ambiguous_current_header")
    if headers:
        scope=headers[0].get_text(" ",strip=True)
        dates=re.findall(r"(20\d{2})年\s*(\d{1,2})月\s*(\d{1,2})日",scope)
        cap=headers[0].find_parent("caption")
        identity=cap.get_text(" ",strip=True)+" "+" ".join(img.get("alt","") for img in cap.select("img[alt]"))
        numbers={int(n) for n in re.findall(r"(?<!\d)(0?[1-9]|1[0-2])\s*(?:レース|R)(?!\d)",identity,re.I)}
        if {tuple(map(int,x)) for x in dates}!={(y,m,d)} or "京都" not in scope or (numbers and numbers!={race}):
            raise ValueError("caption_meeting_race_identity")
        if not numbers:
            # Race number can be graphical or outside the date/time header.
            # A same-race/date action from the current card provides a second
            # original-bound identity, not a generated URL or guessed number.
            from diagnostics.jra_one_shot_market_capture import exact_odds_action
            token=exact_odds_action(raw,"PC",race_day=day,race_number=race)
            if not re.fullmatch(r"pw151ouS[0-9]+"+f"{race:02d}{day}"+r"Z/[A-Za-z0-9]+",token):
                raise ValueError("caption_race_number_unproved")
        before=scope
    else:
        identities=re.findall(date+r".{0,90}?京都.{0,80}?(?<!\d)(0?[1-9]|1[0-2])\s*(?:レース|R)(?!\d)",before,re.I)
        if not identities or {int(n) for n in identities}!={race}:raise ValueError("header_meeting_race_identity")
    times={(int(h),int(m)) for h,m in re.findall(r"発走(?:予定)?(?:時刻)?\s*[:：]?\s*([01]?\d|2[0-3]):([0-5]\d)",before)
           +re.findall(r"発走(?:予定)?(?:時刻)?\s*[:：]?\s*([01]?\d|2[0-3])\s*時\s*([0-5]?\d)\s*分",before)}
    if len(times)!=1:raise ValueError("header_start_ambiguous")
    h,minute=next(iter(times))
    return datetime(y,m,d,h,minute,tzinfo=JST).astimezone(timezone.utc)
def proofs(root,day,run_id,artifact_id):
    report=json.loads(read(root,"g03_receipt.json"))
    meeting=read(root,"official_meeting.html")
    if report.get("schema")!="kyoto_g03_all_races.v1" or report.get("day")!=day or sha(meeting)!=report.get("meeting_sha256"):
        raise ValueError("meeting_original_identity")
    observed=links(meeting,report.get("meeting_url",""),day)
    result={}
    for race,url in observed.items():
        try:
            row=report["races"][str(race)]
            name=f"official_racecard_{race:02d}.html"
            if row.get("original_file")!=name or row.get("source_url")!=url:continue
            raw=read(root,"g03_"+name)
            if sha(raw)!=row.get("original_sha256"):continue
            if "original_bytes" in row and row["original_bytes"]!=len(raw):continue
            captured=utc(row["captured_at_utc"]);start=header_start(raw,day,race)
            if captured>=start or captured.astimezone(JST).strftime("%Y%m%d")!=day:continue
            result[str(race)]={"day":day,"race":race,"kind":"AUTHENTICATED_PC_RACE_HEADER_ONLY","run_id":str(run_id),
                "artifact_id":artifact_id,"source_sha256":sha(raw),"meeting_sha256":sha(meeting),
                "captured_at_utc":captured.isoformat(),"start_utc":start.isoformat(),"roster_certified":False}
        except (OSError,ValueError,KeyError,TypeError,AttributeError,IndexError):continue
    return result
def validated_cutoff(day,race,p):
    if not isinstance(p,dict) or p.get("day")!=day or str(p.get("race"))!=race or p.get("kind")!="AUTHENTICATED_PC_RACE_HEADER_ONLY" or p.get("roster_certified") is not False:
        raise ValueError("condition_start_identity")
    if not re.fullmatch(r"[1-9][0-9]*",str(p.get("run_id",""))) or type(p.get("artifact_id")) is not int or p["artifact_id"]<=0 or any(not re.fullmatch(r"[a-f0-9]{64}",str(p.get(k,""))) for k in ("source_sha256","meeting_sha256")):
        raise ValueError("condition_start_provenance")
    stamp=utc(p["captured_at_utc"]);start=utc(p["start_utc"])
    if not stamp<start or any(t.astimezone(JST).strftime("%Y%m%d")!=day for t in (stamp,start)):raise ValueError("condition_start_timing")
    return start
def attach_cutoffs(day,coverage,archives):
    result=copy.deepcopy(coverage)
    missing={n for n,r in result["races"].items() if r.get("state")=="NO_VERIFIED_ROSTER"}
    if not missing:return result
    by={n:[] for n in missing}
    for (rid,lane),(root,info) in archives.items():
        if lane not in ("pc","auxiliary") or info.get("authenticated_originals") is not True:continue
        try:
            for n,p in proofs(root,day,rid,info["artifact_id"]).items():
                if n in by:
                    validated_cutoff(day,n,p);by[n].append(p)
        except (OSError,ValueError,KeyError,TypeError,AttributeError):continue
    for n,rows in by.items():
        if rows:
            # Earliest independently observed cutoff is conservative even
            # if later official schedule revisions differ.
            result["races"][n]["condition_start_evidence"]=min(rows,key=lambda p:(p["start_utc"],p["source_sha256"],p["run_id"],p["artifact_id"]))
    return result
