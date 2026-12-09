"""Four roles. The simulator hands us observations; only Dispatch emits actions."""
from collections import Counter
from dataclasses import dataclass
from math import dist
import re

from src.logistics.a2a import Bus
from src.logistics.energy import HUB, estimate, inspect_assignment, move_permitted
from src.logistics.mcp_client import Tools

TAGS = {"medical": 0, "urgent": 1, "express": 2, "fragile": 3, "standard": 4}
PREFIX = re.compile(r"^\s*\[([^]]+)\]")
KEYWORDS = re.compile(r"\b(medical|insulin|urgent|express|fragile)\b", re.IGNORECASE)


def priority(text):
    tag = PREFIX.match(text)
    if tag and tag[1].lower() in TAGS:
        return tag[1].lower()
    terms = [m.lower() for m in KEYWORDS.findall(text)]
    return min(("medical" if term == "insulin" else term for term in terms),
               key=TAGS.__getitem__, default="standard")


def action(name, **params):
    return {"action": name, "params": params}


@dataclass
class Mission:
    order: dict
    phase: str = "pickup_requested"


class Analyst:
    def __init__(self):
        self.seen_at = {}

    def queue(self, orders, tick):
        for order in orders:
            self.seen_at.setdefault(order["id"], tick)
        annotated = [{**o, "priority": priority(o["text"])} for o in orders]
        annotated.sort(key=lambda o: (TAGS[o["priority"]], self.seen_at[o["id"]], o["id"]))
        return {"orders": annotated}


class Allocator:
    def __init__(self):
        self.cache = {}

    def propose(self, orders, idle, fleet, weather):
        proposals, reasons = [], {}
        free = set(idle)
        for order in orders:
            key = (order["id"], weather)
            if key not in self.cache:
                options, capable, clear_roundtrip, clear_guarded = [], False, False, False
                for name, drone in fleet.items():
                    if drone["capacity"] < order["mass"]:
                        continue
                    capable = True
                    required = estimate(HUB, order["destination"], drone["discharge"], weather)["required"]
                    clear_roundtrip |= 2 * dist(HUB, order["destination"]) * drone["discharge"] < 100
                    clear_guarded |= estimate(HUB, order["destination"], drone["discharge"], "CLEAR")["required"] <= 100
                    if required <= 100:
                        options.append((required, -drone["speed"], drone["capacity"], name))
                self.cache[key] = (sorted(options), capable, clear_roundtrip, clear_guarded)
            options, capable, clear_roundtrip, clear_guarded = self.cache[key]
            chosen = next((name for required, _, _, name in options
                           if name in free and idle[name]["bat"] >= required), None)
            if chosen is not None:
                free.remove(chosen)
                proposals.append({"drone_id": chosen, "order": order})
            else:
                reasons[str(order["id"])] = (
                    "no_payload_capacity" if not capable else
                    "outside_clear_roundtrip_range" if not clear_roundtrip else
                    "outside_guarded_range" if not clear_guarded else
                    "needs_better_weather" if not options else "waiting_for_drone_or_charge")
        return {"proposals": proposals, "deferred": reasons}


class Auditor:
    def __init__(self, tools):
        self.tools = tools
        self.retry_at = 0

    def inspect(self, order, drone_id, drone, weather, tick):
        args = dict(
            order_id=order["id"], drone_id=drone_id, battery=drone["bat"],
            order_mass=order["mass"], capacity=drone["capacity"],
            position=drone["pos"], destination=order["destination"],
            discharge=drone["discharge"], weather=weather,
        )
        try:
            local = inspect_assignment(**args)
        except (TypeError, ValueError):
            return {"approved": False, "reason": "invalid_telemetry", "source": "local"}
        if not local["approved"]:
            return {**local, "source": "local"}
        if tick < self.retry_at:
            return {**local, "source": "local_fallback"}
        remote = self.tools.inspect_plan(**args)
        if remote["reason"] == "mcp_unavailable":
            self.retry_at = tick + 30
            return {**local, "source": "local_fallback"}
        # Explicit rejection from a functioning verifier still stops dispatch.
        return {**remote, "source": "mcp"}

    @staticmethod
    def continuation(drone, target, weather):
        return {"approved": move_permitted(drone, target, weather)}


class Dispatcher:
    def __init__(self, bus):
        self.bus = bus
        self.active = {}
        self.diversions = 0
        self.defer_reasons = {}
        self.audit_rejections = Counter()
        self.audit_sources = Counter()

    def _safe_move(self, drone, target, weather):
        return self.bus.call("dispatcher", "auditor", "validate_move",
                             drone=drone, target=target, weather=weather)["approved"]

    def _route_active(self, name, mission, drone, weather):
        pos, dest = tuple(drone["pos"]), tuple(mission.order["destination"])
        if mission.phase == "return_loaded" and pos != HUB:
            return action("MOVE", target=HUB)
        if dist(pos, dest) < .1:
            mission.phase = "delivery_requested"
            return action("DELIVER")
        if pos == HUB:
            required = estimate(HUB, dest, drone["discharge"], weather)["required"]
            if drone["bat"] < required:
                mission.phase = "hold_loaded"
                return action("CHARGE") if drone["bat"] < 100 else None
        if self._safe_move(drone, dest, weather):
            mission.phase = "outbound"
            return action("MOVE", target=dest)
        if pos != HUB:
            self.diversions += 1
            mission.phase = "return_loaded"
            return action("MOVE", target=HUB)
        mission.phase = "hold_loaded"
        return action("CHARGE") if drone["bat"] < 100 else None

    def tick(self, state):
        now, weather, fleet = state["time"], state["weather"], state["drones"]
        pending = state["pending_orders"]
        actions, idle = {}, {}
        for name, drone in fleet.items():
            pos = tuple(drone["pos"])
            if drone["status"] == "CRASHED":
                self.active.pop(name, None)
                continue
            mission = self.active.get(name)
            if drone["load"] > 0:
                result = self._route_active(name, mission, drone, weather) if mission else (
                    action("MOVE", target=HUB) if pos != HUB else None)
                if result:
                    actions[name] = result
                continue
            # Reconcile pickup rejection or delivery completion from the next snapshot.
            self.active.pop(name, None)
            if pos != HUB:
                actions[name] = action("MOVE", target=HUB)
            else:
                idle[name] = drone
        queued = self.bus.call("dispatcher", "analyst", "queue", orders=pending, tick=now)
        eligible = queued["orders"]
        weather_deferred = {}
        if weather == "STORMY":
            # Reserve new pickups for medical orders. Existing missions and returns
            # keep following their original safety checks above.
            weather_deferred = {str(o["id"]): "storm_medical_only"
                                for o in eligible if o["priority"] != "medical"}
            eligible = [o for o in eligible if o["priority"] == "medical"]
        alloc = self.bus.call("dispatcher", "allocator", "propose",
                              orders=eligible, idle=idle, fleet=fleet, weather=weather)
        self.defer_reasons = {**weather_deferred, **alloc["deferred"]}
        for proposal in alloc["proposals"]:
            name, order = proposal["drone_id"], proposal["order"]
            verdict = self.bus.call("dispatcher", "auditor", "inspect_plan",
                                    drone_id=name, order=order, drone=idle[name], weather=weather, tick=now)
            self.audit_sources[verdict["source"]] += 1
            if verdict["approved"]:
                self.active[name] = Mission(order)
                actions[name] = action("PICKUP", order_id=order["id"])
            else:
                self.defer_reasons[str(order["id"])] = verdict["reason"]
                self.audit_rejections[verdict["reason"]] += 1
        for name, drone in idle.items():
            if name not in actions and drone["bat"] < 100:
                actions[name] = action("CHARGE")
        return actions


class Controller:
    def __init__(self, tools=None):
        self.bus = Bus()
        self.tools = tools if tools is not None else Tools()
        analyst, allocator, auditor = Analyst(), Allocator(), Auditor(self.tools)
        self.dispatcher = Dispatcher(self.bus)
        self.bus.register("analyst", "queue", analyst.queue)
        self.bus.register("allocator", "propose", allocator.propose)
        self.bus.register("auditor", "inspect_plan", auditor.inspect)
        self.bus.register("auditor", "validate_move", auditor.continuation)

    def tick(self, state):
        return self.dispatcher.tick(state)

    def close(self):
        self.tools.close()
