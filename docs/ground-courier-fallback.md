# Ground courier fallback (separate experiment)

**The stock drone-only scenario remains a separate result.** This branch
tests whether the medical service target becomes reachable if the operation
has two staffed ground couriers at the hub. These vehicles are a hypothetical
addition, not a claim about Genorai's stock simulator or local road conditions.

```sh
python demo_ground.py
python demo_ground.py --format json
python demo_ground.py --seed 7
python demo_ground.py --ground-speed 2
python -m unittest discover -v
```

## What changes

1. Run the existing guarded drone dispatcher normally until the first forced
   storm movement tick. Lock the medical cohort before choosing ground work.
2. Offer only parcels still waiting at the hub to the ground planner. Leave
   loaded drones on the usual guarded policy. Prioritize a bounded set of the
   closest 12 feasible-weight medical stops. Search for up to six stops per
   courier, maximize deliveries among those candidates, and prefer earlier
   returns on ties. Require routes to fit both capacity and the storm window.
3. Track ground ownership and scheduled drop times outside the existing drone
   engine. An assigned ground parcel is removed from the drone dispatcher's
   pending view, so both modes cannot deliver it. The ground clock counts a
   delivery only when its modeled drop time arrives.
4. Report stock and expanded results separately, using the same stock fleet,
   weather seed, storm window, orders and medical cohort at onset.

Model assumptions: two 50 kg couriers ready at the hub; unrestricted rectangular
street grid; three grid units of travel per tick; two ticks to load a courier
and two per stop. Round each leg up to a whole tick. Require both couriers back
before the forced-storm window ends. This does not model traffic, road
closures, proof of delivery, courier breakdowns or real-world storm safety.
The business must verify that ground travel is safe and available before
using this option outside the hypothetical model.

## Default result (seed 42)

| Metric | Stock guarded drone run | Hypothetical air + ground |
|---|---:|---:|
| Medical cohort at storm onset | 35 | 35 |
| Medical delivered during forced storm | 0/35 | **12/35 (34.3%)** |
| Needed to pass 30% | 11 | 11 |
| Drone crashes / drones away at finish | 0 / 0 | 0 / 0 |

All 12 in-window deliveries came from ground. The last drop was tick 138 and
both couriers were home by tick 145; the forced storm affected simulated moves
through tick 151. The original stock CSVs, drone controller, engine and runner
are unmodified. This is not an improvement to the drone-only score.

Two additional runs with the same assumptions passed: seed 7 delivered
**13/36 (36.1%)** during the storm, including one by air; seed 123 delivered
**12/37 (32.4%)**. Both finished with zero drone crashes and all drones home.
The three runs demonstrate the modeled scenario, not a guarantee for roads or
weather outside the model.
