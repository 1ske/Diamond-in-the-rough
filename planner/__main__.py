"""Planner process (tier 3): ticks the mission tree and sends the goal of the skill it chose.

    python -m planner

    subscribes  skills/state           what the robot senses: tags seen, cargo, battery
                skills/status          how the current skill is doing
    Both come from tier 2. The planner reads no sensor and no perception itself: every message it
    gets or sends goes to or from the tier right below it (tests/test_rules.py checks that).
    publishes   skills/goal          {goal_id, skill, params}, every tick
                log/planner          one line per status change in the tree

Each tick (TICK_HZ times per second): sense -> decide -> send
    sense   copy the newest skills/state and skills/status into a read-only Percepts snapshot
    decide  tick the tree with it
    send    the running leaf's goal on skills/goal. No skill leaf running (e.g. the mission
            failed) -> the stand_still goal. Sending it every tick keeps the skills' lease alive:
            if this process dies, the skills stop the robot within 0.5 s.
It never publishes a twist or a gripper command (tests/test_rules.py checks that).
"""
import threading
import time

from common import topics
from common.bus import Bus

from .bt import BehaviorTree, Status
from .mission import Skill, build_tree
from .percepts import Percepts, Sighting

TICK_HZ = 10
STAND_STILL = {"goal_id": 0, "skill": "stand_still", "params": {}}


def next_goal(tree):
    """What the tree wants now: the goal of its running Skill leaf, else stand still."""
    leaf = tree.running_leaf()
    return leaf.goal if isinstance(leaf, Skill) else STAND_STILL


def main():
    bus = Bus("planner")
    lock = threading.Lock()
    seen, inbox = {}, {"cargo": None, "skill": None, "battery": None}   # the MQTT thread writes

    def on_state(topic, env, blob):
        now, d = time.time(), env["data"]
        with lock:                                # ages -> times on our own clock
            seen.clear()
            seen.update({int(k): Sighting(now - t["age"], t["x_err"], t["distance"]) for k, t in d["tags"].items()})
            inbox["cargo"], inbox["battery"] = d["cargo"], d["battery"]

    def on_status(topic, env, blob):
        with lock:
            inbox["skill"] = dict(env["data"], t=time.time())

    bus.subscribe(topics.SKILL_STATE, on_state)
    bus.subscribe(topics.SKILL_STATUS, on_status)
    bus.start()

    def on_change(node, old, new):
        if old is None and new == Status.FAILURE:
            return                                    # "not yet" on the first check is not news
        bus.log(f"{node.path}: {old.value if old else 'start'} → {new.value}")

    tree = BehaviorTree(build_tree(), on_change)
    bus.log("mission: GoTo ROCKS → load a stone → deliver it to the bucket of its colour → repeat; "
            "battery low → GoTo CHARGER and charge first")
    print(tree.ascii(), flush=True)

    period, failed = 1.0 / TICK_HZ, False
    while True:
        t0 = time.time()
        with lock:                                                            # sense
            p = Percepts.snapshot(t0, seen, inbox["cargo"], inbox["skill"], inbox["battery"])
        if not failed and tree.tick(p) == Status.FAILURE:                     # decide
            bus.log("mission FAILED (the line above says which node gave up); standing still")
            failed = True
        bus.publish(topics.SKILL_GOAL, STAND_STILL if failed else next_goal(tree))   # send
        time.sleep(max(0.0, period - (time.time() - t0)))


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
