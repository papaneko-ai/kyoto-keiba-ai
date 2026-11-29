import sys,json,re
from pathlib import Path
from hashlib import sha256
from collections import Counter
from bs4 import BeautifulSoup
from unittest.mock import patch
sys.path.insert(0,str(Path.cwd()))
from diagnostics.jra_official_market_navigation import find_market_links,ACTION
from diagnostics.jra_market_source_chain import _html_race_identity
from diagnostics.jra_one_shot_market_capture import observed_next_market_action
from types import SimpleNamespace
from urllib.parse import urlsplit
root=Path('../replay/raw')
def safe(v):return str(v)[:160] if re.fullmatch(r'[A-Za-z0-9_ .:\-/]+',str(v)) else 'NON_ASCII_OR_REDACTED'
def audit():
    for n in range(1,13):
        rec=json.loads((root/f'r{n:02d}_sp_receipt.json').read_text())
        host=urlsplit(rec['observed_sp_source_url']).hostname
        print('SP_RECEIPT',n,json.dumps({'host':host,'state':rec.get('sp_market_state'),'error':rec.get('sp_market_error_class'),'requests':rec.get('network_requests_started'),'market_originals':[m for m in ('quinella','bracket_quinella') if f'sp_{m}_sha256' in rec]}))
        for p in sorted(root.glob(f'r{n:02d}_official_sp_odds_*.html')):
            raw=p.read_bytes();s=BeautifulSoup(raw.decode('cp932',errors='replace'),'html.parser')
            out={'name':p.name,'sha':sha256(raw).hexdigest(),'title':s.title.get_text(' ',strip=True)[:80] if s.title else None,'legacy_identity':_html_race_identity(raw,'20261129','京都',n),'headings':[{'tag':x.name,'class':x.get('class',[]),'text':x.get_text(' ',strip=True)[:100]} for x in s.select('h1,h2,h3,h4') if len(x.get_text(' ',strip=True))<120][:20],'tables':Counter(' '.join(t.get('class',[])) for t in s.select('table'))}
            links=[]
            for a in s.select('a'):
                m=ACTION.search(a.get('onclick',''))
                if not m:continue
                label=a.get_text(' ',strip=True);token=m.group(2)
                if label in ('馬連','枠連','馬連オッズ','枠連オッズ','単勝','複勝') or '京都' in label or re.search(r'\d+\s*(?:R|レース)',label):
                    links.append({'label':label[:45],'token_prefix':token[:8],'contains_day':'20261129' in token,'contains_race_day':f'{n:02d}20261129' in token,'digest':sha256(token.encode()).hexdigest()[:12],'parents':[{'tag':z.name,'class':z.get('class',[]),'id':z.get('id','')} for z in list(a.parents)[:3]]})
            out['relevant_actions']=links[:40]
            try:find_market_links(raw,expected_race_day='20261129',expected_race_number=n,expected_host=host);out['links']='PASS'
            except Exception as exc:out['links']=safe(str(exc))
            print('ACTUAL_SP_MARKET_PAGE',n,json.dumps(out,ensure_ascii=True,sort_keys=True))
    print('SOURCE_HTTP=0')
def denied(*a,**k):raise AssertionError('source_network_forbidden')
with patch('socket.socket.connect',side_effect=denied),patch('socket.create_connection',side_effect=denied):
    audit()
