# Charge-aware dispatch at the existing hub

This branch adds a stand-alone planning demo. It does not modify the supplied
engine, built-in aircraft, fleet data, dispatch behavior or storm scoring.
It adds no charging pads, drones or ground transport. The demo plans the
next one or two parcels, not the entire city at once.

```sh
python demo_charge_dispatch.py
python demo_charge_dispatch.py --no-batch
python demo_charge_dispatch.py --full-charge
python demo_charge_dispatch.py --audit-stock
python -m unittest discover -v
```

## How the dispatcher thinks

1. Check weight against carrying capacity. If no drone can lift the parcel,
   report that; charging cannot change payload.
2. Calculate the distance from the hub to each stop and back. Budget battery
   for the outbound weather and a storm return, plus the existing one-point
   safety margin. Reject a trip needing more than a 100% battery.
3. For each feasible drone, calculate charge shortfall and its time to top up.
   The default departure minimum is the larger of 80% and the battery needed
   for the route. `--full-charge` requires 100%. Start charging while orders
   are being prepared; do not depart until both the parcels and battery are
   ready. Then account for pickup, flight and delivery time.
4. Compare one parcel, both stop orders on one aircraft, parallel separate
   trips on two aircraft, and two sequential trips on one aircraft. Serve more
   medical orders before lower priorities, honor each deadline, and prefer
   the earlier last drop for equally good coverage. For equal times, prefer
   more landing battery and then lower energy use. A batch must pass its own
   weight, range and time checks; it is never mandatory.

## Inputs and result

The [fleet example](../data/charge_demo/fleet.csv) has name, payload, speed,
drain, current battery, and charge points per tick. The
[order example](../data/charge_demo/orders.csv) has priority, mass, position,
preparation time and deadline. All rows in this teaching example are made up
to show the decision, not updates to Genorai's stock hardware. The original
engine charges at 10 points per tick at the hub for every drone; per-drone
charging rates here are an explicit planning input for the example. Any
simulator integration must recheck actual battery and weather before executing
rather than treating the plan as a real-time safety guarantee.

In the sample, **QuickCharge at 65%** needs at least one charging tick to
qualify. **NearCharge at 77%** is closer to the threshold but takes three
ticks merely to get to 80%. QuickCharge tops up while parcels are prepared.
It can carry both sample medical orders safely, drops them at ticks **10 and
12**, and returns with **20%**. The best plan with batching disabled makes its
last drop at **13** and uses **152** modeled battery points across both drones
versus **80** on the batch. Separate flights may be faster for other orders.

The stock audit freezes the **35 medical orders unpicked at the seed-42 storm
onset** and gives every stock drone the most favorable departure battery
(100%). It finds **0/35** can start a whole storm round trip and return safely
under the guard. Faster charging at the original hub cannot change that bound.
This audit is not claiming no loaded aircraft could finish from another
starting point, and the teaching sample is not a pass on the stock 30% target.
