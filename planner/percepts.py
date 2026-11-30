"""What the planner knows on one tick: a read-only snapshot, built fresh before every tick.

    p = Percepts.snapshot(now, seen, cargo, skill)
    p.visible(1), p.distance(1)    # tag 1: seen in the last TAG_FRESH_S seconds? how far?
    p.cargo                        # "red" / "green" / "blue" / None, from the cargo sensor
    p.skill                        # the newest skills/status: {goal_id, skill, status, text, t}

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
    t: float            # when it arrived (the planner's clock)
    x_err: float        # -1 left edge, 0 centre, +1 right edge of the image
    distance: float     # m, from the tag's apparent size


@dataclass(frozen=True)
class Percepts:
    now: float
    tags: Mapping[int, Sighting]
    cargo: str | None
    skill: Mapping | None

    @classmethod
    def snapshot(cls, now, seen, cargo=None, skill=None):
        """Copy the newest data into a read-only snapshot. seen: tag id -> Sighting."""
        return cls(now, MappingProxyType(dict(seen)), cargo,
                   MappingProxyType(dict(skill)) if skill is not None else None)

    def visible(self, tag):
        s = self.tags.get(tag)
        return s is not None and self.now - s.t < TAG_FRESH_S

    def distance(self, tag):
        return self.tags[tag].distance
