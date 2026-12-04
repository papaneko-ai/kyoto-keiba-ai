import unittest
from datetime import datetime, timezone
from diagnostics import kyoto_meeting_reservation as r

REPO="papaneko-ai/kyoto-keiba-ai"
def programme(day="20270104",venue="京都"):
    d=datetime.strptime(day,"%Y%m%d")
    return (f"<h1>{d.year}年{d.month}月{d.day}日（月曜）　競馬番組</h1>"
            f"<div>1回<span>{venue}</span>1日</div><table><tr><td>1レース</td></tr></table>"
            "<a>京都競馬場</a>").encode()

class CalendarResilienceTests(unittest.TestCase):
    # Minimal synthetic HTML reflecting independently observed official
    # programme headings and cancellation wording, not archived source bytes.
    def page(self,day,sections):
        d=datetime.strptime(day,"%Y%m%d")
        return (f"<h1>{d.year}年{d.month}月{d.day}日（月曜） 競馬番組</h1>"+sections).encode()
    def test_observed_url_month_shape(self):
        for day,month,filename in (("20260104","1","0104.html"),("20260209","2","0209.html"),("20261205","12","1205.html"),("20270104","1","0104.html")):
            self.assertEqual(r.calendar_url(day),f"https://www.jra.go.jp/keiba/calendar{day[:4]}/{day[:4]}/{month}/{filename}")
    def test_repeated_substitute_meeting_and_original_identity(self):
        for day,month_date,next_day in (("20260208","2月9日","20260209"),("20260209","2月10日","20260210")):
            raw=self.page(day,f"<h2>2回京都4日</h2><p>京都競馬は雪のため中止。</p><p>代替競馬は{month_date}（月曜）に実施。</p>")
            result=r.parse_programme(raw,day)
            self.assertEqual(result["state"],"KYOTO_CANCELLED")
            self.assertEqual(result["replacement_days"],[next_day])
        self.assertEqual(r.parse_programme(self.page("20260210","<h2>2回京都4日</h2><td>1レース</td>"),"20260210")["state"],"KYOTO_PLANNED")
    def test_other_venue_cancellation_never_cancels_kyoto(self):
        raw=self.page("20260208","<h2>2回京都4日</h2><td>1レース</td><h2>1回東京4日</h2><p>東京競馬は雪のため中止。</p>")
        self.assertEqual(r.parse_programme(raw,"20260208")["state"],"KYOTO_PLANNED")
    def test_race_only_keeps_other_races(self):
        raw=self.page("20260208","<h2>2回京都4日</h2><td>1レース</td><p>京都競馬は第4レースを取りやめ。</p><td>5レース</td>")
        result=r.parse_programme(raw,"20260208")
        self.assertEqual(result["state"],"KYOTO_PLANNED")
        self.assertEqual(result["cancelled_races"],[4])
    def test_generic_disclaimer_is_not_cancellation(self):
        raw=self.page("20260208","<p>レースの中止・延期といった変更情報が発生する場合があります。</p><h2>2回京都4日</h2><td>1レース</td>")
        self.assertEqual(r.parse_programme(raw,"20260208")["state"],"KYOTO_PLANNED")
    def test_full_cancellation_with_race_rows_is_not_normal_skip(self):
        raw=self.page("20260208","<h2>2回京都4日</h2><p>京都競馬は雪のため中止。</p><td>1レース</td>")
        self.assertEqual(r.parse_programme(raw,"20260208")["state"],"UNKNOWN_PROGRAMME_CONFLICT")
    def test_no_meeting_requires_dated_positive_evidence(self):
        day="20261203"
        raw=self.page(day,"<p>本日は中央競馬の開催はありません。</p>")
        self.assertEqual(r.parse_programme(raw,day)["state"],"NO_CENTRAL_MEETING_CONFIRMED")
        self.assertEqual(r.parse_programme(raw,"20261204")["state"],"UNKNOWN_MEETING_IDENTITY")
        self.assertEqual(r.parse_programme(self.page(day,"<p>空欄</p>"),day)["state"],"UNKNOWN_PROGRAMME_STRUCTURE")
        self.assertEqual(r.parse_programme(self.page(day,"<p>本日は中央競馬の開催はありません。</p><h2>2回京都4日</h2>"),day)["state"],"UNKNOWN_PROGRAMME_CONFLICT")
    def test_no_collection_error_for_known_nonmeeting_or_cancellation(self):
        req=r.reservation("20261203","daytime","utc-0015")
        for state,expected in (("NO_CENTRAL_MEETING_CONFIRMED","NO_CENTRAL_MEETING_PLANNED"),("KYOTO_CANCELLED","KYOTO_MEETING_CANCELLED"),("OTHER_VENUE_ONLY","NO_KYOTO_PLANNED")):
            with self.subTest(state=state):
                rows=r.route_opportunities(req,repo=REPO,calendar=lambda _:{"state":state},
                    list_runs=lambda _:self.fail("no run lookup"),dispatch=lambda *_:self.fail("no dispatch"))
                self.assertEqual([row["state"] for row in rows],[expected,expected])
                self.assertTrue(all(row["acquisition_expected"] is False and not row["source_failure"] for row in rows))
    def test_unknown_calendar_cannot_turn_into_normal_skip(self):
        req=r.reservation("20261203","daytime","utc-0015")
        for obs in (None,[],{"state":"UNKNOWN_HTTP","http_status":404},{"state":"UNKNOWN_HTTP","http_status":403},{"state":"UNKNOWN_HTTP","http_status":429},{"state":"UNKNOWN_PROGRAMME_FORMAT"}):
            rows=r.route_opportunities(req,repo=REPO,calendar=lambda _:obs,list_runs=lambda _:[],dispatch=lambda *_:self.fail("no dispatch"))
            self.assertTrue(all(x["state"]=="CALENDAR_UNRESOLVED" and x["acquisition_expected"] is None and x["calendar_decision_unresolved"] for x in rows))
    def test_cancelled_meeting_followup_independent(self):
        calls=[]
        req=r.reservation("20260208","postrace","utc-1000")
        out=r.route(req,repo=REPO,calendar=lambda _:{"state":"KYOTO_CANCELLED"},list_runs=lambda _:[],dispatch=lambda f,i:calls.append((f,i)))
        self.assertEqual(out["state"],"DISPATCH_ACCEPTED_NOT_RUN_PROOF")
        self.assertTrue(out["cancelled_meeting_followup"])
        self.assertFalse(out["acquisition_proved"])
        self.assertEqual(len(calls),1)
    def test_nonmeeting_does_not_suppress_next_day_report(self):
        calls=[]
        rows=r.route_opportunities(r.reservation("20260210","handoff","utc-1200"),repo=REPO,
            calendar=lambda day:{"state":"NO_CENTRAL_MEETING_CONFIRMED" if day=="20260210" else "KYOTO_CANCELLED"},
            list_runs=lambda _:[],dispatch=lambda f,i:calls.append((f,i)))
        self.assertEqual(rows[0]["state"],"NO_CENTRAL_MEETING_PLANNED")
        self.assertEqual(rows[1]["state"],"DISPATCH_ACCEPTED_NOT_RUN_PROOF")
        self.assertEqual(calls[0][0],r.SALE_REPORT)


class CalendarFailureBoundaryTests(unittest.TestCase):
    def test_malformed_state_does_not_break_independent_opportunities(self):
        for state in ({}, [], 123, None):
            with self.subTest(state=state):
                rows=r.route_opportunities(r.reservation("20261203","daytime","utc-0015"),
                    repo=REPO,calendar=lambda _:{"state":state},list_runs=lambda _:[],
                    dispatch=lambda *_:self.fail("unverified state must not dispatch"))
                self.assertEqual(len(rows),2)
                self.assertTrue(all(x["state"]=="CALENDAR_UNRESOLVED" and x["acquisition_expected"] is None for x in rows))

    def test_mixed_date_headers_are_not_authoritative(self):
        raw=programme()+b"<h1>"+ "2027年1月5日（火曜）競馬番組".encode()+b"</h1>"
        self.assertEqual(r.parse_programme(raw,"20270104")["state"],"UNKNOWN_MEETING_IDENTITY")

    def test_unrecognized_partial_cancellation_does_not_cancel_meeting(self):
        for line in ("京都競馬は第4レースのため中止。","京都競馬は第6レースから第4レースを中止。"):
            raw=programme()+f"<p>{line}</p>".encode()
            self.assertEqual(r.parse_programme(raw,"20270104")["state"],"UNKNOWN_PROGRAMME_CONFLICT")

    def test_range_and_later_race_cancellation_preserve_other_races(self):
        for line,expected in (("京都競馬は第4レースから第6レースを中止。",[4,5,6]),
                              ("京都競馬は第8レース以降を取りやめといたします",list(range(8,13)))):
            raw=programme()+f"<p>{line}</p>".encode()
            result=r.parse_programme(raw,"20270104")
            self.assertEqual(result["state"],"KYOTO_PLANNED")
            self.assertEqual(result["cancelled_races"],expected)

    def test_heading_only_does_not_prove_programme(self):
        raw="<h1>2027年1月4日（月曜）競馬番組</h1><h2>1回京都1日</h2>".encode()
        self.assertEqual(r.parse_programme(raw,"20270104")["state"],"UNKNOWN_PROGRAMME_STRUCTURE")

    def test_original_preservation_replay_and_storage_failure(self):
        import tempfile, hashlib
        from pathlib import Path
        from email.message import Message
        from unittest.mock import Mock
        day="20270104"
        raw=programme(day)
        response=Mock()
        response.geturl.return_value=r.calendar_url(day)
        response.read.return_value=raw
        response.headers=Message()
        response.headers["Content-Type"]="text/html; charset=utf-8"
        opener=Mock()
        from contextlib import nullcontext
        opener.open.side_effect=lambda *a,**k:nullcontext(response)
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            first=r.observe_calendar(day,opener=opener,evidence_dir=root)
            second=r.observe_calendar(day,opener=opener,evidence_dir=root)
            self.assertTrue(first["original_preserved"])
            self.assertEqual(first["original_file"],second["original_file"])
            saved=root/first["original_file"]
            self.assertEqual(saved.read_bytes(),raw)
            self.assertEqual(hashlib.sha256(saved.read_bytes()).hexdigest(),first["sha256"])
            self.assertEqual(len(list(root.iterdir())),1)
            saved.write_bytes(b"corrupt")
            self.assertTrue(r.observe_calendar(day,opener=opener,evidence_dir=root)["original_preserved"])
            self.assertEqual(saved.read_bytes(),raw)
            blocked=root/"blocked"
            blocked.write_bytes(b"not a directory")
            failure=r.observe_calendar(day,opener=opener,evidence_dir=blocked)
            self.assertFalse(failure["original_preserved"])
            self.assertEqual(failure["state"],"KYOTO_PLANNED")
            self.assertIn("original_error_class",failure)


class OfficialNoticeReconciliation(unittest.TestCase):
    def notice(self,day="20260209",venues="京都競馬"):
        d=datetime.strptime(day,"%Y%m%d")
        label=f"{d.month}月{d.day}日（月曜）"
        return (f"<p>{d.year}年{d.month}月{d.day}日</p>"
                f"<h1>本日〖{label}〗の{venues}は開催を中止します</h1>"
                f"<p>本日〖{label}〗の{venues}は、積雪のため、開催を中止します。</p>").encode()
    def index(self,day="20260209",venues="京都競馬"):
        d=datetime.strptime(day,"%Y%m%d")
        return (f"<a href='{d:%m%d}04.html'><span>馬券関連</span> 〖！〗本日〖{d.month}月{d.day}日（月曜）〗の{venues}は開催を中止します</a>").encode()
    def test_positive_notice_scope_and_official_link(self):
        for day,venues in (("20260208","東京競馬および京都競馬"),("20260209","京都競馬")):
            d=datetime.strptime(day,"%Y%m%d")
            self.assertEqual(r.cancellation_notice_urls(self.index(day,venues),day),
                [f"https://www.jra.go.jp/news/{d:%Y%m}/{d:%m%d}04.html"])
            self.assertEqual(r.parse_cancellation_notice(self.notice(day,venues),day)["state"],"KYOTO_CANCELLED")
        self.assertEqual(r.cancellation_notice_urls(self.index(venues="東京競馬"),"20260209"),[])
        self.assertEqual(r.cancellation_notice_urls(self.index().replace(b"020904.html",b"https://example.com/news/202602/020904.html"),"20260209"),[])
        self.assertEqual(r.parse_cancellation_notice(self.notice(),"20260208")["state"],"UNKNOWN_NOTICE_SCOPE")
        self.assertEqual(r.parse_cancellation_notice(self.notice(venues="東京競馬"),"20260209")["state"],"UNKNOWN_NOTICE_SCOPE")
    def test_partial_cancel_not_whole_and_absence_not_nonmeeting(self):
        partial=self.index().decode().replace("開催を中止します","第4レースを取りやめます").encode()
        self.assertEqual(r.cancellation_notice_urls(partial,"20260209"),[])
        plan={"race_day":"20260209","state":"KYOTO_PLANNED"}
        unknown={"race_day":"20260209","state":"UNKNOWN_HTTP","http_status":404}
        for x in (plan,unknown):
            for n in (None,{"state":"NO_MATCHING_NOTICE_OBSERVED"},{"state":"UNKNOWN_NOTICE_HTTP","http_status":429},
                {"state":"KYOTO_CANCELLED","notice_day":"20260208","sha256":"a"*64}):
                self.assertEqual(r.resolve_official_calendar(x,n)["state"],x["state"])
        confirmed={"state":"KYOTO_CANCELLED","notice_day":"20260209","sha256":"a"*64}
        self.assertEqual(r.resolve_official_calendar(plan,confirmed)["state"],"KYOTO_CANCELLED")
    def test_supplemental_check_is_bounded_and_refusal_not_bypassed(self):
        from unittest.mock import Mock
        from contextlib import nullcontext
        from email.message import Message
        from urllib.error import HTTPError
        import tempfile
        from pathlib import Path
        day="20260209"
        urls=[r.calendar_url(day),"https://www.jra.go.jp/news/202602/","https://www.jra.go.jp/news/202602/020904.html"]
        bodies=[programme(day),self.index(),self.notice()]
        calls=[]
        def read(req,**kwargs):
            url=req.full_url;calls.append(url)
            response=Mock();response.geturl.return_value=url
            response.read.return_value=bodies[urls.index(url)]
            response.headers=Message();response.headers["Content-Type"]="text/html; charset=utf-8"
            return nullcontext(response)
        opener=Mock();opener.open.side_effect=read
        with tempfile.TemporaryDirectory() as tmp:
            result=r.observe_official_calendar(day,opener=opener,evidence_dir=tmp)
            self.assertEqual(calls,urls)
            self.assertEqual(result["state"],"KYOTO_CANCELLED")
            self.assertEqual(len(list(Path(tmp).iterdir())),3)
            self.assertEqual(result["programme_before_notice"],"KYOTO_PLANNED")
        for status in (403,429,302):
            calls.clear()
            def refuse(req,**kwargs):
                calls.append(req.full_url)
                raise HTTPError(req.full_url,status,"refused",Message(),None)
            opener.open.side_effect=refuse
            self.assertEqual(r.observe_official_calendar(day,opener=opener)["http_status"],status)
            self.assertEqual(calls,urls[:1])


    def test_rescheduled_meeting_identity_is_stable_across_three_days(self):
        d=["20260208","20260209","20260210"]
        rows=[]
        for i,day in enumerate(d):
            x=datetime.strptime(day,"%Y%m%d")
            section="<h2>2回京都4日</h2>"
            if i<2:
                section+="<p>京都競馬は雪のため中止。</p>"+f"<p>代替競馬は2月{9+i}日（月曜）に実施。</p>"
            else:
                section+="<td>1レース</td>"
            raw=(f"<h1>{x.year}年{x.month}月{x.day}日（月曜）競馬番組</h1>"+section).encode()
            rows.append(r.parse_programme(raw,day))
        self.assertEqual([x["meeting_id"] for x in rows],["2026:KYOTO:2:4"]*3)
        self.assertEqual([x["replacement_days"] for x in rows[:2]],[[d[1]],[d[2]]])
        self.assertEqual([x["state"] for x in rows],["KYOTO_CANCELLED","KYOTO_CANCELLED","KYOTO_PLANNED"])

    def test_notice_replacement_scope_and_identity_conflict(self):
        raw=self.notice()+("<p>第2回京都競馬第4日（代替競馬）　第1レースから第12レース</p>"
             "<p>本日の京都競馬の代替競馬は、2月10日（火曜）に出馬投票をやり直さずに開催します。</p>").encode()
        notice=r.parse_cancellation_notice(raw,"20260209")
        self.assertEqual(notice["meeting_id"],"2026:KYOTO:2:4")
        self.assertEqual(notice["replacement_days"],["20260210"])
        self.assertTrue(notice["replacement_is_plan_only"])
        notice["sha256"]="a"*64
        plan={"race_day":"20260209","state":"KYOTO_PLANNED","meeting_id":"2026:KYOTO:2:4"}
        result=r.resolve_official_calendar(plan,notice)
        self.assertEqual(result["state"],"KYOTO_CANCELLED")
        self.assertEqual(result["replacement_days"],["20260210"])
        self.assertTrue(result["replacement_is_plan_only"])
        plan["meeting_id"]="2026:KYOTO:3:4"
        self.assertEqual(r.resolve_official_calendar(plan,notice)["state"],"UNKNOWN_PROGRAMME_CONFLICT")

class ReservationTests(unittest.TestCase):
    def test_official_shape_date_and_venue_not_navigation(self):
        self.assertEqual(r.parse_programme(programme(),"20270104")["state"],"KYOTO_PLANNED")
        self.assertEqual(r.parse_programme(programme(venue="阪神"),"20270104")["state"],"OTHER_VENUE_ONLY")
        self.assertEqual(r.parse_programme(programme(),"20270105")["state"],"UNKNOWN_MEETING_IDENTITY")
        self.assertEqual(r.parse_programme(b"<h1>error</h1>","20270104")["state"],"UNKNOWN_PROGRAMME_FORMAT")
    def test_arbitrary_future_holiday_and_year_rollover(self):
        self.assertEqual(r.calendar_url("20280101"),"https://www.jra.go.jp/keiba/calendar2028/2028/1/0101.html")
        self.assertEqual(r.parse_programme(programme("20281231"),"20281231")["state"],"KYOTO_PLANNED")
        with self.assertRaises(ValueError):r.reservation("20270230","daytime","utc-0015")
    def test_late_native_slot_keeps_intended_day(self):
        a=r.scheduled_reservation("15 0 * * *",datetime(2027,1,4,0,58,tzinfo=timezone.utc))
        self.assertEqual(a,{"race_day":"20270104","phase":"daytime","slot_id":"utc-0015"})
        a=r.scheduled_reservation("0 13 * * *",datetime(2027,1,5,1,0,tzinfo=timezone.utc))
        self.assertEqual(a["race_day"],"20270104")
    def test_exact_active_only_no_same_day_or_success_gate(self):
        req=r.reservation("20270104","daytime","utc-0015")
        f,_,title=r.request_target(req)
        row={"id":10,"head_repository":{"full_name":REPO},"head_branch":"main","event":"workflow_dispatch",
             "path":".github/workflows/"+f,"display_title":title,"status":"in_progress"}
        self.assertEqual(r.active_match([row],title,REPO,f),[10])
        self.assertEqual(r.active_match([{**row,"status":"completed","conclusion":"success"}],title,REPO,f),[])
        self.assertEqual(r.active_match([{**row,"display_title":title.replace("0015","0115")}],title,REPO,f),[])
    def test_lookup_failure_does_not_block_dispatch(self):
        req=r.reservation("20270104","auxiliary","utc-0430");calls=[]
        def broken(_):raise OSError()
        result=r.route(req,repo=REPO,calendar=lambda _:{"state":"KYOTO_PLANNED"},list_runs=broken,
            dispatch=lambda f,i:calls.append((f,i)))
        self.assertEqual(result["state"],"DISPATCH_ACCEPTED_NOT_RUN_PROOF")
        self.assertFalse(result["acquisition_proved"]);self.assertEqual(len(calls),1)
        self.assertEqual(result["issues"][0]["stage"],"ACTIVE_SLOT_LOOKUP")
    def test_unresolved_distinct_from_other_venue(self):
        req=r.reservation("20270104","daytime","utc-0015")
        def forbidden(*_):self.fail("dispatch should not be invoked by unresolved automatic calendar")
        for state,expected in [("UNKNOWN_HTTP","CALENDAR_UNRESOLVED"),("OTHER_VENUE_ONLY","NO_KYOTO_PLANNED")]:
            result=r.route(req,repo=REPO,calendar=lambda _:{"state":state},list_runs=forbidden,dispatch=forbidden)
            self.assertEqual(result["state"],expected)
            self.assertFalse(result["acquisition_proved"])
    def test_failed_source_event_can_handoff_without_calendar(self):
        event={"workflow_run":{"id":123,"head_repository":{"full_name":REPO},"head_branch":"main",
            "path":".github/workflows/"+r.SOURCE,"event":"workflow_dispatch","status":"completed",
            "conclusion":"failure","display_title":"kyoto-meeting:20270104:postrace:utc-1000"}}
        req=r.trusted_source_handoff(event,REPO)
        self.assertEqual(req,r.reservation("20270104","handoff","source-123"))
        def forbidden(*_):self.fail("archive replay should not require live programme")
        result=r.route(req,repo=REPO,calendar=forbidden,list_runs=lambda _:[],dispatch=lambda *_:None,from_source_completion=True)
        self.assertEqual(result["state"],"DISPATCH_ACCEPTED_NOT_RUN_PROOF")
        event["workflow_run"]["head_branch"]="not-main"
        self.assertIsNone(r.trusted_source_handoff(event,REPO))
    def test_condition_opportunity_independent_of_primary_dispatch(self):
        req=r.reservation("20270104","daytime","utc-0015")
        calls=[];cal=[]
        def calendar(day):
            cal.append(day);return {"state":"KYOTO_PLANNED"}
        def dispatch(f,i):
            calls.append((f,i))
            if f==r.SOURCE:raise OSError()
        rows=r.route_opportunities(req,repo=REPO,calendar=calendar,list_runs=lambda _:[],dispatch=dispatch)
        self.assertEqual(cal,["20270104"])
        self.assertEqual([f for f,_ in calls],[r.SOURCE,r.CONDITION])
        self.assertEqual([v["state"] for v in rows],["DISPATCH_FAILED","DISPATCH_ACCEPTED_NOT_RUN_PROOF"])
        self.assertTrue(all(not v["acquisition_proved"] for v in rows))
    def test_condition_failure_does_not_veto_other_source(self):
        calls=[]
        def dispatch(f,i):
            calls.append(f)
            if f==r.CONDITION:raise OSError()
        rows=r.route_opportunities(r.reservation("20270104","auxiliary","utc-0330"),
            repo=REPO,calendar=lambda _:{"state":"KYOTO_PLANNED"},list_runs=lambda _:[],dispatch=dispatch)
        self.assertEqual(calls,[r.SOURCE,r.CONDITION])
        self.assertEqual([v["state"] for v in rows],["DISPATCH_ACCEPTED_NOT_RUN_PROOF","DISPATCH_FAILED"])
    def test_manual_condition_and_postrace_have_independent_targets(self):
        for phase,workflow in [("condition",r.CONDITION),("postrace",r.SOURCE),("handoff",r.HANDOFF)]:
            rows=r.route_opportunities(r.reservation("20270104",phase,"manual"),repo=REPO,
                calendar=lambda _:{"state":"KYOTO_PLANNED"},list_runs=lambda _:[],dispatch=lambda *_:None)
            self.assertEqual([x["workflow"] for x in rows],[workflow])
    def test_postrace_and_final_completion_independent_handoff(self):
        base={"id":321,"head_repository":{"full_name":REPO},"head_branch":"main",
              "event":"workflow_dispatch","status":"completed","conclusion":"failure"}
        request=r.trusted_source_handoff({"workflow_run":{**base,"path":".github/workflows/"+r.SOURCE,
            "display_title":"kyoto-meeting:20270104:postrace:utc-1000"}},REPO)
        calls=[]
        def dispatch(f,i):
            calls.append((f,i))
            if f==r.HANDOFF:raise OSError()
        result=r.route_opportunities(request,repo=REPO,calendar=lambda _:self.fail("no calendar"),list_runs=lambda _:[],dispatch=dispatch,from_source_completion=True)
        self.assertEqual([f for f,_ in calls],[r.HANDOFF,r.FINAL])
        self.assertEqual(calls[1][1]["parent_run"],"321")
        self.assertEqual([v["state"] for v in result],["DISPATCH_FAILED","DISPATCH_ACCEPTED_NOT_RUN_PROOF"])
        request=r.trusted_source_handoff({"workflow_run":{**base,"id":322,"path":".github/workflows/"+r.FINAL,
            "display_title":"kyoto-final-odds:20270104:source-321"}},REPO)
        self.assertEqual(request,r.reservation("20270104","handoff","final-322"))
        calls.clear()
        result=r.route_opportunities(request,repo=REPO,calendar=lambda _:self.fail("no calendar"),list_runs=lambda _:[],dispatch=lambda f,i:calls.append((f,i)),from_source_completion=True)
        self.assertEqual([f for f,_ in calls],[r.HANDOFF])
    def test_workout_preday_and_morning_slots_bind_intended_meeting(self):
        for cron,actual in [("30 11 * * *",datetime(2027,1,3,11,45,tzinfo=timezone.utc)),
                            ("30 11 * * *",datetime(2027,1,4,1,0,tzinfo=timezone.utc)),
                            ("30 22 * * *",datetime(2027,1,3,23,10,tzinfo=timezone.utc))]:
            v=r.scheduled_reservation(cron,actual)
            self.assertEqual((v["race_day"],v["phase"]),("20270104","workout"))
    def test_independent_workout_after_failed_core_or_aux(self):
        for phase in ("daytime","PC","SP","auxiliary"):
            event={"workflow_run":{"id":321,"head_repository":{"full_name":REPO},"head_branch":"main",
                "event":"workflow_dispatch","status":"completed","conclusion":"failure",
                "path":".github/workflows/"+r.SOURCE,"display_title":f"kyoto-meeting:20270104:{phase}:utc-0015"}}
            v=r.trusted_source_handoff(event,REPO)
            self.assertEqual(v,r.reservation("20270104","workout","source-321"))
            calls=[]
            result=r.route_opportunities(v,repo=REPO,calendar=lambda _:self.fail("no calendar dependency"),
                list_runs=lambda _:[],dispatch=lambda f,i:calls.append((f,i)),from_source_completion=True)
            self.assertEqual([f for f,_ in calls],[r.WORKOUT]);self.assertEqual(calls[0][1]["race_day"],"20270104")
            self.assertFalse(result[0]["acquisition_proved"])
    def test_early_condition_binds_jst_day_and_is_independent(self):
        req=r.scheduled_reservation("30 23 * * *",datetime(2027,1,4,23,38,tzinfo=timezone.utc))
        self.assertEqual(req,r.reservation("20270105","condition","utc-2330"))
        calls=[]
        rows=r.route_opportunities(req,repo=REPO,calendar=lambda _:{"state":"KYOTO_PLANNED"},
            list_runs=lambda _:[],dispatch=lambda f,i:calls.append((f,i)),clock=lambda:datetime(2027,1,4,23,38,tzinfo=timezone.utc))
        self.assertEqual([f for f,_ in calls],[r.CONDITION,r.SOURCE])
        self.assertEqual(calls[1][1],{"race_day":"20270105","phase":"daytime","slot_id":"precore-utc-2330"})
        self.assertEqual(calls[0][1]["race_day"],"20270105")
        self.assertFalse(rows[0]["acquisition_proved"])
    def test_next_day_report_reuses_evening_slot_and_is_independent(self):
        calls=[];calendar_calls=[]
        def calendar(day):
            calendar_calls.append(day)
            return {"state":"KYOTO_PLANNED" if day=="20261231" else "OTHER_VENUE_ONLY"}
        rows=r.route_opportunities(r.reservation("20270101","handoff","utc-1200"),repo=REPO,
            calendar=calendar,list_runs=lambda _:[],dispatch=lambda f,i:calls.append((f,i)))
        self.assertEqual(calendar_calls,["20270101","20261231"])
        self.assertEqual(calls,[(r.SALE_REPORT,{"day":"20261231"})])
        self.assertEqual(rows[0]["state"],"NO_KYOTO_PLANNED")
        self.assertFalse(rows[1]["acquisition_proved"])
        self.assertEqual(rows[1]["expected_run_title"],"kyoto-market-sale-report:20261231")
        calls.clear()
        rows=r.route_opportunities(r.reservation("20270101","handoff","utc-1200"),repo=REPO,
            calendar=lambda _:{"state":"OTHER_VENUE_ONLY"},list_runs=lambda _:[],dispatch=lambda f,i:calls.append((f,i)))
        self.assertEqual(calls,[])
    def test_report_completion_replays_previous_meeting_without_calendar_or_loop(self):
        base={"id":331,"head_repository":{"full_name":REPO},"head_branch":"main","event":"workflow_dispatch",
              "status":"completed","path":".github/workflows/"+r.SALE_REPORT,
              "display_title":"kyoto-market-sale-report:20270104","conclusion":"failure"}
        req=r.trusted_source_handoff({"workflow_run":base},REPO)
        self.assertEqual(req,r.reservation("20270104","handoff","sale-report-331"))
        calls=[]
        def no_calendar(day):raise AssertionError("archive replay does not need calendar")
        receipts=r.route_opportunities(req,repo=REPO,calendar=no_calendar,list_runs=lambda _:[],
            dispatch=lambda f,i:calls.append((f,i)),from_source_completion=True)
        self.assertEqual(calls,[(r.HANDOFF,{"race_day":"20270104","slot_id":"sale-report-331"})])
        self.assertEqual(len(receipts),1);self.assertFalse(receipts[0]["acquisition_proved"])
        for change in ({"head_branch":"other"},{"event":"pull_request"},{"display_title":"kyoto-market-sale-report:20270230"},{"status":"in_progress"}):
            self.assertIsNone(r.trusted_source_handoff({"workflow_run":{**base,**change}},REPO))
    def test_dispatch_failure_is_not_success(self):
        def broken(*_):raise OSError()
        result=r.route(r.reservation("20270104","SP","recovery-1"),repo=REPO,
            calendar=lambda _:{"state":"KYOTO_PLANNED"},list_runs=lambda _:[],dispatch=broken)
        self.assertEqual(result["state"],"DISPATCH_FAILED")
        self.assertTrue(result["dispatch_attempted"]);self.assertFalse(result["acquisition_proved"])

if __name__=="__main__":unittest.main()

class HistoricalReportRecovery(unittest.TestCase):
    def test_previous_day_calendar_error_uses_only_positive_archive_hint(self):
        calls=[]
        hint={"state":"POSTRACE_ARCHIVE_DISCOVERY_HINT","day":"20261129","run_id":5,"artifact_id":6,"digest":"sha256:"+"a"*64,"acquisition_proved":False}
        rows=r.route_opportunities(r.reservation("20261130","handoff","utc-1200"),repo=REPO,
            calendar=lambda day:{"state":"OTHER_VENUE_ONLY" if day=="20261130" else "UNKNOWN_HTTP"},
            list_runs=lambda _:[],dispatch=lambda f,i:calls.append((f,i)),prior_meeting=lambda day:hint)
        self.assertEqual(calls,[(r.SALE_REPORT,{"day":"20261129"})])
        self.assertEqual(rows[1]["planning_fallback"],hint)
        self.assertFalse(rows[1]["acquisition_proved"])
    def test_no_hint_and_positive_other_venue_do_not_dispatch(self):
        for state,hint in (("UNKNOWN_HTTP",None),("OTHER_VENUE_ONLY",{"state":"POSTRACE_ARCHIVE_DISCOVERY_HINT","day":"20261129","acquisition_proved":False})):
            x=r.route(r.reservation("20261129","sale-report","next-day-report"),repo=REPO,calendar=lambda _ :{"state":state},list_runs=lambda _:[],dispatch=lambda *_:self.fail("unexpected dispatch"),prior_meeting=lambda _:hint)
            self.assertFalse(x["dispatch_attempted"])
    def test_metadata_identity(self):
        day="20261129";workflow="kyoto-20261128-29-postrace-evidence.yml"
        row={"id":7,"head_repository":{"full_name":REPO},"head_branch":"main","event":"workflow_dispatch","status":"completed","path":".github/workflows/"+workflow}
        a={"id":8,"name":"kyoto-postrace-7-"+day,"digest":"sha256:"+"a"*64,"expired":False}
        def api(path):
            if "/runs/7/artifacts" in path:return {"artifacts":[a]}
            return {"workflow_runs":[row] if workflow in path else []}
        self.assertEqual(r.historical_postrace_hint(day,REPO,api)["artifact_id"],8)
        a["name"]="kyoto-postrace-7-20261128"
        self.assertIsNone(r.historical_postrace_hint(day,REPO,api))

class IndependentCalendarRecovery(unittest.TestCase):
    def test_transport_failure_does_not_veto_condition(self):
        requests=[];calls=[]
        def calendar(day):
            requests.append(day)
            return {"state":"UNKNOWN_TRANSPORT","error_class":"TimeoutError"} if len(requests)==1 else {"state":"KYOTO_PLANNED"}
        rows=r.route_opportunities(r.reservation("20270104","daytime","utc-0015"),
            repo=REPO,calendar=calendar,list_runs=lambda _:[],dispatch=lambda f,i:calls.append(f))
        self.assertEqual(requests,["20270104","20270104"])
        self.assertEqual(calls,[r.CONDITION,r.SOURCE])
        self.assertEqual([x["state"] for x in rows],["DISPATCH_ACCEPTED_NOT_RUN_PROOF","DISPATCH_ACCEPTED_NOT_RUN_PROOF"])
        self.assertEqual(rows[0]["recovered_from_calendar_receipt"]["state"],"CALENDAR_UNRESOLVED")
        self.assertFalse(rows[0]["recovered_from_calendar_receipt"]["dispatch_attempted"])
        self.assertTrue(all(not x["acquisition_proved"] for x in rows))
    def test_refusal_unknown_structure_and_other_venue_are_not_retried(self):
        for obs in ({"state":"UNKNOWN_HTTP","http_status":429,"retry_after":"120"},
                    {"state":"UNKNOWN_HTTP","http_status":403},
                    {"state":"UNKNOWN_PROGRAMME_STRUCTURE"},
                    {"state":"UNKNOWN_TRANSPORT","error_class":"ValueError"},
                    {"state":"OTHER_VENUE_ONLY"}):
            calls=[]
            def calendar(day):
                calls.append(day)
                return obs
            rows=r.route_opportunities(r.reservation("20270104","daytime","utc-0015"),
                repo=REPO,calendar=calendar,list_runs=lambda _:[],dispatch=lambda *_:self.fail("dispatch forbidden"))
            self.assertEqual(calls,["20270104"])
            self.assertEqual(len(rows),2)
    def test_checkpoint_survives_interruption_after_first_dispatch(self):
        import tempfile,json
        from pathlib import Path
        with tempfile.TemporaryDirectory() as d:
            calls=[]
            def dispatch(f,i):
                calls.append(f)
                if f==r.CONDITION:raise KeyboardInterrupt()
            with self.assertRaises(KeyboardInterrupt):
                r.route_opportunities(r.reservation("20270104","daytime","utc-0015"),
                    repo=REPO,calendar=lambda _:{"state":"KYOTO_PLANNED"},list_runs=lambda _:[],
                    dispatch=dispatch,checkpoint=lambda rows:r.write_route_checkpoint(d,rows))
            saved=json.loads((Path(d)/"opportunity_checkpoint.json").read_text())
            self.assertEqual(calls,[r.SOURCE,r.CONDITION])
            self.assertEqual(len(saved["receipts"]),1)
            self.assertEqual(saved["receipts"][0]["workflow"],r.SOURCE)
            self.assertFalse(saved["acquisition_proved"])
    def test_checkpoint_failure_does_not_stop_other_dispatch(self):
        calls=[]
        def broken(_):raise OSError()
        rows=r.route_opportunities(r.reservation("20270104","daytime","utc-0015"),
            repo=REPO,calendar=lambda _:{"state":"KYOTO_PLANNED"},list_runs=lambda _:[],
            dispatch=lambda f,i:calls.append(f),checkpoint=broken)
        self.assertEqual(calls,[r.SOURCE,r.CONDITION])
        self.assertTrue(all(x["issues"][-1]["stage"]=="ROUTER_CHECKPOINT" for x in rows))

class UnattemptedSourceRecovery(unittest.TestCase):
    def test_positive_calendar_recovers_primary_even_if_condition_dispatch_fails(self):
        calls=[];cal=[];snapshots=[]
        def calendar(day):
            cal.append(day)
            if len(cal)==1:raise TimeoutError()
            return {"state":"KYOTO_PLANNED","sha256":"a"*64}
        def dispatch(f,i):
            calls.append((f,i))
            if f==r.CONDITION:raise OSError()
        rows=r.route_opportunities(r.reservation("20270104","auxiliary","utc-0330"),
            repo=REPO,calendar=calendar,list_runs=lambda _:[],dispatch=dispatch,
            checkpoint=lambda rs:snapshots.append(tuple(x["state"] for x in rs)))
        self.assertEqual(cal,["20270104"]*2)
        self.assertEqual([f for f,_ in calls],[r.CONDITION,r.SOURCE])
        self.assertEqual(calls[1][1],{"race_day":"20270104","phase":"auxiliary","slot_id":"utc-0330"})
        self.assertEqual([x["state"] for x in rows],["DISPATCH_ACCEPTED_NOT_RUN_PROOF","DISPATCH_FAILED"])
        self.assertEqual(rows[0]["calendar"],rows[1]["calendar"])
        self.assertEqual(snapshots,[("CALENDAR_UNRESOLVED",),("CALENDAR_UNRESOLVED","DISPATCH_FAILED"),("DISPATCH_ACCEPTED_NOT_RUN_PROOF","DISPATCH_FAILED")])
    def test_second_transport_failure_or_other_venue_never_dispatches(self):
        for second in ({"state":"UNKNOWN_TRANSPORT","error_class":"TimeoutError"},
                       {"state":"OTHER_VENUE_ONLY"},{"state":"UNKNOWN_HTTP","http_status":429}):
            observations=iter([{"state":"UNKNOWN_TRANSPORT","error_class":"TimeoutError"},second])
            rows=r.route_opportunities(r.reservation("20270104","daytime","utc-0015"),
                repo=REPO,calendar=lambda _:next(observations),list_runs=lambda _:[],
                dispatch=lambda *_:self.fail("unverified meeting dispatched"))
            self.assertFalse(rows[0]["dispatch_attempted"])
            self.assertFalse(rows[1]["dispatch_attempted"])
            self.assertNotIn("recovered_from_calendar_receipt",rows[0])
    def test_recovered_primary_respects_exact_active_slot(self):
        req=r.reservation("20270104","daytime","utc-0015")
        f,_,title=r.request_target(req)
        active={"id":9,"head_repository":{"full_name":REPO},"head_branch":"main",
                "event":"workflow_dispatch","path":".github/workflows/"+f,
                "display_title":title,"status":"in_progress"}
        observations=iter([{"state":"UNKNOWN_TRANSPORT","error_class":"TimeoutError"},{"state":"KYOTO_PLANNED"}])
        calls=[]
        rows=r.route_opportunities(req,repo=REPO,calendar=lambda _:next(observations),
            list_runs=lambda workflow:[active] if workflow==r.SOURCE else [],
            dispatch=lambda workflow,i:calls.append(workflow))
        self.assertEqual(calls,[r.CONDITION])
        self.assertEqual(rows[0]["state"],"EXACT_SLOT_ALREADY_ACTIVE")
        self.assertFalse(rows[0]["dispatch_attempted"])
        self.assertEqual(rows[0]["active_run_ids"],[9])

class LegacyReportCompletion(unittest.TestCase):
    def test_observed_scheduled_report_opens_read_only_handoff(self):
        row={"id":46394664868,"head_repository":{"full_name":REPO},"head_branch":"main",
             "path":".github/workflows/"+r.SALE_REPORT,"event":"schedule","status":"completed",
             "conclusion":"success","display_title":"kyoto-market-sale-report:legacy-scheduled",
             "created_at":"2026-11-30T09:52:35Z"}
        req=r.trusted_source_handoff({"workflow_run":row},REPO)
        self.assertEqual(req,r.reservation("20261129","handoff","sale-report-46394664868"))
        calls=[]
        result=r.route_opportunities(req,repo=REPO,calendar=lambda _:self.fail("no calendar"),
            list_runs=lambda _:[],dispatch=lambda f,i:calls.append((f,i)),from_source_completion=True)
        self.assertEqual(calls,[(r.HANDOFF,{"race_day":"20261129","slot_id":"sale-report-46394664868"})])
        self.assertFalse(result[0]["acquisition_proved"])
        for change in ({"created_at":"2026-12-01T00:00:00Z"},{"created_at":"bad"},
                       {"display_title":"kyoto-market-sale-report:20261129"},
                       {"path":".github/workflows/"+r.SOURCE},
                       {"event":"pull_request"},{"head_branch":"candidate"}):
            self.assertIsNone(r.trusted_source_handoff({"workflow_run":{**row,**change}},REPO))

def precore_clock():return datetime(2027,1,3,23,30,tzinfo=timezone.utc)

class PrecoreCollection(unittest.TestCase):
    def test_precore_failure_isolation(self):
        req=r.reservation("20270104","condition","utc-2330")
        for failed in (r.SOURCE,r.CONDITION):
            calls=[];cal=[]
            def calendar(day):
                cal.append(day);return {"state":"KYOTO_PLANNED"}
            def dispatch(f,i):
                calls.append((f,i))
                if f==failed:raise OSError()
            rows=r.route_opportunities(req,repo=REPO,calendar=calendar,list_runs=lambda _:[],dispatch=dispatch,clock=precore_clock)
            self.assertEqual(cal,["20270104"])
            self.assertEqual([f for f,_ in calls],[r.CONDITION,r.SOURCE])
            self.assertEqual(calls[1][1],{"race_day":"20270104","phase":"daytime","slot_id":"precore-utc-2330"})
            self.assertEqual([x["state"] for x in rows],["DISPATCH_FAILED" if f==failed else "DISPATCH_ACCEPTED_NOT_RUN_PROOF" for f,_ in calls])
            self.assertTrue(all(not x["acquisition_proved"] for x in rows))
    def test_precore_respects_calendar_refusal_and_nonkyoto(self):
        req=r.reservation("20270104","condition","utc-2330")
        for obs in ({"state":"OTHER_VENUE_ONLY"},{"state":"UNKNOWN_HTTP","http_status":403},{"state":"UNKNOWN_HTTP","http_status":429}):
            cal=[]
            rows=r.route_opportunities(req,repo=REPO,calendar=lambda day:(cal.append(day),obs)[1],list_runs=lambda _:self.fail("no lookup"),dispatch=lambda *_:self.fail("no dispatch"),clock=precore_clock)
            self.assertEqual(cal,["20270104"])
            self.assertEqual(len(rows),2)
            self.assertTrue(all(not x["dispatch_attempted"] for x in rows))
    def test_precore_exact_active_slot_and_original_slots_preserved(self):
        req=r.reservation("20270104","condition","utc-2330")
        early=r.reservation("20270104","daytime","precore-utc-2330")
        workflow,_,title=r.request_target(early)
        active={"id":10,"head_repository":{"full_name":REPO},"head_branch":"main","event":"workflow_dispatch","path":".github/workflows/"+workflow,"display_title":title,"status":"in_progress"}
        calls=[]
        rows=r.route_opportunities(req,repo=REPO,calendar=lambda _:{"state":"KYOTO_PLANNED"},list_runs=lambda f:[active] if f==workflow else [],dispatch=lambda f,i:calls.append(f),clock=precore_clock)
        self.assertEqual(calls,[r.CONDITION])
        self.assertEqual(rows[1]["state"],"EXACT_SLOT_ALREADY_ACTIVE")
        self.assertEqual({k:v for k,v in r.SLOTS.items() if v in ("daytime","auxiliary")},{"15 0 * * *":"daytime","15 1 * * *":"daytime","10 2 * * *":"daytime","55 2 * * *":"daytime","30 3 * * *":"auxiliary","30 4 * * *":"auxiliary","30 5 * * *":"auxiliary","30 6 * * *":"auxiliary"})
    def test_precore_positive_calendar_recovers_unattempted_condition(self):
        observations=iter([{"state":"UNKNOWN_TRANSPORT","error_class":"TimeoutError"},{"state":"KYOTO_PLANNED"}])
        calls=[]
        rows=r.route_opportunities(r.reservation("20270104","condition","utc-2330"),repo=REPO,calendar=lambda _:next(observations),list_runs=lambda _:[],dispatch=lambda f,i:calls.append(f),clock=precore_clock)
        self.assertEqual(calls,[r.SOURCE,r.CONDITION])
        self.assertEqual(rows[0]["recovered_from_calendar_receipt"]["state"],"CALENDAR_UNRESOLVED")
        self.assertTrue(all(x["state"]=="DISPATCH_ACCEPTED_NOT_RUN_PROOF" for x in rows))

class PrecoreQueueProtection(unittest.TestCase):
    def test_late_optional_never_blocks_normal_slots(self):
        req=r.reservation("20270104","condition","utc-2330")
        calls=[]
        late=lambda:datetime(2027,1,3,23,41,tzinfo=timezone.utc)
        rows=r.route_opportunities(req,repo=REPO,calendar=lambda _:{"state":"KYOTO_PLANNED"},list_runs=lambda _:[],dispatch=lambda f,i:calls.append(f),clock=late)
        self.assertEqual(calls,[r.CONDITION])
        self.assertEqual(rows[1]["state"],"OPTIONAL_PRECORE_DEFERRED_FOR_CORE_WINDOW")
        regular=r.route(r.reservation("20270104","daytime","utc-0015"),repo=REPO,calendar=lambda _:{"state":"KYOTO_PLANNED"},list_runs=lambda _:[],dispatch=lambda f,i:calls.append(f),clock=late)
        self.assertEqual(regular["state"],"DISPATCH_ACCEPTED_NOT_RUN_PROOF")
    def test_active_same_day_source_and_final(self):
        for workflow,title in ((r.SOURCE,"kyoto-meeting:20270104:daytime:utc-0015"),(r.FINAL,"kyoto-final-odds:20270104:source-19")):
            active={"id":19,"head_repository":{"full_name":REPO},"head_branch":"main","event":"workflow_dispatch","path":".github/workflows/"+workflow,"display_title":title,"status":"queued"}
            calls=[]
            rows=r.route_opportunities(r.reservation("20270104","condition","utc-2330"),repo=REPO,calendar=lambda _:{"state":"KYOTO_PLANNED"},list_runs=lambda f:[active] if f==workflow else [],dispatch=lambda f,i:calls.append(f),clock=precore_clock)
            self.assertEqual(calls,[r.CONDITION])
            self.assertEqual(rows[1]["state"],"OPTIONAL_PRECORE_DEFERRED_FOR_ACTIVE_SOURCE")
            self.assertEqual(rows[1]["active_run_ids"],[19])
    def test_unknown_queue_optional_only(self):
        def broken(f):
            if f==r.FINAL:raise OSError()
            return []
        calls=[]
        rows=r.route_opportunities(r.reservation("20270104","condition","utc-2330"),repo=REPO,calendar=lambda _:{"state":"KYOTO_PLANNED"},list_runs=broken,dispatch=lambda f,i:calls.append(f),clock=precore_clock)
        self.assertEqual(calls,[r.CONDITION]);self.assertEqual(rows[1]["state"],"OPTIONAL_PRECORE_DEFERRED_FOR_QUEUE_UNKNOWN")
    def test_time_crosses_window_during_lookup(self):
        times=iter([precore_clock(),datetime(2027,1,3,23,41,tzinfo=timezone.utc)])
        calls=[]
        rows=r.route_opportunities(r.reservation("20270104","condition","utc-2330"),repo=REPO,calendar=lambda _:{"state":"KYOTO_PLANNED"},list_runs=lambda _:[],dispatch=lambda f,i:calls.append(f),clock=lambda:next(times))
        self.assertEqual(calls,[r.CONDITION]);self.assertEqual(rows[1]["state"],"OPTIONAL_PRECORE_DEFERRED_FOR_CORE_WINDOW")

class NativeRunCreationClock(unittest.TestCase):
    def row(self,created="2027-01-04T00:16:00Z",**change):
        return {"id":123,"event":"schedule","head_branch":"main","head_sha":"a"*40,
            "head_repository":{"full_name":REPO},"path":".github/workflows/kyoto-meeting-reservation.yml",
            "created_at":created,"run_attempt":1,**change}
    def invoke(self,row,cron="15 0 * * *",now=datetime(2027,1,5,0,30,tzinfo=timezone.utc)):
        calls=[]
        def api(path):
            calls.append(path)
            if isinstance(row,Exception):raise row
            return row
        req,timing=r.native_run_reservation(cron,repo=REPO,run_id="123",head_sha="a"*40,observed_utc=now,api=api)
        self.assertEqual(calls,[f"repos/{REPO}/actions/runs/123"])
        self.assertFalse(timing["provider_nominal_time_verified"])
        return req,timing
    def test_queue_crosses_next_nominal_slot_and_rerun_retains_day(self):
        for attempt in (1,2):
            req,t=self.invoke(self.row(run_attempt=attempt))
            self.assertEqual(req,r.reservation("20270104","daytime","utc-0015"))
            self.assertEqual(t["creation_to_runner_seconds"],87240)
            self.assertEqual(t["basis"],"AUTHENTICATED_RUN_CREATED_AT")
            self.assertTrue(t["run_creation_verified"])
    def test_preceding_evening_and_jst_early_day(self):
        req,t=self.invoke(self.row(created="2027-01-03T11:31:00Z"),"30 11 * * *")
        self.assertEqual(req,r.reservation("20270104","workout","utc-1130"))
        req,t=self.invoke(self.row(created="2027-01-03T23:31:00Z"),"30 23 * * *")
        self.assertEqual(req,r.reservation("20270104","condition","utc-2330"))
    def test_actual_delayed_creation_does_not_invent_provider_nominal_time(self):
        req,t=self.invoke(self.row(created="2026-12-03T02:53:28Z"),"30 3 * * *",
            datetime(2026,12,3,2,53,36,tzinfo=timezone.utc))
        self.assertEqual(req,r.reservation("20261202","auxiliary","utc-0330"))
        self.assertEqual(t["inferred_nominal_to_anchor_seconds"],84208)
        self.assertEqual(t["creation_to_runner_seconds"],8)
        self.assertFalse(t["provider_nominal_time_verified"])
    def test_bad_or_unavailable_metadata_preserves_existing_route(self):
        for row in (OSError(),self.row(id=999),self.row(head_sha="b"*40),
                    self.row(event="workflow_dispatch"),self.row(created="2027-01-06T00:00:00Z")):
            req,t=self.invoke(row)
            self.assertEqual(req,r.reservation("20270105","daytime","utc-0015"))
            self.assertFalse(t["run_creation_verified"])
            self.assertEqual(t["basis"],"RUNNER_CLOCK_FALLBACK")
            self.assertIn("metadata_error_class",t)
