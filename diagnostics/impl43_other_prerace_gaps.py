import sys,json,re
from pathlib import Path
from unittest.mock import patch
from hashlib import sha256
from bs4 import BeautifulSoup
sys.path.insert(0,str(Path.cwd()))
from diagnostics.jra_market_source_chain import _html_race_identity
from diagnostics.kyoto_impl31_sp_saved_roster_audit import inspect_observed_layout
from diagnostics.jra_pc_sp_benchmark import sp_rows
from diagnostics.kyoto_impl30_cancelled_market import parse_current_market
from diagnostics.kyoto_impl30_day_coverage import extract_slot,combine
from diagnostics.jra_one_shot_market_capture import exact_odds_action
day='20261129';rid=46210472820
root=Path('../replay')/str(rid);pc=root/'pc'/'raw';sp=root/'sp'/'raw'
def audit():
    g=json.loads((pc/'g03_receipt.json').read_text())
    bad=[]
    for n in range(3,13):
        raw=(sp/f'r{n:02d}_official_sp_racecard.html').read_bytes()
        row=g['races'][str(n)]
        exact=inspect_observed_layout(raw,day,n)
        match=_html_race_identity(raw,day,'京都',n)
        sp_pairs=tuple((x[0],x[1]) for x in sp_rows(raw))
        expected=tuple((x['number'],x['frame']) for x in row['runners'])
        assert sp_pairs==expected
        print('SP_ACTUAL_IDENTITY',n,'legacy',match,'independent_layout',exact['state'],'roster_match',sp_pairs==expected,'cancelled',exact['cancelled_number_unknown_count'],'sha',sha256(raw).hexdigest())
        if not match:bad.append(n)
        if exact['cancelled_number_unknown_count']:
            receipt=json.loads((sp/f'r{n:02d}_sp_receipt.json').read_text())
            try:
                parse_current_market(b'<html></html>','quinella',expected,racecard=raw,racecard_utc=receipt['racecard_captured_at_utc'],market_utc=receipt['racecard_captured_at_utc'],start_utc='2026-11-29T06:50:00Z',day=day,race=n)
            except Exception as e:
                print('SP_CANCELLED_PREPARSE',n,type(e).__name__,str(e)[:100])
    print('LEGACY_IDENTITY_FALSE_NEGATIVES',bad)
    print('AUDIT_ONLY_SOURCE_HTTP=0')
def denied(*a,**k):raise AssertionError('source_network_forbidden')
with patch('socket.socket.connect',side_effect=denied),patch('socket.create_connection',side_effect=denied):
    audit()
