"""Reopen the exact verified mass source for unresolved weight change.
No extra source-site requests, no date/race-specific first-start exemptions.
Failures remain local and the existing day union is preserved.
"""
import hashlib,io,json,subprocess,tempfile,time,zipfile
from pathlib import Path
if __package__:
    from .kyoto_semantic_data import weight_semantics,utc,digest,sha
else:
    from kyoto_semantic_data import weight_semantics,utc,digest,sha
REPO="papaneko-ai/kyoto-keiba-ai"
O="two-source-production-observer.yml";A="auxiliary-refresh.yml"

def selected_sources(coverage,metadata):
    by={}
    for workflow,lanes in ((O,("pc","sp")),(A,("auxiliary",))):
        for run in metadata.get(workflow,{}).get("runs",[]):
            for lane in lanes:
                a=run.get("artifacts",{}).get(lane,{})
                if a.get("state")=="PRESENT" and len(a.get("ids",[]))==1:
                    by.setdefault((str(run["id"]),lane),[]).append(a["ids"][0])
    tasks={}
    for row in coverage["races"]:
        if row.get("state")=="ROSTER_OR_START_UNPROVED":continue
        missing={str(m["horse"]) for m in row.get("missing",[]) if m.get("family")=="body_weight_change_kg" and "horse" in m}
        for b in row.get("bound_evidence",[]):
            h=str(b.get("horse",""))
            if b.get("family")!="body_weight_kg" or h not in missing:continue
            rid=str(b["run_id"])
            lanes=("sp",) if b.get("channel")=="SP" else ("pc","auxiliary")
            opts=[(lane,aid) for lane in lanes for aid in by.get((rid,lane),[])]
            if len(opts)!=1:continue
            lane,aid=opts[0]
            tasks.setdefault((rid,lane,aid),[]).append((row["race"],h,b))
    return tasks

def get_archive(day,rid,lane,aid,root,key,*,limit):
    # Exact metadata identity, actual ZIP bytes and encrypted original.
    def call(*parts):return subprocess.check_output(["gh","api",*parts],timeout=limit,stderr=subprocess.DEVNULL)
    idx=json.loads(call(f"repos/{REPO}/actions/runs/{rid}/artifacts?per_page=100"))
    if idx["total_count"]!=len(idx["artifacts"]):raise ValueError("artifact_index_incomplete")
    matches=[a for a in idx["artifacts"] if a["id"]==aid and a["name"]==f"kyoto-{lane}-{rid}-{day}" and a["expired"] is False]
    if len(matches)!=1:raise ValueError("archive_identity")
    a=matches[0];expected=a["digest"]
    if not isinstance(expected,str) or not expected.startswith("sha256:") or not sha(expected[7:]) or not 0<a["size_in_bytes"]<=100_000_000:raise ValueError("archive_digest")
    raw=call(f"repos/{REPO}/actions/artifacts/{aid}/zip")
    if len(raw)!=a["size_in_bytes"] or hashlib.sha256(raw).hexdigest()!=expected[7:]:raise ValueError("archive_digest")
    cipher=root/"cipher";cipher.mkdir()
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        fs=[i for i in z.infolist() if not i.is_dir()]
        if len(fs)!=2 or {Path(i.filename).name for i in fs}!={"manifest.json","originals.tar.gz.aesgcm"}:raise ValueError("archive_members")
        for i in fs:
            if ".." in Path(i.filename).parts or not 0<i.file_size<=100_000_000:raise ValueError("archive_member")
            (cipher/Path(i.filename).name).write_bytes(z.read(i))
    from diagnostics.kyoto_nov15_encrypted_evidence import decrypt_evidence
    out=root/"raw";decrypt_evidence(cipher,out,key_hex=key,repo=REPO,run_id=rid,day=day)
    return out,expected[7:]

def pc_cells(raw,numbers,cancelled):
    from bs4 import BeautifulSoup
    from diagnostics.kyoto_g05_conditions import _body_weights
    numeric=_body_weights(raw,numbers,expected_cancelled=cancelled)
    soup=BeautifulSoup(raw.decode("cp932",errors="strict"),"html.parser")
    tables=[t for t in soup.select("table") if all(t.select_one("th."+k) for k in ("horse","num","waku"))]
    if len(tables)!=1:raise ValueError("weight_table")
    table=tables[0];head=table.select_one("th.horse")
    composite="馬体重" in head.get_text(" ",strip=True)
    headings=[th.get_text(" ",strip=True) for th in table.select("tr")[0].find_all("th",recursive=False)]
    indices=[i for i,v in enumerate(headings) if "馬体重" in v]
    rows={}
    for tr in table.select("tr"):
        n=tr.select_one("td.num");h=tr.select_one("td.horse")
        if n is None or h is None:continue
        text=n.get_text(" ",strip=True)
        if not text.isascii() or not text.isdigit():continue
        number=int(text)
        if number in cancelled:continue
        candidates=tr.select("td.bodyweight,td.body-weight,td.batai,td.horse-weight")
        if composite:candidates+=h.select(":scope > div.result_line > div.cell.weight")
        cells=tr.find_all("td",recursive=False)
        if not candidates and len(indices)==1 and len(cells)==len(headings) and cells[indices[0]] is not h:candidates=[cells[indices[0]]]
        if len(candidates)!=1:continue
        label=candidates[0].get_text(" ",strip=True);v=weight_semantics(label)
        if v["state"]=="FIRST_START" and numeric.get(number)==(v["mass"],None):
            rows[str(number)]=label
    return rows

def sp_cells(raw,named,sha256,stamp):
    from bs4 import BeautifulSoup
    from diagnostics.kyoto_impl39_sp_market_union import card_weights
    valid=card_weights(raw,named,sha256,stamp)
    try:text=raw.decode("utf8")
    except UnicodeDecodeError:text=raw.decode("cp932",errors="strict")
    table=BeautifulSoup(text,"html.parser").find("table")
    if table is None:return {}
    rows={}
    for tr in table.select("tr"):
        nums=[c for c in tr.find_all("td",recursive=False) if "uban" in c.get("class",[])]
        if len(nums)!=1:continue
        h=nums[0].get_text(" ",strip=True)
        nodes=tr.select("span.batai")
        if h not in valid or len(nodes)!=1 or nodes[0].find_parent("tr") is not tr or nodes[0].find_parent("table") is not table:continue
        label=nodes[0].get_text(" ",strip=True);v=weight_semantics(label)
        if v["state"]=="FIRST_START" and valid[h]["body_weight_kg"]["value_digest"]==digest(v["mass"]) and "body_weight_change_kg" not in valid[h]:rows[h]=label
    return rows

def review(day,metadata,checked,raw_coverage,roster,key,*,read=get_archive,clock=time.monotonic,budget=150):
    tasks=selected_sources(checked,metadata);proofs=[];errors=[];deadline=clock()+budget
    for (rid,lane,aid),items in sorted(tasks.items()):
        try:
            left=deadline-clock()
            if left<=0:raise TimeoutError("semantic_replay_budget")
            with tempfile.TemporaryDirectory(prefix="kyoto_semantic_") as d:
                root,archive_sha=read(day,rid,lane,aid,Path(d),key,limit=min(25,left))
                for race in sorted({x[0] for x in items}):
                    try:
                        base=raw_coverage["races"][str(race)];named=roster.get(race)
                        if base["state"]!="ROSTER_VERIFIED" or not named or digest(named)!=base["named_roster_digest"]:raise ValueError("roster_identity")
                        if lane=="sp":
                            from diagnostics.kyoto_weekend_postflight import check_originals
                            from diagnostics.kyoto_impl31_sp_saved_roster_audit import assess_checked
                            post=check_originals(root,day=day,channel="SP")
                            audit=assess_checked(root,day,post)
                            # Already independently bound mass evidence must match
                            # the authenticated SP original and receipt exactly.
                            p=root/f"r{race:02d}_official_sp_racecard.html"
                            card=p.read_bytes();src=hashlib.sha256(card).hexdigest()
                            from diagnostics.kyoto_impl39_sp_market_union import assess
                            ctx={str(race):{"roster_digest":base["roster_digest"],"named_roster_digest":base["named_roster_digest"],"start_utc":base["start_utc"],"numbers":[int(x) for x in sorted(base["horses"],key=int)]}}
                            mobile=assess(root,day,rid,post,audit,ctx)["sp_card_weight_observations"].get(str(race))
                            if (not mobile or mobile["card_sha256"]!=src or mobile["named_roster_digest"]!=base["named_roster_digest"]
                                or utc(mobile["start_utc"])!=utc(base["start_utc"])):raise ValueError("sp_weight_source_binding")
                            captured=mobile["card_utc"]
                            labels=sp_cells(card,named,src,utc(captured))
                        else:
                            from diagnostics.kyoto_g03_independent_partial import verify_partial
                            from diagnostics.kyoto_g03_to_g06_input_adapter import records_from_g03
                            if race not in verify_partial(root,expected_day=day)["verified_race_numbers"]:raise ValueError("race_original_unproved")
                            rec=records_from_g03(root,day=day,skip_invalid_races=True)[race]
                            if not rec or digest(rec["expected_named_runners"])!=base["named_roster_digest"] or utc(rec["verified_start_utc"])!=utc(base["start_utc"]):raise ValueError("roster_binding")
                            g=json.loads((root/"g03_receipt.json").read_text())["races"][str(race)]
                            card=(root/f"g03_official_racecard_{race:02d}.html").read_bytes();src=hashlib.sha256(card).hexdigest()
                            if src!=g["original_sha256"]:raise ValueError("source_digest")
                            captured=g["captured_at_utc"]
                            labels=pc_cells(card,[h["number"] for h in g["runners"]],[h["number"] for h in g["runners"] if h.get("cancelled") is True])
                        for n,h,b in items:
                            if n!=race or b["sha256"]!=src:continue
                            if utc(b["utc"])!=utc(captured):continue
                            label=labels.get(h)
                            if not label:continue
                            if lane=="sp":
                                p=mobile["fields"].get(h,{}).get("body_weight_kg",{})
                                if p.get("sha256")!=src or p.get("value_digest")!=digest(weight_semantics(label)["mass"]) or b.get("value_digest")!=p["value_digest"]:continue
                            else:
                                p=base["horses"][h].get("body_weight_kg",{})
                                if p.get("sha256")!=src or p.get("value_digest")!=digest(weight_semantics(label)["mass"]):continue
                            proofs.append({"day":day,"race":race,"horse":h,"run_id":rid,"artifact_id":aid,"archive_sha256":archive_sha,
                                "sha256":src,"utc":b["utc"],"start_utc":base["start_utc"],"named_roster_digest":base["named_roster_digest"],
                                "channel":"SP" if lane=="sp" else "PC","observed_text":label,"value_digest":digest(weight_semantics(label)["mass"])})
                    except Exception as e:errors.append({"run_id":rid,"race":race,"error_class":type(e).__name__})
        except Exception as e:errors.append({"run_id":rid,"error_class":type(e).__name__})
    return {"proofs":proofs,"errors":errors,"source_http_requests":0}
