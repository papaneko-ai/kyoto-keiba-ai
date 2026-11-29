import sys,json
from pathlib import Path
from unittest.mock import patch
from datetime import datetime,timezone,timedelta
from itertools import combinations
from collections import Counter
from hashlib import sha256
from bs4 import BeautifulSoup
sys.path.insert(0,str(Path.cwd()))
from diagnostics.jra_market_source_chain import _html_race_identity
from diagnostics.kyoto_impl30_cancelled_market import parse_current_market
from diagnostics.kyoto_impl31_sp_saved_roster_audit import inspect_observed_layout
from diagnostics.jra_pc_sp_benchmark import sp_rows
day='20261129';rid=46210472820
root=Path('../replay')/str(rid);pc=root/'pc'/'raw';sp=root/'sp'/'raw'
def audit():
    g=json.loads((pc/'g03_receipt.json').read_text())
    for n in range(3,13):
        raw=(sp/f'r{n:02d}_official_sp_racecard.html').read_bytes()
        expected=tuple((h['number'],h['frame'],h['name']) for h in g['races'][str(n)]['runners'])
        assert sp_rows(raw)==expected
        assert _html_race_identity(raw,day,'京都',n),(n,'correct_identity_rejected')
        assert not _html_race_identity(raw,day,'京都',n%12+1),(n,'wrong_race_accepted')
        assert not _html_race_identity(raw,day,'阪神',n),(n,'wrong_venue_accepted')
        print('SPLIT_ACTUAL_REPAIRED',n,sha256(raw).hexdigest())
    n=12
    raw=(sp/'r12_official_sp_racecard.html').read_bytes()
    soup=BeautifulSoup(raw.decode('cp932'),'html.parser')
    rows=[r for r in soup.find('table').select('tr') if r.select_one('td.uban')]
    cancelled={i for i,r in enumerate(rows,1) if r.select_one('td.uban').get_text(' ',strip=True)=='取消'}
    assert len(cancelled)==1
    expected=tuple((h['number'],h['frame']) for h in g['races']['12']['runners'])
    active=tuple(x for x in expected if x[0] not in cancelled)
    rec=json.loads((sp/'r12_sp_receipt.json').read_text())
    stamp=rec['racecard_captured_at_utc']
    start=datetime.fromisoformat('2026-11-29T'+g['races']['12']['start_time_jst']+':00+09:00').astimezone(timezone.utc).isoformat()
    pairs=set(combinations([n for n,f in active],2))
    frames=Counter(f for n,f in active)
    bp=set(combinations(sorted(frames),2))|{(f,f) for f in frames if frames[f]>=2}
    # Synthetic, offline matrix solely to exercise the downstream cancellation
    # parser on the actual authenticated racecard; not real odds evidence.
    q=''.join('<table class="basic narrow-xy umaren">'+str(i)+' '+' '.join(str(j)+' '+('3.0' if (i,j) in pairs else '取消') for j in range(i+1,len(expected)+1))+'</table>' for i in range(1,len(expected)))
    b=''.join('<table class="basic narrow-xy waku">'+' '.join(str(j)+' '+('3.0' if (i,j) in bp else '---') for j in range(i,max(f for n,f in expected)+1))+'</table>' for i in range(1,max(f for n,f in expected)+1))
    for market,label,body,required in [('quinella','馬連オッズ',q,pairs),('bracket_quinella','枠連オッズ',b,bp)]:
        fake=('<html><title>'+label+'</title>'+body+'</html>').encode('cp932')
        parsed,effective=parse_current_market(fake,market,expected,racecard=raw,racecard_utc=stamp,market_utc=stamp,start_utc=start,day=day,race=12)
        assert tuple(effective)==active
        assert set(map(tuple,[p['pair'] for p in parsed['pairs']]))==required
        assert set(parsed['cancelled_horses'])==cancelled
        print('R12_ACTUAL_CANCELLED_CARD_SYNTHETIC_MARKET_GATE',market,'pairs',len(required),'PASS')
    print('ACTUAL_SPLIT_REPLAY_OK 10/10 WRONG_RACE_REJECTED=10/10 WRONG_VENUE_REJECTED=10/10 R12_CANCELLATION_GATE=2/2 SOURCE_HTTP=0')
def denied(*a,**k):raise AssertionError('source_network_forbidden')
with patch('socket.socket.connect',side_effect=denied),patch('socket.create_connection',side_effect=denied):
    audit()
