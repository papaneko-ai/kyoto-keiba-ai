"""Exercise new cache aggregation with exact previously derived real PC/aux slots."""
import os,socket,json,copy
from pathlib import Path
from diagnostics.impl98_actual_future_bank import unseal
from diagnostics.kyoto_future_source_bridge import cached_cards,cache_for
from diagnostics.kyoto_future_slot_union import merge_caches
from diagnostics.kyoto_pair_research_fit import require,digest,utc
from diagnostics.impl89_actual_prestart_features import eligible
DAY="20261129"
def availability(cards):
    return {"races":len(cards),"registered":sum(len(c["rows"]) for c in cards.values()),
        "profile_values":sum(len(h["profile_feature_values"]) for c in cards.values() for h in c["rows"])}
def verify_values(cards, slots):
    """Independent cell-by-cell reference over the authenticated observations."""
    for (_, n), card in cards.items():
        versions = [s["races"][str(n)] for s in slots if str(n) in s["races"]]
        require(bool(versions), "race source absent")
        for h in card["rows"]:
            observations = [v["horses"][str(h["number"])] for v in versions]
            fields = {}
            for obs in observations:
                for name, entry in obs["fields"].items():
                    if entry["value"] is not None and eligible(entry["source"], DAY, card["start"]):
                        fields.setdefault(name, []).append(entry)
            values, sources = {}, {}
            for name, candidates in fields.items():
                latest = max(utc(x["source"]["captured_at_utc"]) for x in candidates)
                tied = [x for x in candidates if utc(x["source"]["captured_at_utc"]) == latest]
                if len({digest(x["value"]) for x in tied}) != 1:
                    continue
                selected = min(tied, key=lambda x: (x["source"]["run_id"], x["source"]["source_sha256"]))
                values[name], sources[name] = selected["value"], selected["source"]
            require(h["profile_feature_values"] == values, "profile values")
            require(h["profile_feature_sources"] == sources, "profile provenance")

def partial_complement(slots):
    # Controlled projections of two distinct authenticated observations.
    # This is a partial-input contract exercise, not a new original replay.
    for left in slots:
        for right in slots:
            if left["ref"] == right["ref"]:
                continue
            for a in sorted(left["races"]):
                for b in sorted(right["races"]):
                    if a == b:
                        continue
                    x, y = copy.deepcopy(left), copy.deepcopy(right)
                    x["races"] = {a: x["races"][a]}
                    y["races"] = {b: y["races"][b]}
                    ca, cb = [cache_for(DAY, [s["ref"]], [s]) for s in (x, y)]
                    ac, ae = cached_cards(merge_caches([ca], DAY), DAY)
                    bc, be = cached_cards(merge_caches([cb], DAY), DAY)
                    joined, je = cached_cards(merge_caches([ca, cb], DAY), DAY)
                    require(not ae and not be and not je, "projected conflicts")
                    require(len(ac) == len(bc) == 1 and len(joined) == 2, "partial race complement")
                    require(joined == {**ac, **bc}, "partial value/proof preservation")
                    verify_values(joined, [x, y])
                    return True
    raise ValueError("distinct source/race projection unavailable")

def denied(*a,**k):raise RuntimeError("source network forbidden")
def main():
    socket.socket.connect=denied;socket.create_connection=denied
    d,_=unseal(os.environ["ARCHIVE_KEY"]);slots=d["p2_source_observations"]
    require(len(slots)==4,"actual slot inventory")
    caches=[cache_for(DAY,[s["ref"]],[s]) for s in slots]
    individual=[availability(cached_cards(merge_caches([c],DAY),DAY)[0]) for c in caches]
    combined=merge_caches(caches,DAY)
    cards,conflicts=cached_cards(combined,DAY)
    after=availability(cards)
    require(not conflicts and after=={"races":12,"registered":151,"profile_values":2446},"actual cross-slot coverage")
    verify_values(cards, slots)
    require(after["profile_values"] >= max(x["profile_values"] for x in individual), "actual coverage preservation")
    require(partial_complement(slots), "partial input complement")
    require(combined==merge_caches(list(reversed(caches))+caches,DAY),"order/idempotence")
    require(combined==merge_caches([combined]+caches,DAY),"cache resume")
    out={"schema":"kyoto_e102_actual_slot_union.v1","day":DAY,"source_slots":len(slots),"individual":individual,
        "combined":after,"previous_original_replays_reused":len(slots),"source_http_requests":0,
        "originals_reopened":0,"order_independent":True,"idempotent":True,
        "cell_values_and_provenance_verified":True,"partial_projection_complement_verified":True,
        "actual_increment_over_best_slot":after["profile_values"]-max(x["profile_values"] for x in individual),
        "new_fixed_item_credit":0,"prospective_freeze_proved":False}
    path=Path(os.environ["GITHUB_WORKSPACE"])/"e102-slot-union";path.mkdir(exist_ok=False)
    (path/"summary.json").write_text(json.dumps(out,sort_keys=True)+"\n")
    print("E102_ACTUAL_SLOT_UNION "+json.dumps(out,sort_keys=True),flush=True)
if __name__=="__main__":main()
