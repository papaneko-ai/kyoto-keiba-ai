import unittest
from urllib.error import HTTPError
from diagnostics.kyoto_impl30_auxiliary_refresh import bounded_auxiliary_fetch,KYOTO_TRACK_PAGE
from diagnostics.kyoto_impl39_aux_gap_recovery import RecoveryTransport,MAX_TOTAL
from diagnostics.kyoto_nov29_public_forms import PC_HOME,PC_ENTRY
from tests.test_kyoto_impl32_auxiliary_track_reserve import Clock,Pacer,CARD
class PublicFormBudget(unittest.TestCase):
    def test_full_card_and_track_opportunity_with_existing_total(self):
        c=Clock();calls=[]
        def read(_,url):calls.append(url);return b"fixture"
        def post(_,token,referer):calls.append(PC_ENTRY);return b"fixture"
        pacer=Pacer(c)
        f,s=bounded_auxiliary_fetch(None,lambda:True,monotonic=c,pacer=pacer,read=read,post=post,public_form_navigation=True)
        f(PC_HOME);f(PC_ENTRY,token="entry",referer=PC_HOME);f(PC_ENTRY,token="meeting",referer=PC_ENTRY)
        for n in range(12):f(CARD)
        with self.assertRaisesRegex(ValueError,"track_reserve"):f(CARD)
        f(KYOTO_TRACK_PAGE)
        self.assertEqual(s["requests"],16)
        with self.assertRaises(ValueError):f(KYOTO_TRACK_PAGE)
        transport=RecoveryTransport(None,lambda:True,pacer,s,start=0,monotonic=c)
        self.assertEqual(transport.initial,16)
        self.assertEqual(MAX_TOTAL-transport.initial,19)
    def test_refusal_still_terminal(self):
        c=Clock()
        def read(_,url):raise HTTPError(url,403,"refused",{},None)
        f,s=bounded_auxiliary_fetch(None,lambda:True,monotonic=c,pacer=Pacer(c),read=read,public_form_navigation=True)
        with self.assertRaises(HTTPError):f(PC_HOME)
        with self.assertRaises(ValueError):f(KYOTO_TRACK_PAGE)
        self.assertEqual(s["requests"],1)
