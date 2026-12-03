"""Tier 2 without the simulator or the broker: feed fake percepts, check the commands."""
import math

from common import profile
from common.topics import TAG_MEMORY_S
from skills.skills import FAILURE, RUNNING, STOP, SUCCESS, SKILLS, Executor, TagMemory, View, state

LIMITS = profile.load("pioneer_p3dx")["skills"]


def started(name, now=0.0, **params):
    skill = SKILLS[name](LIMITS, **params)
    skill.start(now)
    return skill


def tag(x_err, distance, t=0.0, bearing=None):
    return {"t": t, "x_err": x_err, "distance": distance,
            "bearing": -0.5 * x_err if bearing is None else bearing}


ANGLES = [math.radians(a) for a in (75, 45, 20, -20, -45, -75)]


def ranges(t=0.0, **gaps):
    """A range sweep: gaps by sensor angle name, e.g. ranges(l20=0.3) (l = left, r = right)."""
    names = ["l75", "l45", "l20", "r20", "r45", "r75"]
    return {"t": t, "angles": ANGLES, "ranges": [gaps.get(n) for n in names]}


def remembering(name, tag_id, direction, now=0.0, distance=3.0, **params):
    """A started skill whose tag memory says tag_id was last seen in `direction` (rad in the room),
    `distance` m away."""
    skill = started(name, now, tag=tag_id, **params)
    skill.memory = TagMemory()
    skill.memory.seen[tag_id] = (0.0, direction, distance)
    return skill


# ---------------------------------------------------------------- approach_tag
def test_approach_steers_toward_the_tag():
    right = started("approach_tag", tag=1, stop_at=1.0).step(View(0.0, {1: tag(0.2, 3.0)}))
    left = started("approach_tag", tag=1, stop_at=1.0).step(View(0.0, {1: tag(-0.2, 3.0)}))
    assert right.status == RUNNING and right.twist[1] < 0     # tag right of centre -> turn right
    assert left.twist[1] > 0 and right.twist[0] > 0


def test_the_turn_rate_changes_gradually():
    skill = started("approach_tag", tag=1, stop_at=1.0)
    first = skill.step(View(0.0, {1: tag(0.2, 3.0)})).twist[1]
    flipped = skill.step(View(0.05, {1: tag(-0.2, 3.0, t=0.05)})).twist[1]     # the tag jumps to the other side
    assert first < flipped < 0                                # it eases towards turning left, no jerk


def test_approach_slows_down_near_the_stop_distance_but_keeps_moving():
    skill = started("approach_tag", tag=1, stop_at=1.0)
    far = skill.step(View(0.0, {1: tag(0.0, 5.0)})).twist[0]
    near = skill.step(View(0.0, {1: tag(0.0, 1.02)})).twist[0]
    assert far == LIMITS["max_speed"]
    assert near == LIMITS["min_speed"]


def test_approach_turns_first_when_the_tag_is_far_off_centre():
    skill = started("approach_tag", tag=1, stop_at=1.0)
    v, w = skill.step(View(0.0, {1: tag(0.6, 3.0)})).twist
    assert v == 0.0 and w < 0


def test_approach_never_exceeds_the_profiles_turn_limit():
    skill = started("approach_tag", tag=1, stop_at=1.0)
    limits = dict(LIMITS, bearing_gain=10.0)                      # a badly tuned gain
    skill.limits = limits
    assert abs(skill.step(View(0.0, {1: tag(0.9, 3.0)})).twist[1]) == LIMITS["max_turn"]


def test_approach_succeeds_at_the_stop_distance_and_stands_still():
    out = started("approach_tag", tag=1, stop_at=1.25).step(View(0.0, {1: tag(0.0, 1.2)}))
    assert out.status == SUCCESS and out.twist == STOP


def test_approach_fails_when_the_tag_is_no_longer_seen_and_not_remembered():
    skill = started("approach_tag", tag=1, stop_at=1.0)
    assert skill.step(View(5.0, {1: tag(0.0, 3.0, t=0.0)})).status == FAILURE     # 5 s old
    assert skill.step(View(5.0, {})).status == FAILURE


# ---------------------------------------------------------------- approach_tag: the Braitenberg drive
def test_an_obstacle_front_left_turns_the_drive_right_while_it_keeps_moving():
    out = started("approach_tag", tag=3, stop_at=0.8).step(View(0.0, {3: tag(0.0, 3.0)}, ranges=ranges(l20=0.5)))
    v, w = out.twist
    assert out.status == RUNNING and w < 0 and v > 0
    assert out.note                                                # "steering round an obstacle"


def test_the_push_grows_smoothly_as_the_obstacle_gets_nearer():
    turns = []
    for gap in (LIMITS["avoid_range"] - d for d in (0.05, 0.15, 0.25, 0.35)):
        skill = started("approach_tag", tag=3, stop_at=0.8)
        turns.append(skill.step(View(0.0, {3: tag(0.0, 3.0)}, ranges=ranges(l20=gap))).twist[1])
    assert turns[0] < 0 and all(b < a for a, b in zip(turns, turns[1:]))   # steadily harder right


def test_dead_ahead_it_goes_round_on_the_tags_side_and_keeps_that_side():
    blocked = dict(l20=0.5, r20=0.5)
    skill = started("approach_tag", tag=3, stop_at=0.8)
    assert skill.step(View(0.0, {3: tag(0.1, 3.0)}, ranges=ranges(**blocked))).twist[1] < 0    # tag a bit right
    assert skill.step(View(0.1, {3: tag(-0.1, 3.0, t=0.1)}, ranges=ranges(0.1, **blocked))).twist[1] < 0   # still right


def test_beside_the_obstacle_the_tag_pulls_it_back_on_course():
    skill = started("approach_tag", tag=3, stop_at=0.8)
    v, w = skill.step(View(0.0, {3: tag(-0.6, 3.0)}, ranges=ranges(r75=0.5))).twist   # obstacle right, tag left
    assert v > 0 and w > 0


def test_near_its_goal_the_drive_ignores_what_is_ahead():
    near = 0.8 + LIMITS["dock_margin"] - 0.1
    free = started("approach_tag", tag=3, stop_at=0.8).step(View(0.0, {3: tag(0.0, near)})).twist
    blocked = started("approach_tag", tag=3, stop_at=0.8).step(View(0.0, {3: tag(0.0, near)}, ranges=ranges(l20=0.3))).twist
    assert blocked == free                                          # the bucket is the goal, not an obstacle


def test_out_of_view_it_drives_on_by_memory_then_gives_up():
    skill = remembering("approach_tag", 3, direction=0.6, stop_at=0.8)          # seen at t = 0, to the left
    out = skill.step(View(3.0, yaw=0.0))
    assert out.status == RUNNING and out.twist[1] > 0
    assert skill.step(View(TAG_MEMORY_S + 1, yaw=0.0)).status == FAILURE


# ---------------------------------------------------------------- tag memory
def test_tag_memory_knows_where_a_tag_is_after_the_robot_turned():
    memory = TagMemory()
    memory.update(View(0.0, {3: tag(0.0, 3.0, bearing=0.3)}, yaw=1.0))            # seen 0.3 rad left
    assert math.isclose(memory.bearing(3, 1.5), -0.2)                             # turned 0.5 left: now right
    assert math.isclose(memory.bearing(3, 1.3 + 2 * math.pi), 0.0, abs_tol=1e-9)  # whole turns don't matter
    assert memory.bearing(4, 1.0) is None and memory.bearing(3, None) is None


def test_tag_memory_keeps_the_newest_sighting_only():
    memory = TagMemory()
    memory.update(View(1.0, {3: tag(0.0, 3.0, t=1.0, bearing=0.2)}, yaw=0.0))
    memory.update(View(5.0, {3: tag(0.0, 3.0, t=1.0, bearing=0.2)}, yaw=2.0))   # same, old sighting
    assert math.isclose(memory.direction(3), 0.2)


# ---------------------------------------------------------------- search
FULL_TURN = 1.05 * 2 * math.pi / LIMITS["search_turn"]


def test_search_turns_left_on_the_spot_by_default():
    out = started("search", tag=1).step(View(1.0))
    assert out.status == RUNNING and out.twist == (0.0, LIMITS["search_turn"])


def test_search_turns_towards_the_side_the_tag_was_last_seen():
    skill = remembering("search", 1, direction=-1.0)
    assert skill.step(View(0.0, yaw=0.0)).twist == (0.0, -LIMITS["search_turn"])


def test_after_a_full_turn_search_moves_across_the_direction_the_tag_was_in():
    skill = remembering("search", 1, direction=0.0)               # it should be ahead, but isn't seen
    skill.step(View(0.0, yaw=0.0))
    v, w = skill.step(View(FULL_TURN + 0.1, yaw=math.pi / 2)).twist   # facing across it (left): drive
    assert v > 0 and abs(w) < 0.1
    skill.step(View(FULL_TURN + 0.1 + LIMITS["search_wander"], yaw=math.pi / 2))
    assert skill.step(View(FULL_TURN + 0.2 + LIMITS["search_wander"], yaw=math.pi / 2)).twist[0] == 0.0   # look again


def test_search_gives_up_after_its_timeout():
    assert started("search", tag=1).step(View(LIMITS["search_timeout"] + 1)).status == FAILURE


def test_the_executor_remembers_tags_across_goals():
    ex = Executor(LIMITS)
    ex.tick(View(0.0, {3: tag(0.0, 3.0, bearing=0.8)}, yaw=0.0), goal(1, "approach_tag", tag=3, stop_at=0.8), 0.0)
    _, twist, _, _ = ex.tick(View(3.0, yaw=0.0), goal(2, "approach_tag", tag=3, stop_at=0.8), 3.0)   # tag gone
    assert twist[1] > 0                                           # it steers left, where the tag was


def test_the_executor_logs_when_the_drive_starts_and_stops_steering_round_an_obstacle():
    ex = Executor(LIMITS)
    g = goal(1, "approach_tag", tag=3, stop_at=0.8)
    ex.tick(View(0.0, {3: tag(0.0, 3.0)}), g, 0.0)
    *_, log = ex.tick(View(0.1, {3: tag(0.0, 3.0, t=0.1)}, ranges=ranges(0.1, l20=0.5)), g, 0.1)
    assert log == ["goal 1: steering round an obstacle"]
    *_, log = ex.tick(View(1.5, {3: tag(0.0, 3.0, t=1.5)}, ranges=ranges(1.5)), g, 1.5)
    assert log == ["goal 1: clear of obstacles"]


# ---------------------------------------------------------------- charge, stand_still
def test_charge_stands_still_until_the_battery_is_full_enough():
    skill = started("charge", until=0.95)
    out = skill.step(View(1.0, battery={"level": 0.5, "charging": True}))
    assert out.status == RUNNING and out.twist == STOP
    assert skill.step(View(9.0, battery={"level": 0.96, "charging": True})).status == SUCCESS


def test_charge_fails_when_the_battery_doesnt_charge():
    skill = started("charge", until=0.95)
    assert skill.step(View(1.0, battery={"level": 0.2, "charging": False})).status == RUNNING
    t = LIMITS["charge_timeout"] + 0.1
    assert skill.step(View(t, battery={"level": 0.2, "charging": False})).status == FAILURE


def test_stand_still():
    assert started("stand_still").step(View(100.0)) == started("stand_still").step(View(0.0))
    assert started("stand_still").step(View(0.0)).twist == STOP


# ---------------------------------------------------------------- load / unload
def test_load_asks_the_gripper_once_and_waits_for_the_sensor():
    skill = started("load")
    first = skill.step(View(0.0, cargo=None))
    assert first.gripper == "load" and first.status == RUNNING and first.twist == STOP
    assert skill.step(View(1.0, cargo="red")).gripper is None              # asked only once
    assert skill.step(View(1.0, cargo="red")).status == RUNNING            # confirmed, but < handover_time
    assert skill.step(View(LIMITS["handover_time"], cargo="red")).status == SUCCESS


def test_load_fails_if_the_sensor_never_confirms():
    skill = started("load")
    skill.step(View(0.0))
    assert skill.step(View(LIMITS["handover_timeout"] + 0.1, cargo=None)).status == FAILURE


def test_unload_succeeds_when_the_sensor_sees_nothing():
    skill = started("unload")
    assert skill.step(View(0.0, cargo="blue")).gripper == "unload"
    assert skill.step(View(LIMITS["handover_time"], cargo=None)).status == SUCCESS


# ---------------------------------------------------------------- the executor (goal handling)
def goal(goal_id, skill, **params):
    return {"goal_id": goal_id, "skill": skill, "params": params}


def test_executor_runs_a_goal_and_reports_its_status():
    ex = Executor(LIMITS)
    status, twist, gripper, log = ex.tick(View(0.0, {1: tag(0.0, 3.0)}), goal(1, "approach_tag", tag=1, stop_at=1.0), 0.0)
    assert status["goal_id"] == 1 and status["status"] == RUNNING and twist[0] > 0
    assert log == ["goal 1: approach_tag(tag=1, stop_at=1.0)"]


def test_executor_holds_still_after_a_goal_finishes():
    ex = Executor(LIMITS)
    g = goal(1, "approach_tag", tag=1, stop_at=1.0)
    ex.tick(View(0.0, {1: tag(0.0, 0.9)}), g, 0.0)                         # arrived: SUCCESS
    status, twist, _, _ = ex.tick(View(0.1, {1: tag(0.0, 3.0, t=0.1)}), g, 0.1)
    assert status["status"] == SUCCESS and twist == STOP                    # latched, not driving again


def test_a_new_goal_preempts_the_old_one():
    ex = Executor(LIMITS)
    ex.tick(View(0.0), goal(1, "search", tag=1), 0.0)
    status, twist, _, _ = ex.tick(View(0.1), goal(2, "stand_still"), 0.1)
    assert status["goal_id"] == 2 and twist == STOP


def test_without_goals_the_executor_stops_once_then_goes_quiet():
    ex = Executor(LIMITS, lease=0.5)
    ex.tick(View(0.0), goal(1, "search", tag=1), 0.0)
    status, twist, _, log = ex.tick(View(0.6), goal(1, "search", tag=1), 0.0)    # lease expired
    assert status is None and twist == STOP and "no goal" in log[0]
    assert ex.tick(View(0.7), goal(1, "search", tag=1), 0.0) == (None, None, None, [])


def test_an_unknown_skill_fails():
    status, twist, _, _ = Executor(LIMITS).tick(View(0.0), goal(1, "fly"), 0.0)
    assert status["status"] == FAILURE and twist == STOP


def test_the_state_for_the_planner_passes_readings_on():
    """skills/state: the planner's only view of the sensors. Ages, not times, so clocks don't matter."""
    view = View(now=10.0, tags={2: tag(0.2, 1.9, t=9.5)}, cargo="red", battery={"level": 0.24, "charging": False})
    s = state(view)
    assert s["tags"] == {"2": {"age": 0.5, "x_err": 0.2, "distance": 1.9}}
    assert s["cargo"] == "red" and s["battery"] == {"level": 0.24, "charging": False}
    assert state(View(now=0.0)) == {"tags": {}, "cargo": None, "battery": None}
