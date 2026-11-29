import io,json,tempfile,unittest,zipfile
from pathlib import Path
from datetime import datetime,timezone
from unittest.mock import patch
from diagnostics.kyoto_official_market_sale_report import seal,INDEX
from diagnostics.kyoto_sale_report_union import build,attach,sha,REPO,WORKFLOW
DAY="20270104";KEY="ab"*32;NOW="2027-01-05T03:00:00+00:00"
def run(rid,day=DAY,branch="main"):
    return {"id":rid,"head_branch":branch,"head_repository":{"full_name":REPO},"status":"completed",
        "head_sha":"a"*40,"path":".github/workflows/"+WORKFLOW,"event":"workflow_dispatch",
        "display_title":"kyoto-market-sale-report:"+day,"created_at":"2027-01-05T02:00:00Z"}
def archive(rid):
    index='<h2>年度別全成績 2027年</h2><h3>1月4日（月曜）</h3><a href="2027/observed.pdf">1回 京都1日（PDF：100KB）</a>'.encode()
    meta={"day":DAY,"state":"ORIGINAL_CAPTURED","source_http_attempts":2,"index_url":INDEX,
        "url":INDEX+"2027/observed.pdf","meeting":1,"meeting_day":1,"pdf_utc":NOW,"index_utc":NOW}
    with tempfile.TemporaryDirectory() as d:
        p=Path(d)/"enc";seal({"index.html":index,"report.pdf":str(rid).encode()},meta,p,KEY,rid)
        buf=io.BytesIO()
        with zipfile.ZipFile(buf,"w") as z:
            for member in p.iterdir():z.writestr(member.name,member.read_bytes())
            z.writestr("sale-report.json",json.dumps({"races":{"8":{"state":"NOT_OFFERED_EXPLICIT_BOTH_SECTIONS"}}}))
        return buf.getvalue()
class TestUnion(unittest.TestCase):
    def execute(self,states,*,corrupt=False):
        blobs={rid:archive(rid) for rid in states}
        rows=[run(rid) for rid in states]+[run(91,day="20270105"),run(92,branch="other")]
        calls=[]
        def get(p):
            if "/workflows/" in p:return {"workflow_runs":rows,"total_count":len(rows)}
            rid=int(p.split("/")[2]);b=blobs[rid]
            return {"total_count":1,"artifacts":[{"name":f"kyoto-official-market-sale-report-{rid}","id":rid,"size_in_bytes":len(b),"digest":"sha256:"+sha(b),"expired":False,"workflow_run":{"id":rid,"head_sha":"a"*40}}]}
        def fetch(aid):
            calls.append(aid)
            return blobs[aid]+(b"x" if corrupt else b"")
        def parse(raw,day,meeting,meeting_day):
            state=states[int(raw)]
            return {"identified_races":[9],"races":{"9":{"state":state,"page":1,"panel":"LEFT","turnover_row_sha256":"b"*64,"payout_row_sha256":"c"*64}}}
        with patch("diagnostics.kyoto_official_market_sale_report.parse_pdf",side_effect=parse):
            result=build(DAY,repo=REPO,key=KEY,get=get,fetch_zip=fetch)
        self.assertEqual(set(calls),set(states))
        return result
    def test_original_replay_ignores_forged_summary_and_keeps_denominator(self):
        r=self.execute({41:"NOT_OFFERED_EXPLICIT_BOTH_SECTIONS"})
        self.assertEqual(r["races"]["9"]["bracket_quinella"]["state"],"OFFICIAL_NOT_OFFERED")
        self.assertEqual(r["races"]["8"]["bracket_quinella"]["state"],"NOT_ESTABLISHED")
        coverage={"day":DAY,"races":{},"totals":{"official_result":0,"official_payout":0}}
        a=attach(coverage,{},r);self.assertEqual(a["not_offered_races"],[9])
        self.assertEqual(a["races"]["9"]["bracket_quinella"]["proofs"][0]["archive_sha256"],r["sources"][0]["archive_sha256"])
        self.assertFalse(a["denominator_changed"]);self.assertFalse(a["prestart_odds_credit"])
        self.assertEqual(coverage["totals"],{"official_result":0,"official_payout":0})
        conflict=attach(coverage,{"final_markets":{"9":{"bracket_quinella":{"some":"data"}}}},r)
        self.assertEqual(conflict["not_offered_races"],[])
    def test_conflicting_reports_and_corrupt_archives(self):
        r=self.execute({41:"NOT_OFFERED_EXPLICIT_BOTH_SECTIONS",42:"OFFERED_POSITIVE_TURNOVER"})
        self.assertEqual(r["races"]["9"]["bracket_quinella"]["state"],"CONFLICT")
        r=self.execute({41:"NOT_OFFERED_EXPLICIT_BOTH_SECTIONS"},corrupt=True)
        self.assertEqual(r["races"]["9"]["bracket_quinella"]["state"],"NOT_ESTABLISHED")
        self.assertTrue(r["errors"])
