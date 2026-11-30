"""Skills (tier 2): small reactive controllers. Each turns what the robot senses into commands,
20 times per second, and says how it is going: RUNNING, SUCCESS or FAILURE.

    approach_tag(tag, stop_at)   keep the tag centred, drive at it, slow down; SUCCESS at stop_at
    search_turn()                turn on the spot; FAILURE after a little more than a full turn
    stand_still()                (0, 0), RUNNING until told otherwise
    load() / unload()            ask the gripper once, hold still, SUCCESS when the cargo sensor agrees

This file is pure: no MQTT, no simulator, no clock. A skill gets the time in its View, so a test can
feed it fake sightings and check the commands (tests/test_skills.py). The process that connects
the skills to the topics is skills/__main__.py.

Robot-specific numbers (speeds, gains, hand-over times) come from the robot profile's [skills]
section, passed in as `limits`. The skills don't know what a tag *means*, or what the mission is:
"drive to tag 1 and stop at 1.25 m" is all they are told.
"""
import math
from dataclasses import dataclass, field

from common.topics import TAG_FRESH_S

RUNNING, SUCCESS, FAILURE = "RUNNING", "SUCCESS", "FAILURE"
STOP = (0.0, 0.0)


@dataclass(frozen=True)
class View:
    """What a skill sees on one tick. tags: tag id -> {"t": when it arrived, "x_err", "distance"}."""
    now: float
    tags: dict = field(default_factory=dict)
    cargo: str | None = None

    def sighting(self, tag):
        """The tag's newest sighting if it is still current, else None."""
        s = self.tags.get(tag)
        return s if s is not None and self.now - s["t"] < TAG_FRESH_S else None


@dataclass(frozen=True)
class Output:
    """What a skill wants on one tick."""
    status: str
    twist: tuple = STOP                  # (v m/s, w rad/s) for the base
    gripper: str | None = None           # "load" / "unload": send once to the gripper
    text: str = ""                       # why it finished, for the log


def clip(x, lo, hi):
    return max(lo, min(hi, x))


class Skill:
    def __init__(self, limits, **params):
        self.limits, self.params = limits, params

    def start(self, now):
        self.t0 = now

    def step(self, view):
        raise NotImplementedError


class ApproachTag(Skill):
    """Image-based visual servoing (a proportional controller):
        w = -turn_gain * x_err                       tag right of centre -> turn right
        v = slow_down * (distance - stop_at)         slower when close, kept in [min_speed, max_speed]
        v *= max(0, 1 - |x_err| / turn_first)        far off-centre: turn first, then drive
    """

    def step(self, view):
        tag, stop_at, L = self.params["tag"], self.params["stop_at"], self.limits
        s = view.sighting(tag)
        if s is None:
            return Output(FAILURE, text=f"tag {tag} not seen for {TAG_FRESH_S} s")
        if s["distance"] <= stop_at:
            return Output(SUCCESS, text=f"{s['distance']:.2f} m from tag {tag}")
        w = clip(-L["turn_gain"] * s["x_err"], -L["max_turn"], L["max_turn"])
        v = clip(L["slow_down"] * (s["distance"] - stop_at), L["min_speed"], L["max_speed"])
        v *= max(0.0, 1.0 - abs(s["x_err"]) / L["turn_first"])
        return Output(RUNNING, (v, w))


class SearchTurn(Skill):
    """Turn left on the spot. It never succeeds by itself: deciding "found it, now approach" is the
    planner's job. FAILURE after 1.1 full turns."""

    def step(self, view):
        rate = self.limits["search_turn"]
        if view.now - self.t0 > 1.1 * 2 * math.pi / rate:
            return Output(FAILURE, text="a full turn without being told to stop")
        return Output(RUNNING, (0.0, rate))


class StandStill(Skill):
    def step(self, view):
        return Output(RUNNING)


class HandOver(Skill):
    """Ask the gripper once, hold still, and wait for the cargo *sensor* to confirm.
    SUCCESS once it confirms and handover_time has passed; FAILURE after handover_timeout."""
    action = None                          # "load" or "unload"

    def start(self, now):
        super().start(now)
        self.asked = False

    def confirmed(self, cargo):
        raise NotImplementedError

    def step(self, view):
        ask = None if self.asked else self.action
        self.asked = True
        waited = view.now - self.t0
        if self.confirmed(view.cargo) and waited >= self.limits["handover_time"]:
            return Output(SUCCESS, text=f"cargo sensor: {view.cargo or 'nothing'}")
        if waited > self.limits["handover_timeout"]:
            return Output(FAILURE, gripper=ask, text=f"cargo sensor still says {view.cargo or 'nothing'}")
        return Output(RUNNING, gripper=ask)


class Load(HandOver):
    action = "load"

    def confirmed(self, cargo):
        return cargo is not None


class Unload(HandOver):
    action = "unload"

    def confirmed(self, cargo):
        return cargo is None


SKILLS = {
    "approach_tag": ApproachTag,
    "search_turn": SearchTurn,
    "stand_still": StandStill,
    "load": Load,
    "unload": Unload,
}


class Executor:
    """Runs one goal at a time: the "action server" part, still without MQTT.

    Goals arrive as {goal_id, skill, params}. The planner re-sends its goal every tick, so:
      * a new goal_id starts a new skill (and drops the old one: preemption);
      * the same goal_id again just keeps the lease alive;
      * no goal for `lease` seconds means the planner is gone: stop the robot once, then go quiet
        (the base's watchdog takes it from there).
    A skill that has finished keeps reporting its final status, and holds still, until the
    planner sends the next goal.
    """

    def __init__(self, limits, lease=0.5):
        self.limits, self.lease = limits, lease
        self.goal = None                   # the goal being run
        self.final = None                  # its Output once it has finished

    def tick(self, view, goal, t_goal):
        """-> (status dict or None, twist or None, gripper action or None, log lines)."""
        if goal is None or view.now - t_goal > self.lease:
            if self.goal is None:
                return None, None, None, []
            line = f"goal {self.goal['goal_id']}: no goal for {self.lease} s, stopping and waiting"
            self.goal = None
            return None, STOP, None, [line]

        log = []
        if self.goal is None or goal["goal_id"] != self.goal["goal_id"]:
            self.goal, self.final = goal, None
            cls = SKILLS.get(goal["skill"])
            if cls is None:
                self.final = Output(FAILURE, text=f"unknown skill '{goal['skill']}'")
            else:
                self.skill = cls(self.limits, **goal.get("params", {}))
                self.skill.start(view.now)
            args = ", ".join(f"{k}={v}" for k, v in goal.get("params", {}).items())
            log.append(f"goal {goal['goal_id']}: {goal['skill']}({args})")

        out = self.final or self.skill.step(view)
        if out.status != RUNNING and self.final is None:
            self.final = Output(out.status, text=out.text)          # latch: hold still from now on
            log.append(f"goal {goal['goal_id']}: {goal['skill']} {out.status} ({out.text})")
        status = {"goal_id": goal["goal_id"], "skill": goal["skill"], "status": out.status, "text": out.text}
        return status, out.twist, out.gripper, log
