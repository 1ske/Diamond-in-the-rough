"""Tier 2 without the simulator or the broker: feed fake percepts, check the commands."""
import math

from common import profile
from skills.skills import FAILURE, RUNNING, STOP, SUCCESS, Executor, View, SKILLS

LIMITS = profile.load("pioneer_p3dx")["skills"]


def started(name, now=0.0, **params):
    skill = SKILLS[name](LIMITS, **params)
    skill.start(now)
    return skill


def tag(x_err, distance, t=0.0):
    return {"t": t, "x_err": x_err, "distance": distance}


# ---------------------------------------------------------------- approach_tag
def test_approach_steers_toward_the_tag():
    skill = started("approach_tag", tag=1, stop_at=1.0)
    right = skill.step(View(0.0, {1: tag(0.2, 3.0)}))
    left = skill.step(View(0.0, {1: tag(-0.2, 3.0)}))
    assert right.status == RUNNING and right.twist[1] < 0     # tag right of centre -> turn right
    assert left.twist[1] > 0 and right.twist[0] > 0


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
    limits = dict(LIMITS, turn_gain=10.0)                         # a badly tuned gain
    skill.limits = limits
    assert abs(skill.step(View(0.0, {1: tag(0.9, 3.0)})).twist[1]) == LIMITS["max_turn"]


def test_approach_succeeds_at_the_stop_distance_and_stands_still():
    out = started("approach_tag", tag=1, stop_at=1.25).step(View(0.0, {1: tag(0.0, 1.2)}))
    assert out.status == SUCCESS and out.twist == STOP


def test_approach_fails_when_the_tag_is_no_longer_seen():
    skill = started("approach_tag", tag=1, stop_at=1.0)
    assert skill.step(View(5.0, {1: tag(0.0, 3.0, t=0.0)})).status == FAILURE     # 5 s old
    assert skill.step(View(5.0, {})).status == FAILURE


# ---------------------------------------------------------------- search_turn, stand_still
def test_search_turns_left_then_gives_up_after_a_full_turn():
    skill = started("search_turn")
    out = skill.step(View(1.0))
    assert out.status == RUNNING and out.twist == (0.0, LIMITS["search_turn"])
    full_turn = 2 * math.pi / LIMITS["search_turn"]
    assert skill.step(View(1.2 * full_turn)).status == FAILURE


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
    ex.tick(View(0.0), goal(1, "search_turn"), 0.0)
    status, twist, _, _ = ex.tick(View(0.1), goal(2, "stand_still"), 0.1)
    assert status["goal_id"] == 2 and twist == STOP


def test_without_goals_the_executor_stops_once_then_goes_quiet():
    ex = Executor(LIMITS, lease=0.5)
    ex.tick(View(0.0), goal(1, "search_turn"), 0.0)
    status, twist, _, log = ex.tick(View(0.6), goal(1, "search_turn"), 0.0)    # lease expired
    assert status is None and twist == STOP and "no goal" in log[0]
    assert ex.tick(View(0.7), goal(1, "search_turn"), 0.0) == (None, None, None, [])


def test_an_unknown_skill_fails():
    status, twist, _, _ = Executor(LIMITS).tick(View(0.0), goal(1, "fly"), 0.0)
    assert status["status"] == FAILURE and twist == STOP
