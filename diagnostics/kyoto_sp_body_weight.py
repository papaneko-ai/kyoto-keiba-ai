"""Semantically scoped current mobile body mass, independent of odds/history.

No guessed previous-race values or jockey assigned weights. The caller first
binds the observed official source card, UTC, and exact named roster.
"""
import re
import unicodedata
from bs4 import BeautifulSoup
from diagnostics.kyoto_g05_conditions import _MASS

def norm(text):
    return unicodedata.normalize("NFKC",text).replace("−","-").strip()

def decode(raw):
    try:return raw.decode("utf-8-sig")
    except UnicodeDecodeError:return raw.decode("cp932")

def parse_value(text):
    text=norm(text)
    # Explicit units/label may be printed next to a current body mass.
    text=re.sub(r"^馬体重\s*[:：]?\s*","",text)
    m=_MASS.fullmatch(text)
    if not m:return None,None
    return int(m[1]),int(m[2]) if m[2] is not None else None

def extract(raw,named):
    soup=BeautifulSoup(decode(raw),"html.parser")
    table=soup.find("table")
    if table is None:return {}
    expected={n:name for n,_,name in named}
    header=[]
    for tr in table.find_all("tr"):
        if tr.find_parent("table") is not table:continue
        cells=tr.find_all("th",recursive=False)
        if cells and not tr.find_all("td",recursive=False):
            header.append([norm(c.get_text(" ",strip=True)) for c in cells])
    # Column semantics must be explicit and non-ambiguous.
    layouts=[]
    for headings in header:
        indices=[i for i,h in enumerate(headings) if "馬体重" in h and not any(x in h for x in ("前走","過去","前々走"))]
        if len(indices)==1:layouts.append((headings,indices[0]))
    result={};seen=set()
    for tr in table.find_all("tr"):
        if tr.find_parent("table") is not table:continue
        cells=tr.find_all("td",recursive=False)
        nums=[c for c in cells if "uban" in c.get("class",[])]
        if len(nums)!=1:continue
        label=norm(nums[0].get_text(" ",strip=True))
        if not label.isascii() or not label.isdigit():continue
        n=int(label)
        links=[a for a in tr.select('a[href*="/JRADB/accessU.html"]') if a.find_parent("table") is table]
        if n in seen:
            result.pop(n,None);continue
        seen.add(n)
        if n not in expected or len(links)!=1 or links[0].get_text(" ",strip=True)!=expected[n]:continue
        if "keshi" in nums[0].get("class",[]):continue
        candidates=[]
        for headings,index in layouts:
            shift=len(headings)-len(cells)
            if shift==1 and headings[0] in ("枠","枠番") and not any("wban" in c.get("class",[]) for c in cells):
                pass
            elif shift!=0:continue
            j=index-shift
            if j<0 or j>=len(cells):continue
            cell=cells[j]
            if cell is nums[0] or cell.find("table") or cell.find("a"):continue
            heading=headings[index]
            if heading in ("馬体重","馬体重(増減)","馬体重(kg)","馬体重 増減","馬体重(kg) 増減"):
                candidates.append(cell.get_text(" ",strip=True))
        # A current cell with an explicit semantic label is usable even when
        # the mobile layout has composite headers or rowspan. Never inspect
        # a history cell or unlabelled numeric text.
        for cell in cells:
            if cell.find("table") or cell.find("a") or set(cell.get("class",[]))&{"past","past_race","record","record_unit","jockey"}:continue
            text=norm(cell.get_text(" ",strip=True))
            if re.match(r"^馬体重(?:\s|[:：]|[0-9])",text):candidates.append(text)
        values={parse_value(x) for x in candidates}
        if len(values)==1:
            val=next(iter(values))
            if val!=(None,None):result[n]=val
    return result
