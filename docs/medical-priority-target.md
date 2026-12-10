# Medical-first storm rule, with an explicit 30% target

This branch starts from `dev`. It does not change the air-only throughput
experiment, the stock data, the simulator or the existing mission runner.
The comparison is air-only, with the stock fleet and with optional hypothetical
reserve aircraft shown separately.

```sh
python demo_medical_priority.py
python demo_medical_priority.py --seed 123 --format json
python -m unittest discover -v
```

## Rules

1. At the first forced-storm movement tick (101 in the stock scenario), record
   the set of medical orders already arrived and not yet delivered, including
   those already on aircraft. The target is 30% of this fixed set, rounded up
   to a whole order: 35 pending means 11 must be delivered.
2. During the forced window, only those medical orders may be picked up. Keep
   the existing cargo and return-battery checks. If a drone is carrying a
   routine parcel, recall it to the hub and hold the parcel for later. An
   empty drone away from the hub follows the existing safe return path.
3. Track actual delivered order IDs, not proposed trips. Once the target is
   reached, close new storm pickups; already-approved medical work can finish
   safely. The target is a minimum, not a reason to turn a safe, loaded
   medical aircraft away from its destination.
4. Resume ordinary work after the measured storm window. Test the routine
   recalls and the medical service result separately. This demo does not
   model a live weather alert outside the configured forced window.

The optional four long-range reserve aircraft are activated only at onset and
have first refusal over the same fixed medical cohort. Before onset, the fleet
and decisions are identical in both runs. There are no ground carriers or
simulator changes. This is a fleet assumption, not a stock-only solution.

## Default verification

Stock fleet with the medical rule: **0/35**, target not met.
With four reserve aircraft: **12/35 (34.3%)**, target first reached at tick
**140**. In both runs, three routine aircraft were recalled, no routine parcel
was delivered during the window, all recalled routine aircraft were at the
hub by the cutoff, and zero drones crashed. All drones were home at run end.

| Seed | Stock | Four reserves | Tick target reached | Routine aircraft recalled |
|---|---:|---:|---:|---:|
| 42 | 0/35 | 12/35 | 140 | 3 |
| 7 | 1/36 | 13/36 | 136 | 5 |
| 123 | 0/37 | 12/37 | 141 | 3 |
| 1 | 0/35 | 12/35 | 140 | 2 |
| 99 | 0/35 | 12/35 | 140 | 3 |

In each of these ten runs, no routine aircraft still carrying a deferred parcel
was away at storm close; all drones ended the run safely at the hub.
