import sys,json,re,tarfile
from pathlib import Path
from hashlib import sha256
from collections import Counter
from bs4 import BeautifulSoup
from unittest.mock import patch
sys.path.insert(0,str(Path.cwd()))
from diagnostics.jra_official_market_navigation import find_market_links,ACTION
from diagnostics.jra_market_source_chain import _html_race_identity
from diagnostics.jra_one_shot_market_capture import exact_odds_action,observed_next_market_action
from types import SimpleNamespace
def safe(s):return str(s)[:200] if re.fullmatch(r'[A-Za-z0-9_ .:\-/]+',str(s)) else 'NON_ASCII_OR_REDACTED'
def audit():
    p=Path('../replay/raw/g06_source_bundle.tar.gz')
    with tarfile.open(p,'r:gz') as t:
        files={m.name:m for m in t.getmembers() if m.isfile()}
        def load(n):return json.load(t.extractfile(files[n]))
        print('BUNDLE_MEMBER_COUNT',len(files))
        for n in range(5,13):
            prefix=f'r{n:02d}/pc/'
            rec=load(prefix+'receipt.json') if prefix+'receipt.json' in files else {}
            print('RACE_RECEIPT',n,json.dumps({'state':rec.get('state'),'reason':safe(rec.get('reason')),'navigation_reason':safe(rec.get('navigation_reason')),'steps':[x['step'] for x in rec.get('request_receipts',[])],'validation':rec.get('market_receipt',{}).get('classification')}))
            for name in sorted(x for x in files if x.startswith(prefix) and x.endswith('.html') and '/frozen_source/' not in x):
                raw=t.extractfile(files[name]).read();s=BeautifulSoup(raw.decode('cp932',errors='replace'),'html.parser')
                if name.endswith('official_racecard.html'):continue
                result={'name':name,'sha':sha256(raw).hexdigest(),'title':s.title.get_text(' ',strip=True)[:80] if s.title else None,'old_identity':_html_race_identity(raw,'20261129','京都',n),'tables':Counter(' '.join(x.get('class',[])) for x in s.select('table')),'headings':[{'tag':x.name,'class':x.get('class',[]),'text':x.get_text(' ',strip=True)[:100]} for x in s.select('h1,h2,h3,h4') if len(x.get_text(' ',strip=True))<120][:20]}
                if 'odds_menu' in name or 'odds_navigation' in name:
                    links=[]
                    for a in s.select('a'):
                        m=ACTION.search(a.get('onclick',''))
                        if not m:continue
                        label=a.get_text(' ',strip=True)
                        token=m.group(2)
                        if label in ('馬連','枠連','馬連オッズ','枠連オッズ','単勝','複勝') or '京都' in label or re.search(r'\d+\s*(?:R|レース)',label):
                            links.append({'label':label[:45],'token_prefix':token[:8],'contains_day':'20261129' in token,'contains_race_day':f'{n:02d}20261129' in token,'digest':sha256(token.encode()).hexdigest()[:12],'parents':[{'tag':z.name,'class':z.get('class',[]),'id':z.get('id','')} for z in list(a.parents)[:3]]})
                    result['relevant_actions']=links[:40]
                    try:find_market_links(raw,expected_race_day='20261129',expected_race_number=n,expected_host='www.jra.go.jp');result['links']='PASS'
                    except Exception as e:result['links']=safe(str(e))
                print('ACTUAL_MARKET_PAGE',n,json.dumps(result,ensure_ascii=True,sort_keys=True))
        if 'g06_batch_receipt.json' in files:
            doc=load('g06_batch_receipt.json')
            for row in doc.get('records',[]):
                print('BATCH_RACE',row.get('race'),json.dumps({'state':row.get('state'),'reason':safe(row.get('reason')),'blocked':row.get('item_level_recovery',{}).get('blocked_evidence',[]),'both':row.get('both_markets_verified'),'recoveries':row.get('live_market_recovery_attempts',[])},ensure_ascii=True)[:2000])
    print('SOURCE_HTTP=0')
def denied(*a,**k):raise AssertionError('source_network_forbidden')
with patch('socket.socket.connect',side_effect=denied),patch('socket.create_connection',side_effect=denied):
    audit()
