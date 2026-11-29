"""Read-only evidence comparison of the exact saved November 29 R9 originals."""
import json,hashlib
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlsplit
from unittest.mock import patch
from diagnostics.kyoto_g03_independent_partial import verify_partial
from diagnostics.kyoto_g03_to_g06_input_adapter import records_from_g03
from diagnostics.kyoto_impl31_sp_saved_roster_audit import assess_checked,utc,exact_mobile_race
from diagnostics.kyoto_weekend_postflight import check_originals
from diagnostics.jra_pc_sp_benchmark import sp_rows
from diagnostics.jra_one_shot_market_capture import exact_odds_action,observed_next_market_action
from diagnostics.jra_market_source_chain import _html_race_identity
from diagnostics.jra_official_market_navigation import find_market_links
from diagnostics.jra_odds_phase import source_odds_phase

DAY='20261129'; N=9; RID=46218138450
def sha(raw):return hashlib.sha256(raw).hexdigest()
def main():
    pc=Path('../replay/pc/raw');sp=Path('../replay/sp/raw')
    assert N in verify_partial(pc,expected_day=DAY)['verified_race_numbers']
    rec=records_from_g03(pc,day=DAY,skip_invalid_races=True)[N]
    roster=tuple(tuple(x) for x in rec['expected_named_runners'])
    cutoff=utc(rec['verified_start_utc'])
    assert 2<=len(roster)<=18 and [x[0] for x in roster]==list(range(1,len(roster)+1))
    pcrec=json.loads((pc/'g03_receipt.json').read_bytes())['races'][str(N)]
    assert pcrec['runner_count']==len(roster)
    post=check_originals(sp,day=DAY,channel='SP')
    audited=assess_checked(sp,DAY,post)['races'][str(N)]
    assert audited['state'] in ('SP_STRUCTURAL_ROSTER_OBSERVED','SP_SPLIT_LAYOUT_OBSERVED')
    assert post['sp_race_integrity'][str(N)]['state']=='DIGEST_UTC_CHECKED_ONLY'
    receipt=json.loads((sp/'r09_sp_receipt.json').read_bytes())
    url=receipt['observed_sp_source_url']; assert exact_mobile_race(url,DAY,N)
    indexed={x['filename']:x for x in post['source_rows']}
    def original(name):
        name='r09_'+name
        meta=indexed[name];raw=(sp/name).read_bytes();stamp=utc(meta['captured_at_utc'])
        assert sha(raw)==meta['sha256'] and stamp.strftime('%Y%m%d')==DAY and stamp<cutoff
        return raw,stamp,meta['sha256']
    card,card_time,card_sha=original('official_sp_racecard.html')
    assert card_sha==audited['source_sha256'] and card_time==utc(audited['captured_at_utc'])
    try:text=card.decode('utf8')
    except UnicodeDecodeError:text=card.decode('cp932')
    mobile=tuple(tuple(x) for x in sp_rows(text.encode('cp932')))
    assert mobile==roster
    token=exact_odds_action(card,'SP',race_day=DAY,race_number=N)
    assert token==receipt['sp_odds_menu_action']
    menu,when,menu_sha=original('official_sp_odds_menu.html')
    assert when>=card_time
    for i in (1,2):
        name=f'official_sp_odds_navigation_{i}.html'
        if 'r09_'+name not in indexed:
            assert i!=1 or 'r09_official_sp_odds_navigation_2.html' not in indexed
            break
        action=observed_next_market_action(menu,'SP',SimpleNamespace(race_day=DAY,race_number=N),step=i-1)
        assert receipt[f'sp_odds_navigation_{i}_action']==action
        menu,stamp,menu_sha=original(name);assert stamp>=when;when=stamp
    assert _html_race_identity(menu,DAY,'京都',N)
    phase=source_odds_phase(menu)
    links=find_market_links(menu,expected_race_day=DAY,expected_race_number=N,expected_host=urlsplit(url).hostname,allow_partial=True)
    frames=[x[1] for x in roster]
    rule_consistent=(len(roster)<=8 and len(set(frames))==len(frames))
    disabled=links['market_link_states'].get('bracket_quinella')=='SOURCE_DISABLED'
    active=links['market_link_states'].get('quinella')=='OBSERVED'
    result={'schema':'kyoto_impl43_r9_sale_evidence.v1','day':DAY,'race':N,'source_run_id':RID,'pc_artifact_id':15293191028,'sp_artifact_id':15292758159,
            'registered_horses':len(roster),'distinct_registered_frames':len(set(frames)),'exact_pc_sp_named_roster_agreement':True,
            'pc_card_sha256':pcrec['original_sha256'],'sp_card_sha256':card_sha,'sp_menu_sha256':menu_sha,
            'sp_menu_utc':when.isoformat(),'start_utc':cutoff.isoformat(),'market_phase':phase,'market_link_states':links['market_link_states'],
            'jra_rule_reference':'https://www.jra.go.jp/kouza/baken/index.html',
            'rule_consistent_with_bracket_not_offered':rule_consistent,'current_menu_explicitly_disables_bracket':disabled,
            'state':'NOT_OFFERED_SUPPORTED_BY_CURRENT_MENU_AND_REGISTERED_FIELD' if rule_consistent and disabled and active and phase=='CURRENT' else 'NOT_OFFERED_NOT_ESTABLISHED',
            'sale_opening_snapshot_independently_proved':False,'coverage_denominator_changed':False,'new_source_http_requests':0}
    Path('../proof-output/r9_sale_evidence.json').write_text(json.dumps(result,sort_keys=True,ensure_ascii=False)+'\n')
    print('E43_R9_SALE_EVIDENCE',json.dumps(result,sort_keys=True,ensure_ascii=True))
def denied(*a,**k):raise AssertionError('source_network_forbidden')
with patch('socket.socket.connect',side_effect=denied),patch('socket.create_connection',side_effect=denied):main()
