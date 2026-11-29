"""Isolated historical-only market original acquisition; no prestart/model credit."""
import argparse,hashlib,io,json,os,subprocess,tempfile,zipfile
from datetime import datetime,timedelta,timezone
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import build_opener,HTTPCookieProcessor
from http.cookiejar import CookieJar
from bs4 import BeautifulSoup
from diagnostics.jra_one_shot_market_capture import (
    exact_odds_action,http_fetch,RequestPacer,NoRedirect,isolated_market_failure,
    prepare_empty_original_directory,persist_original_once,persist_receipt_once)
from diagnostics.jra_market_source_chain import _html_race_identity
from diagnostics.jra_official_market_navigation import find_market_links
from diagnostics.jra_odds_phase import source_odds_phase
from diagnostics.jra_odds_matrix_parser import parse_matrix
from diagnostics.kyoto_g06_roster_aware_bracket import parse_bracket_with_roster
from diagnostics.kyoto_g03_independent_partial import verify_partial
from diagnostics.kyoto_g03_to_g06_input_adapter import records_from_g03
from diagnostics.kyoto_nov15_encrypted_evidence import encrypt_evidence,decrypt_evidence,DAY

REPO="papaneko-ai/kyoto-keiba-ai"
TARGET="20261129"
RACE=1
RID=46205662799
AID=15288175085
ZIP_SHA="43b70abc77543b28eeecfb67758b314db92dd123930e744783647afb6997954f"
MARKETS=("quinella","bracket_quinella")
FILES={"quinella":"official_quinella_odds.html","bracket_quinella":"official_bracket_quinella_odds.html"}
JST=timezone(timedelta(hours=9))
def sha(raw):return hashlib.sha256(raw).hexdigest()
def utc(s):
    t=datetime.fromisoformat(s.replace("Z","+00:00"))
    if t.utcoffset()!=timedelta(0):raise ValueError("not_utc")
    return t
def final_phase(raw):
    soup=BeautifulSoup(raw.decode("cp932",errors="replace"),"html.parser")
    # Actual PC pages have two .cell.time fields: scheduled start under
    # the race heading, and odds state inside the refresh-line container.
    # The generic caution/footer is not a state, and neither is start time.
    fields=soup.select("#contentsBody .race_header .refresh_line div.cell.time strong")
    return (len(fields)==1 and fields[0].get_text(" ",strip=True)=="最終オッズ"
            and source_odds_phase(raw)=="FINAL")
def inspect(raw,market,spec,registered):
    result={"state":"ORIGINAL_SAVED","final_page_observed":False,"matrix_parsed":False}
    if not _html_race_identity(raw,spec.race_day,spec.venue,spec.race_number):
        result["reason"]="RACE_IDENTITY_UNPROVED";return result
    if not final_phase(raw):
        result["reason"]="STRUCTURED_FINAL_PHASE_UNPROVED";return result
    result.update(state="FINAL_PAGE_OBSERVED",final_page_observed=True)
    try:
        parsed=parse_matrix(raw,market,expected_runners=len(registered)) if market=="quinella" else parse_bracket_with_roster(raw,registered)
        if parsed.get("historical_final_detected") is not True:raise ValueError("phase_mismatch")
        result.update(state="FINAL_MATRIX_PARSED_HISTORICAL_RESEARCH_ONLY",matrix_parsed=True,pair_count=parsed["pair_count"])
    except Exception as e:result["parse_error_class"]=type(e).__name__
    return result

def collect(root,card,record,card_evidence,fetch,clock):
    root=prepare_empty_original_directory(root)
    spec=record["race_spec"]
    receipt={"schema":"kyoto_final_market_research.v1","day":spec.race_day,"race":spec.race_number,
             "source_card":card_evidence,"requests":[],"markets":{},"http_attempts":0,
             "scope":"HISTORICAL_RESEARCH_ONLY","prestart_credit":0,"prediction_ready":False,
             "training_ready":False,"full_acquisition_certified":False}
    def request(token,referer,filename):
        receipt["http_attempts"]+=1
        page=fetch(url,cname=token,referer=referer)
        raw=page["raw"]
        persist_original_once(root,filename,raw,page)
        receipt["requests"].append({"file":filename,**{k:v for k,v in page.items() if k!="raw"}})
        if (page.get("requested_url")!=url or page.get("response_url")!=url or page.get("method")!="POST"
            or page.get("observed_action_token")!=token or page.get("http_status")!=200
            or page.get("bytes")!=len(raw) or utc(page["captured_at_utc"])<start
            or utc(page["captured_at_utc"]).astimezone(JST).strftime("%Y%m%d")!=spec.race_day):
            raise ValueError("historical_response_identity")
        return raw
    try:
        spec.validate(require_channels=("PC",))
        start=utc(record["verified_start_utc"]);now=utc(clock())
        if (now<start or now.astimezone(JST).strftime("%Y%m%d")!=spec.race_day
            or utc(card_evidence["captured_at_utc"])>=start
            or card_evidence["sha256"]!=sha(card) or card_evidence["source_url"]!=spec.pc_racecard_url
            or not _html_race_identity(card,spec.race_day,spec.venue,spec.race_number)):
            raise ValueError("historical_input_identity")
        persist_original_once(root,"official_racecard.html",card,card_evidence)
        host=urlsplit(spec.pc_racecard_url).hostname
        url=f"https://{host}/JRADB/accessO.html"
        token=exact_odds_action(card,"PC",race_day=spec.race_day,race_number=spec.race_number)
        menu=request(token,spec.pc_racecard_url,"official_odds_menu.html")
        if not _html_race_identity(menu,spec.race_day,spec.venue,spec.race_number):
            raise ValueError("menu_identity_unproved")
        if source_odds_phase(menu)=="NOT_PUBLISHED":
            receipt["state"]="OFFICIAL_NOT_PUBLISHED";return receipt
        links=find_market_links(menu,expected_race_day=spec.race_day,expected_race_number=spec.race_number,
                                expected_host=host,allow_partial=True)
        for market in MARKETS:
            if market not in links["markets"]:
                receipt["markets"][market]={"state":"NO_OBSERVED_LINK"};continue
            try:
                link=links["markets"][market]
                if link["official_post_url"]!=url:raise ValueError("unobserved_origin")
                raw=request(link["cname"],url,FILES[market])
                receipt["markets"][market]=inspect(raw,market,spec,record["active_runners"])
            except Exception as e:
                local=isolated_market_failure(e) and not (isinstance(e,HTTPError) and e.headers and e.headers.get("Retry-After"))
                receipt["markets"][market]={"state":"REQUEST_OR_EVIDENCE_FAILURE","error_class":type(e).__name__,
                                            "local_transport_failure":local}
                if isinstance(e,HTTPError):receipt["markets"][market]["http_status"]=e.code
                if not local:break
        receipt["state"]="HISTORICAL_ORIGINAL_RESEARCH_COMPLETE"
    except Exception as e:
        receipt.update(state="HISTORICAL_RESEARCH_PARTIAL",error_class=type(e).__name__)
        if isinstance(e,HTTPError):receipt["http_status"]=e.code
    finally:
        persist_receipt_once(root,"receipt.json",receipt)
    return receipt

def input_archive(root,key):
    raw=subprocess.check_output(["gh","api",f"repos/{REPO}/actions/artifacts/{AID}/zip"],timeout=30)
    if len(raw)!=3431661 or sha(raw)!=ZIP_SHA:raise ValueError("input_zip_digest")
    root=Path(root);cipher=root/"cipher";cipher.mkdir()
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        members=[i for i in z.infolist() if not i.is_dir()]
        if len(members)!=2 or {Path(i.filename).name for i in members}!={"manifest.json","originals.tar.gz.aesgcm"}:raise ValueError("input_members")
        for i in members:
            if not 0<i.file_size<=10_000_000 or ".." in Path(i.filename).parts:raise ValueError("input_size")
            (cipher/Path(i.filename).name).write_bytes(z.read(i))
    original=root/"original"
    decrypt_evidence(cipher,original,key_hex=key,repo=REPO,run_id=str(RID))
    if RACE not in verify_partial(original,expected_day=TARGET)["verified_race_numbers"]:raise ValueError("input_race_unverified")
    record=records_from_g03(original,day=TARGET,skip_invalid_races=True)[RACE]
    if not record:raise ValueError("input_record_unverified")
    item=json.loads((original/"g03_receipt.json").read_text(encoding="utf8"))["races"][str(RACE)]
    card=(original/f"g03_official_racecard_{RACE:02d}.html").read_bytes()
    evidence={"run_id":RID,"artifact_id":AID,"artifact_sha256":ZIP_SHA,"sha256":item["original_sha256"],
              "source_url":item["source_url"],"captured_at_utc":item["captured_at_utc"]}
    return card,record,evidence

def main():
    p=argparse.ArgumentParser();p.add_argument("--out",type=Path,required=True);a=p.parse_args()
    repo=os.environ.get("GITHUB_REPOSITORY");rid=os.environ.get("GITHUB_RUN_ID","");key=os.environ.get("ARCHIVE_KEY","")
    now=datetime.now(JST)
    if (repo!=REPO or not rid.isdigit() or DAY!=TARGET or os.environ.get("KYOTO_FINAL_MARKET_RESEARCH_APPROVED")!="YES"
        or os.environ.get("GITHUB_EVENT_NAME")!="push" or os.environ.get("GITHUB_REF")!="refs/heads/proof/impl45-historical-final-market-20261129"
        or now.strftime("%Y%m%d")!=TARGET or not 15<=now.hour<18):raise ValueError("one_off_research_not_authorized")
    with tempfile.TemporaryDirectory() as d:
        root=Path(d);card,record,evidence=input_archive(root,key);raw=root/"research"
        opener=build_opener(NoRedirect(),HTTPCookieProcessor(CookieJar()));pacer=RequestPacer()
        def fetch(url,*,cname,referer):
            return http_fetch(opener,"PC",url,cname=cname,referer=referer,pacer=pacer)
        report=collect(raw,card,record,evidence,fetch,lambda:datetime.now(timezone.utc).isoformat())
        encrypt_evidence(raw,a.out,key_hex=key,repo=REPO,run_id=rid)
        print("HISTORICAL_FINAL_RESEARCH",json.dumps({k:report[k] for k in ("state","day","race","http_attempts","markets","prestart_credit","prediction_ready")},sort_keys=True))
if __name__=="__main__":main()
