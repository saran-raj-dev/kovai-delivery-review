# KovaiDelivery | Guarded dispatch

Private review draft for Saran Raj. A civilian delivery simulation, not software for controlling real aircraft.

The rule at the center of this implementation: **don't dispatch a drone unless it can complete the outbound leg and has enough battery to return in a storm.** I/O, matching and simulation are kept separate so a bad decision can be traced to the input, proposed plan, or safety check.

## Run it

Python 3.11+ on macOS or Linux. Tested on Python 3.12. No hosted model, credentials or API key.

```sh
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m unittest discover -v
python run_mission.py
python run_mission.py --fleet data/sample/fleet_sample.csv --orders data/sample/orders_sample.csv
python run_mission.py --seed 7 --storm-start 40 --storm-end 90
```

The runner emits JSON. Read [architecture and evidence](docs/architecture.md) for the tradeoffs and benchmark. The [original brief](docs/upstream-brief.md) is kept for reference.

## Data flow

```text
Simulator snapshot -> Dispatcher -> Order Analyst -> Resource Allocator
                          |                              |
                          +-------- proposal ------------+
                          |
                          +-> Safety Auditor -> MCP plan inspection
                          |
                          +-> approved action -> unchanged simulator
```

- **Order Analyst:** parses the original priority tag; has a small keyword fallback for untagged text. The CSV's weight and destination stay authoritative.
- **Resource Allocator:** considers medical jobs first, then urgency and age; chooses the lowest estimated battery cost among currently eligible drones. It reports why an order was deferred.
- **Dispatcher:** keeps each carried order assigned, explicitly moves returning drones on every tick, and can hold and charge at the hub before resuming a loaded mission.
- **Safety Auditor:** checks new assignments through the official MCP Python SDK's stdio server and independently checks each outbound move against the return reserve. If MCP is unavailable, the same deterministic rule runs locally and the report shows the fallback. A functioning MCP tool can still veto an assignment.

The agent handoffs use correlated **JSON-RPC 2.0** requests and responses in one process, matching the brief's handoff pattern. This is not a claim of full networked A2A interoperability. MCP is real stdio and is tested with the official SDK client. The original simulator engine and input files are unmodified.

## Result and limit

The full run delivered **34/200** with **zero crashes** and **all drones at the hub** across the seven tested runs. On the default seed, the starter delivered **84/200**, crashed **16**, and left **79** other drones away from base. Those are different outcomes: a package arriving is not the same as a flight returning safely.

The solution **does not meet the 30% storm medical target** against the whole outstanding cohort. On the default seed, **0/35** of that cohort finished during the forced storm; none was eligible for a new full storm round trip from the hub. That hub eligibility figure doesn't rule out an already-airborne delivery; the report lists actual completions separately. The tested policy is a feasible heuristic, not a proof of globally maximum throughput.

Based on Genorai's Apache-2.0 [KovaiDelivery starter](https://github.com/genorai-tech/kovai-delivery-hackathon/tree/8c0859c). See [LICENSE](LICENSE).
