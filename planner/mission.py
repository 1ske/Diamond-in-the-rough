"""The mission as a behaviour tree (tier 3): *what* to do next, never *how* to move.

The mission, read straight off the tree (build_tree below):
    1. GoTo ROCKS          drive to the ROCKS tag (it stands behind the pile)
    2. Load a stone        ask for a stone; the world puts a random one on the robot
    3. Deliver the stone   one branch per colour: "Carrying RED? -> GoTo RED -> Unload", ...
    then repeat.
Why rocks first? Because step 1 comes first in the mission Sequence. Which bucket? The branch
whose "Carrying <colour>?" check matches what the cargo sensor reports.

The leaves are of two kinds only:
    Condition   a question about the read-only percepts: "See ROCKS?", "Carrying RED?"
    Skill       asks tier 2 to run a skill: Skill("Drive to ROCKS", "approach_tag", tag=1, stop_at=1.25)
                and returns the status the skills process reports for *that* goal.
No leaf computes a speed or touches a motor or the gripper. The robot knows no coordinates: only
what each tag means and how close to stop.
"""
import itertools

from .bt import Action, Condition, Fallback, Repeat, Sequence, Status

# ---------------------------------------------------------------------------- what the robot knows
TAG_NAMES = {1: "ROCKS", 2: "RED", 3: "GREEN", 4: "BLUE"}   # what each printed tag means
ROCKS_TAG = 1
BUCKET_TAGS = {"red": 2, "green": 3, "blue": 4}            # stone colour -> the tag of its bucket
# The ROCKS tag stands behind the pile, about 0.9 m behind its front edge.
# Stopping 1.25 m from the tag leaves the bumper ~35 cm short of the rocks: the robot turns
# around there, and while it turns its rear corners swing ~20 cm further out than its bumper.
# (These two depend on where the tags hang *and* on the robot's size: see docs/porting.md.)
STOP_AT_ROCKS = 1.25
STOP_AT_BUCKET = 0.80     # the bucket tags hang above the buckets; 0.80 m keeps the bumper clear

SKILL_ANSWER_TIMEOUT = 2.0   # s without a status for our goal -> the skills process is gone: FAILURE


# ---------------------------------------------------------------------------- leaves
def visible(tag_id):
    """Condition: the tag was seen recently (topics.TAG_FRESH_S)."""
    return lambda p: p.visible(tag_id)


def close_to(tag_id, stop_at):
    """Condition: the tag is visible and nearer than stop_at."""
    return lambda p: p.visible(tag_id) and p.distance(tag_id) <= stop_at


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
def go_to(tag_id, stop_at):
    """GoTo <place>: arrived? else, if the tag is visible, drive to it; else search for it."""
    name = TAG_NAMES[tag_id]
    return Fallback(f"GoTo {name}", [
        Condition(f"At {name}? (≤ {stop_at:.2f} m)", close_to(tag_id, stop_at)),
        Sequence(f"Approach {name}", [
            Condition(f"See {name}?", visible(tag_id)),
            Skill(f"Drive to {name}", "approach_tag", tag=tag_id, stop_at=stop_at),
        ]),
        Skill(f"Search for {name}", "search_turn"),
    ])


def deliver(colour):
    """Deliver <COLOUR>: only if that is what the robot carries; then go to its bucket, unload.
    With memory: once "Carrying?" has passed it isn't re-checked, so the branch can finish
    the unload (after which the robot carries nothing)."""
    name = colour.upper()
    return Sequence(f"Deliver {name}", [
        Condition(f"Carrying {name}?", lambda p: p.cargo == colour),
        go_to(BUCKET_TAGS[colour], STOP_AT_BUCKET),
        Skill(f"Unload the {name} stone", "unload"),
    ], memory=True)


def build_tree():
    return Repeat("forever", Sequence("mission", [
        go_to(ROCKS_TAG, STOP_AT_ROCKS),
        Skill("Load a stone", "load"),
        Fallback("Deliver the stone", [deliver(colour) for colour in BUCKET_TAGS]),
    ], memory=True))
