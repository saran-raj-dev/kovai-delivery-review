# Charge-aware dispatch from clinic bases

This branch adds a separate delivery experiment. It does not alter the stock
order or fleet CSVs, simulator, agent or mission runner. No new aircraft,
ground transport, battery swaps, roadside charging pads or parcel relays.
All coordinates are hypothetical grid sites, not named or approved facilities.

```sh
python demo_clinic_bases.py
python demo_clinic_bases.py --seed 7 --format json
python demo_clinic_bases.py --battery 65 --bays 1
python -m unittest discover -v
```

## How it works

1. Run the guarded stock dispatcher up to storm onset; lock the same 35
   outstanding medical order IDs for seed 42. The denominator includes any
   loaded parcels. Only unpicked orders are eligible for clinic dispatch.
2. Before comparing cases, assign inventory to one clinic per order and stage
   named stock aircraft that had no hub pickups before onset. Have the stock
   simulator rerun without the pre-positioned aircraft to confirm the same
   medical cohort. Test whether the aircraft can reach its new base in clear
   conditions with a reserve. Pre-positioning lead time and SKU availability
   remain assumptions, not observed results.
3. At the clinic, compare weight, round-trip range, charger availability and
   delivery ETA. The default scenario starts batteries at 65%, charges at the
   stock 10 points per tick and allows one charger and one departure lane per
   clinic. A flight must have 80% battery or its full round-trip requirement
   plus the landing reserve, whichever is higher. No route may exceed 100%.
4. Replay each charge-aware trip with the stock distance/drain calculation
   and return it to its clinic by the end of the 51 ticks. Freeze inventory
   and aircraft assignments across stress and closure runs. A closed site
   contributes no parcels or aircraft to another site. Do not count clinic
   staging as delivery.

The separate replay deliberately does not count continuing stock airborne
missions. It measures new clinic sorties alongside the stock result instead
of running a joined whole-city simulation. Stress uses 80% of the default
storm movement speed, 10% higher storm battery drain and a 15% landing reserve
instead of 10%. These are grid assumptions, not permission to fly in real
adverse weather.

## Results

| Seed | Stock | Two sites, default / stress / worst closure | Four sites, default / stress / worst closure |
|---:|---:|---:|---:|
| 42 | 0/35 | 15 / 6 / 1 of 35 | 19 / 18 / 12 of 35 |
| 7 | 1/36 | 15 / 6 / 1 of 36 | 19 / 18 / 12 of 36 |
| 123 | 0/37 | 15 / 6 / 1 of 37 | 19 / 18 / 12 of 37 |

Here “worst closure” combines stress with the loss of one clinic and takes
the lowest result after closing each site in turn. At seed 42 the four-clinic
default run returned all dispatched aircraft by elapsed tick 24. It is a
conditional pass on the unchanged cohort, not a stock single-hub pass.

## Cost and rollout

Use two partner sites for a low-commitment pilot, and validate four if the
target must hold through reduced speed or a closure. Ask for site fees,
setup, charger capacity, restocking, storage, inventory expiry and readiness
costs. Divide the incremental cost by additional on-time deliveries. The
model has no real site or inventory prices and does not claim rupee savings.
Confirm stocked medicines, operating approvals, site readiness and real
weather limits before a live pilot.
