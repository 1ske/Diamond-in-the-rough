"""Tier 3 without the simulator or the broker: the behaviour-tree engine, and the mission ticked with
fake percepts. The planner's only output is a skill goal, so that is what these tests check."""
import dataclasses

import pytest

from planner.__main__ import STAND_STILL, next_goal
from planner.bt import Action, BehaviorTree, Condition, Fallback, Repeat, Sequence, Status
from common.topics import TAG_MEMORY_S
from planner.mission import (BATTERY_FULL, BATTERY_LOW, BUCKET_TAGS, CHARGER_TAG, LOOK_FROM,
                             SKILL_ANSWER_TIMEOUT, STOP_AT_BUCKET, STOP_AT_CHARGER, STOP_AT_ROCKS,
                             build_tree)
from planner.percepts import Percepts, Sighting

S, F, R = Status.SUCCESS, Status.FAILURE, Status.RUNNING


# ---------------------------------------------------------------------------- the engine
class Steps(Action):
    """RUNNING for n ticks, then SUCCESS. Counts how often it was started."""
    def __init__(self, name, n):
        super().__init__(name)
        self.n, self.starts = n, 0

    def start(self, percepts):
        self.left, self.starts = self.n, self.starts + 1

    def run(self, percepts):
        self.left -= 1
        return S if self.left <= 0 else R


def test_sequence_with_memory_does_not_rerun_finished_children():
    flag = {"ok": True}
    seq = Sequence("seq", [Condition("a", lambda p: flag["ok"]), Steps("b", 3)], memory=True)
    assert seq.tick(None) == R
    flag["ok"] = False                  # a would now fail, but it already succeeded
    assert seq.tick(None) == R
    assert seq.tick(None) == S


def test_sequence_without_memory_rechecks_and_halts():
    flag = {"ok": True}
    b = Steps("b", 5)
    seq = Sequence("seq", [Condition("a", lambda p: flag["ok"]), b])
    seq.tick(None)
    flag["ok"] = False
    assert seq.tick(None) == F
    assert b.status is None             # halted
    flag["ok"] = True
    seq.tick(None)
    assert b.starts == 2                # restarted from scratch


def test_fallback_takes_the_first_child_that_does_not_fail():
    low = Steps("low", 10)
    flag = {"high": False}
    fb = Fallback("fb", [Condition("high", lambda p: flag["high"]), low])
    assert fb.tick(None) == R and low.status == R
    flag["high"] = True
    assert fb.tick(None) == S
    assert low.status is None           # the lower-priority action was stopped


def test_repeat_restarts_its_child():
    a = Steps("a", 1)
    rep = Repeat("rep", Sequence("seq", [a], memory=True))
    for _ in range(3):
        assert rep.tick(None) == R
    assert rep.laps == 3 and a.starts == 3


def test_status_changes_are_reported_once():
    changes = []
    tree = BehaviorTree(Sequence("root", [Steps("a", 3)]), lambda n, old, new: changes.append((n.name, old, new)))
    for _ in range(3):
        tree.tick(None)
    assert [c for c in changes if c[0] == "a"] == [("a", None, R), ("a", R, S)]


def test_running_leaf_is_the_bottom_of_the_active_path():
    b = Steps("b", 5)
    tree = BehaviorTree(Sequence("root", [Condition("a", lambda p: True), b]))
    assert tree.running_leaf() is None              # not ticked yet
    tree.tick(None)
    assert tree.running_leaf() is b


# ---------------------------------------------------------------------------- the percepts
def test_percepts_are_read_only():
    p = Percepts.snapshot(0.0, {1: Sighting(0.0, 0.1, 2.0)}, cargo=None)
    with pytest.raises(dataclasses.FrozenInstanceError):
        p.cargo = "red"
    with pytest.raises(TypeError):
        p.tags[2] = Sighting(0.0, 0.0, 1.0)
    with pytest.raises(AttributeError):
        p.tags[1].distance = 0.5


# ---------------------------------------------------------------------------- the mission
class Robot:
    """Ticks the mission like planner/__main__.py does, with a fake clock and fake percepts.
    Like the planner, it keeps the newest sighting of every tag (a tag seen once stays in `seen`,
    and goes stale). answer() plays the skills process: it reports a status for the goal the
    planner sent last."""

    def __init__(self):
        self.tree = BehaviorTree(build_tree())
        self.now, self.skill, self.goal, self.seen = 100.0, None, None, {}

    def tick(self, seen=None, cargo=None, dt=0.1, battery=None):
        self.now += dt
        self.seen.update({i: Sighting(self.now, x, d) for i, (x, d) in (seen or {}).items()})
        status = self.tree.tick(Percepts.snapshot(self.now, self.seen, cargo, self.skill,
                                                  None if battery is None else {"level": battery, "charging": False}))
        self.goal = next_goal(self.tree)
        return status

    def answer(self, status):
        self.skill = {"goal_id": self.goal["goal_id"], "skill": self.goal["skill"],
                      "status": status, "text": "", "t": self.now}

    def wants(self, skill, **params):
        return self.goal["skill"] == skill and all(self.goal["params"][k] == v for k, v in params.items())


def test_recharging_comes_before_the_mission():
    priorities = build_tree().children[0]
    assert [c.name for c in priorities.children] == ["Recharge", "mission"]


def test_mission_order_is_rocks_then_load_then_deliver():
    mission = build_tree().children[0].children[1]
    assert mission.memory
    assert [c.name for c in mission.children] == ["Have a stone", "Deliver the stone"]
    have = mission.children[0]
    assert [c.name for c in have.children] == ["Carrying a stone?", "Fetch a stone"]
    assert [c.name for c in have.children[1].children] == ["GoTo ROCKS", "Load a stone"]
    assert [c.name for c in mission.children[1].children] == [f"Deliver {c.upper()}" for c in BUCKET_TAGS]


def test_every_goto_is_arrived_or_drive_or_search_with_no_avoidance_node():
    goto = build_tree().children[0].children[1].children[0].children[1].children[0]
    assert goto.name == "GoTo ROCKS"
    assert [c.name for c in goto.children] == ["At ROCKS? (≤ 1.25 m)", "Approach ROCKS", "Search for ROCKS"]
    assert [c.name for c in goto.children[1].children] == [f"Seen ROCKS? (in the last {TAG_MEMORY_S:.0f} s)",
                                                           "Drive to ROCKS"]


def test_robot_searches_when_target_not_visible():
    robot = Robot()
    robot.tick()
    assert robot.wants("search", tag=1)
    assert robot.tree.active_path().endswith("Search for ROCKS")


def test_robot_asks_to_approach_a_visible_target_and_computes_no_speeds():
    robot = Robot()
    robot.tick({1: (0.2, 2.0)})                              # ROCKS tag a bit to the right, 2 m away
    assert robot.wants("approach_tag", tag=1, stop_at=STOP_AT_ROCKS)
    assert set(robot.goal) == {"goal_id", "skill", "params"}  # a goal, not a v/w command
    assert robot.tree.active_path().endswith("Drive to ROCKS")


def test_a_goal_keeps_its_id_while_it_runs_and_a_new_one_gets_a_new_id():
    robot = Robot()
    robot.tick({1: (0.2, 2.0)})
    first = robot.goal["goal_id"]
    robot.answer("RUNNING")
    robot.tick({1: (0.1, 1.9)})
    assert robot.goal["goal_id"] == first                    # same goal: the lease is renewed
    robot.tick(dt=1.5)                                       # tag out of view: still the same drive
    assert robot.wants("approach_tag", tag=1) and robot.goal["goal_id"] == first
    robot.tick(dt=TAG_MEMORY_S)                              # gone for long: search, a new goal
    assert robot.wants("search", tag=1) and robot.goal["goal_id"] != first


def test_at_the_rocks_it_asks_for_a_stone_and_waits_for_it():
    robot = Robot()
    robot.tick({1: (0.0, STOP_AT_ROCKS - 0.05)})             # arrived at the rocks
    assert robot.wants("load")
    for _ in range(30):                                      # 3 s: the skill keeps saying RUNNING
        robot.answer("RUNNING")
        robot.tick()
    assert robot.wants("load") and robot.tree.active_path().endswith("Load a stone")


def test_status_reports_for_an_older_goal_are_ignored():
    robot = Robot()
    robot.tick({1: (0.0, 2.0)})
    robot.answer("SUCCESS")                                  # for the approach goal...
    robot.tick({1: (0.0, STOP_AT_ROCKS - 0.05)})             # ...the planner has moved on to load
    assert robot.wants("load")
    robot.tick()
    assert robot.wants("load")                               # the old SUCCESS didn't finish the load


def test_it_goes_to_the_bucket_of_the_colour_it_carries():
    for colour, tag in BUCKET_TAGS.items():
        robot = Robot()
        robot.tick({1: (0.0, STOP_AT_ROCKS - 0.05)})         # at the rocks: load
        robot.answer("SUCCESS")
        robot.tick({tag: (0.1, 3.0)}, cargo=colour)          # loaded, bucket tag in view
        assert robot.wants("approach_tag", tag=tag, stop_at=STOP_AT_BUCKET), robot.goal
        assert robot.tree.active_path().endswith(f"Drive to {colour.upper()}")


def test_unloading_finishes_the_lap_and_it_goes_back_to_the_rocks():
    robot = Robot()
    robot.tick({1: (0.0, 1.0)})                              # load
    robot.answer("SUCCESS")
    robot.tick({3: (0.0, 0.7)}, cargo="green")               # at GREEN: unload
    assert robot.wants("unload")
    robot.answer("SUCCESS")
    robot.tick(cargo=None)
    assert robot.tree.root.laps == 1
    robot.tick(dt=TAG_MEMORY_S)                              # the ROCKS tag hasn't been seen for long
    assert robot.wants("search", tag=1) and robot.tree.active_path().endswith("Search for ROCKS")


# ---------------------------------------------------------------------------- the battery
def test_a_low_battery_interrupts_the_mission_for_the_charger():
    robot = Robot()
    robot.tick({1: (0.0, 3.0)}, battery=0.9)
    assert robot.wants("approach_tag", tag=1)                # on its way to the rocks
    robot.tick({1: (0.0, 2.9), CHARGER_TAG: (0.3, 2.5)}, battery=BATTERY_LOW - 0.01)
    assert robot.wants("approach_tag", tag=CHARGER_TAG, stop_at=STOP_AT_CHARGER)
    assert robot.tree.active_path().startswith("priorities › Recharge")


def test_a_charger_out_of_sight_is_looked_for_from_the_rocks():
    robot = Robot()
    robot.tick({1: (0.0, 4.0)}, battery=0.1)                 # e.g. inside the building: no charger in view
    tag, stop_at = LOOK_FROM
    assert robot.wants("approach_tag", tag=tag, stop_at=stop_at)
    robot.tick({1: (0.0, stop_at - 0.1)}, battery=0.1)        # there: now turn and look
    assert robot.wants("search", tag=CHARGER_TAG)


def test_charging_means_it_is_at_the_charger_even_without_the_tag_in_view():
    robot = Robot()
    robot.tick(battery=0.2)
    robot.tree.tick(Percepts.snapshot(robot.now + 0.1, {}, None, None, {"level": 0.2, "charging": True}))
    assert next_goal(robot.tree)["skill"] == "charge"


def test_a_bucket_out_of_sight_is_looked_for_from_the_rocks():
    robot = Robot()
    robot.tick({1: (0.0, 3.5)}, cargo="blue")                # e.g. at the charger: no bucket in view
    tag, stop_at = LOOK_FROM
    assert robot.wants("approach_tag", tag=tag, stop_at=stop_at)
    robot.tick({1: (0.0, stop_at - 0.1)}, cargo="blue")
    assert robot.wants("search", tag=4)


def test_it_charges_until_full_and_then_goes_on_with_its_stone():
    robot = Robot()
    robot.tick({CHARGER_TAG: (0.0, STOP_AT_CHARGER - 0.05)}, cargo="red", battery=0.2)
    assert robot.wants("charge", until=BATTERY_FULL)
    robot.answer("RUNNING")
    robot.tick(cargo="red", battery=0.5)                     # no longer "low", but not full yet:
    assert robot.wants("charge")                             # keeps charging (memory)
    robot.answer("SUCCESS")
    robot.tick(cargo="red", battery=0.96)
    robot.tick({2: (0.0, 3.0)}, cargo="red", battery=0.96)
    assert robot.wants("approach_tag", tag=2)                # straight to the RED bucket, not the rocks


# ---------------------------------------------------------------------------- lost tags
def test_a_tag_lost_from_view_is_still_driven_to_then_searched_for():
    robot = Robot()
    rocks = {1: (0.0, 1.5)}                                  # (the ROCKS sign stays in view: look from here)
    robot.tick({3: (0.0, 3.0), **rocks}, cargo="green")
    first = robot.goal["goal_id"]
    for _ in range(30):                                      # 3 s out of view (turning round the cylinder)
        robot.answer("RUNNING")
        robot.tick(rocks, cargo="green")
    assert robot.wants("approach_tag", tag=3) and robot.goal["goal_id"] == first   # still the same drive
    for _ in range(int(TAG_MEMORY_S * 10)):
        robot.answer("RUNNING")
        robot.tick(rocks, cargo="green")
    assert robot.wants("search", tag=3)
    robot.tick({3: (-0.2, 2.0), **rocks}, cargo="green")     # back in view
    assert robot.wants("approach_tag", tag=3)
