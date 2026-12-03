"""The mission as a behaviour tree (tier 3): *what* to do next, never *how* to move.

The tree, read straight off build_tree() below. Two priorities, the first one wins:
    Recharge    if the battery is low: GoTo CHARGER, then charge until it is nearly full
    mission     1. Have a stone    already carrying one? Else GoTo ROCKS and load one
                2. Deliver it      one branch per colour: "Carrying RED? -> GoTo RED -> Unload", ...
    then repeat.
Why rocks first? Because getting a stone comes first in the mission Sequence. Which bucket? The
branch whose "Carrying <colour>?" check matches what the cargo sensor reports. Why can the charger
interrupt everything? Because Recharge is left of the mission in the top Fallback.

Every GoTo is the same subtree (go_to below): arrived? / drive to it (seen in the last
TAG_MEMORY_S) / search for it. Avoiding obstacles is not a decision of the tree: the drive skill
is a Braitenberg vehicle that steers round them by itself, as a reflex.

The leaves are of two kinds only:
    Condition   a question about the read-only percepts: "See ROCKS?", "Carrying RED?"
    Skill       asks tier 2 to run a skill: Skill("Drive to ROCKS", "approach_tag", tag=1, stop_at=1.25)
                and returns the status the skills process reports for *that* goal.
No leaf computes a speed or touches a motor or the gripper. The robot knows no coordinates: only
what each tag means and how close to stop.
"""
import itertools

from common.topics import TAG_MEMORY_S

from .bt import Action, Condition, Fallback, Repeat, Sequence, Status

# ---------------------------------------------------------------------------- what the robot knows
TAG_NAMES = {1: "ROCKS", 2: "RED", 3: "GREEN", 4: "BLUE", 5: "CHARGER"}   # what each printed tag means
ROCKS_TAG = 1
CHARGER_TAG = 5
BUCKET_TAGS = {"red": 2, "green": 3, "blue": 4}            # stone colour -> the tag of its bucket
# The ROCKS tag stands behind the pile, about 0.9 m behind its front edge.
# Stopping 1.25 m from the tag leaves the bumper ~35 cm short of the rocks: the robot turns
# around there, and while it turns its rear corners swing ~20 cm further out than its bumper.
# (These two depend on where the tags hang *and* on the robot's size: see docs/porting.md.)
STOP_AT_ROCKS = 1.25
STOP_AT_BUCKET = 0.80     # the bucket tags hang above the buckets; 0.80 m keeps the bumper clear
STOP_AT_CHARGER = 0.60    # the CHARGER tag stands behind the charging pad: 0.60 m puts the robot on it
# The ROCKS sign is the world's hub: it can be seen from everywhere, and from 2 m in front of it the
# robot can turn and see the buckets (through the door) and the charger. Those can't be seen from
# everywhere (the charger not from inside the building, the buckets not from the charger), so a
# robot that can't find one goes there first and looks from there.
LOOK_FROM = (ROCKS_TAG, 2.0)

BATTERY_LOW = 0.25        # below this, go and charge (the most important thing to do)
BATTERY_FULL = 0.95       # charge until this much


SKILL_ANSWER_TIMEOUT = 2.0   # s without a status for our goal -> the skills process is gone: FAILURE


# ---------------------------------------------------------------------------- leaves
def close_to(tag_id, stop_at):
    """Condition: the tag is visible and nearer than stop_at."""
    return lambda p: p.visible(tag_id) and p.distance(tag_id) <= stop_at


def battery_low(p):
    level = p.battery_level()
    return level is not None and level < BATTERY_LOW


class Skill(Action):
    """A leaf that asks the skills process (tier 2) to run one skill.

    start()  makes a new goal {goal_id, skill, params}, with a goal_id no earlier goal had;
    run()    returns the status the skills process reports for *this* goal_id. Reports for older
             goals are ignored. RUNNING until the first report arrives; FAILURE if none arrives
             for SKILL_ANSWER_TIMEOUT s.
    The goal is not sent from here: the planner loop asks the tree for its running leaf after the
    tick and sends that leaf's goal (planner/__main__.py).
    """
    _ids = itertools.count(1)

    def __init__(self, name, skill, **params):
        super().__init__(name)
        self.skill, self.params = skill, params
        self.goal = None

    def start(self, p):
        self.goal = {"goal_id": next(Skill._ids), "skill": self.skill, "params": self.params}
        self.t_answer = p.now

    def run(self, p):
        s = p.skill
        if s is not None and s["goal_id"] == self.goal["goal_id"] and p.now - s["t"] < SKILL_ANSWER_TIMEOUT:
            self.t_answer = p.now
            return Status(s["status"])
        if p.now - self.t_answer > SKILL_ANSWER_TIMEOUT:
            return Status.FAILURE
        return Status.RUNNING


# ---------------------------------------------------------------------------- the tree
def go_to(tag_id, stop_at, look_from=None, or_when=None):
    """GoTo <place>, three choices, the first that applies wins:
        At <place>?           arrived: SUCCESS
        Approach <place>      the tag was seen in the last TAG_MEMORY_S: drive to it. The drive skill
                              steers round obstacles by itself, and while the tag is out of view it
                              steers by where it was last seen.
        Search for <place>    look around (and move) until it is in view
    look_from=(tag, stop_at): search from in front of that tag, because <place> can't be seen
    from everywhere. Getting there is a GoTo of its own.
    or_when=(text, condition): another way to know the robot has arrived, e.g. "charging"."""
    name = TAG_NAMES[tag_id]
    arrived = Condition(f"At {name}? (≤ {stop_at:.2f} m)", close_to(tag_id, stop_at))
    if or_when is not None:
        text, fn = or_when
        near = close_to(tag_id, stop_at)
        arrived = Condition(f"At {name}? (≤ {stop_at:.2f} m, or {text})", lambda p: near(p) or fn(p))
    search = Skill(f"Search for {name}", "search", tag=tag_id)
    if look_from is not None:
        search = Sequence(f"Look for {name} from {TAG_NAMES[look_from[0]]}", [
            go_to(*look_from), search], memory=True)
    return Fallback(f"GoTo {name}", [
        arrived,
        Sequence(f"Approach {name}", [
            Condition(f"Seen {name}? (in the last {TAG_MEMORY_S:.0f} s)", lambda p: p.seen_within(tag_id, TAG_MEMORY_S)),
            Skill(f"Drive to {name}", "approach_tag", tag=tag_id, stop_at=stop_at),
        ]),
        search,
    ])


def deliver(colour):
    """Deliver <COLOUR>: only if that is what the robot carries; then go to its bucket, unload.
    With memory: once "Carrying?" has passed it isn't re-checked, so the branch can finish
    the unload (after which the robot carries nothing)."""
    name = colour.upper()
    return Sequence(f"Deliver {name}", [
        Condition(f"Carrying {name}?", lambda p: p.cargo == colour),
        go_to(BUCKET_TAGS[colour], STOP_AT_BUCKET, look_from=LOOK_FROM),
        Skill(f"Unload the {name} stone", "unload"),
    ], memory=True)


def recharge():
    """Recharge: only if the battery is low; then go to the charger and charge. With memory: once
    "Battery low?" has passed it isn't re-checked, so the robot charges until BATTERY_FULL."""
    return Sequence("Recharge", [
        Condition(f"Battery low? (< {BATTERY_LOW:.0%})", battery_low),
        # the battery saying "charging" is the robot's charging contacts: it is on the charger
        go_to(CHARGER_TAG, STOP_AT_CHARGER, look_from=LOOK_FROM, or_when=("charging", lambda p: p.charging())),
        Skill(f"Charge to {BATTERY_FULL:.0%}", "charge", until=BATTERY_FULL),
    ], memory=True)


def build_tree():
    """Recharge comes first: while it runs, the mission waits (and starts over afterwards, which is
    why getting a stone begins with "Carrying a stone?")."""
    return Repeat("forever", Fallback("priorities", [
        recharge(),
        Sequence("mission", [
            Fallback("Have a stone", [
                Condition("Carrying a stone?", lambda p: p.cargo is not None),
                Sequence("Fetch a stone", [
                    go_to(ROCKS_TAG, STOP_AT_ROCKS),
                    Skill("Load a stone", "load"),
                ], memory=True),
            ]),
            Fallback("Deliver the stone", [deliver(colour) for colour in BUCKET_TAGS]),
        ], memory=True),
    ]))
