import unittest
from datetime import datetime, timezone
from diagnostics import kyoto_meeting_reservation as r

REPO="papaneko-ai/kyoto-keiba-ai"
def programme(day="20270104",venue="京都"):
    d=datetime.strptime(day,"%Y%m%d")
    return (f"<h1>{d.year}年{d.month}月{d.day}日（月曜）　競馬番組</h1>"
            f"<div>1回<span>{venue}</span>1日</div><table><tr><td>1レース</td></tr></table>"
            "<a>京都競馬場</a>").encode()

class ReservationTests(unittest.TestCase):
    def test_official_shape_date_and_venue_not_navigation(self):
        self.assertEqual(r.parse_programme(programme(),"20270104")["state"],"KYOTO_PLANNED")
        self.assertEqual(r.parse_programme(programme(venue="阪神"),"20270104")["state"],"OTHER_VENUE_ONLY")
        self.assertEqual(r.parse_programme(programme(),"20270105")["state"],"UNKNOWN_MEETING_IDENTITY")
        self.assertEqual(r.parse_programme(b"<h1>error</h1>","20270104")["state"],"UNKNOWN_PROGRAMME_FORMAT")
    def test_condition_slots_use_japan_meeting_day_and_independent_target(self):
        request=r.scheduled_reservation("40 23 * * *",datetime(2027,1,3,23,49,tzinfo=timezone.utc))
        self.assertEqual(request,r.reservation("20270104","conditions","utc-2340"))
        f,inputs,title=r.request_target(request)
        self.assertEqual(f,r.CONDITIONS)
        self.assertEqual(inputs,{"race_day":"20270104","slot_id":"utc-2340","family":"both"})
        self.assertEqual(title,"kyoto-conditions:20270104:utc-2340:both")
    def test_arbitrary_future_holiday_and_year_rollover(self):
        self.assertEqual(r.calendar_url("20280101"),"https://www.jra.go.jp/keiba/calendar2028/2028/01/0101.html")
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
    def test_dispatch_failure_is_not_success(self):
        def broken(*_):raise OSError()
        result=r.route(r.reservation("20270104","SP","recovery-1"),repo=REPO,
            calendar=lambda _:{"state":"KYOTO_PLANNED"},list_runs=lambda _:[],dispatch=broken)
        self.assertEqual(result["state"],"DISPATCH_FAILED")
        self.assertTrue(result["dispatch_attempted"]);self.assertFalse(result["acquisition_proved"])

if __name__=="__main__":unittest.main()
