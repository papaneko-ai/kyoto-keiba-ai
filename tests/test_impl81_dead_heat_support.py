import unittest
from diagnostics.impl81_dead_heat_support import resolve_dead_heat
from diagnostics.kyoto_postrace_observation_ledger import digest
class DeadHeatSupport(unittest.TestCase):
    def fixture(self):
        roster=[{"horse":h,"frame":h,"y":10*i} for i,h in enumerate((1,2,3,4),1)]
        rows=[{"text":"33テスト牡3鹿57〃同着12.0","bbox":[0,28,10,32]}]
        obs=[{"state":"OBSERVED_NOT_EXPLICIT_FINAL","value_digest":digest([(1,1,"1"),(2,2,"2"),(3,3,"2"),(4,4,"4")])}]
        return rows,roster,obs
    def test_tie_and_rank_gap(self):
        rows,roster,obs=self.fixture()
        p=resolve_dead_heat(rows,roster,obs)
        self.assertEqual(p["state"],"DEAD_HEAT_ORDER_CONSISTENT_WITH_OBSERVED_RANKS")
        self.assertEqual(p["rank_groups"],[{"rank":1,"horses":[1]},{"rank":2,"horses":[2,3]},{"rank":4,"horses":[4]}])
        self.assertFalse(p["strict_finality_credit"])
    def test_ambiguous_marker_and_conflict(self):
        rows,roster,obs=self.fixture()
        self.assertEqual(resolve_dead_heat([{"text":"同着","bbox":[0,28,10,32]}],roster,obs)["state"],"DEAD_HEAT_RELATION_UNESTABLISHED")
        self.assertEqual(resolve_dead_heat(rows,roster,obs+[{"state":"OBSERVED_NOT_EXPLICIT_FINAL","value_digest":"0"*64}])["state"],"DEAD_HEAT_ORDER_UNRECONCILED")
        self.assertEqual(resolve_dead_heat(rows+[{"text":"失格","bbox":[0,1,2,3]}],roster,obs)["state"],"OTHER_SPECIAL_PLACING_UNESTABLISHED")
    def test_first_row_not_a_tie_with_predecessor(self):
        _,roster,obs=self.fixture()
        self.assertEqual(resolve_dead_heat([{"text":"11テスト〃同着1.0","bbox":[0,8,10,12]}],roster,obs)["state"],"DEAD_HEAT_RELATION_UNESTABLISHED")
