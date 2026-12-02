"""Exercise new cache aggregation with exact previously derived real PC/aux slots."""
import os,socket,json,copy
from pathlib import Path
from diagnostics.impl98_actual_future_bank import unseal
from diagnostics.kyoto_future_source_bridge import cached_cards,cache_for
from diagnostics.kyoto_future_slot_union import merge_caches
from diagnostics.kyoto_pair_research_fit import require,digest
DAY="20261129"
def availability(cards):
    return {"races":len(cards),"registered":sum(len(c["rows"]) for c in cards.values()),
        "profile_values":sum(len(h["profile_feature_values"]) for c in cards.values() for h in c["rows"])}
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
    require(after["profile_values"]>max(x["profile_values"] for x in individual),"actual complementary values")
    require(combined==merge_caches(list(reversed(caches))+caches,DAY),"order/idempotence")
    require(combined==merge_caches([combined]+caches,DAY),"cache resume")
    out={"schema":"kyoto_e102_actual_slot_union.v1","day":DAY,"source_slots":len(slots),"individual":individual,
        "combined":after,"previous_original_replays_reused":len(slots),"source_http_requests":0,
        "originals_reopened":0,"order_independent":True,"idempotent":True,
        "new_fixed_item_credit":0,"prospective_freeze_proved":False}
    path=Path(os.environ["GITHUB_WORKSPACE"])/"e102-slot-union";path.mkdir(exist_ok=False)
    (path/"summary.json").write_text(json.dumps(out,sort_keys=True)+"\n")
    print("E102_ACTUAL_SLOT_UNION "+json.dumps(out,sort_keys=True),flush=True)
if __name__=="__main__":main()
