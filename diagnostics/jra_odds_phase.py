"""Read actual JRA odds state fields rather than filtering unrelated text.

Legacy layouts remain conservative for compatibility. Known structured pages
are classified from the official status field only; unknown/conflicting
status is retained as evidence, never certified live.
"""
import re
from bs4 import BeautifulSoup

_PC_CURRENT=re.compile(r"(?:[01]?\d|2[0-3])時[0-5]?\d分\s*現在オッズ")
_SP_CURRENT=re.compile(r"(?:[01]?\d|2[0-3]):[0-5]\d\s*現在オッズ$")
_FINAL=re.compile(r"最終オッズ$")
_UNPUBLISHED=re.compile(r"(?:今週の)?オッズは未発表(?:です)?[。.]?$")

def source_odds_phase(raw):
    """Return current, final, unpublished, structured-unknown or legacy state."""
    soup=BeautifulSoup(raw.decode("cp932",errors="replace"),"html.parser")
    mobile=soup.select("h2.oddsSubTitle")
    pc=soup.select("#contentsBody div.cell.time strong")
    if mobile or pc or soup.select_one("#contentsBody div.cell.time"):
        if mobile and (pc or len(mobile)!=1):
            return "STRUCTURE_UNKNOWN"
        current=[];final=[];unpublished=[]
        for n in mobile or pc:
            s=n.get_text(" ",strip=True)
            if (_SP_CURRENT.search(s) if mobile else _PC_CURRENT.fullmatch(s)):
                current.append(n)
            elif (_FINAL.search(s) if mobile else _FINAL.fullmatch(s)):
                final.append(n)
            elif (_UNPUBLISHED.search(s) if mobile else _UNPUBLISHED.fullmatch(s)):
                unpublished.append(n)
        if len(current)+len(final)+len(unpublished)!=1:
            return "STRUCTURE_UNKNOWN"
        if current:return "CURRENT"
        if final:return "FINAL"
        return "NOT_PUBLISHED"
    # Older/unidentified layouts have no observed dedicated status field.
    # Preserve their existing conservative behaviour, never infer CURRENT.
    text=raw.decode("cp932",errors="replace")
    if "最終オッズ" in text or "最終オッズ" in soup.get_text(" ",strip=True):
        return "FINAL"
    if "オッズは未発表" in text or "オッズは未発表" in soup.get_text(" ",strip=True):
        return "NOT_PUBLISHED"
    return "LEGACY_UNKNOWN"

def source_final_odds_detected(raw):
    return source_odds_phase(raw)=="FINAL"

def source_not_published_detected(raw):
    return source_odds_phase(raw)=="NOT_PUBLISHED"

def source_phase_blocks_live(raw):
    return source_odds_phase(raw) in ("FINAL","NOT_PUBLISHED","STRUCTURE_UNKNOWN")
