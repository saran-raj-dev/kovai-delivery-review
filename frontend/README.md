# KovaiDelivery mission replay

Run from the repository root. Use Python 3.11+ and Node.js/npm. No Docker, API key, or cloud deployment.

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
npm ci --prefix frontend
.venv/bin/python -m frontend.serve
```

Open **http://localhost:8765** for the live demo. Press **Start**, then **Simulate storm** at any time. It changes weather on that same mission before the next dispatch decision, and the same engine applies storm speed and battery rules. The storm lasts 51 simulated ticks and then clears. Restart begins a fresh run. The default live policy is Guarded; use `/?case=original` or `/?case=batched` for the other stock policies. No preselected storm start or random weather is used in this mode. The medical denominator is the unfinished medical orders already received when you click; it is not the fixed replay benchmark.

Every branch keeps its existing runner. The viewer automatically uses this checkout's dispatcher. Fixed experiments such as clinics, couriers, charging plans, reserve aircraft and range sensitivity open directly to their own replay instead of offering a live storm switch they don't support. These scenarios are labeled with their assumptions. Historical branches show the dispatcher available at that point in development.

For the detailed comparison, open **http://localhost:8765/replay**. Select a dispatch case and press **Play**, drag the timeline to any tick, or use the storm, first delivery, first return, and first crash buttons. Follow a drone to move the camera with it. Click a marker to inspect it; click an event to revisit its tick. Drag to orbit, scroll to zoom, right-drag to pan. WebGL is needed for the map, but the controls and readouts also work without it.

## Suggested demo

1. **Genorai · starter** shows actual engine crashes (seed 42: 84/200 delivered, 16 crashes, 79 surviving drones away).
2. **Guarded · stock** keeps the same inputs (34/200, no crashes, every drone home, 0/35 storm medical).
3. **Four clinic bases** shows the modeled operating change (19/35 of the fixed storm medical cohort, 11 needed). **Four clinics · severe + outage** shows the worst modeled single clinic closure (12/35). These are clinic sorties only, not improved scores for the unmodified simulator.

The stock cases use actual engine states and events. The clinic experiment emits flight milestones rather than engine positions. Its map interpolates positions and intermediate battery values; drop/return times and landing charge are model outputs. Terrain is a simulation grid, not real Coimbatore geography. The live counters follow the scrubbed tick. The result card always shows the selected run's final numbers. Each stock policy has its own storm-onset cohort; don't compare those denominators as if all policies had the exact same outstanding orders.

## Connect a different simulator

The browser does not compute a route or guess whether a delivery succeeded. It asks for a list of cases and consumes a versioned replay:

- `GET /api/cases`: list of `{id, label, scope}` objects.
- `GET /api/replay?case=guarded&seed=42`: version 1 JSON described below.
- If you don't want to serve those endpoints, export the same JSON and use **Import replay**. You can export the bundled cases with `curl 'http://localhost:8765/api/replay?case=guarded&seed=42' > replay.json`.

Register a new backend in `frontend/replay.py` or implement these two endpoints in another server serving the UI. Stat counters, markers, weather, timing and available cases come from the backend, not a list baked into the browser. Existing stock engine/CLI files are not changed. The original dispatcher is a byte-for-byte copy from the Apache-2.0 challenge; other bundled policies are the separate dispatcher and clinic experiments brought into the viewer so one checkout demos all of them.

### Version 1 replay

| Field | Format |
|---|---|
| `version, case, seed` | Schema version (1), case ID, simulation seed |
| `orders` | Objects with `id, label, medical, mass, pos: [x,y], request` |
| `bases` | Objects with `name, pos: [x,y]` and optional `closed, inventory, drones` (array of home drone IDs) |
| `frames` | Consecutive integer ticks, with initial state typically at -1. Each frame has `tick, weather, drones, events`. |
| `drones` in each frame | Object keyed by drone ID. Value is `[[x,y], batteryPercent, status, payloadKg, actionOrNull]`. Send all drones in the first frame; subsequent frames may omit unchanged entries. |
| `events` in each frame | Objects with `type` (`delivered`, `crashed`, or `returned`), `drone, pos, order` (order ID or null). |
| `window, cohort` | Inclusive storm window `[start,end]` and the IDs pending at onset. |
| `summary` | `delivered, total, medical, crashes, away, storm_delivered, target` |
| `trajectory` | Short explanation of what is recorded versus interpolated |

The Python server binds to loopback only. Keep it local for the private review.

The diorama is illustrative: low-poly streets, roofs, pads, rotors, visual altitude, parcels, crash descent and smoke are display layers. Positions, battery, events, order counts and recorded results still come from the replay. Spotlight buttons replay a few ticks before and after verified events, and First crash is disabled in a case without crashes.
