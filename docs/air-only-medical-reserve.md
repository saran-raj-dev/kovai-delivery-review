# Air-only medical reserve experiment

No ground carriers, parcel handoffs, pre-delivery delays or altered order data.
The stock scenario still reports separately. The passing scenario is an explicit
**fleet change**: add dedicated medical reserve aircraft at the hub when the
forced storm first affects movement. The experimental parameters are simulator
values, not real aircraft specs or guidance for flying in bad weather.

```sh
python demo_air_only.py                               # Five modes, seed 42
python demo_air_only.py --mode range-speed --count 4   # Small passing configuration
python demo_air_only.py --mode range-speed --count 4 --seed 123 --format json
python -m unittest discover -v
```

## What stays fixed

- Same stock fleet, order CSV, simulation engine and weather seed.
- Same drone-only decisions before the storm. At tick 101, capture the medical
  orders arrived and unfinished before enabling any experimental aircraft.
- Same return-reserve logic. Reserve aircraft only accept orders in that
  cohort and only start new jobs during the forced window. The stock fleet can
  still finish in-flight orders. The dispatcher will not allocate the same
  pending parcel to both fleets.
- Record real simulated delivery events during ticks 101–151. No fake
  deliveries or denominator changes. Check crashes and all-home status at
  simulation finish, not necessarily at the storm cutoff.

## Compare changes one at a time

Seed 42, same 35 pending at onset; 11 required. All comparisons below had
zero crashes and all drones home at the run's end.

| Mode | What changes | Storm medical |
|---|---|---:|
| Stock | No reserve aircraft | 0/35 |
| More | Add 12 copies of stock profiles | 0/35 |
| Faster | Add 12 stock-profile aircraft with twice the stock-profile speeds; same drain per distance | 0/35 |
| Range | Add 12 high-endurance reserves; cap speed at stock maximum | 22/35 |
| Range + speed | Add 12 high-endurance reserves with the faster profile | 34/35 |

The default high-endurance profile has a 10 kg cargo limit and 0.5 modeled
battery points per distance unit in calm weather. The range-only case caps
speed at 3 grid units per tick; the faster profile uses 6. The engine still
applies its normal storm effects. A range improvement fixes the energy budget;
speed then helps fit more sorties into the storm window. Faster flight alone
does not change how far a stock aircraft can go on one charge in this model.

## How many reserves?

With the default range + speed profile:

| Seed | 3 reserves | 4 reserves | 6 reserves | 12 reserves |
|---:|---:|---:|---:|---:|
| 42 | 10/35 | **13/35** | 19/35 | 34/35 |
| 7 | 11/36 | **14/36** | 20/36 | 35/36 |
| 123 | 10/37 | **13/37** | 19/37 | 34/37 |
| 1 | 10/35 | **13/35** | 19/35 | 34/35 |
| 99 | 10/35 | **13/35** | 19/35 | 34/35 |

Four was the smallest tested configuration passing all five seeds for this
particular profile and dispatcher. Three passed seed 7 but fell short in the
other four. This is not a proof that four is a global minimum or that the model
passes in untested weather windows. A secondary seed-42 sweep found that six
reserves with stock-maximum speed also narrowly passed (11/35) at 0.8 drain,
but fell short (10/35) at 1.0. There is a count, endurance and time tradeoff.

Aircraft capacity, drain and speed are scenario assumptions. Introducing
real vehicles would require independent weather, availability and safety
validation. The stock drill does not suddenly pass, and the main simulator,
stock runner, guarded dispatcher and input files are all unchanged.

### Highest observed throughput

The seed-42 sweep also found a stronger observed schedule at 12 reserves, speed
6 and drain 0.6 (rather than the default 0.5). It delivered **35/35**, then
36/36, 35/37, 35/35 and 35/35 on seeds 7, 123, 1 and 99. All five had zero
crashes and no drones away at finish. A higher-drain setting doing better on
these inputs is a scheduling effect, not a claim that using more energy
extends range. The dispatcher is not a global optimizer.

```sh
python demo_air_only.py --mode range-speed --count 12 --discharge .6
```
