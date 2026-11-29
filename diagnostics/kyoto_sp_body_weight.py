"""Semantically scoped current mobile body mass, independent of odds/history.

No guessed previous-race values or jockey assigned weights. The caller first
binds the observed official source card, UTC, and exact named roster.
"""
import re
import unicodedata
from bs4 import BeautifulSoup
from diagnostics.kyoto_g05_conditions import parse_current_weight,first_start_weight

def norm(text):
    return unicodedata.normalize("NFKC",text).replace("−","-").strip()

def decode(raw):
    try:return raw.decode("utf-8-sig")
    except UnicodeDecodeError:return raw.decode("cp932")

def parse_value(text):
    text=norm(text)
    # Explicit units/label may be printed next to a current body mass.
    text=re.sub(r"^馬体重\s*[:：]?\s*","",text)
    return parse_current_weight(text)

def current_composite_text(text):
    """Return the semantically scoped current weight portion only."""
    text=norm(text)
    if parse_value(text)!=(None,None):return text
    # Only the declared sex/age and coat roles may precede a mass. Never
    # search for an arbitrary kg token in a composite horse cell.
    parts=[x.strip() for x in text.split("/")]
    if len(parts)==3 and re.fullmatch(r"(?:牡|牝|せん|セン|騸|セ)\s*[0-9]{1,2}",parts[0]) and re.fullmatch(r"(?:鹿毛|黒鹿毛|青鹿毛|栗毛|栃栗毛|青毛|芦毛|白毛|鹿|黒鹿|青鹿|栗|栃栗|青|芦|白)",parts[1]):
        return parts[2]
    return ""

def current_composite(text):
    return parse_value(current_composite_text(text))

def extract(raw,named,*,first_starts=None):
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
    # Observed SP layout: the current horse identity and weight share the
    # composite header, while .uma/.batai scopes the actual weight role.
    composite=any(any("馬名" in h and "性齢" in h and "毛色" in h and "馬体重" in h
                  and not any(x in h for x in ("前走","過去","前々走")) for h in headings)
                  for headings in header)
    result={};seen=set();markers={}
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
            result.pop(n,None);markers.pop(n,None);continue
        seen.add(n)
        if n not in expected or len(links)!=1 or links[0].get_text(" ",strip=True)!=expected[n]:continue
        if "keshi" in nums[0].get("class",[]):continue
        candidates=[];composite_values=[];composite_labels=[]
        if composite:
            horse_cells=[c for c in cells if "uma" in c.get("class",[]) and c in links[0].parents]
            if len(horse_cells)==1:
                horse_cell=horse_cells[0]
                # Only the current horse cell, not the history button or
                # any nested table, link, or historical substructure.
                weights=[]
                for node in horse_cell.select(".batai"):
                    ancestors=[]
                    for parent in node.parents:
                        if parent is horse_cell:break
                        ancestors.append(parent)
                    forbidden={"past","past_race","record","record_unit","kako","kakoBtn","jockey","kinryo","history","past-performance"}
                    if node.find(["table","a"]) or any(
                        x.name in ("table","a","button") or set(x.get("class",[]))&forbidden
                        for x in [node,*ancestors]):continue
                    weights.append(node)
                # Multiple current nodes are ambiguous, not permission to
                # select an arbitrary bodyweight.
                if len(weights)==1:
                    label=current_composite_text(weights[0].get_text(" ",strip=True))
                    composite_labels.append(label)
                    composite_values.append(parse_value(label))
                elif weights:composite_values.append((None,None))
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
        values={parse_value(x) for x in candidates}|set(composite_values)
        if len(values)==1:
            val=next(iter(values))
            if val!=(None,None):
                result[n]=val
                labels=candidates+composite_labels
                if labels and all(first_start_weight(re.sub(r"^馬体重\s*[:：]?\s*","",norm(x))) for x in labels):markers[n]=val[0]
    if first_starts is not None:first_starts.update(markers)
    return result
