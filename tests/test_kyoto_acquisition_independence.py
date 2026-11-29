"""Changed behavior only; fixture tokens are never live source requests."""
import tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from diagnostics.kyoto_acquisition_context import valid_meeting_day,official_hosts
from diagnostics.kyoto_weekend_capture import validate_day
from diagnostics.kyoto_g03_all_races import links,acquire_all

class AcquisitionIndependence(unittest.TestCase):
    def test_dates_are_identity_inputs(self):
        for day in ("20261128","20261129","20270104","20270105","20300212"):
            self.assertTrue(valid_meeting_day(day))
            validate_day(day,live=False)
            validate_day(day,live=True)
        for day in ("20270229","20261131","invalid","202701040",None):
            self.assertFalse(valid_meeting_day(day))
        self.assertEqual(official_hosts("PC"),("jra.jp","www.jra.go.jp"))
        self.assertEqual(official_hosts("SP"),("sp.jra.jp","app.jra.jp"))
    def test_bad_race_and_bad_optional_order_do_not_cancel_peers(self):
        for day in ("20261128","20270104","20300212"):
            def a(n,sig,label=None):
                token="pw01dde0108"+day[:4]+"0101"+f"{n:02d}"+day+"/"+sig
                return f'<a href="/JRADB/accessD.html?CNAME={token}">{n if label is None else label}R</a>'
            raw=("<html>"+a(1,"AA")+a(2,"AB")+a(2,"AC")+a(3,"AD",4)+a(4,"AE")+"</html>").encode("cp932")
            parent="https://www.jra.go.jp/JRADB/accessD.html"
            rejected={}
            found=links(raw,parent,day,rejections=rejected)
            self.assertEqual(set(found),{1,4})
            self.assertEqual(rejected["2"],"AMBIGUOUS_RACE_LINK")
            self.assertEqual(rejected["3"],"CONTRADICTORY_RACE_LABEL")
            calls=[]
            def fetch(url):calls.append(url);return b"fixture original"
            with tempfile.TemporaryDirectory() as t,patch("diagnostics.kyoto_g03_all_races.parse",side_effect=ValueError("unseen structure")):
                root=Path(t)/"capture"
                report=acquire_all(day=day,root=root,meeting_raw=raw,meeting_url=parent,fetch=fetch,captured_at_utc=lambda:"2027-01-04T10:00:00+00:00",allowed=True,race_order=[2])
                self.assertEqual(calls,[found[1],found[4]])
                self.assertEqual(report["optional_order_error"],"OPTIONAL_ORDER_REJECTED_DEFAULT_USED")
                self.assertFalse(report["complete"])
                for n in (1,4):
                    row=report["races"][str(n)]
                    self.assertEqual(row["state"],"SOURCE_OR_PARSE_FAILED")
                    self.assertEqual((root/row["original_file"]).read_bytes(),b"fixture original")
                    self.assertEqual(len(row["original_sha256"]),64)
                    self.assertEqual(row["captured_at_utc"],"2027-01-04T10:00:00+00:00")
if __name__=="__main__":unittest.main()
