"""Read-only actual coordinator readiness; no schema creation or JRA HTTP.

This diagnostic is distinct from activation and storage quota verification.
It only uses the already approved existing coordinator identity.
"""
import json
import os
import time
from diagnostics.kyoto_weekend_remote_claim_runtime import _validated_claim_client
from diagnostics.kyoto_turso_capture_claims import TABLE as CLAIM_TABLE
from diagnostics.kyoto_durable_original_checkpoint import TABLE as ORIGINAL_TABLE

FLAGS=("KYOTO_SHARED_CLAIM_ACTIVATE","KYOTO_SHARED_TRANSPORT_ACTIVATE",
       "KYOTO_DURABLE_MARKET_ACTIVATE","KYOTO_DURABLE_ORIGINAL_ACTIVATE")

def inspect(environ=None,*,transport=None,clock=time.monotonic):
    env=os.environ if environ is None else environ
    report={"schema":"kyoto_p1_coordinator_readiness.v1",
            "flags":{k:env.get(k)=="YES" for k in FLAGS},
            "existing_production_approval":env.get("KYOTO_SHARED_CLAIM_PRODUCTION_APPROVED")=="YES",
            "claim_schema_readable":False,"original_schema_readable":False,
            "allocated_db_bytes":None,"remote_write_verified":False,
            "provider_quota_verified":False,"actual_jra_http":0,"errors":{},"roundtrip_ms":{}}
    repo="papaneko-ai/kyoto-keiba-ai"
    if (env.get("GITHUB_REPOSITORY")!=repo or env.get("GITHUB_REF")!="refs/heads/main"
        or env.get("GITHUB_EVENT_NAME")!="push"
        or env.get("GITHUB_WORKFLOW_REF")!=repo+"/.github/workflows/impl97-handoff-release.yml@refs/heads/main"
        or env.get("GITHUB_JOB")!="verify"):
        report["state"]="OUTSIDE_APPROVED_PRODUCTION_PROOF_SCOPE"
        return report
    if env.get("KYOTO_SHARED_CLAIM_TARGET")!="PRODUCTION" or not report["existing_production_approval"]:
        report["state"]="COORDINATOR_NOT_APPROVED_EXISTING_CONFIGURATION_RETAINED"
        return report
    try:client=_validated_claim_client(env,transport)
    except Exception as exc:
        report["state"]="CONFIG_UNCONFIRMED"
        report["errors"]["config"]=type(exc).__name__
        return report
    def read(label,sql,*args):
        start=clock()
        try:
            result=client._single(sql,*args)
            report["roundtrip_ms"][label]=round((clock()-start)*1000)
            return result
        except Exception as exc:
            report["errors"][label]=type(exc).__name__
            return None
    for label,sql,flag in (
        ("claim",f"SELECT owner,generation,expires_at,state,receipt_sha256 FROM {CLAIM_TABLE} WHERE claim_key=? LIMIT 1","claim_schema_readable"),
        ("original",f"SELECT object_id,part_no FROM {ORIGINAL_TABLE} WHERE checkpoint_id=? LIMIT 1","original_schema_readable")):
        report[flag]=read(label,sql,"__kyoto_readonly_schema_probe__") is not None
    # Distinguish a confirmed absent table from a failed schema read.
    # Query only the two expected names; do not enumerate unrelated tables.
    for label,table,flag in (("claim",CLAIM_TABLE,"claim_schema_readable"),
                             ("original",ORIGINAL_TABLE,"original_schema_readable")):
        rows=read(label+"_catalog","SELECT name FROM sqlite_master WHERE type='table' AND name=?",table)
        if rows==[[table]] or rows==[(table,)]:
            state="PRESENT_READABLE" if report[flag] else "PRESENT_READ_UNCONFIRMED"
        elif rows==[] and not report[flag]:
            state="ABSENT_FROM_READABLE_CATALOG"
        elif rows==[] and report[flag]:
            state="CATALOG_READ_CONFLICT"
        else:
            state="CATALOG_UNCONFIRMED"
        report[label+"_schema_state"]=state
    pages=read("page_count","PRAGMA page_count")
    size=read("page_size","PRAGMA page_size")
    try:
        n=int(pages[0][0]);sz=int(size[0][0])
        if n>=0 and sz>0:report["allocated_db_bytes"]=n*sz
    except (TypeError,ValueError,IndexError):pass
    report["state"]="READ_ONLY_PROBE_COMPLETE"
    return report

if __name__=="__main__":
    print("P1_COORDINATOR_READINESS="+json.dumps(inspect(),sort_keys=True))
