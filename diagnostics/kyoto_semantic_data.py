"""Common semantic contract, independent of source acquisition and numeric credit.

Adapters must establish applicability with original evidence before calling
the overlay. Unknown is not not-applicable; zero is a real observed value.
Legacy counters are preserved. No source HTTP or model promotion here.
"""
import copy,hashlib,json,re
from datetime import datetime,timedelta
from enum import Enum
from unicodedata import normalize

SCHEMA="kyoto_semantic_data.v1"
class Acquisition(str,Enum):
    ORIGINAL_OBSERVED="ORIGINAL_OBSERVED"
    NOT_ACQUIRED="NOT_ACQUIRED"
    NOT_ESTABLISHED="NOT_ESTABLISHED"
class Applicability(str,Enum):
    APPLICABLE="APPLICABLE"
    NOT_APPLICABLE="NOT_APPLICABLE"
    UNKNOWN="UNKNOWN"
class Interpretation(str,Enum):
    VERIFIED_VALUE="VERIFIED_VALUE"
    VERIFIED_NOT_APPLICABLE="VERIFIED_NOT_APPLICABLE"
    NOT_YET_DUE="NOT_YET_DUE"
    NOT_PUBLISHED="NOT_PUBLISHED"
    ACQUISITION_FAILED="ACQUISITION_FAILED"
    PARSE_FAILED="PARSE_FAILED"
    CONFLICT="CONFLICT"
    UNKNOWN="UNKNOWN"
RULES={
    "OFFICIAL_FIRST_START":("body_weight_change_kg",),
    "OFFICIAL_PRESTART_CANCELLATION":("body_weight_kg","body_weight_change_kg"),
    "OFFICIAL_NONSALE_EXPLICIT_BOTH_SECTIONS":("bracket_quinella","paired_market_same_slot"),
}
# A new reason needs an independently proven, family-specific adapter.
# Never infer non-applicability from missingness, race class or number of runners.
def sha(s):return isinstance(s,str) and re.fullmatch(r"[0-9a-f]{64}",s) is not None
def digest(value):return hashlib.sha256(json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(",",":"),allow_nan=False).encode()).hexdigest()
def utc(v):
    t=datetime.fromisoformat(v.replace("Z","+00:00"))
    if t.utcoffset()!=timedelta(0):raise ValueError("not_utc")
    return t
def commit_verified_cell(coverage,row,family,proof,*,horse=None):
    """Atomically add one already domain-validated value, never a sibling.

    Source identity, time and domain meaning are established by the caller.
    This common boundary does not authenticate originals or promote a model.
    A rejected transaction preserves the original state and all healthy cells.
    """
    try:
        def matches(v):
            return isinstance(v,dict) and v.get("family")==family and str(v.get("horse",""))==(str(horse) if horse is not None else "")
        if not matches(proof) or not sha(proof.get("sha256")) or not sha(proof.get("value_digest")):
            return "PROOF_IDENTITY"
        rid=str(proof.get("run_id",""))
        if not rid.isascii() or not rid.isdigit() or int(rid)<=0:return "PROOF_IDENTITY"
        utc(proof["utc"])
        gaps=row["missing"];bound=row.get("bound_evidence",[])
        if not isinstance(gaps,list) or not isinstance(bound,list):return "CELL_INVENTORY_INVALID"
        existing=[v for v in bound if matches(v)]
        selected=[v for v in gaps if matches(v)]
        if any(matches(v) for section in ("weight_not_applicable","market_not_applicable","semantic_not_applicable") for v in row.get(section,[])):
            return "APPLICABILITY_ALREADY_ESTABLISHED"
        if existing:
            return "ALREADY_PRESENT" if len(existing)==1 and not selected and existing[0]==proof else "CELL_CONFLICT"
        if len(selected)!=1:return "NOT_EXACT_MISSING_CELL"
        count=coverage["counts"][family]
        if type(count["verified"]) is not int or type(count["expected"]) is not int or not 0<=count["verified"]<count["expected"]:
            return "CELL_COUNT_INVALID"
        new=copy.deepcopy(proof)
        row.setdefault("bound_evidence",[]).append(new)
        gaps.remove(selected[0]);count["verified"]+=1
        return "ADDED"
    except (TypeError,ValueError,KeyError,AttributeError,OverflowError):
        return "CELL_CONTRACT_INVALID"

def commit_market_exemption(coverage,row,family,reason,evidence):
    """Independently commit one already verified non-sale applicability fact."""
    try:
        if reason!="OFFICIAL_NONSALE_EXPLICIT_BOTH_SECTIONS" or family not in RULES[reason] or not isinstance(evidence,list) or not evidence:
            return "PROOF_IDENTITY"
        def matches(v):return isinstance(v,dict) and v.get("family")==family and "horse" not in v
        gaps=row["missing"];bound=row.get("bound_evidence",[])
        exemptions=row.get("market_not_applicable",[])
        if not all(isinstance(x,list) for x in (gaps,bound,exemptions)):return "CELL_INVENTORY_INVALID"
        selected=[v for v in gaps if matches(v)]
        existing=[v for v in exemptions if matches(v)]
        if any(matches(v) for v in bound):return "CELL_CONFLICT"
        claim={"family":family,"reason":reason,"evidence":copy.deepcopy(evidence)}
        if existing:return "ALREADY_PRESENT" if len(existing)==1 and existing[0]==claim and not selected else "CELL_CONFLICT"
        if len(selected)!=1:return "NOT_EXACT_MISSING_CELL"
        count=coverage["counts"][family]
        if type(count["verified"]) is not int or type(count["expected"]) is not int or not 0<=count["verified"]<count["expected"]:return "CELL_COUNT_INVALID"
        row.setdefault("market_not_applicable",[]).append(claim)
        gaps.remove(selected[0]);count["expected"]-=1
        return "ADDED"
    except (TypeError,ValueError,KeyError,AttributeError,OverflowError):
        return "CELL_CONTRACT_INVALID"

def weight_semantics(text):
    """Interpret only a dedicated, independently identified current weight cell."""
    if not isinstance(text,str):raise ValueError("weight_text")
    t=normalize("NFKC",text).replace("−","-").strip()
    m=re.fullmatch(r"([2-7][0-9]{2})\s*kg(?:\s*\(([^()]*)\))?",t)
    if not m:return {"mass":None,"change":None,"state":"UNKNOWN"}
    mass=int(m[1]);delta=(m[2] or "").strip()
    if delta=="初出走":return {"mass":mass,"change":None,"state":"FIRST_START"}
    if re.fullmatch(r"(?:[+-]?[0-9]{1,3}|±0)",delta):
        v=0 if delta=="±0" else int(delta)
        if abs(v)<=199:return {"mass":mass,"change":v,"state":"VALUE"}
    return {"mass":mass,"change":None,"state":"UNKNOWN"}

def status(interpretation):
    """Explicit states only: unclassified source failures stay UNKNOWN.
    No interpretation can be inferred merely from a null value.
    """
    state=Interpretation(interpretation)
    observed=state in (Interpretation.VERIFIED_VALUE,Interpretation.VERIFIED_NOT_APPLICABLE,
                       Interpretation.NOT_PUBLISHED,Interpretation.PARSE_FAILED,Interpretation.CONFLICT)
    acquisition=Acquisition.ORIGINAL_OBSERVED if observed else Acquisition.NOT_ACQUIRED if state==Interpretation.ACQUISITION_FAILED else Acquisition.NOT_ESTABLISHED
    applicability=Applicability.APPLICABLE if state==Interpretation.VERIFIED_VALUE else Applicability.NOT_APPLICABLE if state==Interpretation.VERIFIED_NOT_APPLICABLE else Applicability.UNKNOWN
    return {"acquisition":acquisition.value,"applicability":applicability.value,"interpretation":state.value}

def nonapplicable(family,reason,evidence):
    if family not in RULES.get(reason,()) or not isinstance(evidence,dict) or not evidence:
        raise ValueError("unsupported_applicability")
    # Caller supplies evidence from independent domain verification, never
    # a generic completion flag. Keep provenance as data, not numeric credit.
    return {"schema":SCHEMA,"family":family,"reason":reason,"value":None,
            **status(Interpretation.VERIFIED_NOT_APPLICABLE),
            "evidence":copy.deepcopy(evidence),"numeric_credit":False}

def apply_first_starts(coverage,proofs,day,allowed,raw_coverage,conflicts=()):
    """Only verified same-card first-start statements resolve missing change.
    Do not mutate fixed numeric counters, invent zero, or erase a conflict.
    """
    result=copy.deepcopy(coverage);allowed=set(map(str,allowed));conflicts=set(conflicts)
    rows={r["race"]:r for r in result["races"]};accepted=[];rejected=[]
    # Invalid evidence in one horse must not prevent other first-start facts.
    valid_proofs=[]
    for p in proofs:
        try:
            if type(p["race"]) is not int or not str(p["horse"]).isascii() or not str(p["horse"]).isdigit():raise ValueError("proof_identity")
            valid_proofs.append(p)
        except (TypeError,KeyError,ValueError,AttributeError):
            rejected.append({"reason":"invalid_first_start_proof_identity"})
    for p in sorted(valid_proofs,key=lambda v:(v["race"],int(v["horse"]),digest(v))):
        try:
            n=p["race"];h=str(p["horse"]);row=rows[n];base=raw_coverage["races"][str(n)]
            if not isinstance(n,int) or base["state"]!="ROSTER_VERIFIED" or h not in base["horses"]:raise ValueError("roster")
            if (n,h) in conflicts or base["horses"][h].get("body_weight_change_kg",{}).get("state") not in (None,"MISSING"):raise ValueError("change_conflict")
            if (p["day"]!=day or str(p["run_id"]) not in allowed or p["named_roster_digest"]!=base["named_roster_digest"] or p["start_utc"]!=base["start_utc"]
                or utc(p["utc"])>=utc(base["start_utc"]) or (utc(p["utc"])+timedelta(hours=9)).strftime("%Y%m%d")!=day
                or not sha(p["sha256"]) or not sha(p["archive_sha256"]) or type(p["artifact_id"]) is not int or p["artifact_id"]<=0):raise ValueError("source_identity")
            parsed=weight_semantics(p["observed_text"])
            if parsed["state"]!="FIRST_START" or p["value_digest"]!=digest(parsed["mass"]):raise ValueError("first_start_not_proved")
            masses=[b for b in row.get("bound_evidence",[]) if b.get("family")=="body_weight_kg" and str(b.get("horse"))==h]
            if len(masses)!=1 or any(str(masses[0][k])!=str(p[k]) for k in ("run_id","sha256","utc")):raise ValueError("weight_binding")
            if any(b.get("family")=="body_weight_change_kg" and str(b.get("horse"))==h for b in row.get("bound_evidence",[])):raise ValueError("numeric_change_present")
            gaps=[m for m in row["missing"] if m.get("family")=="body_weight_change_kg" and str(m.get("horse"))==h]
            existing=[x for x in row.get("semantic_not_applicable",[]) if x["family"]=="body_weight_change_kg" and str(x.get("horse"))==h]
            if existing:
                if len(existing)==1 and existing[0]["evidence"]==p and not gaps:continue
                raise ValueError("duplicate_or_conflicting_applicability")
            if len(gaps)!=1:raise ValueError("no_exact_unresolved_cell")
            state=nonapplicable("body_weight_change_kg","OFFICIAL_FIRST_START",p)
            state["horse"]=h;row.setdefault("semantic_not_applicable",[]).append(state)
            row["missing"].remove(gaps[0]);accepted.append({"race":n,**state})
            if row.get("state")=="GAPS" and not row["missing"]:row["state"]="ALL_REVIEWED_CELLS_PRESENT"
        except (ValueError,KeyError,TypeError,IndexError,AttributeError) as exc:
            rejected.append({"race":p.get("race"),"horse":p.get("horse"),"reason":str(exc)[:100]})
    # Keep the original all-reviewed numeric predicate and certification flags.
    return result,{"schema":SCHEMA,"day":day,"first_start_rows":accepted,"rejected":rejected,"source_http_requests":0}

def summarize(coverage):
    """Normalize existing domain-certified exclusions into parallel metrics.
    Older cancellation/non-sale adapters already subtract their exclusions;
    restore gross inventory without changing their historical count contract.
    """
    legacy={};new={};seen=set()
    for r in coverage["races"]:
        for field,store in (("weight_not_applicable",legacy),("market_not_applicable",legacy),("semantic_not_applicable",new)):
            for a in r.get(field,[]):
                f=a["family"];reason=a["reason"];identity=(r["race"],f,str(a.get("horse","")))
                if identity in seen or f not in RULES.get(reason,()):raise ValueError("applicability_identity")
                if field=="semantic_not_applicable" and (a.get("schema")!=SCHEMA or a.get("interpretation")!="VERIFIED_NOT_APPLICABLE" or a.get("numeric_credit") is not False):raise ValueError("semantic_identity")
                seen.add(identity);store[f]=store.get(f,0)+1
    out={}
    for f,c in coverage.get("counts",{}).items():
        expected=c["expected"];verified=c["verified"];unknown=c["unknown_denominator_races"]
        a=legacy.get(f,0);b=new.get(f,0)
        if any(type(x) is not int or x<0 for x in (expected,verified,unknown,a,b)) or verified+b>expected:raise ValueError("semantic_denominator")
        out[f]={"fixed_observed_inventory":expected+a,"verified_value_count":verified,
                "not_applicable_verified":a+b,"applicable_inventory":expected-b,
                "resolved_count":verified+a+b,"unresolved_known_inventory":expected-verified-b,
                "unknown_denominator_races":unknown}
    return {"schema":SCHEMA,"families":out,"all_known_cells_resolved":bool(out) and all(not x["unresolved_known_inventory"] and not x["unknown_denominator_races"] for x in out.values()),
            "full_acquisition_certified":False,"model_promotion":False}

def feature_weight_change(text):
    """Shared input contract for future feature adapters, never fill null with 0."""
    v=weight_semantics(text)
    return {"body_weight_kg":v["mass"],"body_weight_change_kg":v["change"],
            "first_start":True if v["state"]=="FIRST_START" else False if v["state"]=="VALUE" else None,
            "weight_change_applicability":"NOT_APPLICABLE" if v["state"]=="FIRST_START" else "APPLICABLE" if v["state"]=="VALUE" else "UNKNOWN"}
