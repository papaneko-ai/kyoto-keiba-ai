"""Exact historical runtime comparison; no source-site HTTP, no live credit."""
import ast,base64,hashlib,io,json,os,subprocess,tempfile,zipfile
from pathlib import Path
from collections import Counter
from urllib.parse import urlsplit
from unittest.mock import patch,Mock
from diagnostics import jra_one_shot_market_capture as capture
from diagnostics.jra_official_market_navigation import find_market_links
from diagnostics.jra_odds_phase import source_odds_phase
from diagnostics.kyoto_nov15_encrypted_evidence import decrypt_evidence
from diagnostics.kyoto_weekend_postflight import check_originals
from diagnostics.kyoto_sp_observed_source import _capture_sp_observed_markets
DAY="20261129"
REPO=os.environ["GITHUB_REPOSITORY"]
def sha(b):return hashlib.sha256(b).hexdigest()
def gh(p):return subprocess.check_output(["gh","api",f"repos/{REPO}/{p}"],timeout=45,stderr=subprocess.DEVNULL)
def previous(pin):
    path="diagnostics/jra_one_shot_market_capture.py"
    source=base64.b64decode(json.loads(gh(f"contents/{path}?ref={pin}"))["content"])
    node=next(n for n in ast.parse(source).body if isinstance(n,ast.FunctionDef) and n.name=="exact_odds_action")
    scope=dict(vars(capture))
    exec(compile(ast.Module(body=[node],type_ignores=[]),path,"exec"),scope)
    return scope["exact_odds_action"],any(x.arg=="race_day" for x in node.args.kwonlyargs)
def assess(fn,*args,**kwargs):
    try:return fn(*args,**kwargs),None
    except (ValueError,TypeError,KeyError) as e:return None,type(e).__name__
def deny(*a,**kw):raise RuntimeError("source_network_forbidden")
refs=[
(46205662799,15288085488,"df34b15f1272f0b1ab5fd37daabab2c01fc73919fe4be87ec67d6912fc7ef3d7","fed005c89fcfa940c479538ee983f211598a6640",141169386052),
(46210472820,15290036042,"a146cf3faa6da8e19648f4cda974e464673c2aadf721362a27dbf25a7864576f","fed005c89fcfa940c479538ee983f211598a6640",141183230729),
(46214697481,15291820664,"557ab0d494da8d3a88a8ee804cd804b4294f81483d59cfed8bf6845ff1a26763","562c7b3bfc7ccba6fefb8c25f0821149b8314c6c",141196486893)]
rows=[]
with tempfile.TemporaryDirectory() as td:
    root=Path(td)
    for rid,aid,d,pin,job in refs:
        meta=json.loads(gh(f"actions/artifacts/{aid}"))
        assert meta["workflow_run"]["id"]==rid and meta["digest"]=="sha256:"+d
        blob=gh(f"actions/artifacts/{aid}/zip")
        assert sha(blob)==d
        cipher=root/f"{rid}-cipher";cipher.mkdir()
        with zipfile.ZipFile(io.BytesIO(blob)) as z:
            assert set(z.namelist())=={"manifest.json","originals.tar.gz.aesgcm"}
            for name in z.namelist():(cipher/name).write_bytes(z.read(name))
        raw=root/str(rid)
        decrypt_evidence(cipher,raw,key_hex=os.environ["ARCHIVE_KEY"],repo=REPO,run_id=str(rid),day=DAY)
        verified=check_originals(raw,day=DAY,channel="SP")
        sources={x["filename"]:x for x in verified["source_rows"]}
        old,scoped=previous(pin)
        for n in range(1,13):
            prefix=f"r{n:02d}_";name=prefix+"official_sp_racecard.html"
            rec=json.loads((raw/(prefix+"sp_receipt.json")).read_text())
            card=(raw/name).read_bytes()
            assert sha(card)==sources[name]["sha256"]
            kw={"race_day":DAY,"race_number":n}
            with patch("socket.socket.connect",side_effect=deny),patch("socket.create_connection",side_effect=deny):
                before,err=assess(old,card,"SP",**(kw if scoped else {}))
                after,newerr=assess(capture.exact_odds_action,card,"SP",**kw)
            row={"run_id":rid,"job_id":job,"historical_collector":pin,"race":n,"card_sha256":sha(card),"recorded_state":rec.get("sp_market_state"),"recorded_error_class":rec.get("sp_market_error_class"),"recorded_request_count":rec.get("network_requests_started"),"historical_action_accepted":bool(before),"historical_action_error_class":err,"candidate_action_accepted":bool(after),"candidate_action_error_class":newerr}
            menu=prefix+"official_sp_odds_menu.html"
            if menu in sources:
                b=(raw/menu).read_bytes()
                assert sha(b)==sources[menu]["sha256"]
                host=urlsplit(rec["observed_sp_source_url"]).hostname
                assert host in ("sp.jra.jp","app.jra.jp")
                links,err=assess(find_market_links,b,expected_race_day=DAY,expected_race_number=n,expected_host=host,allow_partial=True)
                row.update(menu_sha256=sha(b),menu_phase=source_odds_phase(b),observed_families=sorted((links or {}).get("markets",{})),legacy_text_stop=("最終オッズ" in b.decode("cp932",errors="replace") or "オッズは未発表" in b.decode("cp932",errors="replace")))
                if after and links:
                    requests=[]
                    # Reuse the real menu but return synthetic response bytes for
                    # market actions whose historical response was never acquired.
                    def fetch(opener,channel,url,*,cname,referer,pacer):
                        requests.append(cname)
                        data=b if len(requests)==1 else b"<html>simulation only</html>"
                        return {"raw":data,"sha256":sha(data),"captured_at_utc":"2026-11-29T02:00:00Z"}
                    folder=root/f"simulate-{rid}-{n}";folder.mkdir()
                    receipt={"network_requests_started":0}
                    with patch("socket.socket.connect",side_effect=deny),patch("socket.create_connection",side_effect=deny),patch("diagnostics.kyoto_sp_observed_source.http_fetch",side_effect=fetch):
                        _capture_sp_observed_markets(folder,object(),card,rec["observed_sp_source_url"],DAY,n,receipt,Mock())
                    assert receipt["sp_odds_originals_verified"] is False
                    row["simulated_market_requests"]=len(requests)-1
                    row["simulated_state"]=receipt["sp_market_state"]
            rows.append(row)
assert len(rows)==36
out=Path("morning-stage-proof");out.mkdir(exist_ok=True)
summary={"historical_action_rejected":sum(not r["historical_action_accepted"] for r in rows),"new_action_recovered":sum(not r["historical_action_accepted"] and r["candidate_action_accepted"] for r in rows),"historical_receipt_errors":dict(Counter(str(r["recorded_error_class"]) for r in rows)),"menu_phases":dict(Counter(r["menu_phase"] for r in rows if "menu_phase" in r)),"simulated_market_requests":sum(r.get("simulated_market_requests",0) for r in rows),"source_network_requests":0,"new_live_coverage_credit":0}
(out/"summary.json").write_text(json.dumps(summary,sort_keys=True)+"\n")
(out/"rows.json").write_text(json.dumps(rows,sort_keys=True)+"\n")
print("E66_MORNING_STAGE",json.dumps(summary,sort_keys=True))
