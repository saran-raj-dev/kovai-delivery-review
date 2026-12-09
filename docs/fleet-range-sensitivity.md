# Fleet range sensitivity (not a stock solution)

**Question:** If 30% of medical orders still pending at storm onset is a hard
service requirement, what happens if the fleet can go farther on one charge?

This experiment changes only an **explicitly hypothetical** in-memory fleet
setting: battery drain per grid unit, speed, or both. The bundled CSVs, weather
draws, orders, simulation engine, and dispatcher policy are unchanged.
A drain factor of 0.375 is 62.5% less drain per grid unit, not a change to the reserve.
There is no delay rule to alter the set of orders remaining at storm onset.

```sh
python -m experiments.fleet_range --discharge .6 --discharge .4 --discharge .375 --discharge .35 --discharge .3 --discharge .25 --discharge .2
python -m experiments.fleet_range --speed 2
python -m experiments.fleet_range --seed 7 --seed 123 --discharge .3 --discharge .2
python -m experiments.fleet_range --storm-start 40 --storm-end 90 --seed 42 --seed 7 --discharge .3 --discharge .2
```

Each command runs a stock fleet comparison on the same seed. Combined
`--discharge` and `--speed` flags also run their Cartesian product.
The default report still uses the existing JSON schema; only the experiment
requests the order IDs needed for fixed-cohort comparisons.

## Default storm override, steps 100–150 (affects movement at 101–151)

| Seed | Drain factor | Speed factor | Pending medical completed during storm | Of that run's fixed stock cohort: during storm / served before storm / total | All deliveries | Pass own cohort? |
|---:|---:|---:|---:|---:|---:|:---|
| 42 | 1 | 1 | 0/35 | 0 / 0 / 35 | 34/200 | No |
| 42 | 1 | 2 | 0/35 | 0 / 0 / 35 | 34/200 | No |
| 42 | 0.6 | 1 | 1/25 | 1 / 10 / 35 | 96/200 | No |
| 42 | 0.4 | 1 | 3/14 | 3 / 21 / 35 | 163/200 | No |
| 42 | 0.375 | 1 | 4/13 | 4 / 22 / 35 | 170/200 | Yes |
| 42 | 0.35 | 1 | 2/13 | 2 / 22 / 35 | 175/200 | No |
| 42 | 0.3 | 1 | 3/10 | 3 / 25 / 35 | 183/200 | Yes |
| 42 | 0.25 | 1 | 1/7 | 1 / 28 / 35 | 198/200 | No |
| 42 | 0.2 | 1 | 3/7 | 3 / 28 / 35 | 200/200 | Yes |
| 7 | 1 | 1 | 1/36 | 1 / 0 / 36 | 34/200 | No |
| 7 | 0.3 | 1 | 5/12 | 5 / 24 / 36 | 183/200 | Yes |
| 7 | 0.2 | 1 | 5/9 | 5 / 27 / 36 | 200/200 | Yes |
| 123 | 1 | 1 | 0/37 | 0 / 0 / 37 | 34/200 | No |
| 123 | 0.3 | 1 | 2/8 | 2 / 29 / 37 | 183/200 | No |
| 123 | 0.2 | 1 | 2/5 | 2 / 32 / 37 | 200/200 | Yes |

All listed runs finished with zero crashes and no drones away from base. The
0.375× factor is the highest tested unchanged-speed factor to pass the default
seed's own-cohort metric, **not** a minimum guaranteed hardware requirement.
The 0.2× factor passes that metric on all three stock-window seeds tested. The
fraction is not monotonic with range: more deliveries before the storm and
different job assignments can change both the numerator and denominator.

## Earlier storm override, steps 40–90 (movement at 41–91)

| Seed | Drain factor | Pending medical completed during storm | Fixed stock cohort completed during storm | All deliveries |
|---:|---:|---:|---:|---:|
| 42 | 1 | 0/20 | 0/20 | 34/200 |
| 42 | 0.3 | 8/11 | 8/20 | 183/200 |
| 42 | 0.2 | 9/11 | 9/20 | 200/200 |
| 7 | 1 | 1/20 | 1/20 | 34/200 |
| 7 | 0.3 | 6/11 | 6/20 | 183/200 |
| 7 | 0.2 | 10/11 | 10/20 | 200/200 |

## Decision

This is a way to negotiate requirements, not a candidate to merge as the
stock fleet solution. At the default window, no tested fleet upgrade met 30%
when **both** the reference stock cohort and in-window constraint were fixed.
Many orders in that stock cohort were served earlier, which is beneficial but
does not count as an in-window delivery. For example, the 0.375× run delivered
26 of the original 35 by storm end, but only 4 of those 35 during the storm.
Faster drones alone did not change the default result: speed changes how fast
a drone covers distance, while the simulator's drain is charged per distance.
A grading decision must distinguish the three metrics: own pending cohort
served during the storm, fixed cohort served during the storm, and fixed cohort
served by storm end. Keep the stock run as the answer if changing fleet
capabilities is out of scope.
