"""Diagnose real final-market archive, never refetch source or expose original bytes."""
import hashlib,json,os,tempfile
from pathlib import Path
from collections import Counter
from unittest.mock import patch
from bs4 import BeautifulSoup
from diagnostics.kyoto_final_odds_runtime import open_archive,read_member,flat,WORKFLOW,MARKETS
from diagnostics.kyoto_final_odds_route import structured_final,result_roster,parse_final_matrix,seed_from_result
from diagnostics.jra_market_source_chain import _html_race_identity
from diagnostics.jra_odds_phase import source_odds_phase
DAY="20261129"
RUN=46250567518
ART=15305334277
DIG="5fe0d358c010ceb6f4e3d927cc4222330ad7ec5a631389a896bea74114e62a6b"
def hash_(raw):return hashlib.sha256(raw).hexdigest()
def denied(*a,**k):raise RuntimeError("source_network_forbidden")
def error(e):
    s=str(e)
    return {"type":type(e).__name__,"reason":s if s and len(s)<90 and s.isascii() and all(c.isalnum() or c=="_" for c in s) else "UNCLASSIFIED"}
def check(fn):
    try:return {"ok":True,"value":fn()}
    except Exception as exc:return {"ok":False,**error(exc)}
def main():
    assert os.environ["KYOTO_TARGET_DAY"]==DAY
    with tempfile.TemporaryDirectory() as tmp,patch("socket.socket.connect",side_effect=denied),patch("socket.create_connection",side_effect=denied):
        path,p=open_archive(Path(tmp)/"capture",DAY,RUN,WORKFLOW,os.environ["ARCHIVE_KEY"])
        assert p["artifact_id"]==ART and p["archive_sha256"]==DIG
        report=json.loads((path/"receipt.json").read_bytes())
        assert report["day"]==DAY and report["schema"]=="kyoto_final_odds_day.v1"
        rows=[]
        for race in range(1,13):
            row={"race":race,"capture_state":report["races"][str(race)]["state"],"markets":{}}
            rows.append(row)
            if not (path/flat(race,"receipt.json")).is_file():continue
            receipt=json.loads(read_member(path,race,"receipt.json"))
            assert receipt["day"]==DAY and receipt["race"]==race
            seed=read_member(path,race,"result_seed.html")
            meta=receipt["seed"]
            assert hash_(seed)==meta["seed_sha256"]
            roster=check(lambda:result_roster(seed,meta["result_url"]))
            row["roster"]={k:v for k,v in roster.items() if k!="value"}
            if roster["ok"]:
                reg,act,cancelled,_=roster["value"]
                row["roster"].update(registered=len(reg),active=len(act),cancelled=len(cancelled))
            row["receipt_error"]=receipt.get("error_class")
            row["requests"]=len(receipt["requests"])
            for market in MARKETS:
                got=receipt["markets"][market]
                item={"receipt_state":got.get("state"),"receipt_error":got.get("validation_error_class") or got.get("error_class"),"file_present":(path/flat(race,market+".html")).is_file()}
                row["markets"][market]=item
                if not item["file_present"]:continue
                raw=read_member(path,race,market+".html")
                request=[r for r in receipt["requests"] if r["file"]==market+".html"]
                assert len(request)==1 and request[0]["sha256"]==hash_(raw) and request[0]["bytes"]==len(raw)
                item["source_sha256"]=hash_(raw)
                item["phase"]=check(lambda:source_odds_phase(raw))
                item["structured_final"]=check(lambda:structured_final(raw))
                item["race_identity"]=check(lambda:_html_race_identity(raw,DAY,"京都",race))
                soup=BeautifulSoup(raw.decode("cp932",errors="strict"),"html.parser")
                item["status_count"]=len(soup.select("#contentsBody div.cell.time strong"))
                item["final_status_count"]=sum(n.get_text(" ",strip=True)=="最終オッズ" for n in soup.select("#contentsBody div.cell.time strong"))
                item["market_title_match"]=bool(soup.title and ("馬連オッズ" if market=="quinella" else "枠連オッズ") in soup.title.get_text(" ",strip=True))
                tables=soup.select("table.basic.narrow-xy.umaren" if market=="quinella" else "table.basic.narrow-xy.waku")
                item["table_count"]=len(tables)
                item["table_shapes"]=[{"th":len(t.select("th")),"td":len(t.select("td")),"tr":len(t.select("tr")),"tokens":len(t.get_text(" ",strip=True).split())} for t in tables[:18]]
                if roster["ok"]:
                    parsed=check(lambda:parse_final_matrix(raw,market,reg,act))
                    item["matrix"]={k:v for k,v in parsed.items() if k!="value"}
                    if parsed["ok"]:item["matrix"]["pair_count"]=parsed["value"]["pair_count"]
        counts=Counter()
        for row in rows:
            for market,item in row["markets"].items():
                counts[market+":"+item["receipt_state"]]+=1
                if item.get("file_present"):
                    for key in ("phase","structured_final","race_identity","matrix"):
                        v=item.get(key)
                        if v is not None:counts[market+":"+key+":"+str(v.get("reason",v.get("value",v.get("ok"))))]+=1
                    if not row["roster"]["ok"]:counts["roster:"+row["roster"].get("reason","UNKNOWN")]+=1
        result={"day":DAY,"run_id":RUN,"archive_id":ART,"archive_sha256":DIG,"counts":dict(counts),"races":rows,"new_source_http_requests":0,"production_write":False}
        dest=Path(os.environ["GITHUB_WORKSPACE"])/"final-diagnosis";dest.mkdir(exist_ok=True)
        (dest/"diagnosis.json").write_text(json.dumps(result,sort_keys=True,ensure_ascii=True)+"\n")
        print("E46_FINAL_DIAGNOSIS",json.dumps({"counts":dict(counts),"races":[{"race":r["race"],"roster":r.get("roster"),"capture":r["capture_state"],"markets":{m:{k:v for k,v in a.items() if k not in ("source_sha256","table_shapes")} for m,a in r["markets"].items()}} for r in rows]},sort_keys=True))
if __name__=="__main__":main()
