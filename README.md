# KovaiDelivery | Guarded dispatch

Private review draft for Saran Raj. A civilian delivery simulation, not software for controlling real aircraft.

The rule at the center of this implementation: **don't dispatch a drone unless it can complete the outbound leg and has enough battery to return in a storm.** I/O, matching and simulation are kept separate so a bad decision can be traced to the input, proposed plan, or safety check.

## Run it

Start in the repository folder with Python 3.11 or newer on macOS or Linux (tested on Python 3.12). No account, hosted model, or API key is needed.

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python run_mission.py --sample --format text
```

The five-order demo should say **Delivered: 2/5**, with **0 crashes** and **0 drones away from hub**. An undelivered order is not necessarily a bug: the dispatcher skips trips it cannot safely complete with the available fleet. “Local fallback” means the simulator checked the same safety rule locally because the MCP tool was unavailable.

```sh
python run_mission.py --format text                     # Full stock scenario
python run_mission.py > report.json                     # Same run, full machine-readable details
python run_mission.py --seed 7 --storm-start 40 --storm-end 90
python -m unittest discover -v
```

For your own inputs, use `--fleet path/to/fleet.csv --orders path/to/orders.csv` and follow the headers in the [sample data](data/sample). Don't combine custom files with `--sample`. With no flags the runner still emits JSON.

**New to the code?** Start at [the runner](run_mission.py), which loads orders and advances the simulation one tick at a time. Then follow [the agent](src/agent/my_agent.py) to the [order matching and dispatch rules](src/logistics/agents.py). See [architecture and evidence](docs/architecture.md) for the benchmark and [the original brief](docs/upstream-brief.md) for requirements.

On this experiment branch, see the [air-only medical reserve demo](docs/air-only-medical-reserve.md). Run `python demo_air_only.py` to compare the original fleet with hypothetical reserve aircraft; no ground carriers are used.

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
