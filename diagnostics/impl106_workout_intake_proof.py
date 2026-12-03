"""Exercise new admission against already sealed E94 records; do not reopen source pages."""
import json,os,socket,copy
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from diagnostics.impl90_actual_p3_replay import archive,read,sha
from diagnostics.kyoto_future_workout_intake import attach, FIELDS
from diagnostics.kyoto_pair_research_fit import require,digest,WORK_COUNT,WORK_REST
REF=(46569466728,15450135489,"ce76b6fbe717aaff80828e7d9e644ab6045a9219","da3c7099cdfa779b876e066ca52ea108f8f8046d425f060e1755ffb44f86054e")
DATA="9d01997683ad10538da422f7061ff13eb813494487c76342a5c7421dae0a566b"
REPO="papaneko-ai/kyoto-keiba-ai"
def denied(*a,**k):raise RuntimeError("source network forbidden")
def main():
    require(os.environ["GITHUB_REPOSITORY"]==REPO,"repo");socket.socket.connect=denied;socket.create_connection=denied
    blob=archive(REF);m=json.loads(read(blob,"manifest.json"));c=read(blob,"research_inputs.aesgcm")
    aad=f"{REPO}|P3_RESEARCH_INPUT|{REF[0]}"
    require(m["aad"]==aad and m["dataset_sha256"]==DATA and sha(c)==m["ciphertext_sha256"],"sealed proof")
    raw=AESGCM(bytes.fromhex(os.environ["ARCHIVE_KEY"])).decrypt(bytes.fromhex(m["nonce_hex"]),c,aad.encode());require(sha(raw)==DATA,"data")
    d=json.loads(raw);matches=0;races=0;omitted=0
    for section in ("training","evaluation"):
        for c in d[section].values():
            day=c["day"];n=c["race"];k=str(n);old=copy.deepcopy(c)
            r={"named_roster_digest":digest(sorted((h["number"],h["frame"],h["name"]) for h in c["rows"])),"start":c["start"],"horses":{}}
            decoded={"proof":{"schema":"kyoto_independent_workout_day_replay.v1","day":day,"source_http_requests":0,"races":{k:r},"errors":[]},"records":{k:{}},"conflict_keys":{}}
            expected={}
            for h in c["rows"]:
                hn=str(h["number"]);p=c.get("workout_provenance",{}).get(hn)
                if not p or h["cancelled"]:continue
                if p["ambiguous_records_excluded"]:omitted+=1;continue
                q={"state":"INDEPENDENT_WORKOUT_SOURCE_REPLAYED","value_digest":p["value_digest"],"record_count":len(p["records"]),"source_proofs":p["source_proofs"]}
                r["horses"][hn]=q;decoded["records"][k][hn]={"proof":q,"records":p["records"]}
                expected[hn]={f:h["values"][f] for f in (WORK_COUNT,WORK_REST) if f in h["values"]}
            out,report=attach({n:c},decoded,day)
            require(c==old and not report["errors"],"actual local adapter")
            for h in out[n]["rows"]:
                hn=str(h["number"])
                if hn in expected:
                    require({f:h["values"][f] for f in (WORK_COUNT,WORK_REST) if f in h["values"]}==expected[hn],"actual count/recency mismatch")
                    matches+=len(expected[hn])
            races+=1
    require(races==14 and matches>0,"actual evidence coverage")
    print("E106_WORKOUT_INTAKE "+json.dumps({"races":races,"matched_count_recency_cells":matches,"ambiguous_horses_excluded":omitted,"source_originals_reopened":0,"new_source_http_requests":0,"live_bridge_proved":False,"new_fixed_credit":0},sort_keys=True))
if __name__=="__main__":main()
