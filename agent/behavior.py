"""Behavior: decides what the robot does, with a behaviour tree.

    python -m agent.behavior

The mission, read straight off the tree (build_tree below):
    1. GoTo ROCKS          drive to the ROCKS tag (it stands behind the pile)
    2. Load a stone        ask for a stone; the world puts a random one on the robot
    3. Deliver the stone   one branch per colour: "Carrying RED? -> GoTo RED -> Unload", ...
    then repeat.
Why rocks first? Because step 1 comes first in the mission Sequence. Which bucket? The branch
whose "Carrying <colour>?" check matches what the cargo sensor reports.
The robot knows no coordinates: only what each tag means and how close to stop.

Each tick (TICK_HZ times per second): sense -> think -> act
    sense  copy the newest tag sightings and the cargo reading into the blackboard (bb)
    think  tick the tree; the action that runs puts its wishes in bb["cmd"] / bb["cargo_cmd"]
    act    publish bb["cmd"] on robot/cmd/twist (no action ran -> (0, 0): stand still),
           and bb["cargo_cmd"] (load / unload) on robot/cmd/gripper when an action asked for it
"""
import math
import threading
import time

from common import topics
from common.bus import Bus

from .bt import Action, BehaviorTree, Condition, Fallback, Repeat, Sequence, Status

# ---------------------------------------------------------------------------- what the robot knows
TAG_NAMES = {1: "ROCKS", 2: "RED", 3: "GREEN", 4: "BLUE"}   # what each printed tag means
ROCKS_TAG = 1
BUCKET_TAGS = {"red": 2, "green": 3, "blue": 4}            # stone colour -> the tag of its bucket
# The ROCKS tag stands behind the pile, about 0.9 m behind its front edge.
# Stopping 1.25 m from the tag leaves the bumper ~35 cm short of the rocks: the robot turns
# around there, and while it turns its rear corners swing ~20 cm further out than its bumper.
STOP_AT_ROCKS = 1.25
STOP_AT_BUCKET = 0.80     # the bucket tags hang above the buckets; 0.80 m keeps the bumper clear
HANDOVER_TIME = 3.0       # s standing still while a stone is loaded / unloaded
HANDOVER_TIMEOUT = 8.0    # s: no confirmation from the cargo sensor by then -> FAILURE

# ---------------------------------------------------------------------------- tuning
TICK_HZ = 10
SEEN_FOR = 1.0            # s: a tag counts as visible if it was seen this recently (camera frames can be 0.2-0.5 s apart)
SEARCH_TURN = 0.5         # rad/s while searching (left turn)
MAX_SPEED = 0.35          # m/s
SLOW_DOWN = 0.8           # speed = SLOW_DOWN * (distance - stop_at), capped at MAX_SPEED ...
MIN_SPEED = 0.05          # ... but at least this, so the robot actually arrives
TURN_GAIN = 1.0           # rad/s of turn per unit of x_err (x_err = 1: tag at the image edge)


# ---------------------------------------------------------------------------- leaves
def visible(tag_id):
    """Condition: the tag was seen less than SEEN_FOR seconds ago."""
    def fn(bb):
        s = bb["seen"].get(tag_id)
        return s is not None and bb["now"] - s["t"] < SEEN_FOR
    return fn


def close_to(tag_id, stop_at):
    """Condition: the tag is visible and nearer than stop_at."""
    is_visible = visible(tag_id)
    return lambda bb: is_visible(bb) and bb["seen"][tag_id]["distance"] <= stop_at


class DriveToTag(Action):
    """Steer so the tag stays in the middle of the image, drive forward, slow down near it."""

    def __init__(self, name, tag_id, stop_at):
        super().__init__(name)
        self.tag_id, self.stop_at = tag_id, stop_at

    def run(self, bb):
        tag = bb["seen"][self.tag_id]
        w = -TURN_GAIN * tag["x_err"]                         # tag right of centre -> turn right
        v = min(MAX_SPEED, max(MIN_SPEED, SLOW_DOWN * (tag["distance"] - self.stop_at)))
        v *= max(0.0, 1.0 - abs(tag["x_err"]) / 0.5)          # far off-centre: turn first, then drive
        bb["cmd"] = (v, w)
        return Status.RUNNING                                 # "arrived" is the Close-to condition's job


class SearchTurn(Action):
    """Turn on the spot. FAILURE after a full turn without the tag showing up."""

    def start(self, bb):
        self.t0 = bb["now"]

    def run(self, bb):
        if bb["now"] - self.t0 > 1.1 * 2 * math.pi / SEARCH_TURN:
            return Status.FAILURE
        bb["cmd"] = (0.0, SEARCH_TURN)
        return Status.RUNNING


class HandOver(Action):
    """Stand still and ask the world to load or unload a stone (robot/cmd/gripper).
    SUCCESS once the cargo sensor confirms it and HANDOVER_TIME has passed;
    FAILURE if there is no confirmation within HANDOVER_TIMEOUT (e.g. the pile is empty)."""

    def __init__(self, name, action):
        super().__init__(name)
        self.action = action                                   # "load" or "unload"

    def start(self, bb):
        self.t0 = bb["now"]
        bb["cargo_cmd"] = self.action

    def run(self, bb):
        bb["cmd"] = (0.0, 0.0)
        if self.action == "load":
            confirmed = bb["cargo"] is not None
        else:
            confirmed = bb["cargo"] is None
        waited = bb["now"] - self.t0
        if confirmed and waited >= HANDOVER_TIME:
            return Status.SUCCESS
        if waited > HANDOVER_TIMEOUT:
            return Status.FAILURE
        return Status.RUNNING


# ---------------------------------------------------------------------------- the tree
def go_to(tag_id, stop_at):
    """GoTo <place>: arrived? else, if the tag is visible, drive to it; else search for it."""
    name = TAG_NAMES[tag_id]
    return Fallback(f"GoTo {name}", [
        Condition(f"At {name}? (≤ {stop_at:.2f} m)", close_to(tag_id, stop_at)),
        Sequence(f"Approach {name}", [
            Condition(f"See {name}?", visible(tag_id)),
            DriveToTag(f"Drive to {name}", tag_id, stop_at),
        ]),
        SearchTurn(f"Search for {name}"),
    ])


def deliver(colour):
    """Deliver <COLOUR>: only if that is what the robot carries; then go to its bucket, unload.
    With memory: once "Carrying?" has passed it isn't re-checked, so the branch can finish
    the unload (after which the robot carries nothing)."""
    name = colour.upper()
    return Sequence(f"Deliver {name}", [
        Condition(f"Carrying {name}?", lambda bb: bb["cargo"] == colour),
        go_to(BUCKET_TAGS[colour], STOP_AT_BUCKET),
        HandOver(f"Unload the {name} stone", "unload"),
    ], memory=True)


def build_tree():
    return Repeat("forever", Sequence("mission", [
        go_to(ROCKS_TAG, STOP_AT_ROCKS),
        HandOver("Load a stone", "load"),
        Fallback("Deliver the stone", [deliver(colour) for colour in BUCKET_TAGS]),
    ], memory=True))


# ---------------------------------------------------------------------------- process
def main():
    bus = Bus("behavior")
    inbox = {}                                        # newest messages (the MQTT thread writes)
    lock = threading.Lock()

    def on_tags(topic, env, blob):
        with lock:
            inbox["tags"] = env["data"]["tags"]

    def on_cargo(topic, env, blob):
        with lock:
            inbox["cargo"] = env["data"]["stone"]

    bus.subscribe(topics.TAGS, on_tags)
    bus.subscribe(topics.CARGO, on_cargo)
    bus.start()

    def on_change(node, old, new):
        if old is None and new == Status.FAILURE:
            return                                    # "not yet" on the first check is not news
        bus.log(f"{node.path}: {old.value if old else 'start'} → {new.value}")

    tree = BehaviorTree(build_tree(), on_change)
    bb = {"seen": {}, "now": time.time(), "cmd": (0.0, 0.0), "cargo": None, "cargo_cmd": None}
    bus.log("mission: GoTo ROCKS → load a stone → deliver it to the bucket of its colour → repeat")
    print(tree.ascii(), flush=True)

    period, done = 1.0 / TICK_HZ, False
    while True:
        t0 = time.time()
        # sense
        bb["now"] = t0
        with lock:
            tags = inbox.pop("tags", [])
            if "cargo" in inbox:
                bb["cargo"] = inbox.pop("cargo")
        for t in tags:
            bb["seen"][t["id"]] = {"t": t0, "x_err": t["x_err"], "distance": t["distance"]}
        # think
        bb["cmd"] = (0.0, 0.0)
        if not done:
            status = tree.tick(bb)
            if status == Status.FAILURE:
                bus.log("mission FAILED (the line above says which node gave up); standing still")
                done = True
        # act
        v, w = bb["cmd"]
        bus.publish(topics.TWIST, {"v": round(v, 3), "w": round(w, 3)})
        if bb["cargo_cmd"]:
            bus.publish(topics.GRIPPER_CMD, {"action": bb["cargo_cmd"]}, qos=1)
            bb["cargo_cmd"] = None
        time.sleep(max(0.0, period - (time.time() - t0)))


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
