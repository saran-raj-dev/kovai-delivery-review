# Stock aircraft with charging stops

**No added aircraft, no changed aircraft specs, and no ground deliveries.**
The modeled addition is charging infrastructure only. The original drone
engine, dispatcher, data and score remain unchanged.

```sh
python demo_charging_pads.py
python demo_charging_pads.py --bays 1
python demo_charging_pads.py --seed 123 --format json
python -m unittest discover -v
```

## Why this option

- **Charge at the original hub first.** Good dispatch practice: require at
  least 80% battery to enter the ready pool and top up to 100% before pickup.
  But once 100% is still too little, waiting longer at that hub can't help.
- **Two parcels per aircraft.** Batching can save overlapping mileage for
  nearby stops, as the separate pairing demo shows. It can't make a parcel
  reachable if the drone can't get there and then reach a safe charging point.
- **Relay.** A parcel handoff needs a new action, which the stock engine doesn't
  provide. A relay could use powered staging stations, but a handoff alone
  cannot create a safe onward leg to an otherwise unreachable address.
- **Charge between legs.** Start with stock drones already at the hub. Fly
  hub → powered pad(s) → drop → powered pad(s) → hub. No parcel is delivered
  by a ground vehicle or handed to a second drone.

## Model and limits

At tick 101, freeze outstanding medical IDs from the actual stock guarded
simulation, including any parcels already loaded. Plan only unassigned parcels
for the charging-pad experiment. Reuse the actual aircraft objects ready at the
hub. The response gives each drone at most one parcel; it never invents route
capacity by changing rated drain, speed or payload.

Eight hypothetical stations sit 6 and 12 grid units from the hub in the four
cardinal directions. They charge at 10 battery points per tick, with a
configurable number of parallel bays. Each launch from a charger starts fully
charged. Every segment to a charger is checked under sustained storm drain,
with at least one battery point left. The delivery stop does not recharge: the
plan has to carry enough charge to get from the last pad to that drop and back
to the pad. Movement uses the original Drone class, including the normal storm
speed and drain. Pickup and drop each consume a tick. The run models queuing
at pads during the actual tick-by-tick replay, not just independent ETAs.

Only new hub sorties are replayed. Other stock flights after onset are outside
this isolated experiment. In seed 7 an existing stock air mission delivered one
medical parcel in the full guarded run; the hub-only row here intentionally
does not count existing airborne missions. The supplied seed-42 stock score
remains 0/35. Pads, charging capacity and all-weather availability are modeled
assumptions, not real-world flight or infrastructure validation.

## Results

| Seed | Hub-only new sorties | Two bays per pad | Required |
|---:|---:|---:|---:|
| 42 | 0/35 | **12/35 (34.3%)** | 11 |
| 7 | 0/36 | **12/36 (33.3%)** | 11 |
| 123 | 0/37 | **12/37 (32.4%)** | 12 |

One bay per pad delivered **8/35** on seed 42: queue time matters.
With two bays, no dispatched aircraft crashed and all eventually returned,
with the last return at tick 195. Returns can extend beyond the delivery
cutoff at tick 151; the replay keeps the storm active even after that cutoff.
Do not call these results a pass inside the stock hub-only operation.
