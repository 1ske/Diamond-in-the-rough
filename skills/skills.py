"""Skills (tier 2): small reactive controllers. Each turns what the robot senses into commands,
20 times per second, and says how it is going: RUNNING, SUCCESS or FAILURE.

    approach_tag(tag, stop_at)   a Braitenberg vehicle: pulled towards the tag, pushed away from what the
                                 range sensors feel, all the time; steers by memory while the tag is out
                                 of view; SUCCESS at stop_at
    search(tag)                  look around for the tag; if it isn't there, move a bit and look again
    charge(until)                stand still on the charger; SUCCESS when the battery is full enough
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

from common.topics import RANGE_FRESH_S, TAG_FRESH_S, TAG_MEMORY_S

RUNNING, SUCCESS, FAILURE = "RUNNING", "SUCCESS", "FAILURE"
STOP = (0.0, 0.0)


@dataclass(frozen=True)
class View:
    """What a skill sees on one tick.
    tags     tag id -> {"t": when it arrived, "x_err", "bearing", "distance"}
    cargo    "red" / "green" / "blue" / None, from the cargo sensor
    ranges   the newest range sweep: {"t", "angles": [rad, + = left], "ranges": [m or None]}
    battery  {"level": 0..1, "charging": bool}, from the battery
    yaw      rad turned since the start (+ = left), from the IMU
    """
    now: float
    tags: dict = field(default_factory=dict)
    cargo: str | None = None
    ranges: dict | None = None
    battery: dict | None = None
    yaw: float | None = None

    def sighting(self, tag):
        """The tag's newest sighting if it is still current, else None."""
        s = self.tags.get(tag)
        return s if s is not None and self.now - s["t"] < TAG_FRESH_S else None

    def sweep(self):
        """[(angle, distance or None)] from the newest range sweep, or None if there is no recent one."""
        r = self.ranges
        if r is None or self.now - r["t"] >= RANGE_FRESH_S:
            return None
        return list(zip(r["angles"], r["ranges"]))


def state(view):
    """What tier 2 tells tier 3, every tick: a summary of what the robot senses (skills/state).
    The planner hears nothing else from below, so it never reads a sensor or perception itself.
        tags     tag id -> {age: s since last seen, x_err, distance}, every tag seen so far
        cargo    "red" / "green" / "blue" / None, as the cargo sensor says
        battery  {level, charging} as the battery says, or None
    It passes the readings on, not decisions: what "low" or "close enough" means is the planner's."""
    return {"tags": {str(k): {"age": round(view.now - s["t"], 3), "x_err": s["x_err"], "distance": s["distance"]}
                     for k, s in view.tags.items()},
            "cargo": view.cargo,
            "battery": dict(view.battery) if view.battery is not None else None}


@dataclass(frozen=True)
class Output:
    """What a skill wants on one tick."""
    status: str
    twist: tuple = STOP                  # (v m/s, w rad/s) for the base
    gripper: str | None = None           # "load" / "unload": send once to the gripper
    text: str = ""                       # why it finished, for the log
    note: str = ""                       # what it is doing now, if worth a log line (logged when it changes)


def clip(x, lo, hi):
    return max(lo, min(hi, x))


def wrap(angle):
    """An angle in -pi..pi."""
    return (angle + math.pi) % (2 * math.pi) - math.pi


# ---------------------------------------------------------------------------- Braitenberg
TIE = 0.1          # both sides feel something, within this of each other: it is dead ahead


def fear(sweep, L):
    """Braitenberg's "fear" wiring, from the range sensors to the steering: -> (push, front, felt, dead_ahead).
        a_i   = how much sensor i feels: 0 when nothing is nearer than avoid_range, 1 at avoid_min
        push  = sum over the sensors of  -sign(angle) * cos(angle) * a_i,  kept in -1..1
                crossed wires: what a left sensor feels turns the robot right, and the other way
                round; a sensor looking ahead (cos 20 deg = 0.94) counts more than one looking to
                the side (cos 75 deg = 0.26), because what is beside the robot isn't in its way
        front = the strongest  a_i * cos(angle): how blocked the way straight ahead is, 0..1
        felt  = the strongest  a_i: does any sensor feel anything?
        dead_ahead = both sides feel it, about equally: left and right cancel out, so the caller
                must pick a side to go round on"""
    left = right = front = felt = 0.0
    for angle, d in sweep:
        a = 0.0 if d is None else clip((L["avoid_range"] - d) / (L["avoid_range"] - L["avoid_min"]), 0.0, 1.0)
        if angle > 0:
            left += math.cos(angle) * a
        else:
            right += math.cos(angle) * a
        if abs(angle) < math.pi / 2:
            front = max(front, a * math.cos(angle))
        felt = max(felt, a)
    dead_ahead = left > 0 and right > 0 and abs(left - right) < TIE
    return clip(right - left, -1.0, 1.0), front, felt, dead_ahead


# ---------------------------------------------------------------------------- tag memory
class TagMemory:
    """Where each tag was last seen, as a direction in the room: the IMU's yaw plus the tag's
    bearing in the image, at that moment.

    Later, `bearing(tag, yaw_now)` = that direction - yaw_now says where the tag is *now*,
    relative to the robot, even after the robot has turned. It stays right while the robot turns
    on the spot, and roughly right after it moves a little. It is not a map, only "it was over there".
    The Executor updates it on every tick; approach_tag (while the tag is out of view) and search read it.
    """

    def __init__(self):
        self.seen = {}                    # tag -> (time of the sighting, direction in the room, distance)

    def update(self, view):
        if view.yaw is None:
            return
        for tag, s in view.tags.items():
            if "bearing" in s and (tag not in self.seen or s["t"] > self.seen[tag][0]):
                self.seen[tag] = (s["t"], view.yaw + s["bearing"], s["distance"])

    def direction(self, tag):
        """The direction in the room (same frame as the IMU's yaw) the tag was last seen in, or None."""
        return self.seen[tag][1] if tag in self.seen else None

    def distance(self, tag):
        """How far away the tag was when it was last seen (m), or None."""
        return self.seen[tag][2] if tag in self.seen else None

    def age(self, tag, now):
        """Seconds since the tag was last seen (inf if never)."""
        return now - self.seen[tag][0] if tag in self.seen else math.inf

    def bearing(self, tag, yaw):
        """Where the tag is now, relative to the robot: rad, + = left, -pi..pi. None if unknown."""
        d = self.direction(tag)
        return None if d is None or yaw is None else wrap(d - yaw)


# ---------------------------------------------------------------------------- the skills
class Skill:
    memory = None                         # the Executor's TagMemory (None in tests that don't need it)

    def __init__(self, limits, **params):
        self.limits, self.params = limits, params

    def start(self, now):
        self.t0 = now

    def step(self, view):
        raise NotImplementedError

    def remembered(self, view):
        """Where params["tag"] is now, from the tag memory (rad, + = left), or None."""
        if self.memory is None:
            return None
        return self.memory.bearing(self.params.get("tag"), view.yaw)


class ApproachTag(Skill):
    """Drive to the tag: a Braitenberg vehicle that loves the tag and fears obstacles. One reflex,
    the same on every tick, never a change of mode:
        w = bearing_gain * bearing * (1 - front)  +  avoid_turn * push       the tag pulls, obstacles push
        v = slow_down * (distance - stop_at), kept in [min_speed, max_speed],  * (1 - front)
    (push, front: see fear().) Far from obstacles it is plain visual servoing: turn towards the tag,
    slow down when close, and turn on the spot first if the tag is more than turn_first rad off.
    Nearer an obstacle the push grows smoothly and the robot curves round it in one arc; the pull
    fades only with what is ahead, so beside the obstacle the tag pulls the robot back on course.
    - Dead ahead, left and right cancel out: the robot goes round on the tag's side, picked when the
      obstacle first comes dead ahead and kept while it stays there, so it can't dither. The next
      obstacle (e.g. a door post after the cylinder) gets its own choice.
    - The goal itself is not an obstacle: when the tag is within stop_at + dock_margin, the range
      sensors are ignored (the pile, a bucket, the charger sign stand right behind their tags).
    - Tag out of view (turned away while going round, or hidden): steer by the tag memory, for up to
      TAG_MEMORY_S since it was last seen. Then FAILURE.
    - The turn rate changes gradually: each tick it moves turn_smoothing of the way to the new value,
      so a range reading jumping from one sensor cone to the next doesn't jerk the robot.
    SUCCESS when the tag is seen within stop_at.
    """

    def start(self, now):
        super().start(now)
        self.side, self.t_ahead, self.t_felt, self.w = None, None, None, None

    def step(self, view):
        tag, stop_at, L = self.params["tag"], self.params["stop_at"], self.limits
        s = view.sighting(tag)
        if s is not None:
            if s["distance"] <= stop_at:
                return Output(SUCCESS, text=f"{s['distance']:.2f} m from tag {tag}")
            bearing, distance = s["bearing"], s["distance"]
        else:
            bearing = self.remembered(view)
            if bearing is None or self.memory.age(tag, view.now) > TAG_MEMORY_S:
                return Output(FAILURE, text=f"tag {tag} not seen for {TAG_MEMORY_S} s")
            distance = self.memory.distance(tag)

        sweep = view.sweep() or []
        if distance <= stop_at + L["dock_margin"]:
            sweep = []                                  # what is ahead is the goal itself
        push, front, felt, dead_ahead = fear(sweep, L)
        if felt > 0:
            self.t_felt = view.now
        elif self.t_felt is not None and view.now - self.t_felt > 1.0:
            self.t_felt = None                          # clear of obstacles for a second
        if dead_ahead:                                  # go round on the tag's side
            if self.side is None or view.now - self.t_ahead > 0.5:
                self.side = 1 if bearing >= 0 else -1   # a new obstacle dead ahead: pick a side for it
            self.t_ahead = view.now
            push = self.side * front

        w = L["bearing_gain"] * bearing * (1.0 - front) + L["avoid_turn"] * push
        v = clip(L["slow_down"] * (distance - stop_at), L["min_speed"], L["max_speed"]) * (1.0 - front)
        if self.t_felt is None:                         # open space: turn on the spot first if far off
            v *= max(0.0, 1.0 - abs(bearing) / L["turn_first"])
        w = clip(w, -L["max_turn"], L["max_turn"])
        self.w = w if self.w is None else self.w + L["turn_smoothing"] * (w - self.w)
        note = "steering round an obstacle" if self.t_felt is not None else ""
        return Output(RUNNING, (v, self.w), note=note)


class Search(Skill):
    """Look for a tag that isn't in view. It never succeeds by itself: deciding "found it, now
    approach" is the planner's job. Two phases, repeated:
      look   turn a full turn on the spot, towards the side the tag was last seen on (else left);
      move   the tag wasn't there: maybe something hides it (a tag behind the cylinder). Head
             across the direction the tag was last seen in (else straight on) and drive for
             search_wander s times the lap number, pushed away from obstacles (Braitenberg).
             Every lap goes the other way, a little further: an expanding zig-zag.
    FAILURE after search_timeout.
    """

    def start(self, now):
        super().start(now)
        self.phase, self.t_phase, self.lap = "look", now, 0
        self.turn = self.heading = None

    def step(self, view):
        L = self.limits
        if view.now - self.t0 > L["search_timeout"]:
            return Output(FAILURE, text=f"not found in {L['search_timeout']} s")
        if self.phase == "look":
            if self.turn is None:
                b = self.remembered(view)
                self.turn = -1 if b is not None and b < 0 else 1
            if view.now - self.t_phase < 1.05 * 2 * math.pi / L["search_turn"]:
                return Output(RUNNING, (0.0, self.turn * L["search_turn"]))
            self.phase, self.t_phase, self.lap = "move", view.now, self.lap + 1
            side = 1 if self.lap % 2 else -1
            d = self.memory.direction(self.params.get("tag")) if self.memory else None
            self.heading = None if d is None or view.yaw is None else d + side * math.pi / 2
        if view.now - self.t_phase >= L["search_wander"] * self.lap:
            self.phase, self.t_phase, self.turn = "look", view.now, None
            return Output(RUNNING, STOP)
        err = 0.0 if self.heading is None or view.yaw is None else wrap(self.heading - view.yaw)
        push, front, _, dead_ahead = fear(view.sweep() or [], L)
        if dead_ahead:
            push = front                                # go round on the left
        w = clip(L["bearing_gain"] * err + L["avoid_turn"] * push, -L["max_turn"], L["max_turn"])
        v = L["search_speed"] * (1.0 - front) * max(0.0, 1.0 - abs(err) / L["turn_first"])
        return Output(RUNNING, (v, w))


class Charge(Skill):
    """Stand still on the charger until the battery is full enough. SUCCESS at level >= until;
    FAILURE if the battery hasn't said "charging" after charge_timeout (the robot isn't on the pad)."""

    def step(self, view):
        b, until = view.battery, self.params.get("until", 1.0)
        if b is not None and b["level"] >= until:
            return Output(SUCCESS, text=f"battery at {b['level']:.0%}")
        if (b is None or not b["charging"]) and view.now - self.t0 > self.limits["charge_timeout"]:
            return Output(FAILURE, text=f"not charging after {self.limits['charge_timeout']} s: not on the charger?")
        return Output(RUNNING)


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
    "search": Search,
    "charge": Charge,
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
    The Executor also keeps the TagMemory up to date on every tick, whatever skill runs, so a
    skill started later (approach_tag, search) knows where a tag was last seen.
    When a skill's note changes (e.g. approach_tag starts steering round an obstacle), it is logged.
    """

    def __init__(self, limits, lease=0.5):
        self.limits, self.lease = limits, lease
        self.goal = None                   # the goal being run
        self.final = None                  # its Output once it has finished
        self.note = ""                     # the running skill's last note
        self.memory = TagMemory()

    def tick(self, view, goal, t_goal):
        """-> (status dict or None, twist or None, gripper action or None, log lines)."""
        self.memory.update(view)
        if goal is None or view.now - t_goal > self.lease:
            if self.goal is None:
                return None, None, None, []
            line = f"goal {self.goal['goal_id']}: no goal for {self.lease} s, stopping and waiting"
            self.goal = None
            return None, STOP, None, [line]

        log = []
        if self.goal is None or goal["goal_id"] != self.goal["goal_id"]:
            self.goal, self.final, self.note = goal, None, ""
            cls = SKILLS.get(goal["skill"])
            if cls is None:
                self.final = Output(FAILURE, text=f"unknown skill '{goal['skill']}'")
            else:
                self.skill = cls(self.limits, **goal.get("params", {}))
                self.skill.memory = self.memory
                self.skill.start(view.now)
            args = ", ".join(f"{k}={v}" for k, v in goal.get("params", {}).items())
            log.append(f"goal {goal['goal_id']}: {goal['skill']}({args})")

        out = self.final or self.skill.step(view)
        if out.note != self.note:
            log.append(f"goal {goal['goal_id']}: {out.note or 'clear of obstacles'}")
            self.note = out.note
        if out.status != RUNNING and self.final is None:
            self.final = Output(out.status, text=out.text)          # latch: hold still from now on
            log.append(f"goal {goal['goal_id']}: {goal['skill']} {out.status} ({out.text})")
        status = {"goal_id": goal["goal_id"], "skill": goal["skill"], "status": out.status, "text": out.text}
        return status, out.twist, out.gripper, log
