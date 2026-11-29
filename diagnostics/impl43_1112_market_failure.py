import sys,tarfile,unittest,json
from pathlib import Path
from bs4 import BeautifulSoup
from hashlib import sha256
from unittest.mock import patch
sys.path.insert(0,str(Path.cwd()))
from diagnostics.jra_official_market_navigation import find_market_links,MarketNavigationError
from diagnostics.jra_market_source_chain import _html_race_identity
from diagnostics.jra_odds_phase import source_final_odds_detected,source_odds_phase,source_phase_blocks_live,source_not_published_detected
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
    expected='FINAL' if final else 'CURRENT'
    assert source_odds_phase(raw)==expected,(lane,n,'dedicated status')
    assert source_phase_blocks_live(raw)==final
    # Introduce unrelated arbitrary text, duplicate market labels and valid-looking
    # alternate actions outside the actual market tabs. Never access those links.
    for notice in ('最終オッズ','今週のオッズは未発表です。','新しい未知の注意書き 最終オッズ 未発表','広告や別レースの最終オッズ'):
        soup=BeautifulSoup(raw.decode('cp932'),'html.parser')
        # Real source status must stay unchanged when other page contents change.
        for node in soup.select('div.caution.narrow span.txt,div.oddsSSIArea p.ssiOddsComment'):
            node.string=notice
        extra=soup.new_tag('aside');extra.string=notice
        a=soup.new_tag('a');a.string='馬連';a['onclick']="doAction('/JRADB/accessO.html','"+('pw' if lane=='PC' else 'sw')+f"154ouS{n:02d}20261129/INVALID')"
        extra.append(a);soup.body.append(extra)
        changed=str(soup).encode('cp932',errors='xmlcharrefreplace')
        assert source_odds_phase(changed)==expected,(lane,n,'unrelated text')
        assert source_phase_blocks_live(changed)==final
        alternate=find_market_links(changed,expected_race_day='20261129',expected_race_number=n,expected_host=host,allow_partial=True)
        assert alternate['markets']==links['markets'],(lane,n,'unrelated action')
    if not final:
        soup=BeautifulSoup(raw.decode('cp932'),'html.parser')
        node=soup.select_one('h2.oddsSubTitle') if lane=='SP' else next(x for x in soup.select('#contentsBody div.cell.time strong') if '現在オッズ' in x.get_text(' ',strip=True))
        if lane=='SP':
            node.string=node.get_text(' ',strip=True).rsplit(' ',1)[0]+' 最終オッズ'
        else:node.string='最終オッズ'
        assert source_phase_blocks_live(str(soup).encode('cp932',errors='xmlcharrefreplace')),(lane,n,'genuine changed status')
    if n==9 and lane=='SP':
        assert links['market_link_states']['bracket_quinella']=='SOURCE_DISABLED'

    print('ACTUAL_REPLAY_OK',lane,n,'FINAL' if final else 'CURRENT',sorted(links['markets']),sha256(raw).hexdigest())
def main():
    suite=unittest.defaultTestLoader.loadTestsFromName('tests.test_impl43_actual_odds_phase')
    if not unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful():raise AssertionError('targeted tests failed')
    with tarfile.open(root/'pc'/'raw'/'g06_source_bundle.tar.gz','r:gz') as t:
        for n in range(5,13):
            audit(t.extractfile(f'r{n:02d}/pc/official_odds_menu.html').read(),'PC',n)
    for n in range(1,13):
        audit((root/'sp'/'raw'/f'r{n:02d}_official_sp_odds_menu.html').read_bytes(),'SP',n)
    print('POSITIVE_ACTUAL_REPLAY_OK CURRENT=16/16 FINAL=4/4 UNRELATED_TEXT_AND_ACTION=80/80 R9_PARTIAL=2/2 SOURCE_HTTP=0 NO_TARGET_ODDS_CERTIFICATION')
def denied(*a,**k):raise AssertionError('source_network_forbidden')
with patch('socket.socket.connect',side_effect=denied),patch('socket.create_connection',side_effect=denied):main()
