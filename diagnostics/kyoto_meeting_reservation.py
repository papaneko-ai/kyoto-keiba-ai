"""Official programme-based reservation router; collection and certification stay separate.

Native schedules and the existing external timer use the same request format.
A calendar is planning evidence only. Never infer a successful capture from a
dispatch receipt, or a missing meeting from a transport/parser failure.
"""
from __future__ import annotations
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import unicodedata
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import HTTPRedirectHandler, Request, build_opener
from zoneinfo import ZoneInfo

JST = ZoneInfo("Asia/Tokyo")
SOURCE = "kyoto-meeting-source.yml"
HANDOFF = "kyoto-meeting-handoff.yml"
CONDITION = "kyoto-meeting-condition-source.yml"
FINAL = "kyoto-meeting-final-odds.yml"
WORKOUT = "kyoto-meeting-workout.yml"
SALE_REPORT = "kyoto-official-market-sale-report.yml"
PHASES = {"daytime", "PC", "SP", "auxiliary", "postrace", "handoff", "condition", "final-odds", "workout", "sale-report"}
# These are acquisition opportunities inherited from the Nov29 operating
# schedule, not a date allowlist or a cutoff for any source/research command.
SLOTS = {
    "15 0 * * *": "daytime", "15 1 * * *": "daytime",
    "10 2 * * *": "daytime", "55 2 * * *": "daytime",
    "30 3 * * *": "auxiliary", "30 4 * * *": "auxiliary",
    "30 5 * * *": "auxiliary", "30 6 * * *": "auxiliary",
    "0 10 * * *": "postrace", "0 12 * * *": "handoff",
    "0 13 * * *": "postrace",
    "30 11 * * *": "workout", "30 22 * * *": "workout",
    # 08:30 JST: an independent pre-core opportunity for both conditions.
    "30 23 * * *": "condition",
}
VENUES = "札幌|函館|福島|新潟|中山|東京|中京|京都|阪神|小倉"
RUN_TITLE = re.compile(r"kyoto-meeting:([0-9]{8}):(daytime|PC|SP|auxiliary|postrace)(?::([A-Za-z0-9_-]{1,64}))?")
BLOCKS = {"h1","h2","h3","h4","h5","h6","caption","th","td","div","p","li","section","br"}

def meeting_day(value):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{8}", value):
        raise ValueError("invalid meeting identity")
    datetime.strptime(value, "%Y%m%d")
    return value

def reservation(day, phase, slot):
    meeting_day(day)
    if phase not in PHASES or not isinstance(slot,str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}",slot):
        raise ValueError("invalid reservation identity")
    return {"race_day":day,"phase":phase,"slot_id":slot}

def scheduled_reservation(cron, observed_utc):
    if observed_utc.tzinfo is None or cron not in SLOTS:
        raise ValueError("invalid scheduled event")
    m,h,*_=cron.split()
    now=observed_utc.astimezone(timezone.utc)
    # Infer the most recent nominal slot, not an exact-minute gate. Native
    # GitHub events do not supply a guaranteed scheduled instant. External
    # timer callers provide the intended race_day explicitly.
    nominal=now.replace(hour=int(h), minute=int(m),second=0,microsecond=0)
    if nominal>now:
        nominal-=timedelta(days=1)
    # 20:30 JST on the preceding evening and 07:30 JST on race day.
    # Resolve the intended meeting, even if native delivery crosses midnight.
    target=nominal.astimezone(JST)+(timedelta(days=1) if cron=="30 11 * * *" else timedelta())
    day=target.strftime("%Y%m%d")
    return reservation(day,SLOTS[cron],f"utc-{int(h):02d}{int(m):02d}")

def native_run_reservation(cron, *, repo, run_id, head_sha, observed_utc, api):
    """Use the original run creation clock, not a delayed runner/re-run clock.
    Provider delivery before creation remains unknown: never claim exact nominal
    scheduled time or source success. Metadata failure retains the prior route.
    """
    if observed_utc.tzinfo is None or cron not in SLOTS:raise ValueError("invalid scheduled event")
    now=observed_utc.astimezone(timezone.utc)
    timing={"basis":"RUNNER_CLOCK_FALLBACK","runner_observed_utc":now.isoformat(),
            "provider_nominal_time_verified":False,"run_creation_verified":False}
    anchor=now
    try:
        if not re.fullmatch(r"[1-9][0-9]*",str(run_id)):raise ValueError("router_run_id")
        row=api(f"repos/{repo}/actions/runs/{run_id}")
        if (row.get("id")!=int(run_id) or row.get("event")!="schedule"
            or row.get("head_branch")!="main" or row.get("head_sha")!=head_sha
            or row.get("head_repository",{}).get("full_name")!=repo
            or str(row.get("path","")).split("@",1)[0]!=".github/workflows/kyoto-meeting-reservation.yml"):
            raise ValueError("router_run_identity")
        created=datetime.fromisoformat(row["created_at"].replace("Z","+00:00"))
        if created.utcoffset()!=timedelta(0) or created>now:raise ValueError("router_created_time")
        anchor=created
        timing.update(basis="AUTHENTICATED_RUN_CREATED_AT",run_creation_verified=True,
            run_created_utc=created.isoformat(),creation_to_runner_seconds=int((now-created).total_seconds()),
            run_attempt=row.get("run_attempt"))
    except Exception as exc:
        timing["metadata_error_class"]=type(exc).__name__
    m,h,*_=cron.split()
    nominal=anchor.replace(hour=int(h),minute=int(m),second=0,microsecond=0)
    if nominal>anchor:nominal-=timedelta(days=1)
    timing.update(inferred_nominal_utc=nominal.isoformat(),
        inferred_nominal_to_anchor_seconds=int((anchor-nominal).total_seconds()))
    return scheduled_reservation(cron,anchor),timing

def calendar_url(day):
    d=datetime.strptime(meeting_day(day),"%Y%m%d")
    return f"https://www.jra.go.jp/keiba/calendar{d.year}/{d.year}/{d.month}/{d.month:02d}{d.day:02d}.html"

class ProgrammeText(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts=[];self.hidden=0
    def handle_starttag(self,tag,attrs):
        if tag in ("script","style"): self.hidden+=1
        if tag in BLOCKS and not self.hidden: self.parts.append("\n")
    def handle_endtag(self,tag):
        if tag in ("script","style"): self.hidden=max(0,self.hidden-1)
        if tag in BLOCKS and not self.hidden: self.parts.append("\n")
    def handle_data(self,data):
        if not self.hidden:self.parts.append(data)
    def lines(self):
        return [" ".join(s.split()) for s in unicodedata.normalize("NFKC","".join(self.parts)).splitlines() if s.strip()]

def parse_programme(raw, day, *, charset=None):
    d=datetime.strptime(meeting_day(day),"%Y%m%d")
    if not isinstance(raw,bytes):raise TypeError("programme bytes required")
    decoded=None
    for encoding in dict.fromkeys([charset,"utf-8-sig","cp932","euc_jp"]):
        if not encoding:continue
        try:
            candidate=raw.decode(encoding)
        except (UnicodeError,LookupError):continue
        if "競馬番組" in candidate:
            decoded=candidate;break
    if decoded is None:return {"state":"UNKNOWN_PROGRAMME_FORMAT","venues":[]}
    parser=ProgrammeText();parser.feed(decoded);lines=parser.lines()
    date=re.compile(rf"{d.year}年\s*{d.month}月\s*{d.day}日(?:\s*\([^)]*\))?\s*競馬番組")
    venue=re.compile(rf"[0-9]+\s*回\s*({VENUES})\s*[0-9]+\s*日")
    all_dates=[x for x in lines if re.fullmatch(r"[0-9]{4}年\s*[0-9]{1,2}月\s*[0-9]{1,2}日(?:\s*\([^)]*\))?\s*競馬番組",x)]
    if len(all_dates)!=1 or not date.fullmatch(all_dates[0]):
        return {"state":"UNKNOWN_MEETING_IDENTITY","venues":[]}
    # Preserve the scope of each meeting heading. A generic disclaimer or
    # a different course's cancellation must never cancel Kyoto.
    headings=[(i,m.group(1)) for i,line in enumerate(lines) if (m:=venue.fullmatch(line))]
    meeting_ids=[]
    for i,v in headings:
        m=re.fullmatch(rf"([0-9]+)\s*回\s*({VENUES})\s*([0-9]+)\s*日",lines[i])
        if v=="京都":meeting_ids.append(f"{d.year}:KYOTO:{int(m.group(1))}:{int(m.group(3))}")
    venues=sorted({v for _,v in headings})
    explicit_no_meeting=any(re.fullmatch(r"(?:本日|当日|この日)(?:は|の)?(?:JRA|中央競馬)の開催(?:はありません|はございません|なし)[。]?",line) for line in lines)
    if not venues:
        return {"state":"NO_CENTRAL_MEETING_CONFIRMED" if explicit_no_meeting else "UNKNOWN_PROGRAMME_STRUCTURE","venues":[]}
    if explicit_no_meeting:
        return {"state":"UNKNOWN_PROGRAMME_CONFLICT","venues":venues}
    if "京都" not in venues:return {"state":"OTHER_VENUE_ONLY","venues":venues}
    sections=[]
    for n,(i,v) in enumerate(headings):
        if v=="京都":
            sections.append(lines[i+1:headings[n+1][0] if n+1<len(headings) else len(lines)])
    if len(sections)!=1:
        return {"state":"UNKNOWN_PROGRAMME_CONFLICT","venues":venues}
    section=sections[0]
    # Exact full-meeting statements are distinct from race-level cancellations.
    # Observed JRA Feb 8/9 wording: Kyoto meeting cancelled due to snow.
    whole=re.compile(r"京都競馬は[、]?(?:(?:雪|積雪|降雪|悪天候|台風|強風|大雨|馬場状態|地震)(?:の影響)?のため[、]?)?(?:開催を)?中止(?:します|となりました|いたします|です)?[。]?")
    race_cancel=re.compile(r"京都競馬は[、]?第([1-9]|1[0-2])レース(?:(?:から|〜|~|～)第?([1-9]|1[0-2])レース|(以降))?を(?:取りやめ|中止)(?:ます|します|とします|といたします|いたします)?[。]?")
    cancelled=[line for line in section if whole.fullmatch(line)]
    race_ids=set();recognized=set()
    for line in section:
        m=race_cancel.fullmatch(line)
        if m:
            start=int(m.group(1));end=12 if m.group(3) else int(m.group(2) or start)
            if end>=start:
                race_ids.update(range(start,end+1));recognized.add(line)
    races=sorted(race_ids)
    race_rows={int(m.group(1)) for line in section if (m:=re.fullmatch(r"([1-9]|1[0-2])レース",line))}
    ambiguous=[line for line in section if line.startswith("京都競馬は") and ("中止" in line or "取りやめ" in line) and not whole.fullmatch(line) and line not in recognized]
    if ambiguous:
        return {"state":"UNKNOWN_PROGRAMME_CONFLICT","venues":venues,"kyoto_change_scope":"UNRECOGNIZED_CHANGE"}
    if cancelled:
        if race_rows or races:
            return {"state":"UNKNOWN_PROGRAMME_CONFLICT","venues":venues,"kyoto_change_scope":"CONFLICT"}
        replacements=[]
        for line in section:
            m=re.fullmatch(r"代替競馬は([0-9]{1,2})月([0-9]{1,2})日(?:\([^)]*\))?に実施[。]?",line)
            if m:
                try:
                    target=d.replace(month=int(m.group(1)),day=int(m.group(2)))
                    if target<=d and d.month==12 and target.month==1:target=target.replace(year=d.year+1)
                    if target>d:replacements.append(target.strftime("%Y%m%d"))
                except ValueError:pass
        return {"state":"KYOTO_CANCELLED","venues":venues,"kyoto_change_scope":"WHOLE_MEETING",
                "replacement_days":sorted(set(replacements)),"meeting_id":meeting_ids[0]}
    if not race_rows and not races:
        return {"state":"UNKNOWN_PROGRAMME_STRUCTURE","venues":venues}
    return {"state":"KYOTO_PLANNED","venues":venues,
            "kyoto_change_scope":"RACE_ONLY" if races else "NO_CONFIRMED_WHOLE_MEETING_CANCELLATION",
            "cancelled_races":races,"meeting_id":meeting_ids[0]}


def cancellation_notice_urls(raw, day):
    """Positive discovery only. No link or unknown index is not proof of absence."""
    d=datetime.strptime(meeting_day(day),"%Y%m%d")
    date=rf"{d.month}月{d.day}日\([^)]*\)"
    # JRA monthly news titles observed 2026-02-08 and 2026-02-09.
    title=re.compile(rf"(?:\[!\])?本日\[{date}\]の(?:東京競馬および)?京都競馬は開催を中止します[。]?")
    prefix=f"/news/{d:%Y%m}/"
    filename=rf"{d:%m%d}[0-9]{{2}}\.html"
    from urllib.parse import urljoin, urlsplit
    class Links(HTMLParser):
        def __init__(self):
            super().__init__(convert_charrefs=True);self.href=None;self.parts=[];self.urls=set()
        def handle_starttag(self,tag,attrs):
            if tag=="a":self.href=dict(attrs).get("href");self.parts=[]
        def handle_data(self,data):
            if self.href is not None:self.parts.append(data)
        def handle_endtag(self,tag):
            if tag!="a" or self.href is None:return
            text=" ".join(unicodedata.normalize("NFKC","".join(self.parts)).split())
            text=re.sub(r"^(?:馬券関連|レース関連)\s*","",text).replace("【","[").replace("】","]").replace("〖","[").replace("〗","]")
            url=urljoin(f"https://www.jra.go.jp{prefix}",self.href)
            parts=urlsplit(url)
            if (parts.scheme=="https" and parts.netloc=="www.jra.go.jp" and not parts.query and not parts.fragment
                and re.fullmatch(re.escape(prefix)+filename,parts.path) and title.fullmatch(text)):
                self.urls.add(url)
            self.href=None
    parser=Links()
    # Never accept a partial decode or a guessed link.
    parser.feed(raw.decode("utf-8-sig"))
    return sorted(parser.urls)

def parse_cancellation_notice(raw, day):
    d=datetime.strptime(meeting_day(day),"%Y%m%d")
    parser=ProgrammeText();parser.feed(raw.decode("utf-8-sig"));lines=[x.replace("【","[").replace("】","]").replace("〖","[").replace("〗","]") for x in parser.lines()]
    date=rf"{d.month}月{d.day}日\([^)]*\)"
    title=re.compile(rf"(?:\[!\])?本日\[{date}\]の(?:東京競馬および)?京都競馬は開催を中止します[。]?")
    body=re.compile(rf"本日\[{date}\]の(?:東京競馬および)?京都競馬は[、]?(?:(?:雪|積雪|降雪|悪天候|台風|強風|大雨|馬場状態|地震)(?:の影響)?のため[、]?)?開催を中止します[。]?")
    if (f"{d.year}年{d.month}月{d.day}日" not in lines or not any(title.fullmatch(x) for x in lines)
        or not any(body.fullmatch(x) for x in lines)):
        return {"state":"UNKNOWN_NOTICE_SCOPE"}
    # The cancellation article can also identify the original meeting and
    # a replacement date; never infer that the replacement actually occurred.
    ids={f"{d.year}:KYOTO:{int(m.group(1))}:{int(m.group(2))}" for line in lines
         for m in re.finditer(r"第([0-9]+)回京都競馬第([0-9]+)日(?:\(代替競馬\))?",line)}
    replacements=set()
    replacement=re.compile(r"本日の京都競馬の代替競馬は[、]?([0-9]{1,2})月([0-9]{1,2})日\([^)]*\)に(?:出馬投票をやり直さずに)?開催します[。]?")
    for line in lines:
        m=replacement.match(line)
        if m:
            try:
                target=d.replace(month=int(m.group(1)),day=int(m.group(2)))
                if target<=d and d.month==12 and target.month==1:target=target.replace(year=d.year+1)
                if target>d:replacements.add(target.strftime("%Y%m%d"))
            except ValueError:pass
    return {"state":"KYOTO_CANCELLED","kyoto_change_scope":"WHOLE_MEETING","notice_day":day,
            "meeting_id":next(iter(ids)) if len(ids)==1 else None,
            "replacement_days":sorted(replacements),"replacement_is_plan_only":True}

def resolve_official_calendar(programme, notice):
    """An authenticated same-day cancellation overrides a planning-only table.
    Unknown or failed supplemental evidence never vetoes a valid programme.
    Neither notice absence nor a failed read proves non-meeting.
    """
    if not isinstance(programme,dict):programme={"state":"UNKNOWN_CALENDAR_ERROR"}
    if not isinstance(notice,dict):notice={"state":"UNKNOWN_NOTICE_SCOPE"}
    result={**programme,"change_notice":notice}
    if (notice.get("state")=="KYOTO_CANCELLED" and notice.get("notice_day")==programme.get("race_day")
        and isinstance(notice.get("sha256"),str) and re.fullmatch(r"[0-9a-f]{64}",notice["sha256"])):
        p_id=programme.get("meeting_id");n_id=notice.get("meeting_id")
        if p_id and n_id and p_id!=n_id:
            result.update(state="UNKNOWN_PROGRAMME_CONFLICT",kyoto_change_scope="MEETING_ID_CONFLICT")
            return result
        p_days=programme.get("replacement_days") or []
        n_days=notice.get("replacement_days") or []
        result.update(state="KYOTO_CANCELLED",kyoto_change_scope="WHOLE_MEETING",
                      programme_before_notice=programme.get("state"),meeting_id=n_id or p_id,
                      replacement_days=n_days or p_days,replacement_is_plan_only=True,
                      replacement_plan_conflict=bool(p_days and n_days and p_days!=n_days))
    return result

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):return None

def observe_calendar(day, *, opener=None, evidence_dir=None):
    url=calendar_url(day)
    result={"url":url,"race_day":day,"observed_at_utc":datetime.now(timezone.utc).isoformat(),
            "state":"UNKNOWN_TRANSPORT","venues":[],"planned_not_live_verified":True}
    try:
        # One public programme request per routing opportunity; no retry on
        # access refusal, throttling, redirect, or non-success response.
        opener=opener or build_opener(NoRedirect())
        with opener.open(Request(url,headers={"User-Agent":"KyotoResearchCalendar/1.0","Accept":"text/html"}),timeout=20) as response:
            if response.geturl()!=url:
                raise ValueError("unexpected official programme URL")
            raw=response.read(2_000_001)
            if len(raw)>2_000_000:raise ValueError("programme response exceeds read budget")
            result.update(sha256=hashlib.sha256(raw).hexdigest(),bytes=len(raw))
            if evidence_dir is not None:
                try:
                    evidence=Path(evidence_dir);evidence.mkdir(parents=True,exist_ok=True)
                    destination=evidence/(day+"-"+result["sha256"]+".html")
                    if not destination.exists() or hashlib.sha256(destination.read_bytes()).hexdigest()!=result["sha256"]:
                        with tempfile.NamedTemporaryFile(dir=evidence,prefix=".programme-",delete=False) as f:
                            tmp=Path(f.name)
                            try:
                                f.write(raw);f.flush();os.fsync(f.fileno())
                                f.close();tmp.replace(destination)
                            finally:tmp.unlink(missing_ok=True)
                    result["original_file"]=destination.name
                    result["original_preserved"]=True
                except Exception as exc:
                    result.update(original_preserved=False,original_error_class=type(exc).__name__)
            result.update(parse_programme(raw,day,charset=response.headers.get_content_charset()))
    except HTTPError as exc:
        result.update(state="UNKNOWN_HTTP",http_status=exc.code)
        if exc.headers and exc.headers.get("Retry-After"):
            result["retry_after"]=exc.headers["Retry-After"]
    except Exception as exc:
        result["error_class"]=type(exc).__name__
    return result


def observe_change_notice(day, *, opener=None, evidence_dir=None):
    """Bounded positive discovery; one index, at most one confirmed article.
    No retries or alternate endpoints after rejection, redirect or throttling.
    """
    d=datetime.strptime(meeting_day(day),"%Y%m%d")
    index=f"https://www.jra.go.jp/news/{d:%Y%m}/"
    result={"state":"UNKNOWN_NOTICE","index_url":index,"notice_day":day,
            "observed_at_utc":datetime.now(timezone.utc).isoformat(),"sources":[]}
    opener=opener or build_opener(NoRedirect())
    def read(url,kind):
        receipt={"url":url,"kind":kind};result["sources"].append(receipt)
        with opener.open(Request(url,headers={"User-Agent":"KyotoResearchCalendar/1.0","Accept":"text/html"}),timeout=8) as response:
            if response.geturl()!=url:raise ValueError("unexpected official notice URL")
            raw=response.read(2_000_001)
            if len(raw)>2_000_000:raise ValueError("notice response exceeds read budget")
        digest=hashlib.sha256(raw).hexdigest()
        receipt.update(sha256=digest,bytes=len(raw))
        if evidence_dir is not None:
            tmp=None
            try:
                root=Path(evidence_dir);root.mkdir(parents=True,exist_ok=True)
                dest=root/(day+"-"+kind+"-"+digest+".html")
                if not dest.exists() or hashlib.sha256(dest.read_bytes()).hexdigest()!=digest:
                    with tempfile.NamedTemporaryFile(dir=root,prefix=".notice-",delete=False) as f:
                        tmp=Path(f.name);f.write(raw);f.flush();os.fsync(f.fileno())
                    tmp.replace(dest)
                receipt.update(original_preserved=True,original_file=dest.name)
            except Exception as exc:
                receipt.update(original_preserved=False,original_error_class=type(exc).__name__)
            finally:
                if tmp is not None:tmp.unlink(missing_ok=True)
        return raw
    try:
        urls=cancellation_notice_urls(read(index,"news-index"),day)
        if len(urls)!=1:
            result["state"]="NO_MATCHING_NOTICE_OBSERVED" if not urls else "UNKNOWN_MULTIPLE_NOTICES"
            result["candidate_count"]=len(urls)
            return result
        raw=read(urls[0],"cancellation")
        result.update(parse_cancellation_notice(raw,day),url=urls[0],sha256=hashlib.sha256(raw).hexdigest())
    except HTTPError as exc:
        result.update(state="UNKNOWN_NOTICE_HTTP",http_status=exc.code)
        if exc.headers and exc.headers.get("Retry-After"):result["retry_after"]=exc.headers["Retry-After"]
    except Exception as exc:
        result.update(state="UNKNOWN_NOTICE_ERROR",error_class=type(exc).__name__)
    return result

def observe_official_calendar(day, *, opener=None, evidence_dir=None):
    programme=observe_calendar(day,opener=opener,evidence_dir=evidence_dir)
    # Do not pursue supplementary requests after an official HTTP refusal,
    # throttle, redirect or transport failure. A missing page is not a veto
    # on independently published positive change evidence.
    if (programme.get("state")=="UNKNOWN_HTTP" and programme.get("http_status")!=404
        or programme.get("state")=="UNKNOWN_TRANSPORT"):
        return programme
    # The programme already has positive cancellation or explicit nonmeeting;
    # don't add traffic for a known cancelled meeting or unrelated venues.
    if programme.get("state") not in ("KYOTO_PLANNED","UNKNOWN_HTTP","UNKNOWN_PROGRAMME_CONFLICT"):
        return programme
    notice=observe_change_notice(day,opener=opener,evidence_dir=evidence_dir)
    return resolve_official_calendar(programme,notice)

def trusted_source_handoff(event, repo):
    run=event.get("workflow_run",{})
    head=run.get("head_repository")
    if (not isinstance(head,dict) or head.get("full_name")!=repo or run.get("head_branch")!="main"
        or run.get("event") not in ("workflow_dispatch","schedule") or run.get("status")!="completed"
        or str(run.get("path","")).split("@",1)[0] not in (".github/workflows/"+SOURCE,".github/workflows/"+FINAL,".github/workflows/"+SALE_REPORT)):
        return None
    title=run.get("display_title") or run.get("name") or ""
    rid=run.get("id")
    if str(run.get("path","")).split("@",1)[0]==".github/workflows/"+SALE_REPORT:
        if type(rid) is not int or rid<=0:return None
        try:
            if run["event"]=="schedule":
                # Exact legacy producer targeted yesterday (20261129 only).
                # The handoff authenticates archive day and original bytes.
                # A delayed/other-day run cannot infer a new meeting.
                if title!="kyoto-market-sale-report:legacy-scheduled":return None
                created=datetime.fromisoformat(run["created_at"].replace("Z","+00:00"))
                if created.tzinfo is None or created.utcoffset()!=timedelta(0):return None
                if created.astimezone(JST).strftime("%Y%m%d")!="20261130":return None
                day="20261129"
            else:
                m=re.fullmatch(r"kyoto-market-sale-report:([0-9]{8})",title)
                if not m:return None
                day=meeting_day(m.group(1))
            # A failed acquisition can still have saved partial originals.
            # Completion starts a read-only archive replay, never another report fetch.
            return reservation(day,"handoff",f"sale-report-{rid}")
        except (ValueError,KeyError,TypeError,AttributeError):return None
    if run.get("event")!="workflow_dispatch":return None
    if str(run.get("path","")).split("@",1)[0]==".github/workflows/"+FINAL:
        m=re.fullmatch(r"kyoto-final-odds:([0-9]{8})(?::[A-Za-z0-9_-]{1,64})?",title)
        return reservation(m.group(1),"handoff",f"final-{rid}") if m and type(rid) is int and rid>0 else None
    m=RUN_TITLE.fullmatch(title)
    if not m or type(rid) is not int or rid<=0:
        return None
    # The prior successful operating pattern launched independent workout
    # collection after core/aux completion, including partial/failed runs.
    return reservation(m.group(1),"handoff" if m.group(2)=="postrace" else "workout",f"source-{rid}")

def request_target(request):
    day,phase,slot=(request[k] for k in ("race_day","phase","slot_id"))
    reservation(day,phase,slot)
    if phase=="sale-report":
        return SALE_REPORT,{"day":day},f"kyoto-market-sale-report:{day}"
    if phase=="handoff":
        return HANDOFF,{"race_day":day,"slot_id":slot},f"kyoto-handoff:{day}:{slot}"
    if phase=="final-odds":
        parent=slot[7:] if re.fullmatch(r"source-[1-9][0-9]*",slot) else "0"
        return FINAL,{"race_day":day,"slot_id":slot,"parent_run":parent},f"kyoto-final-odds:{day}:{slot}"
    if phase=="workout":
        return WORKOUT,{"race_day":day,"slot_id":slot},f"kyoto-workout:{day}:{slot}"
    if phase=="condition":
        return CONDITION,{"race_day":day,"slot_id":slot},f"kyoto-condition:{day}:{slot}"
    return SOURCE,{"race_day":day,"phase":phase,"slot_id":slot},f"kyoto-meeting:{day}:{phase}:{slot}"

def active_match(rows,title,repo,workflow):
    active={"queued","in_progress","waiting","pending","requested"}
    return [r["id"] for r in rows if type(r.get("id")) is int
            and r.get("head_repository",{}).get("full_name")==repo
            and r.get("head_branch")=="main" and r.get("event")=="workflow_dispatch"
            and str(r.get("path","")).split("@",1)[0]==".github/workflows/"+workflow
            and (r.get("display_title") or r.get("name"))==title and r.get("status") in active]

def historical_postrace_hint(day,repo,api):
    """Positive archive metadata is a discovery hint, never source certification.
    A past programme outage must not prevent acquiring a report for a known
    postrace archive. No JRA request is made here.
    """
    d=datetime.strptime(meeting_day(day),"%Y%m%d").date().isoformat()
    if repo!="papaneko-ai/kyoto-keiba-ai":return None
    paths=(SOURCE,"kyoto-20261128-29-postrace-evidence.yml")
    for workflow in paths:
        try:
            index=api(f"repos/{repo}/actions/workflows/{workflow}/runs?branch=main&created={d}&per_page=100")
            rows=index["workflow_runs"]
        except Exception:continue
        if not isinstance(rows,list):continue
        for row in rows:
            try:
                rid=row["id"];title=row.get("display_title") or row.get("name","")
                if (type(rid) is not int or rid<=0 or row["head_repository"]["full_name"]!=repo
                    or row["head_branch"]!="main" or row["status"]!="completed"
                    or row["event"] not in ("workflow_dispatch","schedule")
                    or row["path"].split("@",1)[0]!=".github/workflows/"+workflow):continue
                if workflow==SOURCE and not re.fullmatch(r"kyoto-meeting:"+day+r":postrace(?::[A-Za-z0-9_-]{1,64})?",title):continue
                inv=api(f"repos/{repo}/actions/runs/{rid}/artifacts?per_page=100")
                for a in inv["artifacts"]:
                    if (a.get("name")!=f"kyoto-postrace-{rid}-{day}" or a.get("expired") is not False
                        or type(a.get("id")) is not int or a["id"]<=0
                        or not re.fullmatch(r"sha256:[0-9a-f]{64}",a.get("digest",""))):continue
                    wr=a.get("workflow_run")
                    if wr is not None and (not isinstance(wr,dict) or wr.get("id")!=rid):continue
                    return {"state":"POSTRACE_ARCHIVE_DISCOVERY_HINT","day":day,"run_id":rid,"artifact_id":a["id"],"digest":a["digest"],"acquisition_proved":False}
            except (KeyError,TypeError,ValueError,AttributeError):continue
            except Exception:continue
    return None

def precore_window(day, now):
    # Only the supplemental 08:30 opportunity is subject to this admission.
    # 35 minutes before 09:15 = PC 20 + SP 12 + 3 minutes dispatch reserve.
    start=datetime.strptime(day,"%Y%m%d").replace(tzinfo=JST,hour=8,minute=30)
    return start<=now.astimezone(JST)<=start+timedelta(minutes=10)

def source_day_active(rows, day, repo, workflow):
    prefix="kyoto-meeting:"+day+":" if workflow==SOURCE else "kyoto-final-odds:"+day
    active={"queued","in_progress","waiting","pending","requested"}
    found=[]
    for row in rows:
        title=row.get("display_title") or row.get("name") or ""
        if (row.get("head_repository",{}).get("full_name")==repo and row.get("head_branch")=="main"
            and row.get("event")=="workflow_dispatch" and str(row.get("path","")).split("@")[0]==".github/workflows/"+workflow
            and row.get("status") in active and type(row.get("id")) is int
            and (title.startswith(prefix) if workflow==SOURCE else title==prefix or title.startswith(prefix+":"))):
            found.append(row["id"])
    return found

def route(request, *, repo, calendar, list_runs, dispatch, from_source_completion=False, prior_meeting=None, clock=lambda:datetime.now(timezone.utc)):
    workflow,inputs,title=request_target(request)
    receipt={"schema":"kyoto_meeting_reservation.v1","request":request,
             "workflow":workflow,"expected_run_title":title,"acquisition_proved":False,
             "dispatch_attempted":False,"issues":[]}
    if not from_source_completion:
        # Automatic routing uses the programme; manually dispatching either
        # collector directly or replaying old originals is always independent.
        try:observed=calendar(request["race_day"])
        except Exception as exc:observed={"state":"UNKNOWN_CALENDAR_ERROR","error_class":type(exc).__name__}
        if not isinstance(observed,dict):
            observed={"state":"UNKNOWN_CALENDAR_ERROR","error_class":"InvalidCalendarResult"}
        receipt["calendar"]=observed
        state=observed.get("state")
        if not isinstance(state,str):
            state="UNKNOWN_CALENDAR_ERROR"
            observed={**observed,"state":state,"error_class":"InvalidCalendarState"}
            receipt["calendar"]=observed
        # A cancelled meeting may still need return/correction/archive work.
        # Do not authorize a new pre-start acquisition on a cancelled meeting.
        cancelled_followup=state=="KYOTO_CANCELLED" and request["phase"] in ("postrace","handoff","sale-report","final-odds")
        if cancelled_followup:receipt["cancelled_meeting_followup"]=True
        if state!="KYOTO_PLANNED" and not cancelled_followup:
            hint=None
            if (request["phase"]=="sale-report" and state not in ("OTHER_VENUE_ONLY","NO_CENTRAL_MEETING_CONFIRMED","KYOTO_CANCELLED") and prior_meeting is not None):
                try:hint=prior_meeting(request["race_day"])
                except Exception as exc:receipt["issues"].append({"stage":"PRIOR_MEETING_HINT","error_class":type(exc).__name__})
            if (isinstance(hint,dict) and hint.get("state")=="POSTRACE_ARCHIVE_DISCOVERY_HINT"
                and hint.get("day")==request["race_day"] and hint.get("acquisition_proved") is False):
                receipt["planning_fallback"]=hint
            else:
                receipt["state"]={"OTHER_VENUE_ONLY":"NO_KYOTO_PLANNED",
                    "NO_CENTRAL_MEETING_CONFIRMED":"NO_CENTRAL_MEETING_PLANNED",
                    "KYOTO_CANCELLED":"KYOTO_MEETING_CANCELLED"}.get(state,"CALENDAR_UNRESOLVED")
                receipt["acquisition_expected"]=None if receipt["state"]=="CALENDAR_UNRESOLVED" else False
                receipt["source_failure"]=False
                receipt["calendar_decision_unresolved"]=receipt["state"]=="CALENDAR_UNRESOLVED"
                return receipt
    else:
        receipt["calendar"]={"state":"NOT_REQUIRED_FOR_ARCHIVE_REPLAY"}
    optional=request["phase"]=="daytime" and request["slot_id"]=="precore-utc-2330"
    if optional:
        checked=clock()
        receipt["optional_admission_utc"]=checked.astimezone(timezone.utc).isoformat()
        if not precore_window(request["race_day"],checked):
            receipt["state"]="OPTIONAL_PRECORE_DEFERRED_FOR_CORE_WINDOW"
            return receipt
    try:
        rows=list_runs(workflow)
        matching=active_match(rows,title,repo,workflow)
        if matching:
            receipt.update(state="EXACT_SLOT_ALREADY_ACTIVE",active_run_ids=matching)
            return receipt
        if optional:
            busy=source_day_active(rows,request["race_day"],repo,SOURCE)+source_day_active(list_runs(FINAL),request["race_day"],repo,FINAL)
            if busy:
                receipt.update(state="OPTIONAL_PRECORE_DEFERRED_FOR_ACTIVE_SOURCE",active_run_ids=sorted(set(busy)))
                return receipt
            if not precore_window(request["race_day"],clock()):
                receipt["state"]="OPTIONAL_PRECORE_DEFERRED_FOR_CORE_WINDOW"
                return receipt
    except Exception as exc:
        if optional:
            receipt.update(state="OPTIONAL_PRECORE_DEFERRED_FOR_QUEUE_UNKNOWN",error_class=type(exc).__name__)
            return receipt
        # Metadata lookup failure never vetoes an otherwise due dispatch.
        receipt["issues"].append({"stage":"ACTIVE_SLOT_LOOKUP","error_class":type(exc).__name__})
    receipt["dispatch_attempted"]=True
    try:
        dispatch(workflow,inputs)
        receipt["state"]="DISPATCH_ACCEPTED_NOT_RUN_PROOF"
    except Exception as exc:
        receipt.update(state="DISPATCH_FAILED",error_class=type(exc).__name__)
    return receipt

def route_opportunities(request, *, repo, calendar, list_runs, dispatch, from_source_completion=False, prior_meeting=None, checkpoint=None, clock=lambda:datetime.now(timezone.utc)):
    # The eight existing daytime/auxiliary opportunities also make the two
    # course-level source families available. No previous run or primary
    # dispatch failure vetoes the condition dispatch, or vice versa.
    observed={}
    receipts=[]
    def once(day):
        if day not in observed:
            try:result=calendar(day)
            except Exception as exc:result={"state":"UNKNOWN_CALENDAR_ERROR","error_class":type(exc).__name__}
            if not isinstance(result,dict):result={"state":"UNKNOWN_CALENDAR_ERROR","error_class":"InvalidCalendarResult"}
            # Do not propagate a transient transport failure to an independent
            # existing opportunity. Preserve HTTP refusal/rate-limit, redirects,
            # unknown HTML, and positive programme decisions without extra HTTP.
            transient=(result.get("state") in ("UNKNOWN_TRANSPORT","UNKNOWN_CALENDAR_ERROR")
                       and result.get("error_class") in ("TimeoutError","URLError","OSError",
                           "ConnectionError","ConnectionResetError","ConnectionAbortedError",
                           "ConnectionRefusedError","RemoteDisconnected","BrokenPipeError"))
            if not transient:observed[day]=result
            return result
        return observed[day]
    def one(req, *, replace_unattempted=None):
        receipt=route(req,repo=repo,calendar=once,list_runs=list_runs,dispatch=dispatch,
                     from_source_completion=from_source_completion,prior_meeting=prior_meeting,clock=clock)
        if replace_unattempted is None:
            receipts.append(receipt)
        else:
            receipt["recovered_from_calendar_receipt"]=replace_unattempted
            receipts[0]=receipt
        if checkpoint is not None:
            try:checkpoint(tuple(receipts))
            except Exception as exc:
                receipt["issues"].append({"stage":"ROUTER_CHECKPOINT","error_class":type(exc).__name__})
        return receipt
    primary=one(request)
    # Completed postrace (even failure) opens both independent archive paths.
    # A final-market completion opens a fresh handoff, never a dispatch loop.
    if from_source_completion and request["phase"]=="handoff" and re.fullmatch(r"source-[1-9][0-9]*",request["slot_id"]):
        one(reservation(request["race_day"],"final-odds",request["slot_id"]))
    if request["phase"] in ("daytime","auxiliary") and not from_source_completion:
        condition=one(reservation(request["race_day"],"condition",request["slot_id"]))
        # Reuse the exact positive programme recovered by the independent
        # condition route. No additional calendar request or repeat dispatch.
        if (primary["state"]=="CALENDAR_UNRESOLVED"
            and primary["dispatch_attempted"] is False
            and condition.get("calendar",{}).get("state")=="KYOTO_PLANNED"
            and observed.get(request["race_day"],{}).get("state")=="KYOTO_PLANNED"):
            one(request,replace_unattempted=primary)
    # P1: reuse the existing 08:30 JST condition opportunity, preserving
    # the eight original core/aux slots and source authorization boundaries.
    if (not from_source_completion and request["phase"]=="condition"
        and request["slot_id"]=="utc-2330"):
        early=one(reservation(request["race_day"],"daytime","precore-utc-2330"))
        if (primary["state"]=="CALENDAR_UNRESOLVED"
            and primary["dispatch_attempted"] is False
            and early.get("calendar",{}).get("state")=="KYOTO_PLANNED"
            and observed.get(request["race_day"],{}).get("state")=="KYOTO_PLANNED"):
            one(request,replace_unattempted=primary)
    # Reuse the existing evening opportunity, without a new provider timer.
    # Today's non-Kyoto status or failed handoff must not suppress yesterday's
    # completed-meeting official report. Publication and identity are
    # independently established by the report collector.
    if (not from_source_completion and request["phase"]=="handoff" and request["slot_id"]=="utc-1200"):
        previous=(datetime.strptime(request["race_day"],"%Y%m%d")-timedelta(days=1)).strftime("%Y%m%d")
        one(reservation(previous,"sale-report","next-day-report"))
    return receipts

def write_route_checkpoint(out, receipts):
    # Separate partial receipt: never mistaken for the complete router report.
    # Atomic replacement retains the preceding checkpoint if a write is interrupted.
    out=Path(out)
    tmp=None
    try:
        with tempfile.NamedTemporaryFile(mode="w",encoding="utf8",dir=out,
                                         prefix=".route-",delete=False) as f:
            tmp=Path(f.name)
            json.dump({"schema":"kyoto_router_opportunity_checkpoint.v1",
                       "router_run_id":os.environ.get("GITHUB_RUN_ID"),
                       "state":"PARTIAL_OPPORTUNITIES","acquisition_proved":False,
                       "receipts":list(receipts)},f,ensure_ascii=False,sort_keys=True)
            f.write("\n")
            f.flush()
            os.fsync(f.fileno())
        tmp.replace(out/"opportunity_checkpoint.json")
    finally:
        if tmp is not None:tmp.unlink(missing_ok=True)

def gh_api(path, *, payload=None):
    args=["gh","api",path]
    if payload is not None:args.extend(["--method","POST","--input","-"])
    result=subprocess.run(args,input=json.dumps(payload) if payload is not None else None,
                          text=True,capture_output=True,check=True,timeout=30)
    return json.loads(result.stdout) if result.stdout.strip() else None

def main():
    repo=os.environ["GITHUB_REPOSITORY"]
    event_name=os.environ["GITHUB_EVENT_NAME"]
    event=json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_text(encoding="utf8"))
    out=Path("reservation-receipt");out.mkdir(exist_ok=True)
    native_timing=None
    if event_name=="schedule":
        request,native_timing=native_run_reservation(event["schedule"],repo=repo,
            run_id=os.environ.get("GITHUB_RUN_ID"),head_sha=os.environ.get("GITHUB_SHA"),
            observed_utc=datetime.now(timezone.utc),api=gh_api)
        # Save the identity before calendar/dispatch calls, including if interrupted.
        (out/"native_timing.json").write_text(json.dumps({"request":request,**native_timing},sort_keys=True)+"\n",encoding="utf8")
    elif event_name=="workflow_dispatch":
        i=event["inputs"];request=reservation(i["race_day"],i["phase"],i["slot_id"])
    elif event_name=="workflow_run":
        request=trusted_source_handoff(event,repo)
    else:raise ValueError("unexpected routing event")
    if request is None:
        receipt={"state":"NO_POSTRACE_HANDOFF_EVENT","acquisition_proved":False,"dispatch_attempted":False}
    else:
        receipts=route_opportunities(request,repo=repo,calendar=lambda day:observe_official_calendar(day,evidence_dir=out/"calendar-originals"),
            list_runs=lambda f:gh_api(f"repos/{repo}/actions/workflows/{f}/runs?branch=main&per_page=100")["workflow_runs"],
            dispatch=lambda f,i:gh_api(f"repos/{repo}/actions/workflows/{f}/dispatches",payload={"ref":"main","inputs":i}),
            from_source_completion=event_name=="workflow_run",prior_meeting=lambda day:historical_postrace_hint(day,repo,gh_api),
            checkpoint=lambda rows:write_route_checkpoint(out,rows))
        receipt=receipts[0]
        receipt["independent_opportunities"]=receipts[1:]
    receipt["router_run_id"]=os.environ.get("GITHUB_RUN_ID")
    receipt["router_event"]=event_name
    if native_timing is not None:receipt["native_timing"]=native_timing
    (out/"receipt.json").write_text(json.dumps(receipt,ensure_ascii=False,sort_keys=True,indent=2)+"\n",encoding="utf8")
    print(json.dumps(receipt,ensure_ascii=False,sort_keys=True))
    # A failed dispatch or unresolved calendar has a retained failure receipt,
    # not an acquisition success. Independent later/manual lanes are unaffected.
    states=[receipt["state"],*(x["state"] for x in receipt.get("independent_opportunities",[]))]
    return 1 if any(x in ("DISPATCH_FAILED","CALENDAR_UNRESOLVED") for x in states) else 0

if __name__=="__main__":sys.exit(main())
