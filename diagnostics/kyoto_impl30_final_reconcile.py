"""Post-race evidence reconciliation; no settlement/prediction authorization.

Two independently fetched official pages, matching identity and amounts, are
required. Unknown layouts, ambiguous refund or correction markers stay pending.
Synthetic fixtures are not evidence of the live official format.
"""
from datetime import datetime, timezone
from hashlib import sha256
from itertools import combinations, product
from pathlib import Path
import json,re
from bs4 import BeautifulSoup
from diagnostics.parse_jra_result_roster import extract_result_roster
from diagnostics.p6_virtual_settlement_fixture_lab import _utc

class FinalEvidenceRejected(ValueError): pass

MARKETS={'quinella':('馬連','馬単',18),'bracket_quinella':('枠連','ワイド',8)}

def _text(raw):
    if type(raw) is not bytes or not 0<len(raw)<=1_500_000:raise FinalEvidenceRejected('invalid_original')
    try:s=raw.decode('cp932','strict')
    except UnicodeDecodeError:s=raw.decode('utf8','strict')
    return BeautifulSoup(s,'html.parser').get_text(' ',strip=True)

def _identity(text,day,race=None):
    y,m,d=map(int,(day[:4],day[4:6],day[6:]))
    if not re.search(fr'{y}年\s*{m}月\s*{d}日.{{0,50}}京都',text):raise FinalEvidenceRejected('wrong_meeting')
    if race is not None and not re.search(fr'京都.{{0,50}}(?<!\d){race}\s*(?:R|レース)(?!\d)',text):raise FinalEvidenceRejected('wrong_race')

def _pairs(text,market,*,official=False):
    label,end,limit=MARKETS[market]
    boundary=r'(?:単勝|複勝|枠連|馬連|ワイド|馬単|3連複|3連単|３連複|３連単)' if official else end
    blocks=re.findall(r'(?<!\S)'+label+r'\s+(.+?)\s+'+boundary+r'(?=\s|$)',text)
    if len(blocks)!=1:raise FinalEvidenceRejected('market_section_not_unique:'+market)
    rest=blocks[0].strip();result={}
    pattern=re.compile(r'(\d{1,2})\s*[-－]\s*(\d{1,2})\s+((?:\d{1,3}(?:,\d{3})+|\d+))\s*円(?:\s+\d+\s+番人気)?(?:\s+|$)')
    while rest:
        m=pattern.match(rest)
        if not m:raise FinalEvidenceRejected('unrecognized_payout_fields:'+market)
        a,b,y=map(int,(m[1],m[2],m[3].replace(',','')));pair=(a,b)
        if not 1<=a<=b<=limit or (market=='quinella' and a==b) or not 100<=y<=20_000_000 or pair in result:raise FinalEvidenceRejected('invalid_or_duplicate_payout_pair')
        result[pair]=y;rest=rest[m.end():].strip()
    if not result:raise FinalEvidenceRejected('empty_payouts')
    return result

def _refunds(text):
    """Recognize explicit market-qualified pair refunds only; never infer frame refunds from horse withdrawal alone."""
    if not re.search(r'返還',text):return {'quinella':set(),'bracket_quinella':set()}
    # Recognize explicit no-refund statement or an unambiguous pair list.
    if re.search(r'返還\s*[:：]?\s*(?:なし|ありません)(?=\s|$)',text) and len(re.findall('返還',text))==1:return {'quinella':set(),'bracket_quinella':set()}
    matches=list(re.finditer(r'返還\s*(馬連|枠連)\s*[:：]\s*((?:\d{1,2}[-－]\d{1,2}(?:\s+|$))+)',text))
    if len(matches)!=len(re.findall('返還',text)):raise FinalEvidenceRejected('refund_layout_unverified')
    out={'quinella':set(),'bracket_quinella':set()}
    for m in matches:
        market='quinella' if m[1]=='馬連' else 'bracket_quinella';limit=MARKETS[market][2]
        for a,b in re.findall(r'(\d{1,2})[-－](\d{1,2})',m[2]):
            a,b=int(a),int(b)
            if not 1<=a<=b<=limit or (a==b and market=='quinella') or (a,b) in out[market]:raise FinalEvidenceRejected('invalid_refund_pair')
            out[market].add((a,b))
    return out

def _official_sections(result_raw,payout_raw,day,race,*,partial=False):
    def soup(raw):
        try:text=raw.decode('cp932','strict')
        except UnicodeDecodeError:text=raw.decode('utf8','strict')
        return BeautifulSoup(text,'html.parser')
    ar,br=soup(result_raw),soup(payout_raw)
    ra=ar.select('div.race_result_unit div.refund_area')
    units=br.select('ul.hrai_unit_list > li[id^="harai_"]')
    if not ra and not units:return None
    if len(ra)!=1:raise FinalEvidenceRejected('official_layout_ambiguous')
    if partial:
        # One independently identified unit suffices for item observation.
        chosen=[x for x in units if x.get('id')==f'harai_{race}R']
        if len(chosen)!=1:raise FinalEvidenceRejected('official_race_unit_ambiguous')
    elif len(units)!=12 or {x.get('id') for x in units}!={f'harai_{i}R' for i in range(1,13)}:
        raise FinalEvidenceRejected('official_layout_ambiguous')
    heads=[x for x in ar.select('h1') if x.get_text(' ',strip=True).startswith('レース結果')];pheads=[x for x in br.select('h1') if x.get_text(' ',strip=True).startswith('払戻金一覧')]
    if len(heads)!=1 or len(pheads)!=1:raise FinalEvidenceRejected('official_heading_ambiguous')
    h=heads[0].get_text(' ',strip=True);ph=pheads[0].get_text(' ',strip=True)
    _identity(h,day,race);_identity(ph,day)
    if not h.startswith('レース結果') or not ph.startswith('払戻金一覧'):raise FinalEvidenceRejected('official_heading_invalid')
    unit=next(x for x in units if x.get('id')==f'harai_{race}R')
    _identity(unit.get_text(' ',strip=True),day)
    if len(unit.select(f'img[alt="{race}レース"]'))!=1:raise FinalEvidenceRejected('official_race_badge_missing')
    if [x.get_text(' ',strip=True) for x in ra[0].select('h2')]!=['払戻金']:raise FinalEvidenceRejected('official_payout_heading_missing')
    return ra[0],unit

def _official_refunds(node,rows,cancelled,*,only_market=None):
    # Only the race-local explicit refund definition list is admissible.
    matches=[]
    for dl in node.select('dl'):
        if any(dt.get_text(' ',strip=True)=='返還' for dt in dl.select('dt')):
            matches.append(dl)
    if len(matches)>1:raise FinalEvidenceRejected('official_refund_ambiguous')
    horses,frames=set(),set();frame_label=None
    if matches:
        dd=matches[0].select('dd')
        if len(dd)!=1:raise FinalEvidenceRejected('official_refund_value_ambiguous')
        t=dd[0].get_text(' ',strip=True)
        m=re.fullmatch(r'返還馬番\s*((?:\d{1,2}番[\s、,]*)+)(?:(返還枠番|返還同枠)\s*((?:[1-8]枠[\s、,]*)+))?',t)
        if not m:raise FinalEvidenceRejected('official_refund_layout_unverified')
        horses={int(x) for x in re.findall(r'(\d+)番',m[1])}
        frame_label=m[2]
        frames={int(x) for x in re.findall(r'(\d+)枠',m[3] or '')}
    if horses!=cancelled:raise FinalEvidenceRejected('official_refund_horse_mismatch')
    all_pairs=list(combinations(rows,2))
    q={tuple(sorted((x['horse_number'],y['horse_number']))) for x,y in all_pairs if {x['horse_number'],y['horse_number']}&horses}
    # A missing or ambiguous FRAME refund cannot erase an explicitly verified
    # horse-number refund. The old full-market contract stays unchanged.
    if only_market=='quinella':return {'quinella':q}
    if only_market not in (None,'bracket_quinella'):raise FinalEvidenceRejected('unknown_refund_market')
    initial={tuple(sorted((x['frame_number'],y['frame_number']))) for x,y in all_pairs}
    available={tuple(sorted((x['frame_number'],y['frame_number']))) for x,y in all_pairs if x['horse_number'] not in horses and y['horse_number'] not in horses}
    lost=initial-available
    affected={r['frame_number'] for r in rows if r['horse_number'] in horses}
    required={f for f in affected if (f,f) in lost or not any(r['frame_number']==f and r['horse_number'] not in horses for r in rows)}
    if frames!=required:raise FinalEvidenceRejected('official_refund_frame_mismatch')
    # The independently observed official label distinguishes the same-frame
    # combination from withdrawal of every runner in that frame. Never use
    # the same-frame label as evidence of an entirely unavailable frame.
    if frame_label=='返還同枠':
        same_frame={f for f in affected if (f,f) in lost and any(r['frame_number']==f and r['horse_number'] not in horses for r in rows)}
        if frames!=same_frame:raise FinalEvidenceRejected('official_same_frame_refund_mismatch')
    return {'quinella':{tuple(sorted((x['horse_number'],y['horse_number']))) for x,y in all_pairs if {x['horse_number'],y['horse_number']}&horses},'bracket_quinella':lost}

def reconcile(*,result_raw,payout_raw,day,race,registered,result_url,result_utc,payout_utc,start_utc):
    """Compare independently acquired result and payout originals; explicit finality still required."""
    if type(race) is not int or not 1<=race<=12:raise FinalEvidenceRejected('invalid_race')
    if not (_utc(start_utc)<_utc(result_utc) and _utc(start_utc)<_utc(payout_utc)):raise FinalEvidenceRejected('not_post_start')
    if sha256(result_raw).digest()==sha256(payout_raw).digest():raise FinalEvidenceRejected('not_independent_pages')
    a,b=_text(result_raw),_text(payout_raw)
    _identity(a,day,race);_identity(b,day)
    # Meeting payout page must identify each race separately. Reject duplicate
    # sections instead of borrowing the closest or first race's prices.
    official=_official_sections(result_raw,payout_raw,day,race)
    if official:
        a,section=(x.get_text(' ',strip=True) for x in official)
    else:
        sections=list(re.finditer(r'(?<!\d)(1[0-2]|[1-9])\s*(?:R|レース)(?!\d)',b))
        chosen=[i for i,m in enumerate(sections) if int(m[1])==race]
        if len(chosen)!=1:raise FinalEvidenceRejected('payout_race_section_ambiguous')
        i=chosen[0];section=b[sections[i].end():sections[i+1].start() if i+1<len(sections) else len(b)]
    roster=extract_result_roster(result_raw,result_url)
    if roster['parse_errors'] or roster['race_count']!=1:raise FinalEvidenceRejected('result_roster_invalid')
    rows=roster['races'][0]['rows'];actual=sorted((r['horse_number'],r['frame_number'],r['horse_name']) for r in rows)
    if actual!=sorted(tuple(x) for x in registered):raise FinalEvidenceRejected('registered_roster_mismatch')
    def rank(row):
        match=re.fullmatch(r'(\d{1,2})(?:\s*同着)?',row['placing'])
        return int(match[1]) if match else None
    first=[r for r in rows if rank(r)==1];second=[r for r in rows if rank(r)==2]
    if len(first)>=2 and not second:winning=list(combinations(first,2))
    elif len(first)==1 and second:winning=list(product(first,second))
    else:raise FinalEvidenceRejected('unresolved_placing')
    expected={'quinella':{tuple(sorted((x['horse_number'],y['horse_number']))) for x,y in winning},'bracket_quinella':{tuple(sorted((x['frame_number'],y['frame_number']))) for x,y in winning}}
    cancelled={r['horse_number'] for r in rows if r['placing'] in ('取消','除外','出走取消','競走除外')}
    if official:
        refund_a,refund_b=(_official_refunds(x,rows,cancelled) for x in official)
    else:refund_a,refund_b=_refunds(a),_refunds(section)
    if refund_a!=refund_b:raise FinalEvidenceRejected('independent_refunds_disagree')
    registered_numbers={r['horse_number'] for r in rows}
    expected_cancel_refunds={p for p in combinations(sorted(registered_numbers),2) if set(p)&cancelled}
    if not expected_cancel_refunds<=refund_a['quinella']:raise FinalEvidenceRejected('cancelled_refunds_unproved')
    for m,field in (('quinella','horse_number'),('bracket_quinella','frame_number')):
        allowed={r[field] for r in rows}
        if any(not set(p)<=allowed for p in refund_a[m]):raise FinalEvidenceRejected('refund_outside_roster')
    markets={}
    for market in MARKETS:
        pa,pb=_pairs(a,market,official=bool(official)),_pairs(section,market,official=bool(official))
        if pa!=pb or set(pa)!=expected[market] or set(pa)&refund_a[market]:raise FinalEvidenceRejected('payout_or_placing_conflict:'+market)
        markets[market]={'payout_per_100':{'-'.join(map(str,p)):v for p,v in sorted(pa.items())},'refunded_pairs':[list(p) for p in sorted(refund_a[market])]}
    # Explicit finality of BOTH sections, never infer from evening time.
    final=all(re.search(r'(?<![未不非])確定(?:結果|払戻|着順)|(?:結果|払戻金|着順)\s*確定',s)
              and not re.search(r'未確定|確定前|確定待ち|速報|審議中',s) for s in (a,section))
    correction=any('訂正' in s for s in (a,section))
    if correction and not all('訂正' in s for s in (a,section)):raise FinalEvidenceRejected('correction_not_independently_confirmed')
    return {'schema':'kyoto_impl30_reconciled_postrace.v1','day':day,'race':race,'markets':markets,'result_sha256':sha256(result_raw).hexdigest(),'payout_sha256':sha256(payout_raw).hexdigest(),'result_utc':result_utc,'payout_utc':payout_utc,'state':'DUAL_PAGE_EXPLICIT_FINAL' if final else 'DUAL_PAGE_MATCH_FINALITY_UNPROVEN','correction':correction,'official_payout_publication_verified':bool(official and not any(re.search(r'未確定|確定前|確定待ち|速報|審議中',t) for t in (a,section))),'settlement_authorized':False}

def append_revision(directory,observation):
    """Immutable per-race sequence. Repeat identical payload is idempotent; change requires later explicit correction."""
    if observation.get('state')!='DUAL_PAGE_EXPLICIT_FINAL':raise FinalEvidenceRejected('finality_unproven')
    directory=Path(directory);directory.mkdir(parents=True,exist_ok=True)
    if directory.is_symlink():raise FinalEvidenceRejected('unsafe_revision_directory')
    def canonical(x):return json.dumps(x,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False).encode()
    prior=None;head='0'*64;versions=sorted(directory.glob('revision-*.json'))
    for i,path in enumerate(versions,1):
        if path.is_symlink() or path.name!=f'revision-{i:04d}.json':raise FinalEvidenceRejected('revision_sequence_invalid')
        row=json.loads(path.read_bytes());payload=row['observation'];body={'version':i,'previous_sha256':head,'observation':payload}
        if row!={**body,'sha256':sha256(canonical(body)).hexdigest()}:raise FinalEvidenceRejected('revision_chain_invalid')
        head=row['sha256'];prior=payload
    if prior is not None:
        if (prior['day'],prior['race'])!=(observation['day'],observation['race']):raise FinalEvidenceRejected('cross_race_revision')
        if prior['markets']==observation['markets']:return {'state':'UNCHANGED','version':len(versions),'sha256':head}
        if not observation['correction'] or min(_utc(observation[k]) for k in ('result_utc','payout_utc'))<=max(_utc(prior[k]) for k in ('result_utc','payout_utc')):raise FinalEvidenceRejected('unproven_or_stale_correction')
    body={'version':len(versions)+1,'previous_sha256':head,'observation':observation};row={**body,'sha256':sha256(canonical(body)).hexdigest()}
    with (directory/f'revision-{body["version"]:04d}.json').open('xb') as f:f.write(canonical(row)+b'\n')
    return {'state':'APPENDED','version':body['version'],'sha256':row['sha256']}
