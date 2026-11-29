import unittest,tempfile,json
from pathlib import Path
from hashlib import sha256
from diagnostics.kyoto_impl39_sp_market_union import assess,context
from diagnostics.kyoto_impl30_day_coverage import digest,proof,combine
from diagnostics.kyoto_weekend_postflight import check_originals
from diagnostics.kyoto_impl31_sp_saved_roster_audit import assess_checked
from tests.test_jra_market_source_chain import html,MENU,Q,B,RUNNERS,TOKEN1,TOKEN2
DAY="20261129";STAMP="2026-11-29T02:00:00Z";START="2026-11-29T06:45:00+00:00"
class SPUnion(unittest.TestCase):
    def test_authenticated_source_bridge_and_negative_cases(self):
        for host in ("sp.jra.jp","app.jra.jp"):
            with self.subTest(host=host),tempfile.TemporaryDirectory() as td:
                p=Path(td)
                names=tuple((n,f,"馬"+str(n)) for n,f in RUNNERS)
                row={"roster_digest":"a"*64,"named_roster_digest":digest(names),"start_utc":START,"racecard":proof("b"*64,STAMP),"horses":{str(n):{} for n,_ in RUNNERS},"track":{},"markets":{}}
                pc={"day":DAY,"run_id":"1","races":{"11":row}}
                bound=context([pc],DAY)
                url=f"https://{host}/JRADB/accessD.html?CNAME=sw01dde01082026050611{DAY}%2FAA"
                nav=f'<a href="{url}">京都 11R</a>'.encode("cp932")
                (p/"official_sp_discovery_1.html").write_bytes(nav)
                (p/"sp_discovery_receipt.json").write_text(json.dumps({"day":DAY,"not_pc_derived":True,"attempts":[{"file":"official_sp_discovery_1.html","url":f"https://{host}/","sha256":sha256(nav).hexdigest(),"captured_at_utc":STAMP}]}))
                rec={"day":DAY,"channel":"SP","race_number":11,"local_target_race_key":f"KYOTO:{DAY}:11","observed_sp_source_url":url,"racecard_fetched":True}
                def save(name,key,raw,token=None,stamp=STAMP):
                    (p/("r11_"+name)).write_bytes(raw)
                    rec.update({key+"_sha256":sha256(raw).hexdigest(),key+"_captured_at_utc":stamp})
                    if token:rec[key+"_action"]=token
                def emit(): (p/"r11_sp_receipt.json").write_text(json.dumps(rec))
                def current(title,body):return html(title,body).replace("11月7日".encode("cp932"),"11月29日".encode("cp932")).replace(b"20261107",DAY.encode())
                t1=TOKEN1.replace("pw","sw",1).replace("20261107",DAY);t2=TOKEN2.replace("pw","sw",1).replace("20261107",DAY)
                menu=MENU.replace(TOKEN1,t1).replace(TOKEN2,t2)
                card=('<html><h2>2026年11月29日 京都 11R 出馬表 6頭</h2><a onclick="return doAction(\'/JRADB/accessO.html\',\'swMenu/A0\')">オッズ</a><table>'+''.join(f'<tr><td class="wban">{f}</td><td class="uban">{n}</td><td><a href="/JRADB/accessU.html">{nm}</a></td></tr>' for n,f,nm in names)+'</table></html>').encode("cp932")
                save("official_sp_racecard.html","racecard",card)
                save("official_sp_odds_menu.html","sp_odds_menu",current("オッズ",menu),"swMenu/A0")
                save("official_sp_quinella_odds.html","sp_quinella",current("馬連オッズ",Q),t1)
                save("official_sp_bracket_quinella_odds.html","sp_bracket_quinella",current("枠連オッズ",B),t2)
                emit()
                def replay():
                    post=check_originals(p,day=DAY,channel="SP")
                    return assess(p,DAY,2,post,assess_checked(p,DAY,post),bound)
                result=replay()
                self.assertTrue(result["races"]["11"]["paired_same_slot"])
                c=combine(DAY,[pc],sp_slots=[result])
                self.assertEqual(c["totals"]["racecards"],1)
                self.assertEqual(c["totals"]["registered_horses_known"],6)
                self.assertEqual(c["totals"]["paired_same_slot_races"],1)
                self.assertEqual(c["authenticated_pc_slots"],1)
                self.assertEqual(c["races"]["11"]["markets"]["quinella"]["channel"],"SP")
                rec["sp_bracket_quinella_action"]="swBad/A0";emit()
                partial=replay();self.assertEqual(set(partial["races"]["11"]["markets"]),{"quinella"})
                self.assertEqual(combine(DAY,[pc],sp_slots=[partial])["totals"]["paired_same_slot_races"],0)
                rec["sp_quinella_captured_at_utc"]=START;emit()
                self.assertEqual(replay()["races"],{})
                self.assertEqual(combine(DAY,[],sp_slots=[result])["totals"]["racecards"],0)
                # Card conditions survive unavailable market menu, only under exact
                # authenticated same-roster prestart matching.
                conditions='<div id="raceTitle"><div class="kyosoJoken"><span>天候:曇　ダート:良</span></div></div>'.encode("cp932")
                save("official_sp_racecard.html","racecard",card.replace(b"<table>",conditions+b"<table>"));emit()
                bound_conditions=replay()
                self.assertEqual(set(bound_conditions["races"]["11"]["track"]),{"weather","dirt_going"})
                merged=combine(DAY,[pc],sp_slots=[bound_conditions])
                self.assertEqual(merged["totals"]["weather"],1)
                self.assertEqual(merged["totals"]["dirt_going"],1)
                self.assertEqual(merged["totals"]["turf_going"],0)
                self.assertEqual(merged["races"]["11"]["track"]["weather"]["channel"],"SP")
                save("official_sp_racecard.html","racecard",card);emit()
                # PC absence must not discard an independently complete prestart SP card.
                rec["sp_bracket_quinella_action"]=t2
                rec["sp_quinella_captured_at_utc"]=STAMP
                full=card.replace("</h2>".encode("cp932")," 発走時刻：15時45分</h2>".encode("cp932"))
                save("official_sp_racecard.html","racecard",full);emit()
                def independent():
                    post=check_originals(p,day=DAY,channel="SP")
                    return assess(p,DAY,2,post,assess_checked(p,DAY,post),{})
                mobile=independent()
                recovered=combine(DAY,[],sp_slots=[mobile])
                self.assertEqual(recovered["totals"]["racecards"],1)
                self.assertEqual(recovered["totals"]["registered_horses_known"],6)
                self.assertEqual(recovered["totals"]["paired_same_slot_races"],1)
                self.assertEqual(recovered["authenticated_pc_slots"],0)
                self.assertEqual(recovered["races"]["11"]["roster_source_channel"],"SP")
                self.assertFalse(recovered["prediction_ready"])
                self.assertEqual(recovered["totals"]["profile"],0)
                self.assertEqual(recovered,combine(DAY,[],sp_slots=[mobile]))
                # Independent SP card also fills weather/going without PC or
                # odds menu. An unrelated bad field must not veto its roster.
                save("official_sp_racecard.html","racecard",full.replace(b"<table>",conditions+b"<table>"));emit()
                rec["sp_odds_menu_action"]="swBad/A0";emit()
                standalone_conditions=independent()
                source=combine(DAY,[],sp_slots=[standalone_conditions])
                self.assertEqual(source["totals"]["racecards"],1)
                self.assertEqual(source["totals"]["weather"],1)
                self.assertEqual(source["totals"]["dirt_going"],1)
                self.assertEqual(source["totals"]["paired_same_slot_races"],0)
                import copy
                forged=copy.deepcopy(standalone_conditions)
                forged["races"]["11"]["track"]["weather"]["sha256"]="f"*64
                checked=combine(DAY,[],sp_slots=[forged])
                self.assertEqual(checked["totals"]["racecards"],1)
                self.assertEqual(checked["totals"]["weather"],0)
                self.assertEqual(checked["totals"]["dirt_going"],1)
                rec["sp_odds_menu_action"]="swMenu/A0";emit()
                save("official_sp_racecard.html","racecard",full);emit()
                # Failed condition parsing must not suppress both genuine
                # market originals in the same authenticated SP race.
                from unittest.mock import patch
                with patch("diagnostics.kyoto_g05_conditions._race_fields",side_effect=ValueError("fixture")):
                    self.assertTrue(replay()["races"]["11"]["paired_same_slot"])
                for bad in (card,full.replace("6頭".encode("cp932"),"7頭".encode("cp932")),full.replace("15時45分".encode("cp932"),"10時00分".encode("cp932")),full.replace("</h2>".encode("cp932")," 発走16:00</h2>".encode("cp932")),full.replace(b'class="uban">1',b'class="uban keshi">'+ "取消".encode("cp932"))):
                    save("official_sp_racecard.html","racecard",bad);emit()
                    self.assertEqual(combine(DAY,[],sp_slots=[independent()])["totals"]["racecards"],0)
                # Different source rosters cannot be silently joined.
                import copy
                save("official_sp_racecard.html","racecard",full);emit()
                conflict=copy.deepcopy(pc);conflict["run_id"]="3";conflict["races"]["11"]["roster_digest"]="c"*64
                self.assertEqual(combine(DAY,[pc,conflict],sp_slots=[mobile])["races"]["11"]["state"],"ROSTER_OR_START_CONFLICT")
                post=check_originals(p,day=DAY,channel="SP")
                separate=assess(p,DAY,2,post,assess_checked(p,DAY,post),context([pc,conflict],DAY))
                self.assertEqual(separate["races"]["11"]["pc_context_state"],"PC_ROSTER_CONFLICT")
                self.assertTrue(separate["races"]["11"]["paired_same_slot"])
                conflict_day=combine(DAY,[pc,conflict],sp_slots=[separate])
                conflict_row=conflict_day["races"]["11"]
                self.assertEqual(conflict_row["state"],"ROSTER_OR_START_CONFLICT")
                self.assertEqual(conflict_day["totals"]["paired_same_slot_races"],0)
                self.assertEqual(conflict_row["markets"],{})
                self.assertEqual(len(conflict_row["retained_conflict_sources"]),3)
                mobile_source=next(x for x in conflict_row["retained_conflict_sources"] if x["origin"]=="SP_INDEPENDENT")
                self.assertEqual(set(mobile_source["markets"]),{"quinella","bracket_quinella"})
                self.assertFalse(mobile_source["pair_certified"])
                self.assertEqual(combine(DAY,[pc],sp_slots=[separate])["totals"]["paired_same_slot_races"],1)
                # Different SP names with independently valid originals remain a conflict.
                different=full.replace("馬1".encode("cp932"),"別馬".encode("cp932"))
                save("official_sp_racecard.html","racecard",different);emit()
                other=independent();other["run_id"]="4"
                self.assertEqual(combine(DAY,[],sp_slots=[mobile,other])["races"]["11"]["state"],"ROSTER_OR_START_CONFLICT")
                self.assertEqual(combine(DAY,[pc],sp_slots=[other])["races"]["11"]["state"],"ROSTER_OR_START_CONFLICT")
                mismatched=replay()
                self.assertEqual(mismatched["races"]["11"]["pc_context_state"],"PC_SP_ROSTER_OR_START_DISAGREEMENT")
                self.assertEqual(combine(DAY,[pc],sp_slots=[mismatched])["totals"]["racecards"],0)
                # Card-only evidence remains available even if market navigation fails.
                rec["sp_odds_menu_action"]="swBad/A0";emit()
                only=combine(DAY,[],sp_slots=[independent()])
                self.assertEqual(only["totals"]["racecards"],1)
                self.assertEqual(only["totals"]["paired_same_slot_races"],0)

    def test_current_dedicated_weight_fields_and_isolation(self):
        from diagnostics.kyoto_impl39_sp_market_union import card_weights
        from datetime import datetime
        from hashlib import sha256
        when=datetime.fromisoformat(STAMP.replace("Z","+00:00"))
        names=((1,1,"馬1"),(2,2,"馬2"),(3,3,"馬3"),(4,4,"馬4"))
        card=('<table><tr><th class="uma">馬名 / 馬体重</th></tr>'+
              ''.join(f'<tr><td class="uban">{n}</td><td><a href="/JRADB/accessU.html">{nm}</a><span><span class="batai">{v}</span></span></td></tr>'
                       for (n,_,nm),v in zip(names,("498kg(-4)","480kg(初出走)","502kg(±0)","未発表")))+
              '</table>').encode("cp932")
        def read(raw):return card_weights(raw,names,sha256(raw).hexdigest(),when)
        got=read(card)
        self.assertEqual(got["1"]["body_weight_kg"],{**proof(sha256(card).hexdigest(),STAMP,498),"channel":"SP","source_kind":"INDEPENDENT_SP_PRESTART_WEIGHT"})
        self.assertEqual(got["1"]["body_weight_change_kg"]["value_digest"],digest(-4))
        self.assertEqual(set(got["2"]),{"body_weight_kg"})
        self.assertEqual(got["3"]["body_weight_change_kg"]["value_digest"],digest(0))
        self.assertNotIn("4",got)
        bad=card.replace(b'498kg(-4)',b'498kg(-4)</span><span class="batai">300kg(+1)')
        self.assertNotIn("1",read(bad));self.assertIn("2",read(bad))
        self.assertEqual(read(card.replace("馬体重".encode("cp932"),"負担重量".encode("cp932"))),{})
        self.assertNotIn("1",read(card.replace("馬1".encode("cp932"),"別馬".encode("cp932"))))
        self.assertEqual(got,read(card))
    def test_explicit_disabled_market_vs_missing_link_and_registered_frames(self):
        from diagnostics.kyoto_impl39_sp_market_union import market_sale_observation
        from datetime import datetime
        from unittest.mock import patch
        when=datetime.fromisoformat(STAMP.replace("Z","+00:00"))
        named=tuple((n,n,"Horse"+str(n)) for n in range(1,9))
        card=('<table>'+''.join(f'<tr><td class="uban">{n}</td></tr>' for n in range(1,9))+'</table>').encode()
        menu=b"fixture current official menu"
        pc={"named_roster_digest":digest(named),"roster_digest":"a"*64,"start_utc":START}
        states={"quinella":"OBSERVED","bracket_quinella":"SOURCE_DISABLED"}
        def read(card=card,named=named,states=states,matched=True,phase="CURRENT"):
            with patch("diagnostics.jra_odds_phase.source_odds_phase",return_value=phase):
                return market_sale_observation(card,menu,day=DAY,number=9,named=named,pc=pc,card_sha=sha256(card).hexdigest(),card_time=when,menu_time=when,links={"market_link_states":states},pc_matched=matched)
        good=read()
        self.assertTrue(good["bracket_current_nonoffer_supported"])
        self.assertFalse(good["sale_opening_snapshot_independently_proved"])
        self.assertEqual(good,read())
        self.assertFalse(read(states={**states,"bracket_quinella":"NO_VERIFIED_LINK"})["bracket_current_nonoffer_supported"])
        self.assertFalse(read(states={**states,"bracket_quinella":"OBSERVED"})["bracket_current_nonoffer_supported"])
        self.assertFalse(read(named=(*named[:7],(8,7,"Horse8")))["bracket_current_nonoffer_supported"])
        self.assertFalse(read(card=card.replace(b'>8<',b'>'+ "取消".encode("cp932")+b'<'))["bracket_current_nonoffer_supported"])
        self.assertFalse(read(matched=False)["bracket_current_nonoffer_supported"])
        self.assertIsNone(read(phase="FINAL"))
if __name__=="__main__":unittest.main()
