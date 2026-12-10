"""Forced-storm service policy for the hypothetical delivery simulator."""
from dataclasses import dataclass, field

from src.logistics.agents import action
from src.logistics.energy import HUB


@dataclass
class MedicalTarget:
    cohort: frozenset[int]
    delivered: set[int] = field(default_factory=set)

    @property
    def required(self):
        """Smallest whole order count that reaches at least 30%."""
        return (3 * len(self.cohort) + 9) // 10

    @property
    def met(self):
        return bool(self.cohort) and len(self.delivered) >= self.required

    def offered(self, pending):
        """Stop new storm pickups once the target has been met."""
        if self.met:
            return []
        return [o for o in pending if o["id"] in self.cohort]

    def count_drop(self, order_id):
        if order_id in self.cohort:
            self.delivered.add(order_id)


def recall_routine(actions, drones, routine_aircraft):
    """Override only the action: the parcel stays assigned for later resumption."""
    for name in routine_aircraft:
        drone = drones[name]
        if drone["status"] == "CRASHED":
            continue
        if tuple(drone["pos"]) != HUB:
            actions[name] = action("MOVE", target=HUB)
        elif drone["bat"] < 100:
            actions[name] = action("CHARGE")
        else:
            actions.pop(name, None)
