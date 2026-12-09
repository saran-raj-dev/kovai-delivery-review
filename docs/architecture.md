# Architecture and evidence

## Decisions to review

1. **Trust structured inputs.** All 200 original descriptions already contain a priority tag; mass and coordinates are structured. A hosted model would not improve ground truth for these inputs. The fallback is intentionally small and isn't a medical-intent model. If untagged intake becomes material, compare typed model extraction against labeled examples, route uncertainty to review, and retain deterministic safety.
2. **Optimize after feasibility.** Score only assignments that pass payload and energy constraints. Favor the protected medical/urgent queue first, then the lowest estimated battery cost. This is priority-first greedy matching, not a global optimizer. A next experiment is min-cost matching on the *same feasible edges*, measured on medical completion and safe returns, not just aggregate deliveries.
3. **Keep the safety guard local.** New proposals pass the shared rule locally first and use MCP inspection while it is available. If MCP fails, the controller uses the validated local decision and retries MCP after 30 simulation ticks. An explicit rejection from a working MCP tool is not overridden. The report records which path audited each proposal. The dispatcher checks each outbound movement locally. This avoids MCP as a dispatch dependency; the simulator and controller are still single processes, not a failover cluster. The model reserves one battery point because observed battery is rounded. Returning aircraft already inside the invariant can continue toward the hub under the simulator's worst drain. The tests do not claim a recovery guarantee for arbitrary externally injected low-battery states.
4. **Keep the engine authoritative.** The engine has no unload or requeue action, so a loaded return preserves the assignment. The runner applies storm overrides after that tick's actions; measured delivery windows use the ticks when moves actually see the forced weather. The engine checks payload capacity but doesn't apply the brief's payload-dependent battery penalty. We match the engine rather than inventing physics.

Energy estimate, in simulator battery points:

```text
required = outbound distance × discharge × current weather multiplier
         + distance from destination to hub × discharge × 2.0
         + 1.0 reserve
```

For an outbound move, reserve the worst-weather return from the next position. If the check fails away from base, return instead of taking that step. This avoids seeing a new storm observation and betting on a forecast to get home.

## Scope and protocol boundaries

- `src/agent/my_agent.py`: simulator adapter. `src/logistics/agents.py`: four bounded responsibilities. `energy.py`: one source of truth for the engine math. `a2a.py`: in-process JSON-RPC with separate requests and responses and a bounded recent trace. `mcp_server.py`: stateless distance/energy/inspection tools; each inspection uses the relevant current snapshot fields, not a second source of truth.
- A2A network discovery, external Agent Cards, and remote task lifecycle are not implemented. JSON-RPC handoffs are the explicit pattern in this take-home; the trace is for local diagnostics.
- Python/Pydantic validate tool inputs; no LLM framework is required for deterministic behavior. PydanticAI was a recommendation, not used here.
- No production routing, geographic mapping, authentication, or aircraft hardware integration.

## Verified full-data runs

34 total deliveries, 8 medical deliveries overall, zero crashes, and zero drones away from the hub in each case. “Storm medical” counts only orders outstanding when the forced storm became active for actions; later arrivals are measured separately.

| Seed | Forced override ticks | Diversions | Storm medical |
|---:|:---|---:|---:|
| 42 | 100–150 | 3 | 0/35 |
| 7 | 100–150 | 1 | 1/36 |
| 123 | 100–150 | 23 | 0/37 |
| 1 | 100–150 | 2 | 0/35 |
| 99 | 100–150 | 1 | 0/35 |
| 42 | 40–90 | 7 | 0/20 |
| 7 | 40–90 | 2 | 1/20 |

Default seed: 645.27 grid units and 2,045.83 summed drone battery points, versus starter 1,704.48 and 6,559.27. The starter used different safety rules, so compare on completed delivery plus recovery, not the distance-to-battery ratio alone. The default sample delivers 2/5 and returns every drone. Two sample orders are out of clear-weather round-trip range even at full charge; a third is rejected by the storm-return reserve.

## Review before sharing

Read the MCP client and the loaded-return transitions, reproduce the default and one early-storm run, and decide whether to keep the strict reserve or ask about the intended denominator. Do not submit the draft without personal review. No Genorai or Nectar customer data, source code from another project, or secret is included; inputs are the public starter fixtures.
