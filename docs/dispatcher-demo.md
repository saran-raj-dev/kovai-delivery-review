# Demo: same simulator, different dispatcher

On `experiment/dispatcher-demo`, install the dependencies in the README and run:

```sh
python demo_dispatch.py                  # Stock fleet, stock orders, seed 42
python demo_dispatch.py --scenario pairing  # Small synthetic batching example
python demo_dispatch.py --dispatcher original
python demo_dispatch.py --dispatcher batched
python demo_dispatch.py --seed 7 --format json
python -m unittest discover -v
```

The comparison reloads identical fleet and order settings with the same weather
seed and override for each dispatcher. No stock engine or data file was changed.
The `original` runner option imports a byte-for-byte copy of Genorai's
[starter dispatcher at 8c0859c](https://github.com/genorai-tech/kovai-delivery-hackathon/blob/8c0859c/src/agent/my_agent.py)
under `reference/genorai_agent.py`, distributed under the same Apache-2.0
license. Its behavior is not patched. Both alternatives are separate; the
ordinary `run_mission.py` command still defaults to guarded one-order dispatch.

## What the new dispatch method changes

- **Original:** first unclaimed parcel that fits, then head to its address.
- **Guarded:** medical priority, capacity and return battery checks, continued
  return moves, charging and a local safety fallback if MCP is unavailable.
- **Batched:** keep guarded dispatch as the default when no good pair exists.
  When two eligible medical orders are nearby, consider carrying both: pick up
  one at a time at the hub, deliver at two addresses and then return.
  Admit at most one new pair per tick, look at up to 12 currently eligible
  medical orders, and preserve their oldest eligible order as the first stop.
  Both existing single-plan audits and the separate combined weight/route
  check must pass. Require positive modeled energy savings versus two
  trips on the same drone. Recheck each move and preserve the return option.
  This is a small heuristic, not a proof of global optimality.

## What to say while showing it

> The simulator hasn't changed. The first dispatcher mostly asks, “Can I lift
> this order?” Ours also asks, “Can I get home safely? Can two medical orders
> share one trip?” That changes the decision, not the rules of the world.

On seed 42 stock, original delivered **84/200** with **16 crashes** and **79
other drones still away**. Guarded and batched both delivered **34/200** with
**0 crashes**, everyone home and **0/35** storm medical. No pair was started in
this run. The original had a different live storm cohort (0/24), because it
completed different orders before onset; its cohort isn't interchangeable with
ours.

In the **separate synthetic pairing example**, one drone serves two nearby
medical addresses. Guarded and batched both delivered **2/2** and returned safely.
Batched used **72** battery points rather than **136** across two single trips
(about **47% less**). Original delivered 1/2 and left its drone away: its battery
figure isn't comparable to a full safe return for both deliveries.

The demo shows what batching can improve when orders are close enough. It does
not claim higher stock throughput, the stock 30% storm target, a real flight
controller or that batching always beats simultaneous separate missions.
