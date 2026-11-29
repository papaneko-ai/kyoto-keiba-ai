"""Independent per-field moisture ledger; measurement != acquisition time.

Historical research is retained without prestart credit. The future live lane
is eligible only after an exact approved workflow, run, archive and original
are independently reopened. A missing field or source never vetoes others.
"""
import copy,hashlib,io,json,os,re,subprocess,sys,tempfile,zipfile
from datetime import datetime,timedelta,timezone
from decimal import Decimal,InvalidOperation
from pathlib import Path
if __package__:
    from .kyoto_impl30_collector_selection import MOISTURE_ORIGINAL_REVIEW_RECEIPT as FIXED
    from .kyoto_semantic_data import commit_verified_cell
else:
    from kyoto_impl30_collector_selection import MOISTURE_ORIGINAL_REVIEW_RECEIPT as FIXED
    from kyoto_semantic_data import commit_verified_cell

REPO="papaneko-ai/kyoto-keiba-ai"
URL="https://www.jra.go.jp/keiba/baba/_data_moist.html"
PIN=FIXED["source"]
WORKFLOW="kyoto-moisture-source.yml"
NEXT_DAYS=("20270104","20270105")
JST=timezone(timedelta(hours=9))
FIELDS=("turf_moisture_finish_pct","turf_moisture_turn4_pct",
        "dirt_moisture_finish_pct","dirt_moisture_turn4_pct")
RACES={str(n) for n in range(1,13)}
MAX_ZIP=3_500_000

def sha(raw):return hashlib.sha256(raw).hexdigest()
def canon(x):return json.dumps(x,sort_keys=True,ensure_ascii=True,separators=(",",":"),allow_nan=False).encode()
def stamp(v):
    if not isinstance(v,str):raise ValueError("timestamp")
    t=datetime.fromisoformat(v.replace("Z","+00:00"))
    if t.utcoffset()!=timedelta(0):raise ValueError("timestamp_not_utc")
    return t.astimezone(timezone.utc)
def day_of(t):return t.astimezone(JST).strftime("%Y%m%d")
def valid_sha(v):return isinstance(v,str) and re.fullmatch("[a-f0-9]{64}",v) is not None
def amount(v):
    if not isinstance(v,str) or not re.fullmatch(r"(?:[0-9]{1,2}(?:\.[0-9]+)?|100(?:\.0+)?)",v):raise ValueError("moisture_value")
    q=Decimal(v)
    if not 0<=q<=100:raise ValueError("moisture_range")
    return format(q.normalize(),"f")
def api(path):
    return json.loads(subprocess.check_output(["gh","api",f"repos/{REPO}/{path}"],timeout=15,stderr=subprocess.DEVNULL))
def download(aid):
    return subprocess.check_output(["gh","api",f"repos/{REPO}/actions/artifacts/{aid}/zip"],timeout=30,stderr=subprocess.DEVNULL)
def complete(doc,key):
    rows=doc[key]
    if not isinstance(rows,list) or type(doc.get("total_count")) is not int or doc["total_count"]!=len(rows) or len(rows)>100:raise ValueError("incomplete_index")
    return rows
def archive_identity(get,rid,*,name=None,aid=None):
    rows=complete(get(f"actions/runs/{rid}/artifacts?per_page=100"),"artifacts")
    candidates=[a for a in rows if (name is None or a.get("name")==name) and (aid is None or a.get("id")==aid)]
    if len(candidates)!=1:raise ValueError("archive_identity")
    a=candidates[0]
    if (type(a.get("id")) is not int or a["id"]<=0 or a.get("expired") is not False or
        type(a.get("size_in_bytes")) is not int or not 0<a["size_in_bytes"]<=MAX_ZIP or
        not isinstance(a.get("digest"),str) or not a["digest"].startswith("sha256:") or not valid_sha(a["digest"][7:])):
        raise ValueError("archive_metadata")
    return a

def reopen(day,rid,a,key,reader,*,fetch_zip=download,require_live=False):
    # Independently download exact original ciphertext, not the prior parsed
    # summary. Only the two fixed archive members may enter the child.
    raw=fetch_zip(a["id"])
    if len(raw)!=a["size_in_bytes"] or sha(raw)!=a["digest"][7:]:raise ValueError("zip_digest")
    reader=Path(reader).resolve()
    if subprocess.check_output(["git","rev-parse","HEAD"],cwd=reader,text=True,timeout=5).strip()!=PIN:
        raise ValueError("reader_revision")
    with tempfile.TemporaryDirectory(prefix="kyoto_moisture_day_") as tmp,zipfile.ZipFile(io.BytesIO(raw)) as z:
        root=Path(tmp);cipher=root/"cipher";cipher.mkdir()
        members=[i for i in z.infolist() if not i.is_dir()]
        if len(members)!=2 or {Path(i.filename).name for i in members}!={"manifest.json","originals.tar.gz.aesgcm"}:raise ValueError("zip_members")
        for i in members:
            if ".." in Path(i.filename).parts or not 0<i.file_size<=MAX_ZIP:raise ValueError("zip_member")
            (cipher/Path(i.filename).name).write_bytes(z.read(i))
        code="""import json,os,socket,sys
from pathlib import Path
sys.path.insert(0,os.getcwd())
from diagnostics.kyoto_nov15_encrypted_evidence import decrypt_evidence
from diagnostics.kyoto_impl44_moisture_capture import replay,SCHEMA
def denied(*a,**k):raise RuntimeError('source_network_forbidden')
socket.socket.connect=denied
socket.create_connection=denied
cipher,raw,repo,rid,day,live=sys.argv[1:]
decrypt_evidence(Path(cipher),Path(raw),key_hex=os.environ['ARCHIVE_KEY'],repo=repo,run_id=rid)
receipt=json.loads((Path(raw)/'receipt.json').read_text(encoding='utf8'))
if live=='YES' and receipt.get('schema')!=SCHEMA:raise ValueError('not_live_capture_schema')
print(json.dumps({'observation':replay(Path(raw),day),'requested_at_utc':receipt['requested_at_utc']},sort_keys=True,allow_nan=False))
"""
        env={"PATH":os.environ.get("PATH",""),"PYTHONUTF8":"1","KYOTO_TARGET_DAY":day,"ARCHIVE_KEY":key}
        result=subprocess.check_output([sys.executable,"-I","-c",code,str(cipher),str(root/"raw"),REPO,str(rid),day,"YES" if require_live else "NO"],
            cwd=reader,env=env,stderr=subprocess.DEVNULL,timeout=25)
        if len(result)>250_000:raise ValueError("reader_output_size")
        return json.loads(result)

def collect(day,key,reader,*,get=api,fetch_zip=download,read=reopen):
    out={"sources":[],"errors":[],"index_complete":True}
    if day==FIXED["day"]:
        try:
            rid=FIXED["original_run"];a=archive_identity(get,rid,aid=FIXED["original_artifact_id"])
            if a["digest"]!="sha256:"+FIXED["original_artifact_sha256"]:raise ValueError("fixed_archive_digest")
            v=read(day,rid,a,key,reader,fetch_zip=fetch_zip,require_live=False)
            o=v["observation"]
            if (o["source_sha256"]!=FIXED["raw_sha256"] or o["captured_at_utc"]!=FIXED["capture_utc"]):raise ValueError("fixed_original_identity")
            out["sources"].append({"run_id":rid,"artifact_id":a["id"],"artifact_sha256":a["digest"][7:],
                "kind":"HISTORICAL_RESEARCH","observation":o})
        except Exception as e:out["errors"].append({"error_class":type(e).__name__})
        return out
    if day not in NEXT_DAYS:
        return out
    try:
        target=datetime.strptime(day,"%Y%m%d").replace(tzinfo=JST)
        begin=target.astimezone(timezone.utc).date().isoformat()
        end=(target+timedelta(days=1)).astimezone(timezone.utc).date().isoformat()
        rows=complete(get(f"actions/workflows/{WORKFLOW}/runs?created={begin}..{end}&per_page=100"),"workflow_runs")
        approved=(Path(__file__).resolve().parents[1]/".github/workflows"/WORKFLOW).read_bytes()
        blob=hashlib.sha1(("blob "+str(len(approved))+"\0").encode()+approved).hexdigest()
        seen=set();eligible=[]
        for r in rows:
            rid=r["id"]
            if type(rid) is not int or rid<=0 or rid in seen:raise ValueError("run_identity")
            seen.add(rid)
            if day_of(stamp(r["created_at"]))!=day:continue
            if (r.get("head_repository",{}).get("full_name")!=REPO or r.get("head_branch")!="main"
                or str(r.get("path","")).split("@",1)[0]!=".github/workflows/"+WORKFLOW
                or r.get("event")!="workflow_dispatch" or not re.fullmatch("[a-f0-9]{40}",r.get("head_sha",""))):
                raise ValueError("run_identity")
            if r.get("status")!="completed":
                out["errors"].append({"run_id":rid,"state":"RUN_NOT_COMPLETE"});continue
            eligible.append(r)
        if len(eligible)>8:raise ValueError("archive_bound")
    except Exception as e:
        out["index_complete"]=False;out["errors"].append({"error_class":type(e).__name__});return out
    for r in sorted(eligible,key=lambda x:x["id"]):
        rid=r["id"]
        try:
            exact=get(f"contents/.github/workflows/{WORKFLOW}?ref={r['head_sha']}")
            if exact.get("sha")!=blob:raise ValueError("live_workflow_revision")
            a=archive_identity(get,rid,name=f"kyoto-moisture-{rid}-{day}")
            v=read(day,rid,a,key,reader,fetch_zip=fetch_zip,require_live=True)
            o=v["observation"];cap=stamp(o["captured_at_utc"])
            requested=stamp(v["requested_at_utc"])
            if not stamp(r["created_at"])<=requested<=cap or day_of(cap)!=day or not 7<=requested.astimezone(JST).hour<17:
                raise ValueError("live_capture_time")
            out["sources"].append({"run_id":rid,"artifact_id":a["id"],"artifact_sha256":a["digest"][7:],
                "kind":"LIVE_CAPTURE","observation":o})
        except Exception as e:out["errors"].append({"run_id":rid,"error_class":type(e).__name__})
    return out

def build(day,coverage,sources):
    """The input sources are independently authenticated by collect(), not PASS flags."""
    if coverage.get("day")!=day or coverage.get("schema")!="kyoto_impl30_day_source_coverage.v1" or coverage.get("race_denominator")!=12 or set(coverage.get("races",{}))!=RACES:
        raise ValueError("coverage_identity")
    cells=[];errors=[];seen=set()
    for s in sources:
        try:
            rid=s["run_id"];aid=s["artifact_id"];o=s["observation"]
            if (type(rid) is not int or rid<=0 or rid in seen or type(aid) is not int or aid<=0
                or s["kind"] not in ("HISTORICAL_RESEARCH","LIVE_CAPTURE") or not valid_sha(s["artifact_sha256"])
                or o["schema"]!="kyoto_impl44_official_moisture.v1" or o["day"]!=day or o["venue"]!="京都" or o["source_url"]!=URL
                or not valid_sha(o["source_sha256"]) or o.get("prediction_ready") is not False or o.get("official_publication_time_verified") is not False):
                raise ValueError("source_identity")
            if s["kind"]=="LIVE_CAPTURE" and day not in NEXT_DAYS:raise ValueError("live_day_not_enabled")
            seen.add(rid);captured=stamp(o["captured_at_utc"])
        except (KeyError,TypeError,ValueError,AttributeError) as e:
            errors.append({"error_class":type(e).__name__});continue
        for row in o.get("observations",[]):
            try:
                measured=stamp(row["measurement_utc"])
                if day_of(measured)!=day or measured>captured:raise ValueError("measurement_identity")
            except (KeyError,TypeError,ValueError,AttributeError) as e:
                errors.append({"run_id":rid,"error_class":type(e).__name__});continue
            for f in FIELDS:
                if f not in row.get("fields",{}):continue
                try:v=amount(row["fields"][f])
                except (ValueError,InvalidOperation,TypeError):
                    errors.append({"run_id":rid,"family":f,"state":"INVALID_VALUE"});continue
                cells.append({"family":f,"value_pct":v,"measurement_utc":measured.isoformat(),"utc":captured.isoformat(),
                    "run_id":str(rid),"artifact_id":aid,"archive_sha256":s["artifact_sha256"],
                    "sha256":o["source_sha256"],"value_digest":sha(canon(v)),"source_kind":s["kind"]})
    # No silently chosen value if the same measurement conflicts. Newer
    # observations are preserved separately, not substituted for earlier races.
    groups={}
    for c in cells:groups.setdefault((c["family"],c["measurement_utc"]),[]).append(c)
    historical=[]
    for (field,when),rows in sorted(groups.items()):
        rows=sorted(rows,key=lambda x:(x["utc"],int(x["run_id"]),x["sha256"],x["value_pct"]))
        values=sorted({r["value_pct"] for r in rows})
        historical.append({"family":field,"measurement_utc":when,
            "state":"OBSERVED" if len(values)==1 else "CONFLICT","values_pct":values,"proofs":rows})
    per_race={}
    for n in sorted(RACES,key=int):
        race=coverage["races"][n];selected={}
        try:
            cutoff=stamp(race["start_utc"])
            if race.get("state")!="ROSTER_VERIFIED" or day_of(cutoff)!=day or not valid_sha(race.get("named_roster_digest")):
                raise ValueError("race_context")
        except (KeyError,TypeError,ValueError,AttributeError):
            per_race[n]={"state":"RACE_START_UNVERIFIED","fields":{}};continue
        for f in FIELDS:
            eligible=[c for c in cells if c["family"]==f and c["source_kind"]=="LIVE_CAPTURE" and stamp(c["utc"])<cutoff]
            if not eligible:continue
            newest=max(c["measurement_utc"] for c in eligible)
            rows=[c for c in eligible if c["measurement_utc"]==newest]
            if len({c["value_pct"] for c in rows})!=1:
                selected[f]={"state":"CONFLICT","proofs":copy.deepcopy(rows)};continue
            p=max(rows,key=lambda c:(c["utc"],int(c["run_id"]),c["sha256"]))
            selected[f]={"state":"SOURCE_VERIFIED_PRESTART","proof":copy.deepcopy(p)}
        per_race[n]={"state":"PER_FIELD_REVIEW","start_utc":cutoff.isoformat(),"fields":selected}
    return {"schema":"kyoto_moisture_day_union.v1","day":day,"race_denominator":12,"historical_measurements":historical,
        "historical_field_count":len({x["family"] for x in historical if x["state"]=="OBSERVED"}),
        "races":per_race,"replay_errors":errors,"new_source_http_requests":0,
        "official_publication_time_verified":False,"prediction_ready":False,
        "full_data_acquisition_certified":False}

def apply(coverage,ledger):
    """Add only still-missing independently verified prestart cells."""
    result=copy.deepcopy(coverage);added={f:0 for f in FIELDS};cell_errors=[]
    if ledger.get("schema")!="kyoto_moisture_day_union.v1" or set(ledger.get("races",{}))!=RACES or ledger.get("race_denominator")!=12:
        raise ValueError("ledger_identity")
    for row in result["races"]:
        entry=ledger["races"][str(row["race"])]
        if row.get("state")=="ROSTER_OR_START_UNPROVED" or entry["state"]!="PER_FIELD_REVIEW":continue
        for f in FIELDS:
            gaps=[x for x in row["missing"] if x.get("family")==f and "horse" not in x]
            v=entry["fields"].get(f,{})
            if len(gaps)!=1 or v.get("state")!="SOURCE_VERIFIED_PRESTART":continue
            try:
                p=v["proof"]
                if p["source_kind"]!="LIVE_CAPTURE" or p["family"]!=f or not valid_sha(p["sha256"]) or stamp(p["utc"])>=stamp(entry["start_utc"]):
                    raise ValueError("prestart_proof")
                evidence={"family":f,**{k:p[k] for k in ("run_id","utc","sha256","value_digest","source_kind","measurement_utc","artifact_id","archive_sha256")}}
                outcome=commit_verified_cell(result,row,f,evidence)
                if outcome=="ADDED":added[f]+=1
                elif outcome!="ALREADY_PRESENT":cell_errors.append({"race":row["race"],"family":f,"reason":outcome})
            except (TypeError,KeyError,ValueError,AttributeError) as exc:
                cell_errors.append({"race":row["race"],"family":f,"reason":type(exc).__name__,"state":"PROOF_REJECTED"})
        if row.get("state")=="GAPS" and not row["missing"]:row["state"]="ALL_REVIEWED_CELLS_PRESENT"
    result["all_reviewed_cells_present"]=all(t["expected"]==t["verified"] and not t["unknown_denominator_races"] for t in result["counts"].values())
    result["full_acquisition_certified"]=False
    if cell_errors:result["moisture_cell_errors"]=cell_errors
    return result,added

def review(day,coverage,key,reader):
    collected=collect(day,key,reader)
    ledger=build(day,coverage,collected["sources"])
    ledger.update(source_index_complete=collected["index_complete"],source_errors=collected["errors"],
                  authenticated_sources=[{k:v for k,v in s.items() if k!="observation"} for s in collected["sources"]])
    return ledger
