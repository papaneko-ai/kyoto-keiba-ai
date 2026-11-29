import sys,json
from pathlib import Path
from unittest.mock import patch
from hashlib import sha256
from bs4 import BeautifulSoup
sys.path.insert(0,str(Path.cwd()))
from diagnostics.kyoto_g05_conditions import _race_fields,_body_weights
from diagnostics.kyoto_impl30_day_coverage import extract_slot,combine,digest
from diagnostics.kyoto_impl39_sp_market_union import assess,context
from diagnostics.kyoto_weekend_postflight import check_originals
from diagnostics.kyoto_impl31_sp_saved_roster_audit import assess_checked
from diagnostics.jra_one_shot_market_capture import exact_odds_action
day='20261129';rid=46210472820
root=Path('../replay')/str(rid);pc=root/'pc'/'raw';sp=root/'sp'/'raw'
def test():
    g03=json.loads((pc/'g03_receipt.json').read_text())
    raw=(pc/'g03_official_racecard_03.html').read_bytes()
    row=g03['races']['3']
    assert sha256(raw).hexdigest()==row['original_sha256']
    values=_body_weights(raw,[h['number'] for h in row['runners']])
    assert len(values)==13 and all(v[0] is not None and v[1] is None for v in values.values())
    soup=BeautifulSoup((sp/'r03_official_sp_racecard.html').read_bytes().decode('cp932'),'html.parser')
    independent=[int(x.get_text(' ',strip=True).split('kg')[0]) for x in soup.select('.batai')]
    assert independent==[values[k][0] for k in sorted(values)]
    print('DEBUT_WEIGHT_PC_SP_MATCH=13/13; CHANGE_NOT_INVENTED=13/13')
    pc_slot=extract_slot(pc,day,rid)
    assert sum('body_weight_kg' in h for h in pc_slot['races']['3']['horses'].values())==13
    post=check_originals(sp,day=day,channel='SP')
    rosters=assess_checked(sp,day,post)
    print('SP_ROSTER_STATES',json.dumps({k:v['state'] for k,v in rosters['races'].items()}))
    mobile=assess(sp,day,rid,post,rosters,context([pc_slot],day))
    print('SP_BOUND_TRACK',json.dumps({k:sorted(v.get('track',{})) for k,v in mobile['races'].items()}))
    assert 'weather' in mobile['races']['4']['track'] and 'dirt_going' in mobile['races']['4']['track']
    union=combine(day,[pc_slot],sp_slots=[mobile])
    assert union['races']['4']['track']['weather']['state']=='SOURCE_VERIFIED'
    assert union['races']['4']['track']['dirt_going']['state']=='SOURCE_VERIFIED'
    assert union['races']['4']['track']['weather']['channel']=='SP'
    assert all('body_weight_kg' in h and h['body_weight_kg']['state']=='SOURCE_VERIFIED' for h in union['races']['3']['horses'].values())
    assert all(h['body_weight_change_kg']['state']=='MISSING' for h in union['races']['3']['horses'].values())
    assert all(k not in mobile['races'] for k in ('1','2'))
    print('ORIGINAL_REPLAY_OK WEIGHT=13/13 SP_TRACK_R4=2/2 POSTSTART_REJECT=2/2 SOURCE_HTTP=0')
def denied(*a,**k):raise AssertionError('source_network_forbidden')
with patch('socket.socket.connect',side_effect=denied),patch('socket.create_connection',side_effect=denied):
    test()
