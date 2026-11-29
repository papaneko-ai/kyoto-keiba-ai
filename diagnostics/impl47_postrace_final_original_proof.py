"""Exercise the changed generic readers against already verified real originals."""
import json,os,tempfile
from pathlib import Path
from unittest.mock import patch
from diagnostics.kyoto_final_odds_runtime import api,open_archive,parent_results,previous_markets,PARENT,GENERIC_FINAL
from diagnostics.kyoto_impl30_postrace_replay import reopen_navigation
DAY="20261129";KEY=os.environ["ARCHIVE_KEY"]
def deny(*a,**k):raise RuntimeError("source_network_forbidden")
def scoped(path):
    # The generic final workflow has not yet been installed. Its empty
    # index in this isolated proof is explicitly scoped, not live evidence.
    if f"actions/workflows/{GENERIC_FINAL}/runs?" in path:return {"total_count":0,"workflow_runs":[]}
    return api(path)
def main():
    with tempfile.TemporaryDirectory() as t,patch("socket.socket.connect",side_effect=deny),patch("socket.create_connection",side_effect=deny):
        root=Path(t);p,proof=open_archive(root/"postrace",DAY,46250366576,PARENT,KEY)
        assert proof["artifact_id"]==15306080815
        pages,_,missing=reopen_navigation(p,DAY)
        assert not missing,missing
        assert all(isinstance(pages[f"r{n:02d}_result.html"],tuple) for n in range(1,13))
        history=root/"history";history.mkdir()
        selected,seeds,errors=parent_results(history,DAY,46250366576,KEY,get=scoped)
        found,more=previous_markets(history,DAY,"0",KEY,selected,seeds,get=scoped)
        counts={m:sum((n,m) in found for n in range(1,13)) for m in ("quinella","bracket_quinella")}
        assert len(selected)==12 and counts=={"quinella":12,"bracket_quinella":11},(errors,more,counts)
        result={"scope":"actual_prior_originals;generic_final_index_not_deployed","result_originals":12,"replayed_final_markets":counts,"source_network_requests":0,"full_data_acquisition_certified":False,"history_errors":errors+more}
    out=Path("generic-postrace-proof");out.mkdir()
    (out/"summary.json").write_text(json.dumps(result,sort_keys=True)+"\n")
    print("E47_POSTRACE_FINAL_ORIGINAL_PROOF",json.dumps(result,sort_keys=True))
if __name__=="__main__":main()
