"""Resolve one immutable collector for both PC and SP lanes; never promote an untested override."""
import json
import os
import re
from urllib.parse import urlencode
from urllib.request import Request,urlopen

SHA=re.compile(r"[0-9a-f]{40}\Z")
REPO=re.compile(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+\Z")
PREFLIGHT="kyoto-impl30-nov28-29-offline-preflight.yml"
DAYS=("20261128","20261129")

def choose(day,baseline,override,verified):
    if day not in DAYS or not isinstance(baseline,str) or not SHA.fullmatch(baseline):
        raise ValueError("invalid_baseline_or_day")
    if day==DAYS[0] or not override or override==baseline:
        return baseline,"BASELINE"
    if not isinstance(override,str) or not SHA.fullmatch(override):
        return baseline,"OVERRIDE_INVALID_BASELINE_RETAINED"
    try:
        if verified(override) is True:
            return override,"EXACT_PREFLIGHT_VERIFIED_OVERRIDE"
    except Exception:
        return baseline,"PREFLIGHT_UNAVAILABLE_BASELINE_RETAINED"
    return baseline,"OVERRIDE_NOT_VERIFIED_BASELINE_RETAINED"

# Exact isolated Impl39 preflight job 140945163242, completed successfully;
# artifact 15259225874 is bound to the same immutable head. Only when this
# reviewed configuration is deployed does the second evidence path apply.
# Previous deployed evidence is preserved in PR #172 and issue #141.
IMPL39_DEPLOYED_RECEIPT={
    "repo":"papaneko-ai/kyoto-keiba-ai",
    "day":"20261129",
    "baseline":"3f4b3d77357745ead05a9f78db34eb6ac2d78637",
    "override":"fed005c89fcfa940c479538ee983f211598a6640",
    "preflight_run":46134005522,
    "preflight_job":140945163242,
    "artifact_id":15259225874,
    "artifact_sha256":"335d93c3aacee3e164613515cdb58effa1fcf9edc3b5a9591a1b81e0c8564aa9",
    "validation_pr":172,
    "validation_scope":"Impl39 B01 saved SP origins and B02 independent source roster exact isolated preflight; validation_pr is prior approved baseline",
}

# Nov29 actual emergency G06 recovery: candidate preflight and authenticated
# original replay passed before this exact production pin was proposed.
# Historic reader/source receipts stay immutable.
IMPL43_ODDS_DEPLOYED_RECEIPT={
    "repo":IMPL39_DEPLOYED_RECEIPT["repo"],
    "day":IMPL39_DEPLOYED_RECEIPT["day"],
    "baseline":IMPL39_DEPLOYED_RECEIPT["baseline"],
    "override":"401efc06319228ff3e1964cc9d593b9ff4df506e",
    "parent_override":IMPL39_DEPLOYED_RECEIPT["override"],
    "preflight_run":46212279186,
    "preflight_job":141188421765,
    "artifact_id":15290072781,
    "artifact_sha256":"9d97095ba64358926ea90b45771b3fab6ac52afaab6f1890c2096d0da4236ed5",
    "prior_validation_pr":172,
    "original_replay_run":46212119164,
    "original_replay_job":141187933333,
    "validation_scope":"840 offline tests and actual authenticated PC10/10 SP12/12 race-specific action selection; wrong-race rejection22/22; no live odds certification or formal risk closure",
}

# Actual Nov29 G05 recovery and saved SP odds validation alignment.
IMPL43_G05_DEPLOYED_RECEIPT={
    "repo":IMPL43_ODDS_DEPLOYED_RECEIPT["repo"],
    "day":IMPL43_ODDS_DEPLOYED_RECEIPT["day"],
    "baseline":IMPL43_ODDS_DEPLOYED_RECEIPT["baseline"],
    "override":"562c7b3bfc7ccba6fefb8c25f0821149b8314c6c",
    "parent_override":IMPL43_ODDS_DEPLOYED_RECEIPT["override"],
    "preflight_run":46213786901,
    "preflight_job":141193111643,
    "artifact_id":15290279985,
    "artifact_sha256":"5df4788131bb9ef1fbef5b4598c9feba25348e6b4baeb3249c97ce08583a17aa",
    "original_replay_run":46214315313,
    "original_replay_job":141194793414,
    "validation_scope":"Authenticated PC/SP R3 debut weights 13/13, SP current track fields and prestart rejection; saved odds replay race context; exact offline preflight; no live acquisition certification",
}

# Actual Nov29 11:12 current odds caution false rejection, SP identity and individual market preservation.
IMPL43_PHASE_DEPLOYED_RECEIPT={
    "repo":IMPL43_G05_DEPLOYED_RECEIPT["repo"],
    "day":IMPL43_G05_DEPLOYED_RECEIPT["day"],
    "baseline":IMPL43_G05_DEPLOYED_RECEIPT["baseline"],
    "override":"4393a29b40fc405645b60813ea310200208f9f93",
    "parent_override":IMPL43_G05_DEPLOYED_RECEIPT["override"],
    "preflight_run":46215365436,
    "preflight_job":141198129378,
    "artifact_id":15291537669,
    "artifact_sha256":"08fdfc73e969d63c1b263050316f54736b65ed53fa6bdb65901e7f3a7113d60d",
    "original_replay_run":46215397514,
    "original_replay_job":141198229659,
    "validation_scope":"Authenticated 11:12 PC8/8 SP12/12 menu replays: 16 current accepted and 4 true final rejected; wrong race and venue rejected; R9 quinella-only links preserved; three targeted tests plus offline preflight; no live target odds certification or formal risk closure",
}

# Positive official status-field extraction and isolated market selection.
IMPL43_POSITIVE_DEPLOYED_RECEIPT={
    "repo":IMPL43_PHASE_DEPLOYED_RECEIPT["repo"],
    "day":IMPL43_PHASE_DEPLOYED_RECEIPT["day"],
    "baseline":IMPL43_PHASE_DEPLOYED_RECEIPT["baseline"],
    "override":"d3272bdbc9043ceb52c1f0a654ba60f996e3ebf3",
    "parent_override":IMPL43_PHASE_DEPLOYED_RECEIPT["override"],
    "preflight_run":46215897620,
    "preflight_job":141199833112,
    "artifact_id":15292016295,
    "artifact_sha256":"8cd9967edd06c54e8bc834fbd353e793928ded7d7b38d98a0ed11eb71d2aa43e",
    "original_replay_run":46215972379,
    "original_replay_job":141200077032,
    "validation_scope":"Authenticated PC8/SP12 actual menu status: current16 and final4; unrelated text/action mutations80/80; R9 individual market retained; four targeted tests and exact preflight; no live target odds certification",
}

# No-cascade data completion: latest exact candidate and prior original proof.
IMPL43_NO_CASCADE_DEPLOYED_RECEIPT={
    "repo":IMPL43_POSITIVE_DEPLOYED_RECEIPT["repo"],
    "day":IMPL43_POSITIVE_DEPLOYED_RECEIPT["day"],
    "baseline":IMPL43_POSITIVE_DEPLOYED_RECEIPT["baseline"],
    "override":"180ab4242d14b36b16c15981e67c3eef3188f02f",
    "parent_override":IMPL43_POSITIVE_DEPLOYED_RECEIPT["override"],
    "preflight_run":46218212393,
    "preflight_job":141206990804,
    "artifact_id":15292837545,
    "artifact_sha256":"b7568dca0762bb6788ab20a222163c3e6c49cee4bdfaf82663d794cbb5206c16",
    "reused_original_replay_run":IMPL43_POSITIVE_DEPLOYED_RECEIPT["original_replay_run"],
    "validation_scope":"Exact offline source and integration preflight: independent SP discovery pages, optional SP ordering, valid daily slots and recovered market proofs survive injected faults; previous real menu proof reused for unchanged parser; no new live acquisition or formal FMEA risk closure",
}

IMPL43_FIELD_INDEPENDENCE_DEPLOYED_RECEIPT={
    "repo":IMPL43_NO_CASCADE_DEPLOYED_RECEIPT["repo"],
    "day":IMPL43_NO_CASCADE_DEPLOYED_RECEIPT["day"],
    "baseline":IMPL43_NO_CASCADE_DEPLOYED_RECEIPT["baseline"],
    "override":"e6a6e209d4bff1d47d91e693c6d80ef920f05304",
    "parent_override":IMPL43_NO_CASCADE_DEPLOYED_RECEIPT["override"],
    "preflight_run":46218547450,
    "preflight_job":141208002355,
    "artifact_id":15292783434,
    "artifact_sha256":"23a1417d859f4199ad250c2b6382ec5b85952fe7b9be53567cc0bbf857a383e5",
    "reused_original_replay_run":IMPL43_NO_CASCADE_DEPLOYED_RECEIPT["reused_original_replay_run"],
    "validation_scope":"Exact offline candidate: independent profile/history and SP conditions under injected parser and source faults; prior real original replay applies to unchanged parser only; no live completeness assertion",
}

# Preserve independent source evidence through a roster conflict.
DEPLOYED_RECEIPT={
    "repo":IMPL43_FIELD_INDEPENDENCE_DEPLOYED_RECEIPT["repo"],
    "day":IMPL43_FIELD_INDEPENDENCE_DEPLOYED_RECEIPT["day"],
    "baseline":IMPL43_FIELD_INDEPENDENCE_DEPLOYED_RECEIPT["baseline"],
    "override":"bf0504b524291915627ab0998218ce2f5a9e2188",
    "parent_override":IMPL43_FIELD_INDEPENDENCE_DEPLOYED_RECEIPT["override"],
    "preflight_run":46219048367,
    "preflight_job":141209491738,
    "artifact_id":15293405106,
    "artifact_sha256":"a3af7642cd0caad908ca6b0928a173daf401ce2a8ea9664b9453b49c8ad65405",
    "reused_original_replay_run":IMPL43_FIELD_INDEPENDENCE_DEPLOYED_RECEIPT["reused_original_replay_run"],
    "validation_scope":"Exact offline candidate: conflicting PC context does not veto independently proved SP evidence; source-bound horse and market proofs retained separately; race track fields only before earliest start; no incompatible roster merge, live completeness claim, or risk closure",
}

# Independently verified evening source and exact original replay.
# This receipt does not alter the previously approved daytime collector.
POSTRACE_RECEIPT={
    "source":"5a16e23d0f2148581dbe0b965d4672b22735602e",
    "preflight_run":46135448305,
    "preflight_job":140949630915,
    "artifact_id":15258839742,
    "artifact_sha256":"b400f4ad591c6df594289d31f1ea7c0a066b11c2e1b8729580ccb90bc784b3b7",
    "original_probe_run":46135477388,
    "original_probe_job":140949714589,
    "original_source_run":46133297877,
    "original_source_artifact":15258294810,
    "observed_repaired_candidates":13,
    "validation_pr":174,
}

# Producer-only feedback fallback. The original independently verified reader and
# navigation/finality receipt above stay unchanged; this delta changes only the
# archive reopening control flow, not the saved-original format or verifier.
POSTRACE_RUNTIME_RECEIPT={
    "source":"0d46856ad831ab644df92914e6338a5e65914e20",
    "reader_source":POSTRACE_RECEIPT["source"],
    "targeted_proof_run":46145061350,
    "targeted_proof_job":140979159546,
    "real_fallback_proof_run":46145305565,
    "real_fallback_proof_job":140979953035,
    "original_source_run":46133297877,
    "original_source_artifact":15258294810,
    "recovered_candidates":13,
    "verification_scope":"Injected newer missing archive; actual earlier encrypted original; no source HTTP or live acquisition certification",
}

# Actual Nov28 22:02 R11 official refund format. Preserve the historic
# navigation and feedback receipts; change the runtime/replay source only.
POSTRACE_REFUND_RECEIPT={
    "source":"37a10cec5a2923c0debf608854e2212ae531062c",
    "parent_runtime_source":POSTRACE_RUNTIME_RECEIPT["source"],
    "previous_reader_source":POSTRACE_RECEIPT["source"],
    "root_probe_run":46168963973,
    "root_probe_job":141052782137,
    "layout_probe_run":46169049223,
    "layout_probe_job":141053040510,
    "actual_refund_proof_run":46169156458,
    "actual_refund_proof_job":141053369741,
    "original_source_run":46147649499,
    "original_source_artifact":15264212507,
    "original_source_artifact_sha256":"d8daff4d184e08a9df9772bd5dd61619627bb63661b37c474eabc4394ae69dc2",
    "race":11,
    "verified_same_frame_refunds":1,
    "verified_quinella_refunds":10,
    "verification_scope":"Actual official two-page refund and publication agreement; explicit finality and settlement not certified",
}

# Producer-only connection to the previously validated SP original parser.
# Independent closure continues to use its separately verified exact reader.
POSTRACE_SP_INPUT_RECEIPT={
    "source":"5820e864abf04f754c5d9046337b9f0aca9aa017",
    "parent_runtime_source":POSTRACE_REFUND_RECEIPT["source"],
    "independent_reader_source":POSTRACE_REFUND_RECEIPT["source"],
    "validated_sp_parser_source":IMPL39_DEPLOYED_RECEIPT["override"],
    "targeted_proof_run":46169636071,
    "targeted_proof_job":141054892305,
    "verification_scope":"Authenticated synthetic SP prereace card through new producer entry, invalid key and blocked conflict rejection; no actual Sunday original or live acquisition certification",
}

# Sunday-only producer recovery; do not replace either independent reader.
POSTRACE_INPUT_INDEPENDENCE_RECEIPT={
    "day":"20261129",
    "source":"39d701543667b6d4bbef249a32997f99bf729980",
    "previous_source":POSTRACE_SP_INPUT_RECEIPT["source"],
    "preflight_run":46230543512,
    "preflight_job":141245129043,
    "artifact_id":15297569042,
    "artifact_sha256":"5e09cee9bda0186b77572a80946c3663fcd66d40914ac7fa4ff5cce98ddb7caa",
    "offline_tests_passed":19,
    "verification_scope":"Exact offline tests: recover same-day canonical seed after local home failure, reject refusal/Retry-After/invalid seed, continue raw acquisition after archive lookup failure and authenticate retained interrupted inputs. No live success or finality certification",
}

# Independent Sunday closure reader only. It preserves the exact earlier
# refund/result parser and integrates the already validated daytime readers.
# It does not replace the separately deployed producer or Saturday reader.
POSTRACE_INDEPENDENT_READER_RECEIPT={
    "source":"40b2b89db9cb86b2ca940d45a4542ca6cc1eeeb5",
    "previous_reader_source":POSTRACE_REFUND_RECEIPT["source"],
    "validated_daytime_source":"bf0504b524291915627ab0998218ce2f5a9e2188",
    "preflight_run":46219494209,
    "preflight_job":141210842343,
    "artifact_id":15293445684,
    "artifact_sha256":"dceaa4a115be516769f487f5dee67c3038ee9e57083341c58571f6e2c9a4507b",
    "verification_scope":"Exact combined offline reader preflight; earlier result/refund/runtime source and tests unchanged; prior authenticated refund proof reused for unchanged reader; no live completeness assertion",
}

# Auxiliary-only delta: release an unnecessary profile reserve only when both
# prior profile and history are bound to authenticated prestart originals.
# Do not change PC/SP, result handoff, or independent reader pins.
AUXILIARY_MARKET_BUDGET_RECEIPT={
    "day":"20261129",
    "source":"109625542d7ea22887fa65d41fbbff3c22838a76",
    "parent_source":"bf0504b524291915627ab0998218ce2f5a9e2188",
    "preflight_run":46223805727,
    "preflight_job":141224203532,
    "artifact_id":15294718700,
    "artifact_sha256":"bd51b49907e601554fe6d3285dbb611ac4ff7a169e8f79a6c73ba374068f778c",
    "verification_scope":"Exact offline profile/history proof reservation positive and negative cases; no source success or risk closure",
}

# Independent SP reader only. Never replace the validated live collectors.
SP_CURRENT_WEIGHT_READER_RECEIPT={
    "day":"20261129",
    "previous_reader_source":"40b2b89db9cb86b2ca940d45a4542ca6cc1eeeb5",
    "source":"32c4824f6e7c96b2b39f67f01203a1a2988f9308",
    "preflight_run":46228036279,
    "preflight_job":141237384888,
    "preflight_artifact_id":15297300278,
    "preflight_artifact_sha256":"4cb9ab6990fcebf37261100103fecd3d6aa6138e66c4116390e15bc7bfc026b7",
    "original_replay_run":46228065299,
    "original_replay_job":141237472988,
    "original_replay_artifact_id":15297345767,
    "original_replay_artifact_sha256":"a58453cf5a61796564e9ad2deca0511fb329ffc943a7ffcde9eca15f9ea65a7c",
    "verification_scope":"Exact SP reader replay: 36 mass/22 delta observations agreed with PC; R9 current-menu non-sale; no new day credit or full closure.",
}

POSTRACE_ITEM_READER_RECEIPT={
    "day":"20261129",
    "previous_reader_source":"32c4824f6e7c96b2b39f67f01203a1a2988f9308",
    "source":"9942f44f080f95820465cea7057f949523dc5988",
    "preflight_run":46229165420,
    "preflight_artifact_id":15297566538,
    "preflight_artifact_sha256":"f6b28f1d673cdcc76067343013ff797e8b1b2644a445d910e8f5969e5140d532",
    "original_replay_run":46229366408,
    "original_replay_job":141241516788,
    "original_replay_artifact_id":15297527085,
    "original_replay_artifact_sha256":"cb76549a76a2c4f4026fcb51cc62572a770427a735e54d736960e41c2190909e",
    "verification_scope":"Actual prior evening R10/R11 both payout families preserved; injected local bracket failure and missing payout preserve unaffected observations. Explicit finality not established.",
}
AUXILIARY_MARKET_ITEM_RECOVERY_RECEIPT={
    "day":"20261129",
    "previous_source":"109625542d7ea22887fa65d41fbbff3c22838a76",
    "source":"cd4ebdc588c4c17126c8eeeb8a8fe0a10c77e4ce",
    "preflight_run":46229291502,
    "preflight_job":141241272849,
    "preflight_artifact_id":15297536971,
    "preflight_artifact_sha256":"e2d5825daa313b134815b4fcdab2bcd9a2054bd40421e4254d189fb8ed4a6df0",
    "verification_scope":"Exact offline local transport failure isolation, global refusal preservation, targeted missing-market request and observed per-market recovery order. New actual acquisition not certified.",
}

def choose_deployed(day,baseline,override,verified,*,repo):
    selected,reason=choose(day,baseline,override,verified)
    receipt=DEPLOYED_RECEIPT
    if (repo,day,baseline,override)==(receipt["repo"],receipt["day"],receipt["baseline"],receipt["override"]):
        if reason=="PREFLIGHT_UNAVAILABLE_BASELINE_RETAINED":
            return override,"PREFLIGHT_UNAVAILABLE_EXACT_DEPLOYED_RECEIPT"
        if reason=="OVERRIDE_NOT_VERIFIED_BASELINE_RETAINED":
            return override,"PREFLIGHT_INDEX_NOT_CONFIRMED_EXACT_DEPLOYED_RECEIPT"
    return selected,reason


def verify_preflight(candidate,repo,token,fetch=urlopen):
    if not SHA.fullmatch(candidate) or not REPO.fullmatch(repo) or not token:
        return False
    url=(f"https://api.github.com/repos/{repo}/actions/workflows/{PREFLIGHT}/runs?"
        +urlencode({"head_sha":candidate,"status":"success","per_page":100}))
    request=Request(url,headers={"Authorization":"Bearer "+token,"Accept":"application/vnd.github+json"})
    with fetch(request,timeout=8) as response:
        report=json.loads(response.read(2_000_001))
    return any(run.get("head_sha")==candidate and run.get("status")=="completed"
        and run.get("conclusion")=="success" and run.get("event") in ("push","workflow_dispatch")
        and run.get("head_repository",{}).get("full_name")==repo
        and run.get("path","").split("@",1)[0]==".github/workflows/"+PREFLIGHT
        for run in report.get("workflow_runs",[]) if isinstance(run,dict))

def main():
    day=os.environ["KYOTO_TARGET_DAY"]
    selected,reason=choose_deployed(day,os.environ["DEFAULT_COLLECTOR_SHA"],
        os.getenv("SUNDAY_OVERRIDE_SHA",""),
        lambda sha:verify_preflight(sha,os.environ["GITHUB_REPOSITORY"],os.getenv("GH_TOKEN","")),
        repo=os.environ["GITHUB_REPOSITORY"])
    with open(os.environ["GITHUB_OUTPUT"],"a",encoding="utf8") as out:
        out.write(f"collector_sha={selected}\nselection_reason={reason}\n")
    print("COLLECTOR_SELECTION="+reason+" SHA="+selected)

if __name__=="__main__":main()

# Independently tested source pin and immutable proof receipts. No performance credit.
AUXILIARY_MARKET_PRIMARY_RECEIPT={
    "day":"20261129",
    "previous_source":AUXILIARY_MARKET_ITEM_RECOVERY_RECEIPT["source"],
    "source":"8303fcd8b90356644a94102c7c56371ce781910b",
    "preflight_run":46231000152,
    "preflight_job":141246535669,
    "preflight_artifact_id":15298575052,
    "preflight_artifact_sha256":"12d97e99a140879cfabced3604003178450180a73d93cc364324fe8be7400d3b",
    "original_replay_run":46231073533,
    "original_replay_artifact_id":15298325539,
    "original_replay_artifact_sha256":"eba6bb4de5329fe292d84f94b7927b90673c30664bc9f935b5cb6f730865b1fd",
    "authenticated_originals":11,
    "actual_replay_primary":"PC",
    "performance_advantage_proven":False,
    "new_market_credit":0,
}
MOISTURE_ORIGINAL_REVIEW_RECEIPT={
    "day":"20261129",
    "source":"6c22a0e5914d43eef21280512a6b5b8f8b9fa743",
    "original_run":46231227851,
    "original_artifact_id":15298355971,
    "original_artifact_sha256":"d56418405594ff9ca771b26b61abdbfbbeab6b25441929f377bd4913bbf8cf3d",
    "raw_sha256":"ad462a714b8602f1ff504ea8a3f01ff564385c9c2f2adaad06c7371c1eb99a7e",
    "replay_run":46231485250,
    "replay_artifact_id":15298516036,
    "replay_artifact_sha256":"443a4af25ead3ff8f9707da947f8009938f692c37f1574a967e13909882f83a3",
    "measurement_utc":"2026-11-28T21:00:00+00:00",
    "capture_utc":"2026-11-29T05:55:58.150142+00:00",
    "historical_fields":4,
    "prestart_credit":0,
    "publication_time_verified":False,
}

# E46 current-condition structural reader repair. Immutable collectors and
# earlier reader receipts remain unchanged. Actual parser proof is not a
# full-day or next-meeting acquisition certificate.
CURRENT_CONDITION_READER_RECEIPTS={
    "20261128":{
        "previous_reader":"37a10cec5a2923c0debf608854e2212ae531062c",
        "reader":"db094265669fb1e1bdfd8bce189f0a63ef988490",
        "parser_blob":"aea2636eea34e982ea3ddba6ec42fa4d1169aa69",
        "actual_parser_proof_run":46246836477,
        "actual_parser_proof_job":141295789652,
        "actual_parser_proof_artifact":15303374816,
        "actual_parser_proof_sha256":"f41b9d62c04bd23892e1b08fa83a65f387132850c423a517eaac67defcf3b9b6",
        "verified_prestart_observations":6,
    },
    "20261129":{
        "previous_reader":"9942f44f080f95820465cea7057f949523dc5988",
        "reader":"4d753107d4c9798f5af29f3705e22dd27f56e676",
        "parser_blob":"8a7ed83b7009413c920210657aadb9bf1c6b60cb",
        "actual_parser_proof_run":46246836477,
        "actual_parser_proof_job":141295789813,
        "actual_parser_proof_artifact":15305015008,
        "actual_parser_proof_sha256":"5bbbc0e6cb88036f3b746cd8240c937fbf64ff833c9675fd1dff086c544a61d0",
        "verified_prestart_observations":91,
    },
}
