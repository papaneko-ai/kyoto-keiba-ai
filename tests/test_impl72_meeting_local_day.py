import unittest
from datetime import datetime,timezone
from diagnostics.kyoto_acquisition_context import observed_meeting_day
from diagnostics.kyoto_impl30_day_coverage import _valid_source_proof,proof
class MeetingLocalDay(unittest.TestCase):
    def test_local_midnight_and_prestart(self):
        cutoff=datetime(2026,11,29,6,45,tzinfo=timezone.utc)
        for ts,accepted in (("2026-11-28T14:59:59Z",False),("2026-11-28T15:00:00Z",True),("2026-11-28T23:30:00Z",True),("2026-11-29T00:00:00Z",True),("2026-11-29T06:45:00Z",False),("2026-11-29T15:00:00Z",False)):
            self.assertEqual(_valid_source_proof(proof("a"*64,ts,1),"20261129",cutoff),accepted,ts)
        self.assertEqual(observed_meeting_day(datetime(2026,11,28,23,30,tzinfo=timezone.utc)),"20261129")
        with self.assertRaises(ValueError):observed_meeting_day(datetime(2026,11,28,23,30))
