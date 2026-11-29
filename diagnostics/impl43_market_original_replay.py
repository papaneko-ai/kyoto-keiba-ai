import json, re, tarfile, sys
from pathlib import Path
from hashlib import sha256
from collections import Counter
from bs4 import BeautifulSoup
sys.path.insert(0,str(Path.cwd()))
from diagnostics.jra_one_shot_market_capture import exact_odds_action
root=Path('../replay')
def safe(v):
    if isinstance(v,(bool,int,float)) or v is None:return v
    if isinstance(v,str) and len(v)<=160 and re.fullmatch(r'[A-Za-z0-9_ .:-]+',v):return v
    return 'REDACTED'
def action_evidence(raw,channel):
    result={}
    try: exact_odds_action(raw,channel);result['old']='PASS'
    except Exception as exc:result['old']=safe(str(exc))
    for enc in ('cp932','utf-8'):
        try:s=BeautifulSoup(raw.decode(enc,errors='strict'),'html.parser')
        except UnicodeError:result[enc]={'decode':'INVALID'};continue
        a=[]
        for el in s.select('a,button,input'):
            attrs={k:str(el.get(k,'')) for k in ('onclick','href','data-cname','data-url','value','title','aria-label')}
            txt=el.get_text(' ',strip=True)
            if 'オッズ' in txt or 'オッズ' in attrs['title'] or 'オッズ' in attrs['aria-label'] or any('accessO.html' in v for v in attrs.values()):
                a.append({'label_exact':txt=='オッズ','label_contains': 'オッズ' in txt,'label_length':len(txt),'title_odds':'オッズ' in attrs['title'],'aria_odds':'オッズ' in attrs['aria-label'],'attributes':{k:{'accessO':'accessO.html' in v,'doAction':'doAction' in v,'prefix':('sw' if re.search(r'\bsw\d',v) else 'pw' if re.search(r'\bpw\d',v) else 'other'),'shape':re.sub(r'(?i)(?:sw|pw)[a-z0-9]+/[a-z0-9]+','TOKEN',v)[:120] if 'accessO.html' in v else ''} for k,v in attrs.items() if v},'image_alt_odds':any('オッズ' in str(i.get('alt','')) for i in el.select('img'))})
        result[enc]={'odds_nodes':a[:18],'nodes_count':len(a),'title_has_odds':bool(s.title and 'オッズ' in s.title.get_text())}
    return result
for n in (3,7,12):
    p=root/'sp'/'raw'/f'r{n:02d}_official_sp_racecard.html'
    if p.is_file():
        print('SP_CARD',n,sha256(p.read_bytes()).hexdigest(),json.dumps(action_evidence(p.read_bytes(),'SP'),ensure_ascii=True,sort_keys=True))
        d=json.loads((p.parent/f'r{n:02d}_sp_receipt.json').read_text())
        print('SP_RECEIPT',n,json.dumps({k:safe(v) for k,v in d.items() if k.endswith(('state','error_class','error_code','reason')) or k=='network_requests_started'}))
p=root/'pc'/'raw'/'g06_source_bundle.tar.gz'
with tarfile.open(p,'r:gz') as t:
    files=t.getmembers()
    print('PC_BUNDLE_COUNT',len(files))
    for m in files:
        if not m.isfile() or m.size>3000000:continue
        name=m.name
        if name.endswith('.json') and ('receipt' in name or 'summary' in name or 'report' in name):
            try:d=json.load(t.extractfile(m))
            except Exception:continue
            if not isinstance(d,dict):continue
            q={k:safe(v) for k,v in d.items() if k.endswith(('state','reason','error_class','error_code')) or k in ('network_requests_started','both_markets_verified','channel','selected_channel')}
            if isinstance(d.get('attempts'),list):q['attempts']=[{k:safe(v) for k,v in x.items() if k in ('state','reason','channel','error_code','error_class')} for x in d['attempts'] if isinstance(x,dict)]
            if isinstance(d.get('races'),list):q['races']=[{k:safe(v) for k,v in x.items() if k in ('race','state','reason','selected_channel','both_markets_verified')} for x in d['races'] if isinstance(x,dict)]
            if q:print('PC_RECEIPT',name,json.dumps(q,sort_keys=True))
        if name.endswith('official_pc_racecard.html') or name.endswith('official_racecard.html'):
            if '/r03/' in '/'+name or '/r07/' in '/'+name or '/r12/' in '/'+name:
                raw=t.extractfile(m).read();print('PC_CARD',name,sha256(raw).hexdigest(),json.dumps(action_evidence(raw,'PC' if '/pc/' in '/'+name else 'SP'),sort_keys=True))
print('NO_SOURCE_HTTP=0')

from diagnostics.jra_one_shot_market_capture import ACTION
def inspect_actions(raw,ch,n):
    soup=BeautifulSoup(raw.decode('cp932'),'html.parser')
    rows=[]
    for a in soup.select('a'):
        if a.get_text(' ',strip=True)!='オッズ':continue
        m=ACTION.search(a.get('onclick',''))
        if not m:continue
        token=m.group(2)
        rows.append({'token_shape':re.sub(r'/[A-Za-z0-9]+$','/SUFFIX',token),
                     'token_digest':sha256(token.encode()).hexdigest()[:16],
                     'race_day_in_token':'20261129' in token,
                     'race_day_pair':f'{n:02d}20261129' in token,
                     'self':{'class':a.get('class',[]),'aria_label':a.get('aria-label','')=='オッズ'},
                     'parents':[{'tag':b.name,'id':b.get('id',''),'class':b.get('class',[])} for b in list(a.parents)[:5]]})
    print('EXACT_ODDS_CANDIDATES',ch,n,json.dumps(rows,ensure_ascii=True))
for n in range(1,13):
    p=root/'sp'/'raw'/f'r{n:02d}_official_sp_racecard.html'
    if p.is_file():inspect_actions(p.read_bytes(),'SP',n)
with tarfile.open(root/'pc'/'raw'/'g06_source_bundle.tar.gz','r:gz') as t:
    for m in t.getmembers():
        if re.fullmatch(r'r\d{2}/pc/official_racecard.html',m.name):
            inspect_actions(t.extractfile(m).read(),'PC',int(m.name[1:3]))
