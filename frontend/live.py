"""A live, stateful session. Weather changes before the dispatcher decides."""
from collections import defaultdict
from contextlib import redirect_stdout
from io import StringIO
from math import ceil
from secrets import token_urlsafe
from time import monotonic

from run_mission import load_fleet, load_orders
from src.simulation.kovai_engine import KovaiSim
from .replay import DATA, HUB, POLICIES, manifest

STORM_TICKS = 51
MAX_TICKS = 1000


class LiveMission:
    def __init__(self, policy="guarded", *, fleet=None, orders=None, agent=None):
        self.case = policy
        fleet = load_fleet(DATA / "fleet.csv") if fleet is None else fleet
        orders = load_orders(DATA / "orders.csv") if orders is None else orders
        self.sim = KovaiSim(fleet_config=fleet)
        self.agent = POLICIES[policy]() if agent is None else agent
        self.orders = manifest(orders)
        self.medical = {o["id"] for o in self.orders if o["medical"]}
        self.arrivals = defaultdict(list)
        for order in orders:
            self.arrivals[order["tick"]].append(order)
        self.storm_start = None
        self.storm_end = None
        self.cohort = set()
        self.storm_deliveries = set()
        self.complete = {}
        self.actions = {}
        self.decision_weather = None
        self.last_used = monotonic()
        self.closed = False

    @property
    def tick(self):
        return self.sim.time_step

    @property
    def finished(self):
        return self.tick >= MAX_TICKS or (
            len(self.complete) == len(self.orders)
            and all(d.position == HUB or d.status == "CRASHED" for d in self.sim.drones.values())
        )

    def close(self):
        if not self.closed:
            self.closed = True
            close = getattr(self.agent, "close", None)
            if close:
                close()

    def trigger_storm(self):
        if self.storm_start is not None or self.finished:
            return self.snapshot()
        self.storm_start = self.tick
        self.storm_end = self.tick + STORM_TICKS
        self.cohort = {o["id"] for o in self.sim.orders if o["status"] != "DELIVERED" and o["id"] in self.medical}
        self.sim.weather = "STORMY"
        return self.snapshot([{"type": "storm", "tick": self.tick}])

    def advance(self):
        if self.finished:
            return self.snapshot()
        running_in_storm = self.storm_start is not None and self.tick < self.storm_end
        old_weather = self.sim.weather
        weather = "STORMY" if running_in_storm else "CLEAR"
        # The stock engine normally applies its override after executing actions.
        # Set weather before both the decision and engine step for a live intervention.
        self.sim.weather = weather
        for o in self.arrivals[self.tick]:
            self.sim.inject_order(o["id"], o["text"], o["mass"], o["dest"])
        old_drones = {i: (d.position, d.status) for i, d in self.sim.drones.items()}
        old_count = len(self.sim.completed_orders)
        with redirect_stdout(StringIO()):
            self.actions = self.agent.decide(self.sim.get_state()) or {}
            self.decision_weather = weather
            self.sim.step(self.actions, weather_override=weather)
        events = []
        if old_weather == "STORMY" and weather == "CLEAR":
            events.append({"type": "clear", "tick": self.tick})
        for order in self.sim.completed_orders[old_count:]:
            order_id = order["id"]
            self.complete[order_id] = self.tick
            if running_in_storm and order_id in self.cohort:
                self.storm_deliveries.add(order_id)
            events.append({"type": "delivered", "tick": self.tick, "order": order_id,
                           "drone": order.get("drone")})
        for name, d in self.sim.drones.items():
            pos, state = old_drones[name]
            if d.status == "CRASHED" and state != "CRASHED":
                kind = "crashed"
            elif pos != HUB and d.position == HUB:
                kind = "returned"
            elif pos == HUB and d.position != HUB:
                kind = "launched"
            else:
                continue
            events.append({"type": kind, "tick": self.tick, "drone": name})
        if self.finished:
            self.close()
        return self.snapshot(events)

    def snapshot(self, events=(), *, initial=False):
        drones = self.sim.drones
        dispatcher = getattr(getattr(self.agent, "controller", None), "dispatcher", None)
        reasons = (getattr(dispatcher, "defer_reasons", {})
                   if self.decision_weather == self.sim.weather else {})
        result = {
            "case": self.case, "tick": self.tick, "weather": self.sim.weather,
            "storm_started": self.storm_start is not None,
            "storm_remaining": max(0, self.storm_end - self.tick) if self.storm_end is not None else 0,
            "delivered": len(self.complete), "total": len(self.orders),
            "medical_in_storm": len(self.storm_deliveries), "medical_cohort": len(self.cohort),
            "medical_target": ceil(.3 * len(self.cohort)),
            "away": sum(d.status != "CRASHED" and d.position != HUB for d in drones.values()),
            "crashes": sum(d.status == "CRASHED" for d in drones.values()),
            "pending": sum(o["status"] == "PENDING" for o in self.sim.orders),
            "weather_hold": sum(o["status"] == "PENDING" and reasons.get(str(o["id"])) == "needs_better_weather"
                                for o in self.sim.orders),
            "arrived": len(self.sim.orders),
            "finished": self.finished,
            "drones": {i: (d.position, round(d.battery, 1), d.status,
                           round(d.current_load, 2), self.actions.get(i, {}).get("action"))
                       for i, d in drones.items()},
            "events": list(events),
        }
        if initial:
            result["orders"] = self.orders
            result["bases"] = [{"name": "Main hub", "pos": HUB}]
        return result


class Sessions:
    """Bound idle sessions; closing one also closes its MCP subprocess."""
    def __init__(self, limit=4, ttl=300):
        self.limit = limit
        self.ttl = ttl
        self.missions = {}

    def prune(self):
        now = monotonic()
        for key in list(self.missions):
            if now - self.missions[key].last_used > self.ttl:
                self.remove(key)

    def start(self, case, previous=None):
        self.prune()
        self.remove(previous)
        if len(self.missions) >= self.limit:
            raise ValueError("Too many open missions. Close another demo tab and try again.")
        key = token_urlsafe(18)
        self.missions[key] = LiveMission(case)
        return key, self.missions[key]

    def get(self, key):
        self.prune()
        mission = self.missions.get(key)
        if mission:
            mission.last_used = monotonic()
        return mission

    def remove(self, key):
        if (mission := self.missions.pop(key, None)) is not None:
            mission.close()

    def close(self):
        for key in list(self.missions):
            self.remove(key)
