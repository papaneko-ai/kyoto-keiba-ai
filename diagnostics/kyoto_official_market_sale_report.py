"""Official static day report acquisition and replay. No prestart odds credit.
Only observed index links; exactly bounded GETs; preserve original bytes even
on extraction failure. Reports are encrypted using a purpose-bound envelope.
"""
import argparse,hashlib,json,os,re,secrets,unicodedata
from datetime import date,datetime,timedelta,timezone
from pathlib import Path
from urllib.parse import urljoin,urlsplit
from urllib.request import Request,build_opener,HTTPRedirectHandler
from xml.etree import ElementTree as ET

INDEX="https://www.jra.go.jp/datafile/seiseki/report/"
JST=timezone(timedelta(hours=9))
SCHEMA="kyoto_official_market_sale_report.v1"
MAX_INDEX=2_000_000
MAX_PDF=15_000_000
MAX_XML=30_000_000
def compact(s):return re.sub(r"\s+","",unicodedata.normalize("NFKC",s))
def sha(b):return hashlib.sha256(b).hexdigest()
def canon(o):return json.dumps(o,sort_keys=True,ensure_ascii=True,separators=(",",":"),allow_nan=False).encode()
def day_date(day):
    if not re.fullmatch(r"20[0-9]{6}",day):raise ValueError("day")
    return date(int(day[:4]),int(day[4:6]),int(day[6:]))
def official_pdf_url(url,year):
    u=urlsplit(url)
    return (u.scheme=="https" and u.netloc=="www.jra.go.jp" and not u.query and not u.fragment
            and re.fullmatch(r"/datafile/seiseki/report/"+str(year)+r"/[A-Za-z0-9_-]+\.pdf",u.path) is not None)
def discover(raw,day):
    from bs4 import BeautifulSoup
    d=day_date(day)
    soup=BeautifulSoup(raw,"html.parser")
    if not any(compact(h.get_text())=="年度別全成績"+str(d.year)+"年" for h in soup.find_all("h2")):
        raise ValueError("index_year_unverified")
    current=None;links=[]
    for node in soup.find_all(["h3","a"]):
        if node.name=="h3":
            m=re.fullmatch(r"(\d{1,2})月(\d{1,2})日(?:\([^)]*\))?",compact(node.get_text()))
            current=(int(m[1]),int(m[2])) if m else None
        elif current==(d.month,d.day):
            m=re.fullmatch(r"(\d+)回京都(\d+)日(?:\(PDF[:：][^)]*\))?",compact(node.get_text()))
            if m:
                url=urljoin(INDEX,node.get("href",""))
                if not official_pdf_url(url,d.year):raise ValueError("invalid_observed_pdf_link")
                links.append((url,int(m[1]),int(m[2])))
    if not links:return None
    if len(set(links))!=1:raise ValueError("ambiguous_day_report")
    url,meeting,meeting_day=links[0]
    return {"url":url,"meeting":meeting,"meeting_day":meeting_day}
class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):return None
def get(url,limit,*,opener=None):
    opener=opener or build_opener(NoRedirect())
    with opener.open(Request(url,headers={"User-Agent":"Kyoto research evidence reader/1.0","Accept":"application/pdf,text/html"}),timeout=20) as response:
        if response.geturl()!=url or response.status!=200:raise ValueError("source_response_identity")
        raw=response.read(limit+1)
    if not 0<len(raw)<=limit:raise ValueError("source_size")
    return raw
PDF_ENGINE_VERSION="1.26.5"
def pdf_xml(raw):
    """Native word coordinates; the exact alternate-engine proof recovered
    Japanese numeric glyphs which Poppler could not recover (run46225473250).
    Never infer a race identity from page order or drop unavailable digits.
    """
    if not isinstance(raw,bytes) or not raw.startswith(b"%PDF-") or not 0<len(raw)<=MAX_PDF:raise ValueError("pdf_original")
    import pymupdf as fitz
    if fitz.VersionBind!=PDF_ENGINE_VERSION:raise ValueError("pdf_engine_version")
    root=ET.Element("doc")
    word_count=0
    with fitz.open(stream=raw,filetype="pdf") as d:
        if not 1<=len(d)<=30 or d.needs_pass:raise ValueError("pdf_page_inventory")
        for p in d:
            page=ET.SubElement(root,"page",width=str(p.rect.width),height=str(p.rect.height))
            for x0,y0,x1,y1,word,*_ in p.get_text("words",sort=False):
                if not word:continue
                word_count+=1
                if word_count>200000 or len(word)>5000:raise ValueError("pdf_word_limit")
                el=ET.SubElement(page,"word",xMin=str(x0),yMin=str(y0),xMax=str(x1),yMax=str(y1))
                el.text=word
    xml=xml_safe(ET.tostring(root,encoding="utf-8"))
    if not 0<len(xml)<=MAX_XML:raise ValueError("bbox_size")
    return xml
def xml_safe(xml):
    # Poppler emits control glyphs for circled runner numbers. XML 1.0
    # forbids these even when encoded as numeric character references.
    # Replace with a visible sentinel, never delete/concatenate characters.
    text=xml.decode("utf-8",errors="strict")
    def permitted(n):
        return n in (9,10,13) or 32<=n<=0xd7ff or 0xe000<=n<=0xfffd or 0x10000<=n<=0x10ffff
    text="".join(c if permitted(ord(c)) else "\ufffd" for c in text)
    def numeric(m):
        n=int(m[1][1:],16) if m[1].startswith("x") else int(m[1])
        return m[0] if permitted(n) else "\ufffd"
    return re.sub(r"&#(x[0-9a-fA-F]{1,8}|[0-9]{1,8});",numeric,text).encode("utf-8")
def panels(xml):
    if len(xml)>MAX_XML:raise ValueError("bbox_size")
    pages=ET.fromstring(xml_safe(xml)).findall(".//{*}page")
    if not 1<=len(pages)<=30:raise ValueError("page_inventory")
    for pageno,p in enumerate(pages,1):
        width=float(p.attrib["width"]);height=float(p.attrib["height"])
        if not 400<=width<=2000 or not 300<=height<=2000 or width<=height:continue
        for side,lo,hi in (("LEFT",0,width/2),("RIGHT",width/2,width)):
            words=[]
            for w in p.findall(".//{*}word"):
                x0,y0,x1,y1=(float(w.attrib[k]) for k in ("xMin","yMin","xMax","yMax"))
                if lo<=x0<x1<=hi and 0<=y0<y1<=height:
                    words.append((x0,y0,x1,y1,w.text or ""))
            # Group by vertical midpoint, never merge across the page centre.
            rows=[]
            for w in sorted(words,key=lambda x:((x[1]+x[3])/2,x[0])):
                center=(w[1]+w[3])/2
                if rows and abs(rows[-1][0]-center)<=2.6:rows[-1][1].append(w)
                else:rows.append((center,[w]))
            result=[]
            for _,row in rows:
                ordered=sorted(row,key=lambda x:x[0]);s=compact("".join(w[4] for w in ordered))
                if s:result.append({"text":s,"bbox":[round(min(w[0] for w in row),2),round(min(w[1] for w in row),2),round(max(w[2] for w in row),2),round(max(w[3] for w in row),2)]})
            yield pageno,side,result
def inspect_panel(rows,day,meeting,meeting_day):
    d=day_date(day)
    heading=re.compile(rf"{d.month}月{d.day}日.*?\({d.year}年{meeting}京都\)第{meeting_day}日第([1-9]|1[0-2])競走")
    hits=[(i,heading.search(x["text"])) for i,x in enumerate(rows) if heading.search(x["text"])]
    if len(hits)!=1:return None
    start,match=hits[0];race=int(match[1])
    block=rows[start+1:]
    # Both separate cells must carry the official explicit negative. The first
    # is a turnover row with colon labels, the second a payout row without
    # colon labels. The adjacent positive markets must also be recognizable.
    def turnover(s):
        return ("単勝:" in s and "複勝:" in s and "枠連:" in s)
    def payout(s):
        return "単勝" in s and "複勝" in s and "枠連" in s and "枠連:" not in s
    a=[(i,x) for i,x in enumerate(block) if turnover(x["text"])]
    b=[(i,x) for i,x in enumerate(block) if payout(x["text"])]
    state="NOT_ESTABLISHED";evidence={}
    if len(a)==1 and len(b)==1 and a[0][0]<b[0][0]:
        ai,ar=a[0];bi,br=b[0]
        between="".join(x["text"] for x in block[max(0,ai-1):bi+3])
        # '売得金' and '払戻金・給付金' may span table rows.
        sections=("売得金" in between and ("払戻金" in between or "給付金" in between))
        sale=re.search(r"枠連:発売なし$",ar["text"])
        pay=re.search(r"枠連発売なし$",br["text"])
        positive=re.search(r"枠連:[1-9][0-9,]*円",ar["text"])
        positive_pay=re.search(r"枠連(?:\([^)]*\)|[0-9]+[-－ー][0-9]+)[0-9,]+円",br["text"])
        if sections and (sale or pay) and (positive or positive_pay):
            state="CONFLICT"
        elif sections and sale and pay:
            state="NOT_OFFERED_EXPLICIT_BOTH_SECTIONS"
        elif sections and positive:
            state="OFFERED_POSITIVE_TURNOVER"
        if state!="NOT_ESTABLISHED":
            evidence={"turnover_bbox":ar["bbox"],"payout_bbox":br["bbox"],"turnover_row_sha256":sha(ar["text"].encode()),"payout_row_sha256":sha(br["text"].encode()),"heading_bbox":rows[start]["bbox"]}
    return race,{"state":state,**evidence}
def parse_xml(xml,day,meeting,meeting_day):
    inventory={};duplicates=set()
    for page,side,rows in panels(xml):
        result=inspect_panel(rows,day,meeting,meeting_day)
        if result is None:continue
        race,row=result
        if race in inventory:duplicates.add(race)
        else:inventory[race]={"page":page,"panel":side,**row}
    for race in duplicates:inventory[race]={"state":"CONFLICT_DUPLICATE_RACE"}
    return {"races":{str(r):inventory.get(r,{"state":"NOT_ESTABLISHED"}) for r in range(1,13)},"identified_races":sorted(inventory)}
def parse_pdf(raw,day,meeting,meeting_day):
    return parse_xml(pdf_xml(raw),day,meeting,meeting_day)
def seal(raws,meta,out,key_hex,run_id):
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    if not re.fullmatch(r"[0-9a-fA-F]{64}",key_hex) or not str(run_id).isdigit():raise ValueError("archive_identity")
    if set(raws)-{"index.html","report.pdf"}:raise ValueError("archive_member")
    import base64
    doc={"meta":meta,"members":{k:base64.b64encode(v).decode("ascii") for k,v in raws.items()}}
    aad=canon({"schema":SCHEMA,"repo":"papaneko-ai/kyoto-keiba-ai","run_id":str(run_id),"day":meta["day"]})
    nonce=secrets.token_bytes(12);encrypted=AESGCM(bytes.fromhex(key_hex)).encrypt(nonce,canon(doc),aad)
    out=Path(out);out.mkdir(exist_ok=False)
    (out/"originals.aesgcm").write_bytes(encrypted)
    (out/"manifest.json").write_bytes(canon({"schema":SCHEMA,"run_id":str(run_id),"day":meta["day"],"nonce":nonce.hex(),"ciphertext_sha256":sha(encrypted),"members":{k:{"sha256":sha(v),"bytes":len(v)} for k,v in raws.items()}})+b"\n")
def reopen(out,key_hex,run_id,day):
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    import base64
    root=Path(out);m=json.loads((root/"manifest.json").read_bytes());cipher=(root/"originals.aesgcm").read_bytes()
    if (m["schema"]!=SCHEMA or m["run_id"]!=str(run_id) or m["day"]!=day or sha(cipher)!=m["ciphertext_sha256"]
        or not re.fullmatch(r"[0-9a-fA-F]{64}",key_hex) or not 0<len(cipher)<=25_000_000):raise ValueError("archive_identity")
    aad=canon({"schema":SCHEMA,"repo":"papaneko-ai/kyoto-keiba-ai","run_id":str(run_id),"day":day})
    doc=json.loads(AESGCM(bytes.fromhex(key_hex)).decrypt(bytes.fromhex(m["nonce"]),cipher,aad))
    raws={k:base64.b64decode(v,validate=True) for k,v in doc["members"].items()}
    if {k:{"sha256":sha(v),"bytes":len(v)} for k,v in raws.items()}!=m["members"] or doc["meta"]["day"]!=day:raise ValueError("archive_hash")
    return raws,doc["meta"]
def collect(day,out,key_hex,run_id,*,fetch=get,clock=lambda:datetime.now(timezone.utc)):
    d=day_date(day)
    if clock().astimezone(JST).date()<=d:raise ValueError("next_day_not_due")
    raws={};meta={"day":day,"index_url":INDEX,"state":"NOT_FETCHED","source_http_attempts":0}
    try:
        meta["source_http_attempts"]+=1
        raws["index.html"]=fetch(INDEX,MAX_INDEX);meta["index_utc"]=clock().isoformat()
        link=discover(raws["index.html"],day)
        if link is None:meta["state"]="NOT_PUBLISHED_OR_INDEX_MISSING"
        else:
            meta.update(link);meta["source_http_attempts"]+=1
            raws["report.pdf"]=fetch(link["url"],MAX_PDF);meta["pdf_utc"]=clock().isoformat();meta["state"]="ORIGINAL_CAPTURED"
    except Exception as exc:meta.update(state="CAPTURE_INCOMPLETE",error_class=type(exc).__name__)
    seal(raws,meta,out,key_hex,run_id)
    return meta
def review(out,key_hex,run_id,day):
    raws,meta=reopen(out,key_hex,run_id,day)
    result={"schema":SCHEMA,"day":day,"run_id":str(run_id),"capture_state":meta["state"],"original_sha256":{k:sha(v) for k,v in raws.items()},"source_http_attempts":meta["source_http_attempts"],"prestart_odds_credit":False,"denominator_changed":False,"full_acquisition_certified":False}
    try:
        if meta["state"]=="ORIGINAL_CAPTURED":
            link=discover(raws["index.html"],day)
            if not link or any(meta[k]!=v for k,v in link.items()):raise ValueError("index_pdf_binding")
            result.update(pdf_url=link["url"],pdf_utc=meta["pdf_utc"],meeting=link["meeting"],meeting_day=link["meeting_day"],pdf_engine="PyMuPDF "+PDF_ENGINE_VERSION,**parse_pdf(raws["report.pdf"],day,link["meeting"],link["meeting_day"]))
    except Exception as exc:result["replay_error_class"]=type(exc).__name__
    return result
def main():
    p=argparse.ArgumentParser();p.add_argument("--day",required=True);p.add_argument("--out",required=True);p.add_argument("--summary",required=True);a=p.parse_args()
    if os.environ.get("KYOTO_STATIC_REPORT_HTTP_APPROVED")!="YES":raise ValueError("static_report_authorization")
    key=os.environ["ARCHIVE_KEY"];rid=os.environ["GITHUB_RUN_ID"]
    collect(a.day,a.out,key,rid)
    result=review(a.out,key,rid,a.day)
    Path(a.summary).write_bytes(canon(result)+b"\n");print(json.dumps(result,ensure_ascii=True,sort_keys=True))
if __name__=="__main__":main()
