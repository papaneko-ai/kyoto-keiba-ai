import sys,tarfile,unittest
from pathlib import Path
from bs4 import BeautifulSoup
from hashlib import sha256
from unittest.mock import patch
sys.path.insert(0,str(Path.cwd()))
from diagnostics.jra_official_market_navigation import find_market_links,MarketNavigationError
from diagnostics.jra_market_source_chain import _html_race_identity
from diagnostics.jra_odds_phase import source_final_odds_detected
root=Path('../replay')
def audit(raw,lane,n):
    final=lane=='SP' and n<=4
    assert source_final_odds_detected(raw)==final,(lane,n,'phase')
    assert _html_race_identity(raw,'20261129','京都',n),(lane,n,'identity')
    assert not _html_race_identity(raw,'20261129','京都',n%12+1),(lane,n,'wrong race')
    assert not _html_race_identity(raw,'20261129','東京',n),(lane,n,'wrong venue')
    host='www.jra.go.jp' if lane=='PC' else 'sp.jra.jp'
    # Only observed market links; never derive tokens or call JRA.
    links=find_market_links(raw,expected_race_day='20261129',expected_race_number=n,expected_host=host,allow_partial=True)
    assert links['source_final_odds_detected']==final
    assert set(links['markets'])==({'quinella'} if n==9 else {'quinella','bracket_quinella'}),(lane,n,'markets')
    assert not links['prices_verified']
    if not final:
        assert source_final_odds_detected(raw+b'<p>'+ '最終オッズ'.encode('cp932')+b'</p>')
    print('ACTUAL_REPLAY_OK',lane,n,'FINAL' if final else 'CURRENT',sorted(links['markets']),sha256(raw).hexdigest())
def main():
    suite=unittest.defaultTestLoader.loadTestsFromName('tests.test_impl43_actual_odds_phase')
    if not unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful():raise AssertionError('targeted tests failed')
    with tarfile.open(root/'pc'/'raw'/'g06_source_bundle.tar.gz','r:gz') as t:
        for n in range(5,13):
            audit(t.extractfile(f'r{n:02d}/pc/official_odds_menu.html').read(),'PC',n)
    for n in range(1,13):
        audit((root/'sp'/'raw'/f'r{n:02d}_official_sp_odds_menu.html').read_bytes(),'SP',n)
    print('ALL_AUTHENTICATED_MENU_PHASE_PROOFS_OK; SOURCE_HTTP=0; NO_TARGET_ODDS_CERTIFICATION')
def denied(*a,**k):raise AssertionError('source_network_forbidden')
with patch('socket.socket.connect',side_effect=denied),patch('socket.create_connection',side_effect=denied):main()
