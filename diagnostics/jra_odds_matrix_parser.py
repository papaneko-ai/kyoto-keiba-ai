"""Strict offline JRA PC odds matrix extraction from original HTML bytes.
Output contains explicit non-live tag and must pass a separate as-of source gate.
"""
from bs4 import BeautifulSoup
from diagnostics.jra_odds_phase import source_final_odds_detected
from diagnostics.kyoto_cancel_odds_classifier import classify_odds_cell
from hashlib import sha256

class OddsMatrixError(ValueError):pass

def parse_matrix(raw,market,*,expected_runners=None):
    if not isinstance(raw,bytes) or not 0<len(raw)<=1500000:
        raise OddsMatrixError("bad_source")
    if market not in ("quinella","bracket_quinella"):
        raise OddsMatrixError("unknown_market")
    soup=BeautifulSoup(raw.decode("cp932",errors="replace"),"html.parser")
    title=soup.title.get_text(" ",strip=True) if soup.title else ""
    label,selector=("馬連オッズ","table.basic.narrow-xy.umaren") if market=="quinella" else ("枠連オッズ","table.basic.narrow-xy.waku")
    if label not in title:raise OddsMatrixError("different_market")
    tables=soup.select(selector)
    if not tables:raise OddsMatrixError("market_tables_absent")
    n=len(tables)+1 if market=="quinella" else len(tables)
    if not 2<=n<=18 or (market=="bracket_quinella" and n>8):
        raise OddsMatrixError("invalid_market_dimension")
    if market=="quinella" and expected_runners is not None and n!=expected_runners:
        raise OddsMatrixError("horse_count_mismatch")
    pairs=[]
    for i,t in enumerate(tables,1):
        tokens=t.get_text(" ",strip=True).split()
        if not tokens or tokens[0]!=str(i):raise OddsMatrixError("bad_market_row")
        # 馬連: first token is the base horse number and is not a pair.
        # 枠連: first token is the same-frame pair's second number.
        rest=tokens[1:] if market=="quinella" else tokens
        if len(rest)%2:raise OddsMatrixError("pair_value_misaligned")
        last=i-1 if market=="bracket_quinella" else i
        for index in range(0,len(rest),2):
            try:
                second=int(rest[index])
            except ValueError as e:
                raise OddsMatrixError("bad_pair_number") from e
            cell=classify_odds_cell(rest[index+1])
            if cell.state!="VALID":
                raise OddsMatrixError("market_cell_"+cell.state.lower())
            odds=cell.odds
            if second<=last or second>n or not odds.is_finite() or odds<1:
                raise OddsMatrixError("bad_pair_or_odds")
            last=second
            pairs.append({"pair":[i,second],"odds":str(odds)})
    expected=n*(n-1)//2 if market=="quinella" else n*(n+1)//2
    if len(pairs)!=expected or len({tuple(p["pair"]) for p in pairs})!=expected:
        raise OddsMatrixError("market_incomplete")
    txt=soup.get_text(" ",strip=True)
    return {"schema":"jra_pc_market_matrix.v1","market":market,
       "title":title,"source_sha256":sha256(raw).hexdigest(),
       "source_bytes":len(raw),"matrix_dimension":n,"pair_count":len(pairs),
       "pairs":pairs,"historical_final_detected":source_final_odds_detected(raw),
       "pre_race_quote_accepted":False,"training_ready":False,"prediction_ready":False}


def observe_market_original(raw,market):
    """Extract actual table cells without a complete-matrix precondition.
    
    This is a research observation, not a certified quote matrix. A table
    may be PC, SP, incomplete, or unfamiliar. Preserve the explicit cell
    boundaries, headers and spans; never guess a pair or fabricate a price.
    Callers bind the source SHA and time independently.
    """
    from unicodedata import normalize
    from diagnostics.kyoto_semantic_data import status,Interpretation,digest
    result={"market":market,"source_sha256":sha256(raw).hexdigest(),
            "tables":[],"source_bytes":len(raw),"numeric_credit":False}
    result.update(status(Interpretation.UNKNOWN))
    result["acquisition"]="ORIGINAL_OBSERVED"
    for encoding in ("utf-8-sig","cp932"):
        try:
            decoded=raw.decode(encoding);break
        except UnicodeError:continue
    else:
        result["interpretation"]="PARSE_FAILED"
        return result
    soup=BeautifulSoup(decoded,"html.parser")
    for table in soup.find_all("table"):
        rows=[]
        for tr in table.find_all("tr"):
            if tr.find_parent("table") is not table:continue
            cells=[]
            for cell in tr.find_all(["th","td"],recursive=False):
                text=normalize("NFKC",cell.get_text(" ",strip=True))
                # Role and content are independent. Do not classify an
                # unlabeled number as odds merely because it is numeric.
                cells.append({"tag":cell.name,"text":text,
                    "classes":sorted(cell.get("class",[])),
                    "rowspan":str(cell.get("rowspan","1")),
                    "colspan":str(cell.get("colspan","1"))})
            if cells:rows.append(cells)
        if rows:result["tables"].append({"classes":sorted(table.get("class",[])),"rows":rows})
    result["interpretation"]="UNKNOWN" if result["tables"] else "PARSE_FAILED"
    return result

def market_observation_reference(raw,market,*,channel,stamp):
    """Persist a replayable reference without publishing plaintext originals."""
    from diagnostics.kyoto_semantic_data import digest
    observed=observe_market_original(raw,market)
    tables=observed.pop("tables")
    mobile=mobile_market_cells(raw,market)
    # Persist count and digest; actual numeric cells are replayable from the
    # same encrypted originals, even when another cell is unresolved.
    return {**observed,"observed_pair_cells":len(mobile["cells"]),
            "observed_numeric_cells":sum(c["state"]=="VALID" for c in mobile["cells"]),
            "unresolved_pair_rows":mobile["unresolved_rows"],"unassigned_numeric_cells":sum(c["state"]=="VALID" for c in mobile["unassigned_cells"]),"unassigned_cells_sha256":digest(mobile["unassigned_cells"]),"pair_cells_sha256":digest(mobile["cells"]),"channel":channel,"utc":stamp,
            "table_count":len(tables),"row_count":sum(len(t["rows"]) for t in tables),
            "cell_count":sum(len(r) for t in tables for r in t["rows"]),
            "structure_sha256":digest(tables),
            "research_replay_available":True}


def mobile_market_cells(raw,market):
    """Read observed SP pair and price roles independently of completeness.

    Quinella rows carry both horse numbers in th.kumiNo. Bracket rows
    carry the second frame in th and the first frame in the enclosing
    outside cell's printed heading. Never infer it from table order.
    Unrecognized rows do not erase other cells.
    """
    import re
    from unicodedata import normalize
    from bs4 import NavigableString
    result={"cells":[],"unassigned_cells":[],"unresolved_rows":0,"recognized":False}
    for encoding in ("utf-8-sig","cp932"):
        try:doc=BeautifulSoup(raw.decode(encoding),"html.parser");break
        except UnicodeError:continue
    else:return result
    label={"quinella":"馬連オッズ","bracket_quinella":"枠連オッズ"}.get(market)
    if not label or not doc.title or label not in doc.title.get_text(" ",strip=True):return result
    def norm(t):return normalize("NFKC",t).strip().replace("−","-")
    for table in doc.find_all("table"):
        outer=table.find_parent("td",class_="outside")
        base=None
        if market=="bracket_quinella" and outer is not None:
            # The printed frame heading may be outside the nested table,
            # or inside its caption. Read the entire leading text before
            # the first pair row, not the position of the table.
            first=next((tr for tr in table.find_all("tr") if tr.find_parent("table") is table),None)
            prefix=[]
            for node in outer.descendants:
                if node is first:break
                if isinstance(node,NavigableString) and str(node).strip():prefix.append(str(node).strip())
            head=norm(" ".join(prefix))
            m=re.fullmatch(r"(?:枠\s*)?([1-8])\s*(?:枠)?",head)
            if m:base=int(m[1])
        for tr in table.find_all("tr"):
            if tr.find_parent("table") is not table:continue
            heads=tr.find_all("th",recursive=False)
            tds=tr.find_all("td",recursive=False)
            if market=="quinella":
                keys=[h for h in heads if "kumiNo" in h.get("class",[])]
                prices=[d for d in tds if set(d.get("class",[]))&{"oz","irr"}]
                if not keys and not prices:continue
                result["recognized"]=True
                m=re.fullmatch(r"(\d{1,2})\s*-\s*(\d{1,2})",norm(keys[0].get_text(" ",strip=True))) if len(keys)==1 else None
                pair=tuple(map(int,m.groups())) if m else None
            else:
                prices=[d for d in tds if set(d.get("class",[]))&{"tdoz","tdoz_irr"}]
                if not prices:continue
                result["recognized"]=True
                text=norm(heads[0].get_text(" ",strip=True)) if len(heads)==1 else ""
                pair=(base,int(text)) if base is not None and re.fullmatch(r"[1-8]",text) else None
            limit=18 if market=="quinella" else 8
            if pair is None or len(prices)!=1 or not 1<=pair[0]<=pair[1]<=limit or (market=="quinella" and pair[0]==pair[1]):
                result["unresolved_rows"]+=1
                # A missing pair identity does not destroy a readable quote.
                for price in prices:
                    value=price.get_text(" ",strip=True);cell=classify_odds_cell(value)
                    result["unassigned_cells"].append({"original":value,"state":cell.state,"odds":str(cell.odds) if cell.odds is not None else None})
                continue
            value=prices[0].get_text(" ",strip=True)
            cell=classify_odds_cell(value)
            result["cells"].append({"pair":list(pair),"original":value,"state":cell.state,
                "odds":str(cell.odds) if cell.odds is not None else None})
    return result

def complete_mobile_market(raw,market,registered,active,cancelled):
    """Only certification needs a full eligible matrix; research cells survive."""
    from itertools import combinations
    from collections import Counter
    obs=mobile_market_cells(raw,market)
    if not obs["recognized"]:return None
    if market=="quinella":
        expected=set(combinations(sorted(n for n,f in active),2))
        universe=set(combinations(sorted(n for n,f in registered),2))
    else:
        counts=Counter(f for n,f in active);frames=sorted({f for n,f in registered})
        expected=set(combinations(sorted(counts),2))|{(f,f) for f in counts if counts[f]>=2}
        universe=set(combinations(frames,2))|{(f,f) for f in frames}
    seen={};excluded=[];pairs=[]
    for cell in obs["cells"]:
        pair=tuple(cell["pair"])
        if pair in seen or pair not in universe:raise OddsMatrixError("mobile_pair_conflict")
        seen[pair]=cell
        if pair in expected:
            if cell["state"]!="VALID" or classify_odds_cell(cell["original"]).odds<1:raise OddsMatrixError("mobile_eligible_quote_unavailable")
            pairs.append({"pair":list(pair),"odds":cell["odds"]})
        else:
            if cell["state"] not in ("CANCELLED","UNAVAILABLE"):raise OddsMatrixError("mobile_ineligible_pair_priced")
            excluded.append(cell)
    if obs["unresolved_rows"] or {tuple(p["pair"]) for p in pairs}!=expected:raise OddsMatrixError("mobile_market_incomplete")
    return {"schema":"jra_sp_market_matrix.v1","market":market,"source_sha256":sha256(raw).hexdigest(),
        "source_bytes":len(raw),"pair_count":len(pairs),"pairs":sorted(pairs,key=lambda p:p["pair"]),
        "excluded_pairs":excluded,"cancelled_horses":sorted(cancelled),
        "historical_final_detected":source_final_odds_detected(raw),"prediction_ready":False}
