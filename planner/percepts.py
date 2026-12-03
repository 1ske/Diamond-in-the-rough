"""What the planner knows on one tick: a read-only snapshot, built fresh before every tick.

    p = Percepts.snapshot(now, seen, cargo, skill, battery)
    p.visible(1), p.distance(1)    # tag 1: seen in the last TAG_FRESH_S seconds? how far?
    p.seen_within(1, 10.0)         # tag 1: seen in the last 10 s (it may be out of view now)?
    p.cargo                        # "red" / "green" / "blue" / None, from the cargo sensor
    p.skill                        # the newest skills/status: {goal_id, skill, status, text, t}
    p.battery_level()              # 0..1 from the battery, None if there is no reading
    p.charging()                   # the battery says it is charging

All of it comes from tier 2 (skills/state, skills/status): the planner reads no sensor itself.
These are the planner's *inputs*. They can't be changed by a node: the dataclass is frozen, the
mappings are read-only views, and each sighting is a tuple. (`p.cargo = "red"` raises.)
The planner's *output* goes the other way: the running leaf's goal, which the loop in
planner/__main__.py reads after the tick and sends to the skills.
"""
from dataclasses import dataclass
from types import MappingProxyType
from typing import Mapping, NamedTuple

from common.topics import TAG_FRESH_S


class Sighting(NamedTuple):
    t: float            # when it was last seen (the planner's clock: now - the age skills/state gives)
    x_err: float        # -1 left edge, 0 centre, +1 right edge of the image
    distance: float     # m, from the tag's apparent size


@dataclass(frozen=True)
class Percepts:
    now: float
    tags: Mapping[int, Sighting]
    cargo: str | None
    skill: Mapping | None
    battery: Mapping | None = None

    @classmethod
    def snapshot(cls, now, seen, cargo=None, skill=None, battery=None):
        """Copy the newest data into a read-only snapshot. seen: tag id -> Sighting."""
        return cls(now, MappingProxyType(dict(seen)), cargo,
                   MappingProxyType(dict(skill)) if skill is not None else None,
                   MappingProxyType(dict(battery)) if battery is not None else None)

    def visible(self, tag):
        return self.seen_within(tag, TAG_FRESH_S)

    def seen_within(self, tag, seconds):
        s = self.tags.get(tag)
        return s is not None and self.now - s.t < seconds

    def distance(self, tag):
        return self.tags[tag].distance

    def battery_level(self):
        return None if self.battery is None else self.battery["level"]

    def charging(self):
        """The battery says it is charging: the robot is standing on the charger."""
        return self.battery is not None and bool(self.battery.get("charging"))
