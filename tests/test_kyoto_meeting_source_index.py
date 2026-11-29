import unittest
from diagnostics.kyoto_meeting_source_index import source_runs,source_run_batches,legacy_observer,legacy_auxiliary,GENERIC
REPO="papaneko-ai/kyoto-keiba-ai"
DAY="20270104"

def row(rid,phase="daytime",day=DAY,**changes):
    return dict({"id":rid,"name":"Kyoto generic meeting source acquisition","display_title":f"kyoto-meeting:{day}:{phase}:slot-1",
        "head_repository":{"full_name":REPO},"head_branch":"main","path":".github/workflows/"+GENERIC,
        "status":"completed","event":"workflow_dispatch","created_at":"2027-01-06T10:00:00Z","conclusion":"failure"},**changes)

class SourceIndexTest(unittest.TestCase):
    def test_arbitrary_meeting_and_late_failed_run_can_supply_originals(self):
        rows=[row(4),row(3,"auxiliary"),row(2,"SP"),row(1,"postrace")]
        errors=[]
        actual=list(source_run_batches(DAY,REPO,lambda _:{"total_count":len(rows),"workflow_runs":rows},
            ("pc","sp","auxiliary","postrace"),errors))
        self.assertEqual(set(actual[0]),{(4,"pc"),(4,"sp"),(3,"auxiliary"),(2,"sp"),(1,"postrace")})
        self.assertEqual(errors,[])
        self.assertEqual(legacy_observer(DAY)+legacy_auxiliary(DAY),[])
    def test_identity_and_current_run(self):
        rows=[row(7),row(6,day="20270105"),row(5,head_branch="other"),row(4,event="pull_request"),
              row(3,head_repository={"full_name":"other/repo"}),row(2,path="other.yml"),row(1)]
        self.assertEqual(list(source_runs(DAY,REPO,lambda _:{"total_count":7,"workflow_runs":rows},
            "pc",[],exclude_run_id="7")),[1])
    def test_malformed_provenance_is_local(self):
        rows=[row(5,head_repository=None),row(4,head_repository="broken"),row(3)]
        self.assertEqual(list(source_runs(DAY,REPO,lambda _:{"total_count":3,"workflow_runs":rows},"pc",[])),[3])
    def test_page_streaming_and_local_failure(self):
        calls=[];errors=[]
        def api(endpoint):
            calls.append(endpoint)
            if "&page=" in endpoint:raise OSError("network")
            rows=[row(101)]+[row(i,day="20270105") for i in range(1,100)]
            return {"total_count":101,"workflow_runs":rows}
        it=source_runs(DAY,REPO,api,"pc",errors)
        self.assertEqual(next(it),101);self.assertEqual(len(calls),1)
        self.assertEqual(list(it),[]);self.assertEqual(errors[0]["error_class"],"OSError")
    def test_legacy_outage_does_not_veto_generic(self):
        day="20261129";errors=[]
        def api(endpoint):
            if GENERIC not in endpoint:raise TimeoutError()
            return {"total_count":1,"workflow_runs":[row(9,day=day)]}
        self.assertEqual(list(source_runs(day,REPO,api,"pc",errors,legacy=legacy_observer(day))),[9])
        self.assertEqual(errors[0]["error_class"],"TimeoutError")
    def test_multiple_pages_and_dedup(self):
        def api(endpoint):
            if "&page=2" in endpoint:return {"total_count":101,"workflow_runs":[row(101)]}
            return {"total_count":101,"workflow_runs":[row(i,day="20270105") for i in range(1,101)]}
        self.assertEqual(list(source_runs(DAY,REPO,api,"pc",[])),[101])
if __name__=="__main__":unittest.main()
