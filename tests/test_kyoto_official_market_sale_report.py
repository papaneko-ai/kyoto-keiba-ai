import copy,tempfile,unittest
from pathlib import Path
from datetime import datetime,timezone
from diagnostics.kyoto_official_market_sale_report import *
DAY="20261129"
class SaleReportTests(unittest.TestCase):
    def index(self):
        return ('<h2>年度別全成績 2026年</h2><h3>11月29日（日曜）</h3><a href="2026/observed-a.pdf">5回 京都8日（PDF：900KB）</a><a href="2026/vote.pdf">発売票数（PDF：700KB）</a><h3>11月28日（土曜）</h3><a href="2026/other.pdf">5回 京都7日（PDF：800KB）</a>').encode()
    def test_index_observed_day_exact(self):
        self.assertEqual(discover(self.index(),DAY),{"url":INDEX+"2026/observed-a.pdf","meeting":5,"meeting_day":8})
        self.assertIsNone(discover(self.index(),"20261205"))
        with self.assertRaises(ValueError):discover(self.index().replace(b"2026/observed-a.pdf",b"https://else.invalid/a.pdf"),DAY)
        with self.assertRaises(ValueError):discover(self.index().replace(b"<h3>11",b'<a href="2026/b.pdf">5\xe5\x9b\x9e \xe4\xba\xac\xe9\x83\xbd8\xe6\x97\xa5</a><h3>11',1).replace(b"<h3>11",b"<h3>11",1),"20251129")
    def rows(self,race=9):
        def row(s,y):return {"text":compact(s),"bbox":[10,y,390,y+8]}
        return [row(f"05008 11月29日 晴 良 (2026年5京都) 第8日 第{race}競走",10),
                row("単勝:100円 複勝:200円 枠連:発売なし",50),
                row("売 得 金 馬連:100円",60),row("払戻金・給付金 単勝 100円 複勝 100円 枠連 発売なし",80)]
    def test_explicit_two_sections_and_negative_cases(self):
        rows=self.rows();r,p=inspect_panel(rows,DAY,5,8)
        self.assertEqual(r,9);self.assertEqual(p["state"],"NOT_OFFERED_EXPLICIT_BOTH_SECTIONS")
        for change in ("枠連:", "枠連:0円","枠連:123円"):
            bad=copy.deepcopy(rows);bad[1]["text"]=bad[1]["text"].replace("枠連:発売なし",change)
            self.assertNotEqual(inspect_panel(bad,DAY,5,8)[1]["state"],"NOT_OFFERED_EXPLICIT_BOTH_SECTIONS")
        bad=copy.deepcopy(rows);bad[-1]["text"]=bad[-1]["text"].replace("発売なし","")
        self.assertEqual(inspect_panel(bad,DAY,5,8)[1]["state"],"NOT_ESTABLISHED")
        bad=copy.deepcopy(rows);bad[1]["text"]=bad[1]["text"].replace("枠連:発売なし","枠連:123円")
        self.assertEqual(inspect_panel(bad,DAY,5,8)[1]["state"],"CONFLICT")
        bad=copy.deepcopy(rows);bad[-1]["text"]=bad[-1]["text"].replace("枠連発売なし","枠連(1-2)123円")
        self.assertEqual(inspect_panel(bad,DAY,5,8)[1]["state"],"CONFLICT")
        self.assertIsNone(inspect_panel(rows,"20261128",5,8))
        self.assertIsNone(inspect_panel(rows,DAY,5,7))
    def test_two_panels_never_mix(self):
        from xml.sax.saxutils import escape
        def words(rows,x):
            return "".join(f'<word xMin="{x}" yMin="{r["bbox"][1]}" xMax="{x+300}" yMax="{r["bbox"][3]}">{escape(r["text"])}</word>' for r in rows)
        left=self.rows(8);left[-1]["text"]=left[-1]["text"].replace("発売なし","")
        right=self.rows(9)
        xml=('<doc><page width="840" height="600">'+words(left,10)+words(right,430)+'</page></doc>').encode()
        result=parse_xml(xml,DAY,5,8)
        self.assertEqual(result["races"]["8"]["state"],"NOT_ESTABLISHED")
        self.assertEqual(result["races"]["9"]["state"],"NOT_OFFERED_EXPLICIT_BOTH_SECTIONS")
        self.assertEqual(result["races"]["9"]["panel"],"RIGHT")
        self.assertEqual(result,parse_xml(xml,DAY,5,8))
    def test_pinned_native_coordinates_and_page_limits(self):
        import pymupdf as fitz
        self.assertEqual(fitz.VersionBind,PDF_ENGINE_VERSION)
        with fitz.open() as d:
            p=d.new_page(width=840,height=600)
            p.insert_text((20,40),"LEFT")
            p.insert_text((440,40),"RIGHT")
            original=d.tobytes()
        xml=pdf_xml(original)
        got={(page,side):rows for page,side,rows in panels(xml)}
        self.assertEqual(got[(1,"LEFT")][0]["text"],"LEFT")
        self.assertEqual(got[(1,"RIGHT")][0]["text"],"RIGHT")
        self.assertEqual(xml,pdf_xml(original))
        with self.assertRaises(ValueError):pdf_xml(b"not a pdf")
        with fitz.open() as d:
            for _ in range(31):d.new_page()
            oversized=d.tobytes()
        with self.assertRaises(ValueError):pdf_xml(oversized)
    def test_invalid_control_glyphs_replaced_not_deleted(self):
        bad=b"<doc><word>a\x02b&#3;c&#x1f;d</word></doc>"
        node=ET.fromstring(xml_safe(bad)).find("word")
        self.assertEqual(node.text,"a\ufffdb\ufffdc\ufffdd")
        self.assertNotIn("発売なし",xml_safe("発売\x03なし".encode()).decode())
        self.assertEqual(ET.fromstring(xml_safe(b"<doc>&amp; &#65;</doc>")).text,"& A")
    def test_capture_preserves_partial_and_replay_tamper(self):
        with tempfile.TemporaryDirectory() as tmp:
            out=Path(tmp)/"enc";key="ab"*32;calls=[]
            def fetch(url,limit):
                calls.append(url)
                if len(calls)==1:return self.index()
                raise TimeoutError()
            clock=lambda:datetime(2026,11,30,1,tzinfo=timezone.utc)
            meta=collect(DAY,out,key,1,fetch=fetch,clock=clock)
            self.assertEqual(meta["state"],"CAPTURE_INCOMPLETE")
            self.assertEqual(reopen(out,key,1,DAY)[0]["index.html"],self.index())
            self.assertEqual(len(calls),2)
            self.assertFalse(review(out,key,1,DAY)["denominator_changed"])
            f=out/"originals.aesgcm";f.write_bytes(f.read_bytes()+b"x")
            with self.assertRaises(ValueError):reopen(out,key,1,DAY)
if __name__=="__main__":unittest.main()


class OfficialMeetingCalendarBoundary(unittest.TestCase):
    def test_legacy_schedule_preserved_without_manual_date_allowlist(self):
        from pathlib import Path
        wf=(Path(__file__).resolve().parents[1]/".github/workflows/kyoto-official-market-sale-report.yml").read_text()
        self.assertIn("15 1,5 30 11 *",wf)
        self.assertNotIn("15 1,5 6,7 12 *",wf)
        self.assertIn('case "$DAY" in 20261129)',wf)
        self.assertLess(wf.index('if [ "${{ github.event_name }}" = schedule ]'),wf.index('case "$DAY" in 20261129)'))
        self.assertLess(wf.index('case "$DAY" in 20261129)'),wf.index('          fi\n          python -m diagnostics.kyoto_official_market_sale_report'))
        self.assertNotIn("20261129|20261205|20261206",wf)
        self.assertIn("kyoto-market-sale-report:{0}",wf)
    def test_arbitrary_completed_day_acquires_only_observed_report(self):
        day="20270104";raw='<h2>年度別全成績 2027年</h2><h3>1月4日（月曜）</h3><a href="2027/observed.pdf">1回 京都1日（PDF：100KB）</a>'.encode()
        clock=lambda:datetime(2027,1,5,12,tzinfo=timezone.utc)
        with tempfile.TemporaryDirectory() as tmp:
            out=Path(tmp)/"enc";calls=[]
            def fetch(url,limit):
                calls.append(url)
                return raw if url==INDEX else b"%PDF-fixture"
            meta=collect(day,out,"ab"*32,42,fetch=fetch,clock=clock)
            self.assertEqual(meta["state"],"ORIGINAL_CAPTURED")
            self.assertEqual(calls,[INDEX,INDEX+"2027/observed.pdf"])
            self.assertEqual(reopen(out,"ab"*32,42,day)[0]["report.pdf"],b"%PDF-fixture")
            self.assertFalse(review(out,"ab"*32,42,day)["denominator_changed"])
            with self.assertRaises(ValueError):collect("20270105",Path(tmp)/"future","ab"*32,43,fetch=fetch,clock=clock)
            self.assertEqual(len(calls),2)
