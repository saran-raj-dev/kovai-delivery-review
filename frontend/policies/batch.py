"""Optional two-medical-parcel dispatch for the unchanged delivery simulator."""
from dataclasses import dataclass
from math import dist

from src.agent.my_agent import KovaiAgent
from src.logistics.agents import action, priority
from src.logistics.energy import HUB, RESERVE, WORST, move_permitted, multiplier


def route_required(stops, discharge, weather):
    """Current-weather distance between stops, plus a worst-weather trip home."""
    points = [HUB, *(tuple(order["destination"]) for order in stops)]
    outbound = sum(dist(a, b) for a, b in zip(points, points[1:]))
    return discharge * (outbound * multiplier(weather) + dist(points[-1], HUB) * WORST) + RESERVE


@dataclass
class Batch:
    waiting: list
    loaded: list
    pickup: dict | None = None
    drop: list | None = None
    returning: bool = False

    def reserved(self):
        return {o["id"] for o in [*self.waiting, *self.loaded, *([self.pickup] if self.pickup else [])]}

    def step(self, drone, pending, weather):
        if self.pickup is not None:
            if self.pickup["id"] not in pending:
                self.loaded.append(self.pickup)
            self.pickup = None
        if self.drop is not None:
            expected_load = sum(o["mass"] for o in self.loaded if o not in self.drop)
            if abs(drone["load"] - expected_load) < 1e-6:
                self.loaded = [o for o in self.loaded if o not in self.drop]
            self.drop = None
        pos = tuple(drone["pos"])
        if pos == HUB:
            self.returning = False
            while self.waiting:
                order = self.waiting.pop(0)
                if order["id"] in pending and drone["load"] + order["mass"] <= drone["capacity"] and (
                    route_required([*self.loaded, order], drone["discharge"], weather) <= drone["bat"]
                ):
                    self.pickup = order
                    return action("PICKUP", order_id=order["id"]), False
            if not self.loaded:
                return None, True
        elif self.returning or not self.loaded:
            return action("MOVE", target=HUB), False

        dest = tuple(self.loaded[0]["destination"])
        if dist(pos, dest) < .1:
            self.drop = [o for o in self.loaded if dist(pos, o["destination"]) < .1]
            return action("DELIVER"), False
        if pos == HUB and route_required(self.loaded, drone["discharge"], weather) > drone["bat"]:
            # If the whole remaining route became unsafe, serve its first stop
            # when safe. Subsequent steps still preserve a safe return.
            if route_required(self.loaded[:1], drone["discharge"], weather) > drone["bat"]:
                return (action("CHARGE") if drone["bat"] < 100 else None), False
        if move_permitted(drone, dest, weather):
            return action("MOVE", target=dest), False
        self.returning = True
        return (action("MOVE", target=HUB) if pos != HUB else
                action("CHARGE") if drone["bat"] < 100 else None), False


class BatchDispatcher:
    """Takes a safe, shorter paired route if there is one; otherwise uses guarded dispatch."""

    def __init__(self, tools=None):
        self.base = KovaiAgent(tools)
        self.controller = self.base.controller  # exposes the existing report diagnostics
        self.active = {}
        self.pairs_started = 0

    def close(self):
        self.base.close()

    def decide(self, state):
        fleet, weather = state["drones"], state["weather"]
        pending = {o["id"]: o for o in state["pending_orders"]}
        actions = {}
        for name, batch in list(self.active.items()):
            if fleet[name]["status"] == "CRASHED":
                del self.active[name]
                continue
            result, finished = batch.step(fleet[name], pending, weather)
            if finished:
                del self.active[name]
            elif result:
                actions[name] = result

        reserved = set().union(*(b.reserved() for b in self.active.values()))
        medical = [o for oid, o in pending.items() if oid not in reserved and priority(o["text"]) == "medical"]
        if len(medical) >= 2:
            idle = {name: d for name, d in fleet.items() if name not in self.active and
                    d["status"] != "CRASHED" and tuple(d["pos"]) == HUB and not d["load"]}
            # This bounded demo searches the first 12 medical orders that have
            # at least one currently eligible single-trip drone.
            charged = {}
            for drone in idle.values():
                profile = drone["capacity"], drone["discharge"]
                charged[profile] = max(charged.get(profile, 0), drone["bat"])
            ready = []
            for order in medical:
                distance = dist(HUB, order["destination"])
                cost_per_discharge = distance * (multiplier(weather) + WORST)
                if any(order["mass"] <= capacity and cost_per_discharge * discharge + RESERVE <= battery
                       for (capacity, discharge), battery in charged.items()):
                    ready.append(order)
                    if len(ready) == 12:
                        break
            if len(ready) >= 2:
                first = ready[0]
                # Keep older eligible medical work first; the second stop may
                # vary but may not postpone the first drop by more than loading.
                options = []
                a = first
                for b in ready[1:]:
                    for name, d in idle.items():
                        if a["mass"] + b["mass"] > d["capacity"]:
                            continue
                        paired = route_required([a, b], d["discharge"], weather)
                        separate = sum(route_required([o], d["discharge"], weather) - RESERVE for o in [a, b])
                        savings = separate - (paired - RESERVE)
                        if paired <= d["bat"] and savings > 0:
                            options.append((-savings, paired, a["id"], b["id"], name, a, b))
                if options:
                    _, _, _, _, name, a, b = min(options, key=lambda x: x[:5])
                    verdicts = [self.controller.bus.call(
                        "dispatcher", "auditor", "inspect_plan", drone_id=name, order=o,
                        drone=fleet[name], weather=weather, tick=state["time"]) for o in (a, b)]
                    for verdict in verdicts:
                        self.controller.dispatcher.audit_sources[verdict["source"]] += 1
                    if all(v["approved"] for v in verdicts):
                        self.active[name] = Batch([b], [], pickup=a)
                        reserved.update((a["id"], b["id"]))
                        actions[name] = action("PICKUP", order_id=a["id"])
                        self.pairs_started += 1

        # Mask only the guarded dispatcher's private view. Keep assigned
        # drones' specs visible for its fleet eligibility cache.
        guarded_state = {**state,
            "drones": {name: {**d, "status": "CRASHED"} if name in self.active else d for name, d in fleet.items()},
            "pending_orders": [o for oid, o in pending.items() if oid not in reserved]}
        return {**self.base.decide(guarded_state), **actions}
