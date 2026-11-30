"""Independent official moisture fragment; historical measurement != prestart availability."""
import argparse,json,os,re,tempfile
from datetime import datetime,timezone,timedelta
from decimal import Decimal
from hashlib import sha256
from pathlib import Path
from urllib.request import Request,build_opener
from urllib.error import HTTPError
from bs4 import BeautifulSoup
from diagnostics.kyoto_nov15_encrypted_evidence import encrypt_evidence,decrypt_evidence,DAY
from diagnostics.kyoto_acquisition_context import require_meeting_day
from diagnostics.kyoto_nov15_two_original_observer import NoRedirect

URL="https://www.jra.go.jp/keiba/baba/_data_moist.html"
REPO="papaneko-ai/kyoto-keiba-ai"
ORIGINAL="g05_official_moisture_fragment.html"
SCHEMA="kyoto_impl44_moisture_capture.v1"
JST=timezone(timedelta(hours=9))
FIELDS={("turf","mg"):"turf_moisture_finish_pct",("turf","m4c"):"turf_moisture_turn4_pct",
        ("dirt","mg"):"dirt_moisture_finish_pct",("dirt","m4c"):"dirt_moisture_turn4_pct"}
MAX=1_500_000

def utc(v):
    t=datetime.fromisoformat(v.replace("Z","+00:00"))
    if t.utcoffset()!=timedelta(0):raise ValueError("non_utc")
    return t.astimezone(timezone.utc)

def parse_original(raw,day,source_url,captured_at_utc):
    if source_url!=URL or type(raw) is not bytes or not 0<len(raw)<=MAX:raise ValueError("source_identity_or_size")
    target=datetime.strptime(day,"%Y%m%d").date();captured=utc(captured_at_utc)
    if not 0<=(captured.astimezone(JST).date()-target).days<=31:raise ValueError("target_outside_recent_window")
    try: text=raw.decode("utf-8-sig");encoding="utf8"
    except UnicodeDecodeError:text=raw.decode("cp932");encoding="cp932"
    soup=BeautifulSoup(text,"html.parser")
    roots=soup.find_all("div",id="moist_data_list")
    if len(roots)!=1:raise ValueError("moisture_root_ambiguous")
    venues=[x for x in roots[0].find_all("div",recursive=False) if x.get("title")=="京都"]
    if len(venues)!=1:raise ValueError("venue_identity")
    out={"schema":"kyoto_impl44_official_moisture.v1","day":day,"venue":"京都",
         "source_url":source_url,"source_sha256":sha256(raw).hexdigest(),"bytes":len(raw),
         "captured_at_utc":captured.isoformat(),"encoding":encoding,
         "measurement_year_basis":"recent_capture_and_printed_weekday",
         "official_publication_time_verified":False,"prediction_ready":False,
         "observations":[],"rejected_target_rows":[]}
    for i,row in enumerate(venues[0].find_all("div",class_="unit",recursive=False)):
        times=row.find_all("div",class_="time",recursive=False)
        if len(times)!=1:continue
        label=times[0].get_text(" ",strip=True)
        m=re.fullmatch(r"(\d{1,2})月(\d{1,2})日[（(]([月火水木金土日])曜[）)]\s*(\d{1,2})時(\d{2})分",label)
        if not m:continue
        month,date,weekday,hour,minute=m.groups()
        if (int(month),int(date))!=(target.month,target.day):continue
        try:
            if weekday!="月火水木金土日"[target.weekday()]:raise ValueError("weekday")
            measured=datetime(target.year,target.month,target.day,int(hour),int(minute),tzinfo=JST).astimezone(timezone.utc)
            if measured>captured:raise ValueError("future_measurement")
        except ValueError:
            out["rejected_target_rows"].append({"row":i,"reason":"MEASUREMENT_TIME_INVALID"});continue
        fields={};missing=[]
        for (surface,location),name in FIELDS.items():
            try:
                blocks=row.find_all("div",class_=surface,recursive=False)
                if len(blocks)!=1:raise ValueError("ambiguous_surface")
                values=blocks[0].find_all("span",class_=location,recursive=False)
                if len(values)!=1 or values[0].find(True):raise ValueError("ambiguous_location")
                val=values[0].get_text(" ",strip=True)
                if not re.fullmatch(r"(?:\d{1,2}(?:\.\d+)?|100(?:\.0+)?)",val):raise ValueError("invalid_value")
                amount=Decimal(val)
                if not 0<=amount<=100:raise ValueError("range")
                fields[name]=format(amount.normalize(),"f")
            except (ValueError,TypeError,AttributeError):missing.append(name)
        out["observations"].append({"measurement_utc":measured.isoformat(),"measurement_label":label,
                                     "fields":fields,"missing_fields":missing})
    return out

def capture(root,day,fetch,clock,*,checkpoint=None):
    require_meeting_day(day)
    root=Path(root);root.mkdir()
    before=utc(clock());receipt={"schema":SCHEMA,"day":day,"source_url":URL,
        "requested_at_utc":before.isoformat(),"http_attempts":1,"state":"REQUEST_FAILED","prediction_ready":False}
    try:
        raw=fetch(URL);stamp=utc(clock())
        if type(raw) is not bytes or not 0<len(raw)<=MAX:raise ValueError("source_size")
        (root/ORIGINAL).write_bytes(raw)
        receipt.update(state="ORIGINAL_SAVED",captured_at_utc=stamp.isoformat(),source_sha256=sha256(raw).hexdigest(),bytes=len(raw))
        # Preserve the captured original independently of semantic parsing.
        if checkpoint is not None:
            try:
                (root/"receipt.json").write_text(json.dumps(receipt,ensure_ascii=False,sort_keys=True)+"\n",encoding="utf8")
                checkpoint(root)
            except Exception as exc:
                receipt["checkpoint_error_class"]=type(exc).__name__
        if stamp<before:raise ValueError("time_order")
        receipt["observation"]=parse_original(raw,day,URL,stamp.isoformat())
        receipt["state"]="ORIGINAL_PARSED"
    except Exception as exc:
        receipt["error_class"]=type(exc).__name__
        if isinstance(exc,HTTPError):receipt["http_status"]=exc.code
    (root/"receipt.json").write_text(json.dumps(receipt,ensure_ascii=False,sort_keys=True)+"\n",encoding="utf8")
    return receipt

def replay(root,day):
    """Re-open authenticated capture or the fixed isolated source research."""
    root=Path(root);rp=root/"receipt.json";op=root/ORIGINAL
    if any(p.is_symlink() or not p.is_file() or not 0<p.stat().st_size<=MAX for p in (rp,op)):raise ValueError("missing_original")
    r=json.loads(rp.read_text(encoding="utf8"));raw=op.read_bytes()
    if (r.get("schema") not in (SCHEMA,"kyoto_moisture_source_probe.v1") or r.get("day")!=day
        or r.get("source_url")!=URL or r.get("http_attempts")!=1 or r.get("prediction_ready") is not False
        or r.get("source_sha256")!=sha256(raw).hexdigest() or r.get("bytes")!=len(raw)):
        raise ValueError("receipt_identity")
    requested=utc(r["requested_at_utc"]);captured=utc(r["captured_at_utc"])
    if requested>captured:raise ValueError("time_order")
    obs=parse_original(raw,day,URL,captured.isoformat())
    # Original bytes are authoritative; an older interpretation cannot veto replay.
    return obs

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--day",required=True,type=require_meeting_day);p.add_argument("--out",type=Path)
    p.add_argument("--checkpoint-out",type=Path)
    p.add_argument("--replay-cipher",type=Path);p.add_argument("--source-run-id")
    a=p.parse_args();repo=os.environ.get("GITHUB_REPOSITORY",REPO);key=os.environ.get("ARCHIVE_KEY","")
    if repo!=REPO or DAY!=a.day or not re.fullmatch(r"[a-fA-F0-9]{64}",key):raise ValueError("source_environment")
    with tempfile.TemporaryDirectory(prefix="kyoto_moisture_") as d:
        raw=Path(d)/"raw"
        if a.replay_cipher is not None:
            if not str(a.source_run_id).isdigit():raise ValueError("source_run_id")
            decrypt_evidence(a.replay_cipher,raw,key_hex=key,repo=repo,run_id=a.source_run_id,day=a.day)
            print(json.dumps(replay(raw,a.day),ensure_ascii=True,sort_keys=True));return
        # Source-only capture; the caller must explicitly authorize the separate
        # acquisition slot. A future day uses the verified meeting configuration.
        rid=os.environ.get("GITHUB_RUN_ID","");now=lambda:datetime.now(timezone.utc)
        if (a.out is None or not rid.isdigit() or os.environ.get("KYOTO_MOISTURE_HTTP_APPROVED")!="YES"
            or os.environ.get("GITHUB_EVENT_NAME") not in ("workflow_run","workflow_dispatch","schedule")
            or os.environ.get("KYOTO_TARGET_DAY")!=a.day):raise ValueError("moisture_capture_not_authorized")
        def fetch(url):
            if url!=URL:raise ValueError("origin")
            req=Request(url,headers={"Accept":"text/html","User-Agent":"Mozilla/5.0"},method="GET")
            with build_opener(NoRedirect()).open(req,timeout=20) as r:
                if r.geturl()!=url or r.status!=200 or "html" not in r.headers.get("Content-Type","").lower():raise ValueError("response_identity")
                return r.read(MAX+1)
        if a.checkpoint_out is not None and a.checkpoint_out.resolve()==a.out.resolve():
            raise ValueError("condition_checkpoint_destination_conflict")
        checkpoint=(lambda root:encrypt_evidence(root,a.checkpoint_out,key_hex=key,repo=repo,run_id=rid,day=a.day)) if a.checkpoint_out is not None else None
        r=capture(raw,a.day,fetch,lambda:now().isoformat(),checkpoint=checkpoint)
        encrypt_evidence(raw,a.out,key_hex=key,repo=repo,run_id=rid,day=a.day)
        print(json.dumps({"day":a.day,"state":r["state"],"http_attempts":1,"prediction_ready":False}))
if __name__=="__main__":main()
