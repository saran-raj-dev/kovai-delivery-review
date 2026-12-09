# Experiment: reserve storm pickups for medical orders

Inspired by the storm-pause idea described in the [public KovaiDelivery writeup](https://github.com/Naveenkumaar/kovai-delivery-hackathon), but not a copy of its implementation. Rather than pausing all movement, this variant defers only **new non-medical pickups** on ticks whose observed weather is `STORMY`. It does not delay a feasible medical order to move it into the storm window. The same allocator, independent safety check, in-flight reserve checks and returns remain in effect. A deferred ordinary pickup can become eligible again as weather improves.

## Comparison

The table compares unmodified `dev` at the start of the experiment to this branch. Each pair uses identical engine, CSVs, seed, override interval and measurement. All eight runs reached 34 total and 8 medical deliveries, with 0 crashes and 0 drones remaining away from the hub. The early override is a sensitivity scenario, not a replacement score.

| Seed | Forced storm ticks | Medical completed / pending at onset (both) | Battery points used (dev → gate) |
|---|---|---:|---:|
| 42 | 100–150 | 0/35 | 2045.83 → 2043.33 |
| 7 | 100–150 | 1/36 | 2299.66 → 2254.27 |
| 42 | 40–90 | 0/20 | 2561.59 → 2541.86 |
| 7 | 40–90 | 1/20 | 2376.83 → 2344.38 |

The gate reduced total battery use slightly in these runs; it **did not improve storm medical throughput** or reach 30%. With the gate in place, no order in the onset cohort had a feasible new full-charge storm round trip from the hub in these scenarios. Seed 7 still delivered one cohort order, demonstrating why that hub-only feasibility check isn't a general bound on airborne deliveries. The gate can also defer otherwise safe ordinary work in other scenarios, so the lower measured battery use does not make it an automatic upgrade.

Reproduce in either checkout with `python run_mission.py --seed 42 --storm-start 100 --storm-end 150`, substituting the seed and bounds in the table. Run `python -m unittest discover -v` to verify both the baseline behavior and the gate-specific tests.
