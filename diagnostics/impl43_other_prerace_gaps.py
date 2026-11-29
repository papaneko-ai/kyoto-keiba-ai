import sys,json,re
from pathlib import Path
from collections import Counter
from hashlib import sha256
from unittest.mock import patch
from bs4 import BeautifulSoup
sys.path.insert(0,str(Path.cwd()))
from diagnostics.kyoto_g05_conditions import _race_fields,_body_weights
from diagnostics.kyoto_g05_official_track import parse_kyoto_track,KYOTO_TRACK_PAGE
from diagnostics.kyoto_impl30_day_coverage import independent_track
root=Path('../replay')
def load(p):
    return json.loads(p.read_text()) if p.is_file() else {}
def safe_text(s):
    # Only structural labels, date and time, and published measurement status;
    # no horse names, navigation tokens, or original HTML.
    return re.sub(r'[A-Za-z0-9]{25,}','TOKEN',s)[:250]
def shape(tag):
    return {'tag':tag.name,'id':tag.get('id',''),'class':tag.get('class',[])}
def count_fields(row,key):
    return sum(isinstance(h.get(key),dict) and h[key].get('value') is not None for h in row.get('horses',{}).values())
def summary():
    p=root/'46210472820'/'pc'/'raw'
    g03=load(p/'g03_receipt.json')
    print('START_KEYS',list(g03.get('races',{}).get('3',{}).keys()))
    for n,r in g03.get('races',{}).items():
        print('START',n,{k:v for k,v in r.items() if isinstance(v,str) and ('start' in k or 'cutoff' in k or 'captured' in k)})
    for lane,path in [('PC',p/'g03_official_racecard_03.html'),('SP',root/'46210472820'/'sp'/'raw'/'r03_official_sp_racecard.html')]:
        s=BeautifulSoup(path.read_bytes().decode('cp932',errors='replace'),'html.parser')
        sel='td.horse > div.result_line > div.cell.weight' if lane=='PC' else '.batai'
        print('R3_CURRENT_WEIGHT_TEXT',lane,json.dumps([x.get_text(' ',strip=True)[:40] for x in s.select(sel)][:18],ensure_ascii=False))
    for lane,path in [('PC',p/'g03_official_racecard_04.html'),('SP',root/'46210472820'/'sp'/'raw'/'r04_official_sp_racecard.html')]:
        s=BeautifulSoup(path.read_bytes().decode('cp932',errors='replace'),'html.parser')
        # Examine text containing weather or current turf/dirt in nonhistorical
        # page headers, preserving only evidence labels not original HTML.
        labels=[]
        for node in s.find_all(string=re.compile(r'天候|馬場状態|馬場\s*[:：]|(?:芝|ダート)\s*(良|稍重|重|不良)')):
            if node.parent.find_parent('table') or node.parent.find_parent(class_='record_unit'):continue
            parent=node.parent
            labels.append({'text':str(node).strip()[:100],'parents':[shape(x) for x in [parent,*list(parent.parents)[:3]] if x.name]})
        print('CURRENT_CONDITION_LABELS',lane,json.dumps(labels[:40],ensure_ascii=False))
    for name in ('g05_official_kyoto_track.html','official_selection.html','official_meeting.html','g03_official_meeting.html'):
        q=p/name
        if not q.is_file():continue
        s=BeautifulSoup(q.read_bytes(),'html.parser')
        rows=[]
        for a in s.select('a'):
            label=a.get_text(' ',strip=True)
            if re.fullmatch(r'.{0,12}(?:馬場情報|馬場状態|含水率|馬場の状態).{0,12}',label):
                href=a.get('href','');onclick=a.get('onclick','')
                rows.append({'label':label,'href':href if re.fullmatch(r'(?:https://(?:www\.)?jra\.(?:go\.jp|jp))?/[a-zA-Z0-9_/.-]+\.html',href) else ('PRESENT_OTHER' if href else ''),'action_path':re.search(r'/JRADB/[A-Za-z]+\.html',onclick).group(0) if re.search(r'/JRADB/[A-Za-z]+\.html',onclick) else None})
        print('TRACK_NAVIGATION',name,json.dumps(rows[:30],ensure_ascii=False))
    q=p/'g05_official_kyoto_track.html'
    s=BeautifulSoup(q.read_bytes(),'html.parser')
    for h in s.select('#moist_data h3,#moist_data h4,#moist_data th,#moist_data caption,#moist_data .grid'):
        print('MOISTURE_LABEL',shape(h),h.get_text(' ',strip=True)[:80])
    print('SOURCE_HTTP=0')
def denied(*a,**k):raise AssertionError('source_network_forbidden')
with patch('socket.socket.connect',side_effect=denied),patch('socket.create_connection',side_effect=denied):
    summary()
