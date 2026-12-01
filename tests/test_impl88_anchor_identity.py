import unittest
from diagnostics.kyoto_weekend_sp_discovery import observed_kyoto_race_candidates,SEED
DAY="20261129"
def url(n):return f"https://sp.jra.jp/JRADB/accessD.html?CNAME=sw01dde010820260508{n:02d}{DAY}%2FAA"
def raw(u,label):return f'<a href="{u}">{label}</a>'.encode("cp932")
class AnchorIdentity(unittest.TestCase):
    def test_exact_token_does_not_need_text(self):
        for n in range(1,13):
            self.assertEqual(observed_kyoto_race_candidates(raw(url(n),""),SEED,DAY)[str(n)],[url(n)])
    def test_explicit_conflict_and_invalid_origins(self):
        for u,label in ((url(1),"京都 2R"),(url(1),"東京 1R"),(url(1),"京都 1R 2R"),(url(1).replace(DAY,"20261128"),""),(url(1).replace("sp.jra.jp","sp.jra.jp.invalid"),"京都 1R")):
            self.assertFalse(any(observed_kyoto_race_candidates(raw(u,label),SEED,DAY).values()))
    def test_ambiguous_tokens_retained_not_arbitrarily_chosen(self):
        a=url(1);b=a[:-2]+"BB"
        self.assertEqual(set(observed_kyoto_race_candidates(raw(a,"")+raw(b,""),SEED,DAY)["1"]),{a,b})
