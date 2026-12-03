"""Actual affected archived PC source regression, no source HTTP."""
import hashlib,io,json,os,subprocess,tempfile,tarfile,zipfile,types
from pathlib import Path
from unittest.mock import patch
from diagnostics.kyoto_nov15_encrypted_evidence import decrypt_evidence
from diagnostics.kyoto_g06_nested_bundle import verify_bundle
from diagnostics import kyoto_impl30_day_coverage as coverage
from diagnostics import kyoto_g06_item_level_recovery as current
REPO="papaneko-ai/kyoto-keiba-ai";DAY="20261129";OLD="e3a71dbee061fab57ec489aeaddddf7ea81bd410"
REFS=[(46214697481,15291810468,"1b70ef59db7de90258ae4636dcfbf3feeac71eb9a5425b5a66f25f5c949ad04d"),(46218138450,15293191028,"43639b09126e5b41dbd5dc570960d549719bc71c7324a48b87808e6fae0691b6")]
def sha(b):return hashlib.sha256(b).hexdigest()
def gh(p):return subprocess.check_output(["gh","api",f"repos/{REPO}/{p}"],timeout=45,stderr=subprocess.DEVNULL)
def deny(*a,**k):raise RuntimeError("source_network_forbidden")
def main():
    import base64
    old=types.ModuleType("prior_market")
    code=base64.b64decode(json.loads(gh(f"contents/diagnostics/kyoto_g06_item_level_recovery.py?ref={OLD}"))["content"])
    exec(compile(code,"prior_market","exec"),old.__dict__)
    report=[]
    for rid,aid,expected in REFS:
        meta=json.loads(gh(f"actions/artifacts/{aid}"));blob=gh(f"actions/artifacts/{aid}/zip")
        assert meta["workflow_run"]["id"]==rid and meta["name"]==f"kyoto-pc-{rid}-{DAY}" and not meta["expired"]
        assert meta["digest"]=="sha256:"+expected and sha(blob)==expected and len(blob)==meta["size_in_bytes"]
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);cipher=root/"cipher";cipher.mkdir()
            with zipfile.ZipFile(io.BytesIO(blob)) as z:
                for name in ("manifest.json","originals.tar.gz.aesgcm"):
                    names=[n for n in z.namelist() if Path(n).name==name];assert len(names)==1
                    (cipher/name).write_bytes(z.read(names[0]))
            raw=root/"raw";decrypt_evidence(cipher,raw,key_hex=os.environ["ARCHIVE_KEY"],repo=REPO,run_id=str(rid),day=DAY)
            bundle=raw/"g06_source_bundle.tar.gz";verify_bundle(bundle)
            with tarfile.open(bundle,"r:gz") as z:
                nav=[m.name for m in z.getmembers() if m.isfile() and "official_odds_navigation_" in m.name]
            with patch("socket.socket.connect",side_effect=deny),patch("socket.create_connection",side_effect=deny):
                with patch.object(coverage,"recover_saved_markets",old.recover_saved_markets):
                    before=coverage.extract_slot(raw,DAY,rid,market_planning_only=True)
                after=coverage.extract_slot(raw,DAY,rid,market_planning_only=True)
            a=before["races"];b=after["races"];assert set(a)==set(b) and a
            lost=[];retained=0
            for race in a:
                for field,proof in a[race]["markets"].items():
                    if b[race]["markets"].get(field)!=proof:lost.append([race,field])
                    else:retained+=1
                assert a[race]["racecard"]==b[race]["racecard"]
            row={"run_id":rid,"artifact_id":aid,"archive_sha256":expected,"races":len(a),"intermediate_originals":len(nav),"retained_market_cells":retained,"lost_market_cells":lost,"before_pairs":sum(x["paired_same_slot"] is True for x in a.values()),"after_pairs":sum(x["paired_same_slot"] is True for x in b.values())}
            print("P1_MARKET_ORIGINAL_REGRESSION",json.dumps(row,sort_keys=True))
            report.append(row)
    assert sum(x["retained_market_cells"] for x in report)>0 and all(not x["lost_market_cells"] for x in report)
    out=Path("p1-market-original-regression");out.mkdir(exist_ok=False)
    (out/"report.json").write_text(json.dumps({"source_http_requests":0,"rows":report},sort_keys=True)+"\n")
if __name__=="__main__":main()
