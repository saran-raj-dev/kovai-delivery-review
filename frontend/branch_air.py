"""Capture the real backend of each air-reserve, medical-target, and pad experiment.

Each experiment keeps its pre-existing decisions and simulation loop. A private
runner copy substitutes an observer in a single invocation; no module globals,
engine code, or dispatch rules are modified.
"""
from importlib import import_module
from types import FunctionType


def _case(id, label, scope):
    return {"id": id, "label": label, "scope": scope}


MODULE_CASES = {
    "demo_air_only": [
        _case("air-stock", "Air only · stock", "The branch's stock comparison, without any added aircraft."),
        *[_case(f"air-{mode}", f"Air reserve · {label}",
                "Four hypothetical reserve aircraft deployed at the forced storm; not the stock fleet.")
          for mode, label in (("more", "more aircraft"), ("faster", "faster aircraft"),
                              ("range", "longer range"), ("range-speed", "longer range + speed"))],
    ],
    "demo_medical_priority": [
        _case("priority-stock", "Medical priority · stock",
              "Strict medical-target dispatch with only the existing stock fleet."),
        _case("priority-reserve", "Medical priority · reserve",
              "Strict medical-target dispatch with four hypothetical reserve aircraft."),
    ],
    "demo_charging_pads": [
        _case("pads-hub", "Charging experiment · hub only",
              "Medical sorties planned at forced storm onset without route charging pads."),
        _case("pads-charging", "Stock aircraft · route charging pads",
              "Medical sorties use the stock aircraft plus eight hypothetical pads with two bays each."),
    ],
}
CASES = [c for cases in MODULE_CASES.values() for c in cases]
_MODULE = {c["id"]: module for module, cases in MODULE_CASES.items() for c in cases}


def _with_binding(fn, name, value):
    """Preserve the branch runner while replacing one dependency for observation."""
    runner = FunctionType(fn.__code__, {**fn.__globals__, name: value}, fn.__name__,
                          fn.__defaults__, fn.__closure__)
    runner.__kwdefaults__ = fn.__kwdefaults__
    return runner


class _EngineLog:
    def __init__(self, base):
        from .replay import event, frame

        self.event = event
        self.frame = frame
        self.frames = []
        self.previous = {}
        self.delivered = {}
        log = self

        class Observed(base):
            def __init__(self, *args, **kwargs):
                super().__init__(*args, **kwargs)
                log.capture(self, -1, self.weather, [], {})

            def step(self, actions=None, weather_override=None):
                actions = actions or {}
                tick, weather, count = self.time_step, self.weather, len(self.completed_orders)
                state = super().step(actions=actions, weather_override=weather_override)
                events = []
                for order in self.completed_orders[count:]:
                    log.delivered[order["id"]] = tick
                    events.append(log.event("delivered", order.get("drone"), order["id"], order["destination"]))
                for name, d in self.drones.items():
                    prior = log.previous.get(name)
                    if d.status == "CRASHED" and (prior is None or prior[2] != "CRASHED"):
                        events.append(log.event("crashed", name, pos=d.position))
                    elif prior and prior[0] != (0, 0) and d.position == (0, 0):
                        events.append(log.event("returned", name, pos=d.position))
                log.capture(self, tick, weather, events, actions)
                return state

        self.simulator = Observed

    def capture(self, sim, tick, weather, events, actions):
        changed = {}
        for name, d in sim.drones.items():
            row = (tuple(d.position), round(d.battery, 1), d.status, round(d.current_load, 2),
                   actions.get(name, {}).get("action"))
            if row != self.previous.get(name):
                changed[name] = self.previous[name] = row
        self.frames.append(self.frame(tick, weather, changed, events))


def _engine_case(module, name, case, seed, fleet, orders):
    from .replay import manifest, pack

    log = _EngineLog(module.KovaiSim)
    if name == "demo_air_only":
        runner = _with_binding(module.run_air, "KovaiSim", log.simulator)
        report = runner(fleet, orders, seed=seed, reserve=module.profiles_for(case.removeprefix("air-"), fleet, 4))
    else:
        runner = _with_binding(module.run_priority, "KovaiSim", log.simulator)
        report = runner(fleet, orders, seed=seed, reserve_count=4 if case == "priority-reserve" else 0)
    order_rows = manifest(orders)
    if report["all_deliveries"] != len(log.delivered):
        raise RuntimeError("Replay delivery events diverged from the experiment report.")
    summary = {"delivered": len(log.delivered), "total": len(orders),
               "medical": sum(o["id"] in log.delivered and o["medical"] for o in order_rows),
               "crashes": report["crashes"], "away": report["away_at_finish"],
               "storm_delivered": len(report["in_window"]), "target": report["required"]}
    return pack(case, seed, order_rows, [{"name": "Main hub", "pos": (0, 0)}], log.frames,
                report["medical_cohort_ids"], report["window"], summary,
                "Positions, status, delivery ticks and battery are from the branch's actual simulation.")


def _pads_case(module, case, seed, fleet, orders):
    from .replay import event, frame, manifest, pack

    cohort, ready = module.storm_snapshot(fleet, orders, seed)
    pads = module.PADS if case == "pads-charging" else ()
    missions = module.plan(cohort, ready, pads)
    initial = {m.aircraft.name: (tuple(m.aircraft.position), round(m.aircraft.battery, 1),
                                 m.aircraft.status, round(m.aircraft.current_load, 2), None) for m in missions}
    previous = initial.copy()
    frames = [frame(module.ONSET - 1, "STORMY", initial)]

    def capture(tick):
        changed, events = {}, []
        for m in missions:
            d = m.aircraft
            prior = previous[d.name]
            pos, battery = tuple(d.position), round(d.battery, 1)
            status, action = ("CRASHED", "MOVE") if d.status == "CRASHED" else (
                ("IDLE", "RETURN") if m.home_tick == tick else
                ("IN_TRANSIT", "MOVE") if prior[0] != pos else
                ("CHARGING", "CHARGE") if battery > prior[1] else
                ("IDLE", "DELIVER") if m.drop_tick == tick else ("IDLE", None))
            row = (pos, battery, status, round(d.current_load, 2), action)
            if m.drop_tick == tick:
                events.append(event("delivered", d.name, m.order["id"], pos))
            if m.home_tick == tick:
                events.append(event("returned", d.name, pos=pos))
            if status == "CRASHED" and prior[2] != "CRASHED":
                events.append(event("crashed", d.name, pos=pos))
            if row != prior:
                changed[d.name] = previous[d.name] = row
        frames.append(frame(tick, "STORMY", changed, events))

    iterator = None

    def observe_range(*args):
        nonlocal iterator

        def ticks():
            for tick in range(*args):
                try:
                    yield tick
                finally:
                    capture(tick)

        iterator = ticks()
        return iterator

    try:
        _with_binding(module.replay, "range", observe_range)(missions, 2)
    finally:
        if iterator is not None:
            iterator.close()
    while frames[-1]["tick"] < module.LAST:
        frames.append(frame(frames[-1]["tick"] + 1, "STORMY", {}))

    ids = {o["id"] for o in cohort}
    delivered = [m for m in missions if m.drop_tick is not None]
    summary = {"delivered": len(delivered), "total": len(ids), "medical": len(delivered),
               "crashes": sum(m.aircraft.status == "CRASHED" for m in missions),
               "away": sum(m.home_tick is None and m.aircraft.status != "CRASHED" for m in missions),
               "storm_delivered": sum(module.ONSET <= m.drop_tick <= module.LAST for m in delivered),
               "target": (3 * len(ids) + 9) // 10}
    bases = [{"name": "Main hub", "pos": (0, 0), "drones": sorted(initial)}]
    bases.extend({"name": f"Charge pad {idx}", "pos": xy} for idx, xy in enumerate(pads, 1))
    return pack(case, seed, [o for o in manifest(orders) if o["id"] in ids], bases,
                frames, ids, (module.ONSET, module.LAST), summary,
                "The pad model starts at storm onset and uses storm movement rules through recovery. Positions, battery, deliveries and returns are recorded from its own replay loop.")


def replay_air(case, seed, fleet, orders):
    name = _MODULE[case]
    module = import_module(name)
    if name == "demo_charging_pads":
        return _pads_case(module, case, seed, fleet, orders)
    return _engine_case(module, name, case, seed, fleet, orders)
