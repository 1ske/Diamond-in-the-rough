"""Behaviour-tree semantics, without the simulator or the broker."""
from agent.behavior import BUCKET_TAGS, HANDOVER_TIME, STOP_AT_ROCKS, build_tree
from agent.bt import Action, BehaviorTree, Condition, Fallback, Repeat, Sequence, Status

S, F, R = Status.SUCCESS, Status.FAILURE, Status.RUNNING


class Steps(Action):
    """RUNNING for n ticks, then SUCCESS. Counts how often it was started."""
    def __init__(self, name, n):
        super().__init__(name)
        self.n, self.starts = n, 0

    def start(self, bb):
        self.left, self.starts = self.n, self.starts + 1

    def run(self, bb):
        self.left -= 1
        return S if self.left <= 0 else R


def test_sequence_with_memory_does_not_rerun_finished_children():
    flag = {"ok": True}
    a = Condition("a", lambda bb: flag["ok"])
    b = Steps("b", 3)
    seq = Sequence("seq", [a, b], memory=True)
    assert seq.tick({}) == R
    flag["ok"] = False                  # a would now fail, but it already succeeded
    assert seq.tick({}) == R
    assert seq.tick({}) == S


def test_sequence_without_memory_rechecks_and_halts():
    flag = {"ok": True}
    b = Steps("b", 5)
    seq = Sequence("seq", [Condition("a", lambda bb: flag["ok"]), b])
    seq.tick({})
    flag["ok"] = False
    assert seq.tick({}) == F
    assert b.status is None             # halted
    flag["ok"] = True
    seq.tick({})
    assert b.starts == 2                # restarted from scratch


def test_fallback_takes_the_first_child_that_does_not_fail():
    low = Steps("low", 10)
    flag = {"high": False}
    fb = Fallback("fb", [Condition("high", lambda bb: flag["high"]), low])
    assert fb.tick({}) == R and low.status == R
    flag["high"] = True
    assert fb.tick({}) == S
    assert low.status is None           # the lower-priority action was stopped


def test_repeat_restarts_its_child():
    a = Steps("a", 1)
    rep = Repeat("rep", Sequence("seq", [a], memory=True))
    for _ in range(3):
        assert rep.tick({}) == R
    assert rep.laps == 3 and a.starts == 3


def test_status_changes_are_reported_once():
    changes = []
    tree = BehaviorTree(Sequence("root", [Steps("a", 3)]), lambda n, old, new: changes.append((n.name, old, new)))
    for _ in range(3):
        tree.tick({})
    assert [c for c in changes if c[0] == "a"] == [("a", None, R), ("a", R, S)]


def test_mission_order_is_rocks_then_load_then_deliver():
    mission = build_tree().children[0]
    assert mission.memory
    assert [c.name for c in mission.children] == ["GoTo ROCKS", "Load a stone", "Deliver the stone"]
    assert [c.name for c in mission.children[2].children] == [f"Deliver {c.upper()}" for c in BUCKET_TAGS]


def bb_with(seen, now=100.0, cargo=None):
    return {"now": now, "cmd": (0.0, 0.0), "cargo": cargo, "cargo_cmd": None,
            "seen": {i: {"t": now, "x_err": x, "distance": d} for i, (x, d) in seen.items()}}


def test_robot_searches_when_target_not_visible():
    tree = BehaviorTree(build_tree())
    bb = bb_with({})
    tree.tick(bb)
    assert bb["cmd"][0] == 0 and bb["cmd"][1] > 0           # turning on the spot
    assert tree.active_path().endswith("Search for ROCKS")


def test_robot_drives_to_visible_target_and_steers_toward_it():
    tree = BehaviorTree(build_tree())
    bb = bb_with({1: (0.2, 2.0)})                            # ROCKS tag a bit to the right, 2 m away
    tree.tick(bb)
    v, w = bb["cmd"]
    assert v > 0 and w < 0                                   # forward, turning right
    assert tree.active_path().endswith("Drive to ROCKS")


def test_at_the_rocks_it_asks_for_a_stone_and_waits_for_it():
    tree = BehaviorTree(build_tree())
    bb = bb_with({1: (0.0, STOP_AT_ROCKS - 0.05)})           # arrived at the rocks
    tree.tick(bb)
    assert tree.active_path().endswith("Load a stone")
    assert bb["cargo_cmd"] == "load" and bb["cmd"] == (0.0, 0.0)
    bb = bb_with({}, now=100.0 + HANDOVER_TIME + 0.1)        # no stone reported yet: keep waiting
    tree.tick(bb)
    assert tree.active_path().endswith("Load a stone")


def test_it_goes_to_the_bucket_of_the_colour_it_carries():
    for colour, tag in BUCKET_TAGS.items():
        tree = BehaviorTree(build_tree())
        tree.tick(bb_with({1: (0.0, STOP_AT_ROCKS - 0.05)}))                  # at the rocks: load
        bb = bb_with({tag: (0.1, 3.0)}, now=100.0 + HANDOVER_TIME + 0.1, cargo=colour)
        tree.tick(bb)                                                          # loaded, bucket tag in view
        assert tree.active_path().endswith(f"Drive to {colour.upper()}"), tree.active_path()
        assert bb["cmd"][0] > 0


def test_unloading_finishes_the_lap_and_it_goes_back_to_the_rocks():
    tree = BehaviorTree(build_tree())
    tree.tick(bb_with({1: (0.0, 1.0)}))                                        # load
    tree.tick(bb_with({3: (0.0, 0.7)}, now=104.0, cargo="green"))              # at GREEN: unload
    assert tree.active_path().endswith("Unload the GREEN stone")
    tree.tick(bb_with({}, now=108.0, cargo=None))                              # stone gone, 4 s later
    assert tree.root.laps == 1
    tree.tick(bb_with({}, now=108.1))
    assert tree.active_path().endswith("Search for ROCKS")


def test_load_fails_if_no_stone_ever_comes():
    tree = BehaviorTree(build_tree())
    tree.tick(bb_with({1: (0.0, 1.0)}))
    assert tree.tick(bb_with({}, now=200.0)) == F            # e.g. the pile is empty
