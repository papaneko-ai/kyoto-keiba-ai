"""Distinguish actual final odds from the exact observed JRA caution.
Unknown final markers remain blocked. No temporal/source gate is relaxed.
"""
import re
from bs4 import BeautifulSoup

_CAUTION="発売締切直後に表示される最終オッズは、その後に競走除外が発生した場合、変動します。"
_PC_CURRENT=re.compile(r"(?:[01]?\d|2[0-3])時[0-5]?\d分現在オッズ")
_SP_CURRENT=re.compile(r"(?:[01]?\d|2[0-3]):[0-5]\d現在オッズ$")

def source_final_odds_detected(raw):
    """Only exclude an exact non-status warning with positive live-status evidence."""
    text=raw.decode("cp932",errors="replace")
    soup=BeautifulSoup(text,"html.parser")
    marker="最終オッズ"
    if marker not in text and marker not in soup.get_text(" ",strip=True):
        return False
    pc=[n for n in soup.select("#contentsBody div.cell.time strong")
        if _PC_CURRENT.fullmatch(n.get_text(" ",strip=True))]
    sp=[n for n in soup.select("h2.oddsSubTitle")
        if _SP_CURRENT.search(n.get_text(" ",strip=True))]
    if len(pc)+len(sp)!=1:
        return True
    allowed=soup.select("#contentsBody div.caution.narrow span.txt") if pc else soup.select("div.oddsSSIArea p.ssiOddsComment")
    nodes=soup.find_all(string=lambda s:s is not None and marker in s)
    if not nodes or text.count(marker)!=len(nodes):
        return True
    for node in nodes:
        if str(node).strip()!=_CAUTION or not any(node.parent is n for n in allowed):
            return True
    return False
