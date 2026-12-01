import unittest
from diagnostics.impl94_research_conditions_workouts import features,WORK_COUNT,WORK_REST,WORK_SPEED
class Workout(unittest.TestCase):
    def rec(self,date="2026-11-27",course="A",distance=1000,clock=60.0):
        return {"training_date":date,"course":course,"distance_m":distance,"elapsed_s":clock}
    def test_recent(self):
        a,clock,b=features([self.rec(),self.rec("2026-10-01")],"20261129","2026-11-29T04:00:00+00:00",[],1)
        self.assertEqual(a,{WORK_COUNT:1,WORK_REST:2});self.assertAlmostEqual(clock[2],1000/60)
    def test_conflict(self):
        a,c,b=features([self.rec()],"20261129","2026-11-29T04:00:00+00:00",[[1,"2026-11-27","A",1000]],1)
        self.assertEqual(a,{});self.assertEqual(b,1)
    def test_mixed_course(self):
        a,c,b=features([self.rec(),self.rec(course="B")],"20261129","2026-11-29T04:00:00+00:00",[],1)
        self.assertEqual(a[WORK_COUNT],2);self.assertIsNone(c)
    def test_future(self):
        with self.assertRaises(ValueError):features([self.rec("2026-11-30")],"20261129","2026-11-29T04:00:00+00:00",[],1)
