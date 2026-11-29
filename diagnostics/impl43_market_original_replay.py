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

def verify(raw,channel,n):
    selector='#race_related_link li.odds a' if channel=='PC' else '#raceTitle .shutubahyoToBtnArea.racecard a'
    from diagnostics.jra_one_shot_market_capture import ACTION,SourceChainError
    soup=BeautifulSoup(raw.decode('cp932'),'html.parser')
    candidates={ACTION.search(a.get('onclick','')).group(2) for a in soup.select(selector) if a.get_text(' ',strip=True)=='オッズ' and ACTION.search(a.get('onclick',''))}
    assert len(candidates)==1,(channel,n,'independent_scoped_candidate_count',len(candidates))
    got=exact_odds_action(raw,channel,race_day='20261129',race_number=n)
    assert got in candidates and f'{n:02d}20261129Z/' in got,(channel,n,'wrong_action')
    try:
        exact_odds_action(raw,channel,race_day='20261129',race_number=n%12+1)
    except SourceChainError:
        pass
    else:
        raise AssertionError('wrong race accepted')
    print('VERIFIED_RACE_SCOPED_ACTION',channel,n,sha256(raw).hexdigest(),sha256(got.encode()).hexdigest())
sp=set()
for n in range(1,13):
    p=root/'sp'/'raw'/f'r{n:02d}_official_sp_racecard.html'
    assert p.is_file(),n
    verify(p.read_bytes(),'SP',n);sp.add(n)
pc=set()
with tarfile.open(root/'pc'/'raw'/'g06_source_bundle.tar.gz','r:gz') as t:
    for m in t.getmembers():
        if re.fullmatch(r'r\d{2}/pc/official_racecard.html',m.name):
            n=int(m.name[1:3]);verify(t.extractfile(m).read(),'PC',n);pc.add(n)
assert pc==set(range(3,13)) and sp==set(range(1,13))
print('IMPL43_EXACT_REPLAY_OK PC=10/10 SP=12/12 WRONG_RACE_REJECTED=22/22 SOURCE_HTTP=0')
