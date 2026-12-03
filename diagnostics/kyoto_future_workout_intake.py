"""Meeting-independent research intake for independently replayed workout records."""
import copy,math
from statistics import mean
from diagnostics.impl94_research_conditions_workouts import features,before
from diagnostics.kyoto_pair_research_fit import WORK_COUNT,WORK_REST,WORK_SPEED,digest,utc,require
FIELDS=(WORK_COUNT,WORK_REST,WORK_SPEED)
def attach(cards,decoded,day):
    out=copy.deepcopy(cards);errors=[];counts=dict.fromkeys(FIELDS,0)
    proof=decoded["proof"]
    require(proof["schema"]=="kyoto_independent_workout_day_replay.v1" and proof["day"]==day and proof["source_http_requests"]==0,"replay identity")
    for n,c in sorted(out.items()):
        if c["day"]!=day or c["race"]!=n:raise ValueError("race key")
        c["workout_provenance"]={}
        for h in c["rows"]:
            for field in FIELDS:h["values"].pop(field,None)
        r=proof["races"].get(str(n))
        if not r:continue
        named=digest(sorted((h["number"],h["frame"],h["name"]) for h in c["rows"]))
        try:
            require(r["named_roster_digest"]==named and utc(r["start"])==utc(c["start"]),"roster binding")
        except (KeyError,ValueError,TypeError,AttributeError):
            errors.append([n,"WORKOUT_ROSTER_REJECTED"]);continue
        grouped={}
        for h in c["rows"]:
            number=h["number"];k=str(number)
            if h["cancelled"]:continue
            try:
                accepted=r["horses"].get(k)
                record=decoded["records"].get(str(n),{}).get(k)
                if not accepted or not record:continue
                require(record["proof"]==accepted and accepted["state"]=="INDEPENDENT_WORKOUT_SOURCE_REPLAYED","record identity")
                rows=record["records"];sources=accepted["source_proofs"]
                require(len(rows)==accepted["record_count"]>0 and digest(rows)==accepted["value_digest"],"record digest")
                require(bool(sources) and all(before(s,day,c["start"],prior=True) and int(s["run_id"])>0 for s in sources),"workout time")
                fs,clock,amb=features(rows,day,c["start"],decoded["conflict_keys"].get(str(n),[]),number)
                h["values"].update(fs)
                for field in fs:counts[field]+=1
                c["workout_provenance"][k]={"value_digest":accepted["value_digest"],"source_proofs":copy.deepcopy(sources),"ambiguous_records_excluded":amb,"records":copy.deepcopy(rows)}
                if clock:
                    course,distance,speed=clock
                    grouped.setdefault((course,distance),[]).append((h,speed))
            except (KeyError,ValueError,TypeError,AttributeError,ArithmeticError,IndexError):
                errors.append([n,number,"WORKOUT_CELL_REJECTED"])
        for (course,distance),group in sorted(grouped.items()):
            if len(group)<2:continue
            avg=mean(v for _,v in group)
            for h,speed in group:
                x=(speed-avg)/avg
                if not math.isfinite(x) or not -1<=x<=1:
                    errors.append([n,h["number"],"WORKOUT_SPEED_REJECTED"]);continue
                h["values"][WORK_SPEED]=x;counts[WORK_SPEED]+=1
                c["workout_provenance"][str(h["number"])]["speed_comparison_group"]={"course":course,"distance_m":distance,"group_size":len(group)}
    return out,{"counts":counts,"errors":errors,"source_replay_errors":copy.deepcopy(proof.get("errors",[]))}
