"""Diagnose the two actual early PC acquisitions, not another source request."""
import ast,base64,hashlib,io,json,os,subprocess,tempfile,tarfile,zipfile
from collections import Counter
from pathlib import Path
from unittest.mock import patch
from diagnostics import jra_one_shot_market_capture as capture
from diagnostics.jra_odds_phase import source_odds_phase
from diagnostics.kyoto_nov15_encrypted_evidence import decrypt_evidence
from diagnostics.kyoto_g06_nested_bundle import verify_bundle
REPO="papaneko-ai/kyoto-keiba-ai";DAY="20261129"
PIN="fed005c89fcfa940c479538ee983f211598a6640"
REFS=((46205662799,15288175085,"43b70abc77543b28eeecfb67758b314db92dd123930e744783647afb6997954f"),
      (46210472820,15289746344,"732f0e641fccf6e7ecbe2a82639f1ee090f793177aaaa0220c36c51eb6d3e68e"))
def sha(b):return hashlib.sha256(b).hexdigest()
def gh(p):return subprocess.check_output(["gh","api",f"repos/{REPO}/{p}"],timeout=45,stderr=subprocess.DEVNULL)
def denied(*a,**k):raise RuntimeError("source_network_forbidden")
def action(fn,raw,n,scoped):
    try:
        return {"accepted":bool(fn(raw,"PC",**({"race_day":DAY,"race_number":n} if scoped else {})))}
    except (ValueError,TypeError,KeyError) as exc:return {"accepted":False,"reason":str(exc)[:100],"class":type(exc).__name__}
def main():
    assert os.environ["GITHUB_REPOSITORY"]==REPO
    prior=base64.b64decode(json.loads(gh(f"contents/diagnostics/jra_one_shot_market_capture.py?ref={PIN}"))["content"])
    node=next(x for x in ast.parse(prior).body if isinstance(x,ast.FunctionDef) and x.name=="exact_odds_action")
    scope=dict(vars(capture));exec(compile(ast.Module(body=[node],type_ignores=[]),"historical_action","exec"),scope)
    scoped=any(x.arg=="race_day" for x in node.args.kwonlyargs)
    report=[]
    for rid,aid,digest in REFS:
        meta=json.loads(gh(f"actions/artifacts/{aid}"))
        assert meta["workflow_run"]["id"]==rid and meta["digest"]=="sha256:"+digest and meta["name"]==f"kyoto-pc-{rid}-{DAY}" and not meta["expired"]
        blob=gh(f"actions/artifacts/{aid}/zip");assert sha(blob)==digest and len(blob)==meta["size_in_bytes"]
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);cipher=root/"cipher";cipher.mkdir()
            with zipfile.ZipFile(io.BytesIO(blob)) as z:
                for n in ("manifest.json","originals.tar.gz.aesgcm"):
                    names=[x for x in z.namelist() if Path(x).name==n];assert len(names)==1
                    (cipher/n).write_bytes(z.read(names[0]))
            raw=root/"raw";decrypt_evidence(cipher,raw,key_hex=os.environ["ARCHIVE_KEY"],repo=REPO,run_id=str(rid),day=DAY)
            bundle=raw/"g06_source_bundle.tar.gz"
            verify_bundle(bundle)
            with tarfile.open(bundle,"r:gz") as z:
                files={m.name:z.extractfile(m).read() for m in z.getmembers() if m.isfile()}
            batch=json.loads(files["g06_batch_receipt.json"])
            records={int(x.get("race_number",x.get("race",0))):x for x in batch.get("records",[]) if str(x.get("race_number",x.get("race",0))).isdigit()}
            rows=[]
            with patch("socket.socket.connect",side_effect=denied),patch("socket.create_connection",side_effect=denied):
                for n in range(1,13):
                    prefix=f"r{n:02d}/";entries=[]
                    for path,data in sorted(files.items()):
                        if not path.startswith(prefix) or not path.endswith("/receipt.json"):continue
                        receipt=json.loads(data);folder=path.rsplit("/",1)[0]+"/"
                        if receipt.get("channel")!="PC":continue
                        steps=[v["step"] for v in receipt.get("request_receipts",[]) if isinstance(v,dict) and isinstance(v.get("step"),str)]
                        card=files.get(folder+"official_racecard.html")
                        menus=[{"file":x.rsplit("/",1)[-1],"phase":source_odds_phase(v),"sha256":sha(v)} for x,v in sorted(files.items()) if x.startswith(folder+"official_odds_") and x.endswith(".html")]
                        entries.append({"state":receipt.get("state"),"reason":receipt.get("reason"),"navigation_reason":receipt.get("navigation_reason"),"steps":steps,
                            "started_at_utc":receipt.get("started_at_utc"),"verified_start_utc":receipt.get("verified_start_utc"),
                            "card_sha256":sha(card) if card else None,"old_action":action(scope["exact_odds_action"],card,n,scoped) if card else None,
                            "current_action":action(capture.exact_odds_action,card,n,True) if card else None,"menus":menus,
                            "quinella_saved":folder+"quinella_original.html" in files,"bracket_saved":folder+"bracket_quinella_original.html" in files})
                    record=records.get(n,{})
                    rows.append({"race":n,"batch_state":record.get("state"),"batch_reason":record.get("reason"),"attempts":entries,
                         "any_saved_market":any(x.startswith(prefix) and x.endswith(("quinella_original.html","bracket_quinella_original.html")) for x in files)})
            report.append({"run_id":rid,"artifact_id":aid,"archive_sha256":digest,"batch_state":batch.get("state"),"batch_pair_count":batch.get("verified_dual_market_races"),"batch_record_count":len(batch.get("records",[])),"rows":rows})
    out=Path(os.environ["GITHUB_WORKSPACE"])/"p1-early-pc-diagnosis";out.mkdir(exist_ok=False)
    (out/"report.json").write_text(json.dumps({"source_http_requests":0,"runs":report},ensure_ascii=False,sort_keys=True,indent=2)+"\n")
    # Only aggregate reason categories and structural evidence in logs.
    for run in report:
        attempts=[a for row in run["rows"] for a in row["attempts"]]
        print("P1_EARLY_PC",json.dumps({"run_id":run["run_id"],"batch_pair_count":run["batch_pair_count"],"batch_record_count":run["batch_record_count"],"batch_states":dict(Counter(str(x["batch_state"]) for x in run["rows"])),"attempt_states":dict(Counter(str(x["state"]) for x in attempts)),"attempt_reasons":dict(Counter(str(x["reason"]) for x in attempts)),"navigation_reasons":dict(Counter(str(x["navigation_reason"]) for x in attempts)),"old_action_rejected":sum(x["old_action"] is not None and not x["old_action"]["accepted"] for x in attempts),"recovered_actions":sum(x["old_action"] is not None and not x["old_action"]["accepted"] and x["current_action"]["accepted"] for x in attempts),"menu_phases":dict(Counter(v["phase"] for x in attempts for v in x["menus"])),"saved_market_races":sum(x["any_saved_market"] for x in run["rows"])},ensure_ascii=False,sort_keys=True))
if __name__=="__main__":main()
