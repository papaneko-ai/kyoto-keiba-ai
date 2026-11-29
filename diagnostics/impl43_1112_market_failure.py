import sys,json,re,tarfile
from pathlib import Path
from bs4 import BeautifulSoup
from hashlib import sha256
from unittest.mock import patch
sys.path.insert(0,str(Path.cwd()))
from diagnostics.jra_official_market_navigation import find_market_links
root=Path('../replay')
def shape(x):return {'tag':x.name,'id':x.get('id',''),'class':x.get('class',[])}
def audit(raw,lane,n):
    soup=BeautifulSoup(raw.decode('cp932',errors='strict'),'html.parser')
    markers=[]
    for s in soup.find_all(string=re.compile('最終オッズ|オッズは未発表')):
        markers.append({'text':str(s).strip()[:70],'ancestors':[shape(x) for x in [s.parent,*list(s.parent.parents)[:5]] if x.name], 'adjacent':s.parent.parent.get_text(' ',strip=True)[:100]})
    status=[]
    for s in soup.find_all(string=re.compile(r'\d{1,2}時\d{1,2}分|\d{1,2}:\d{2}\s*現在|現在のオッズ|オッズ発表|発売なし|発売対象外|発売しておりません')):
        if s.parent.name in ('script','style'):continue
        t=str(s).strip()
        if len(t)<110:status.append({'text':t,'parent':shape(s.parent),'outer':shape(s.parent.parent)})
    frame=[]
    for s in soup.find_all(string=re.compile(r'^\s*枠連\s*$')):
        p=s.parent
        frame.append({'text':p.get_text(' ',strip=True)[:35],'ancestors':[shape(x) for x in [p,*list(p.parents)[:3]] if x.name],'action':bool(p.get('onclick')),'link':p.name=='a','outer':p.parent.get_text(' ',strip=True)[:40]})
    print('PHASE_DOM',lane,n,json.dumps({'sha':sha256(raw).hexdigest(),'markers':markers[:20],'status':status[:20],'frame_nodes':frame[:10]},ensure_ascii=False))
def main():
    with tarfile.open(root/'pc'/'raw'/'g06_source_bundle.tar.gz','r:gz') as t:
        for n in (5,9,12):
            name=f'r{n:02d}/pc/official_odds_menu.html'
            audit(t.extractfile(name).read(),'PC',n)
    for n in (1,5,9,12):
        p=root/'sp'/'raw'/f'r{n:02d}_official_sp_odds_menu.html'
        if p.is_file():audit(p.read_bytes(),'SP',n)
    print('SOURCE_HTTP=0')
def denied(*a,**k):raise AssertionError('source_network_forbidden')
with patch('socket.socket.connect',side_effect=denied),patch('socket.create_connection',side_effect=denied):main()
