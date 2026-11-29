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
    for rid in (46205662799,46210472820):
        p=root/str(rid)/'pc'/'raw'
        g03=load(p/'g03_receipt.json');g04=load(p/'g04_receipt.json');g05=load(p/'g05_receipt.json');track=load(p/'g05_track_receipt.json')
        profiles=g04.get('profiles',[])
        details=[load(q) for q in p.glob('g04_profile_*_parsed.json')]
        print('PROFILE',rid,json.dumps({'count':len(profiles),'verified':sum(x.get('profile_verified') is True for x in profiles),'states':Counter(x.get('state') for x in profiles),'parsed_count':len(details),'parsed_keys':sorted(set(k for x in details for k in x)),'list_length_counts':{k:dict(Counter(len(x[k]) for x in details if isinstance(x.get(k),list))) for k in sorted(set(k for x in details for k,v in x.items() if isinstance(v,list)))}}))
        print('TRACK_RECEIPT',rid,json.dumps({k:v for k,v in track.items() if k in ('state','same_day_official_meeting_heading_verified','weather','turf_going','dirt_going','condition_observation_utc','moisture_observation_utc','undated_moisture_observations','turf_moisture_finish_pct','turf_moisture_turn4_pct','dirt_moisture_finish_pct','dirt_moisture_turn4_pct','captured_at_utc','source_sha256')}))
        trackfile=p/'g05_official_kyoto_track.html'
        if trackfile.is_file():
            raw=trackfile.read_bytes()
            t=BeautifulSoup(raw,'html.parser')
            for node in t.select('div.line.condition,div.line.moist'):
                print('TRACK_LAYOUT',rid,json.dumps({'node':shape(node),'headers':[safe_text(x.get_text(' ',strip=True)) for x in node.select('h3')],'grids':[safe_text(x.get_text(' ',strip=True)) for x in node.select('div.grid')],'caption':[safe_text(x.get_text(' ',strip=True)) for x in node.select('caption')]} ,ensure_ascii=True))
            try:
                replay=parse_kyoto_track(raw,'20261129',KYOTO_TRACK_PAGE,track['captured_at_utc'])
                print('TRACK_REPLAY',rid,json.dumps({k:v for k,v in replay.items() if k in track and k not in ('source_url','prediction_ready')},ensure_ascii=True))
                print('INDEPENDENT_TRACK_FIELDS',rid,sorted(independent_track(p,'20261129')))
            except Exception as exc:print('TRACK_REPLAY_ERROR',rid,type(exc).__name__)
        for n in range(1,13):
            row=g03.get('races',{}).get(str(n),{})
            q=p/f'g03_official_racecard_{n:02d}.html'
            if not q.is_file() or not row.get('runners'):continue
            raw=q.read_bytes();s=BeautifulSoup(raw.decode('cp932',errors='replace'),'html.parser')
            rr=g05.get('races',{}).get(str(n),{})
            active=[h['number'] for h in row['runners'] if h.get('cancelled') is not True]
            # Count printed current bodyweight, never parse previous-result values.
            weights=[];other=[]
            for tr in s.select('tr'):
                if not tr.select_one('td.num') or not tr.select_one('td.horse'):continue
                horse=tr.select_one('td.horse')
                a=horse.select(':scope > div.result_line > div.cell.weight')
                if a:
                    txt=a[0].get_text(' ',strip=True)
                    weights.append('numeric' if re.fullmatch(r'[3-6][0-9]{2}\s*(?:kg)?\s*(?:[（(]\s*[+-]?[0-9]{1,2}\s*[）)])?',txt) else 'blank' if not txt else 'unpublished' if '未' in txt or txt in ('--','---','－','－－','計不') else 'other')
                else:weights.append('no_node')
                for el in horse.select(':scope > div.result_line > div.cell'):
                    if re.search('馬体重',el.get_text(' ',strip=True)) and 'weight' not in el.get('class',[]):other.append(shape(el))
            headings=[safe_text(h.get_text(' ',strip=True)) for h in s.select('table th.horse')][:2]
            cond=[]
            for el in s.select('.weather,.tenkou,.track-condition,.baba,.race-condition,#weather,#baba,#raceCondition,.race_header,.race_data'):
                if el.find_parent('table') or el.select_one('table,.record_unit'):continue
                st=el.get_text(' ',strip=True)
                if '天候' in st or '馬場' in st or re.search(r'(芝|ダート)\s*(良|稍重|重|不良)',st):
                    cond.append({'node':shape(el),'conditions':re.findall(r'(?:天候|芝|ダート|ダ)\s*(?:馬場|コース)?\s*[:：]?\s*(?:晴|曇|雨|小雨|雪|小雪|良|稍重|重|不良)',st)[:8]})
            print('RACE_FIELDS',rid,n,json.dumps({'active':len(active),'receipt_weights':count_fields(rr,'body_weight_kg'),'receipt_changes':count_fields(rr,'body_weight_change_kg'),'track_fields':{k:v is not None for k,v in _race_fields(raw).items()},'weight_layout':Counter(weights),'horse_heading':headings,'condition_layout':cond[:8],'other_weight_labels':other[:2],'capture':row.get('captured_at_utc'),'state':row.get('state'),'sha':sha256(raw).hexdigest()},ensure_ascii=True))
    sp=root/'46210472820'/'sp'/'raw'
    for n in range(1,13):
        p=sp/f'r{n:02d}_official_sp_racecard.html'
        if not p.is_file():continue
        s=BeautifulSoup(p.read_bytes().decode('cp932',errors='replace'),'html.parser')
        # Count current weight-like strings only in named dedicated fields.
        nodes=s.select('.bodyweight,.body-weight,.batai,.horse-weight,.horse_weight,.horseWeight,.weight')
        counts=Counter()
        for a in nodes:
            if a.find_parent(class_='record_unit') or a.select_one('table'):continue
            if re.fullmatch(r'[3-6][0-9]{2}\s*(?:kg)?\s*(?:[（(]\s*[+-]?[0-9]{1,2}\s*[）)])?',a.get_text(' ',strip=True)):
                counts[' '.join(a.get('class',[]))]+=1
        print('SP_WEIGHT_LAYOUT',n,json.dumps(counts))
    print('SOURCE_HTTP=0')
def denied(*a,**k):raise AssertionError('source_network_forbidden')
with patch('socket.socket.connect',side_effect=denied),patch('socket.create_connection',side_effect=denied):
    summary()
