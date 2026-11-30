"""Tier 3 without the simulator or the broker: the behaviour-tree engine, and the mission ticked with
fake percepts. The planner's only output is a skill goal, so that is what these tests check."""
import dataclasses

import pytest

from planner.__main__ import STAND_STILL, next_goal
from planner.bt import Action, BehaviorTree, Condition, Fallback, Repeat, Sequence, Status
from planner.mission import BUCKET_TAGS, SKILL_ANSWER_TIMEOUT, STOP_AT_BUCKET, STOP_AT_ROCKS, build_tree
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
    answer() plays the skills process: it reports a status for the goal the planner sent last."""

    def __init__(self):
        self.tree = BehaviorTree(build_tree())
        self.now, self.skill, self.goal = 100.0, None, None

    def tick(self, seen=None, cargo=None, dt=0.1):
        self.now += dt
        tags = {i: Sighting(self.now, x, d) for i, (x, d) in (seen or {}).items()}
        status = self.tree.tick(Percepts.snapshot(self.now, tags, cargo, self.skill))
        self.goal = next_goal(self.tree)
        return status

    def answer(self, status):
        self.skill = {"goal_id": self.goal["goal_id"], "skill": self.goal["skill"],
                      "status": status, "text": "", "t": self.now}

    def wants(self, skill, **params):
        return self.goal["skill"] == skill and all(self.goal["params"][k] == v for k, v in params.items())


def test_mission_order_is_rocks_then_load_then_deliver():
    mission = build_tree().children[0]
    assert mission.memory
    assert [c.name for c in mission.children] == ["GoTo ROCKS", "Load a stone", "Deliver the stone"]
    assert [c.name for c in mission.children[2].children] == [f"Deliver {c.upper()}" for c in BUCKET_TAGS]


def test_robot_searches_when_target_not_visible():
    robot = Robot()
    robot.tick()
    assert robot.wants("search_turn")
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
    robot.tick({})                                           # tag lost -> search: a new goal
    robot.tick({})
    assert robot.wants("search_turn") and robot.goal["goal_id"] != first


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
    robot.tick()
    assert robot.wants("search_turn") and robot.tree.active_path().endswith("Search for ROCKS")


def test_load_fails_if_the_skill_fails():
    robot = Robot()
    robot.tick({1: (0.0, 1.0)})
    robot.answer("FAILURE")                                  # e.g. the pile is empty
    assert robot.tick() == F


def test_a_skill_leaf_fails_if_the_skills_process_never_answers():
    robot = Robot()
    robot.tick()
    assert robot.tick(dt=SKILL_ANSWER_TIMEOUT / 2) == R
    assert robot.tick(dt=SKILL_ANSWER_TIMEOUT) == F


def test_when_no_skill_leaf_runs_the_goal_is_stand_still():
    assert next_goal(BehaviorTree(build_tree())) == STAND_STILL
