"""E102 reusable meeting source cache. Exact references; conflicts stay local."""
import copy
from diagnostics.kyoto_pair_research_fit import require,digest,utc
from diagnostics.impl89_actual_prestart_features import eligible
def refkey(ref):
    require(isinstance(ref,(list,tuple)) and len(ref)==5,"source reference")
    rid,aid,lane,head,sha=ref
    require(type(rid) is int and rid>0 and type(aid) is int and aid>0 and lane in ("pc","auxiliary","sp"),"source identity")
    require(isinstance(head,str) and len(head)==40 and all(c in "0123456789abcdef" for c in head),"source head")
    require(isinstance(sha,str) and len(sha)==64 and all(c in "0123456789abcdef" for c in sha),"archive digest")
    return tuple(ref)
def source_matches(src,ref,day,start):
    try:
        rid,aid,lane,head,sha=refkey(ref)
        return (src["run_id"],src["artifact_id"],src["lane"],src["source_head"],src["archive_sha256"])==(rid,aid,lane,head,sha) and eligible(src,day,start)
    except (KeyError,ValueError,TypeError,AttributeError):return False
def merge_caches(caches,day):
    """Union independently derived observations, not just latest selected values.
    Same-source disagreements are never resolved by run ID or input order.
    A missing/failing archive cannot erase unrelated source lanes.
    """
    pc={};sp={};refs={};bad=set();sp_bad=set();issues=set()
    for c in caches:
        require(c["schema"]=="kyoto_future_slot_cache.v1" and c["day"]==day,"cache meeting")
        for ref in c["archive_refs"]:
            k=refkey(ref);refs[k]=list(k)
        for lane,table in (("pc_slots",pc),("sp_slots",sp)):
            for s in c.get(lane,[]):
                k=refkey(s["ref"])
                require(k in refs and (k[2]=="sp" if lane=="sp_slots" else k[2] in ("pc","auxiliary")),"cache lane")
                if lane=="pc_slots":
                    if k in bad:continue
                    if k in table and digest(table[k])!=digest(s):
                        bad.add(k);table.pop(k,None);issues.add((k[0],k[2],"SAME_ARCHIVE_DERIVATION_CONFLICT"));continue
                    table[k]=copy.deepcopy(s)
                else:
                    # An SP-only archive can acquire more independently matched
                    # races when a later PC roster becomes available.
                    target=table.setdefault(k,{"ref":list(k),"races":{}})
                    for n,v in s["races"].items():
                        cell=(k,n)
                        if cell in sp_bad:continue
                        if n in target["races"] and digest(target["races"][n])!=digest(v):
                            sp_bad.add(cell);target["races"].pop(n,None);issues.add((k[0],"sp","SAME_ARCHIVE_RACE_CONFLICT:"+n));continue
                        target["races"][n]=copy.deepcopy(v)
        for k0 in c.get("rejected_pc_refs",[]):
            k=refkey(k0);bad.add(k);pc.pop(k,None);issues.add((k[0],k[2],"SAME_ARCHIVE_DERIVATION_CONFLICT"))
        for k0,n in c.get("rejected_sp_races",[]):
            k=refkey(k0);sp_bad.add((k,n))
            if k in sp:sp[k]["races"].pop(n,None)
            issues.add((k[0],"sp","SAME_ARCHIVE_RACE_CONFLICT:"+n))
    return {"schema":"kyoto_future_slot_cache.v1","day":day,"archive_refs":[refs[k] for k in sorted(refs)],
        "pc_slots":[pc[k] for k in sorted(pc)],"sp_slots":[sp[k] for k in sorted(sp)],
        "rejected_pc_refs":[list(k) for k in sorted(bad)],"rejected_sp_races":[[list(k),n] for k,n in sorted(sp_bad)],
        "conflicts":[list(x) for x in sorted(issues)]}
def validate_pc_slot(s,day):
    k=refkey(s["ref"])
    require(k[2] in ("pc","auxiliary"),"PC cache lane")
    for n,r in s["races"].items():
        require(str(r["race"])==n and 1<=int(n)<=12 and source_matches(r["card"],k,day,r["start_utc"]),"PC card source")
        for h in r["horses"].values():
            for f in h["fields"].values():
                require(source_matches(f["source"],k,day,r["start_utc"]),"PC feature source")
    return s
def validate_sp_slot(s,day):
    k=refkey(s["ref"]);require(k[2]=="sp","SP cache lane")
    for n,r in s["races"].items():
        require(1<=int(n)<=12 and source_matches(r["card"],k,day,r["start_utc"]),"SP card source")
        require(isinstance(r["weights"],dict),"SP cells")
        if "standalone_named" in r:
            named=r["standalone_named"]
            require(isinstance(named,list) and 2<=len(named)<=18 and all(isinstance(h,list) and len(h)==3 for h in named),"SP standalone rows")
            require([h[0] for h in named]==list(range(1,len(named)+1)) and all(type(h[0]) is int and type(h[1]) is int and 1<=h[1]<=8 and isinstance(h[2],str) and bool(h[2]) for h in named),"SP standalone roster")
            require(digest(named)==r["named_roster_digest"] and r["roster_digest"]==digest({"kind":"INDEPENDENT_SP_PRESTART_ROSTER","named_digest":r["named_roster_digest"]}),"SP standalone digest")
        require(isinstance(r.get("conditions",{}),dict) and set(r.get("conditions",{}))<={"weather","turf_going","dirt_going"},"SP conditions")
    return s
def sp_matches(r,card):
    named=digest(sorted((h["number"],h["frame"],h["name"]) for h in card["rows"]))
    return (r["roster_digest"]==card["roster_digest"] or "standalone_named" in r) and r["named_roster_digest"]==named and utc(r["start_utc"])==utc(card["start"])

def sp_options(sp_slots,race,card,number,field,day):
    named=digest(sorted((h["number"],h["frame"],h["name"]) for h in card["rows"]))
    out=[]
    for s in sp_slots:
        r=s["races"].get(str(race))
        if not r:continue
        if not sp_matches(r,card):continue
        fields=r["weights"].get(str(number),{})
        if field in fields and source_matches(r["card"],s["ref"],day,card["start"]):out.append((fields[field],r["card"]))
    return out

def sp_condition_options(sp_slots,race,card,field,day):
    out=[]
    for s in sp_slots:
        r=s["races"].get(str(race))
        if r and sp_matches(r,card) and field in r.get("conditions",{}) and source_matches(r["card"],s["ref"],day,card["start"]):
            out.append((r["conditions"][field],r["card"]))
    return out

def standalone_cards(sp_slots,pc_cards,blocked,day):
    """An independent roster can fill a missing PC race, not erase conflicts."""
    cards={};conflicts=[]
    for n in range(1,13):
        key=(day,n)
        rows=[s["races"][str(n)] for s in sp_slots if str(n) in s["races"] and "standalone_named" in s["races"][str(n)]]
        if not rows or n in blocked:continue
        identities={(r["named_roster_digest"],utc(r["start_utc"])) for r in rows}
        if key in pc_cards:
            c=pc_cards[key]
            identities.add((digest(sorted((h["number"],h["frame"],h["name"]) for h in c["rows"])),utc(c["start"])))
        if len(identities)!=1:
            conflicts.append({"race":n,"reason":"INDEPENDENT_SP_ROSTER_OR_START_CONFLICT","observations":len(rows)+(key in pc_cards)})
            continue
        if key in pc_cards:continue
        selected=min(rows,key=lambda r:(-utc(r["card"]["captured_at_utc"]).timestamp(),r["card"]["run_id"],r["card"]["source_sha256"]))
        cards[key]={"day":day,"race":n,"start":selected["start_utc"],"racecard":copy.deepcopy(selected["card"]),
            "roster_digest":selected["roster_digest"],"outcomes_included":False,"extra_provenance":{},"condition_observations":{},"source_conflicts":[],
            "rows":[{"number":h[0],"frame":h[1],"name":h[2],"cancelled":False,"values":{},"profile_feature_values":{},"profile_feature_sources":{}} for h in selected["standalone_named"]]}
    return cards,conflicts
