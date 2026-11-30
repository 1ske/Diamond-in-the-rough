# The behaviour tree: how the robot decides what to do

The behaviour tree is **tier 3, the planner** ([planner/](../planner/)). It decides *what* to do next: which skill to run, with which parameters. It never decides *how* to move. Steering, speeds and the gripper belong to the skills (tier 2, [skills/skills.py](../skills/skills.py)). How the three tiers fit together: [architecture.md](architecture.md).

## The mission in one sentence
Go to the rocks, get a stone, take it to the bucket of its colour, repeat.

That sentence *is* the tree, built in `build_tree()` in [planner/mission.py](../planner/mission.py):

```python
def build_tree():
    return Repeat("forever", Sequence("mission", [
        go_to(ROCKS_TAG, STOP_AT_ROCKS),
        Skill("Load a stone", "load"),
        Fallback("Deliver the stone", [deliver(colour) for colour in BUCKET_TAGS]),
    ], memory=True))
```

**Why does it go to the rocks first?** Because `go_to(ROCKS)` is the first step of the mission Sequence, which runs its steps in order.

**How does it know which bucket?** Two pieces work together:
- **The cargo sensor** reports the colour of the stone the robot carries.
- **"Deliver the stone"** has one branch per colour. Only the branch whose "Carrying <colour>?" check matches can run.

**Who picks the colour?** Not the robot. At the rocks the robot asks for a stone, and the world (the simulated gripper, [hardware/gripper.py](../hardware/gripper.py)) puts a random one from the pile on its back. The robot finds out what it got by reading the cargo sensor, just as it finds tags by reading the camera.

What the planner knows, all at the top of `mission.py`:
```python
TAG_NAMES = {1: "ROCKS", 2: "RED", 3: "GREEN", 4: "BLUE"}   # what each printed tag means
BUCKET_TAGS = {"red": 2, "green": 3, "blue": 4}            # stone colour -> the tag of its bucket
STOP_AT_ROCKS = 1.25      # the ROCKS sign stands behind the pile
STOP_AT_BUCKET = 0.80     # the bucket tags hang above the buckets
```
No speeds, no gains, no robot sizes. Those are in the robot profile ([robots/pioneer_p3dx.toml](../robots/pioneer_p3dx.toml)), which the planner never reads.

## Behaviour trees in 1 minute
The tree is *ticked* 10 times per second, starting at the root. Every node answers **SUCCESS**, **FAILURE** or **RUNNING** (not done yet, tick me again).

| Node | Symbol | Rule |
|---|---|---|
| **Sequence** | → | Do these in order. Ticks children left to right and stops at the first one that doesn't succeed. With *memory* (→\*), children that already succeeded are skipped on the next tick. |
| **Fallback** | ? | Try these in order. Ticks children left to right and stops at the first one that doesn't fail. Without memory, it starts at the first child on every tick, so a higher-priority child takes over as soon as it can. |
| **Condition** | ⬭ | A yes/no question about what the robot senses. SUCCESS or FAILURE, never RUNNING. |
| **Skill** (an Action) | ▭ | Asks the skills process to run one skill, and answers with the status the skill reports. |
| **Repeat** | ↻ | When its child succeeds, start it again. |

The engine is under 200 lines, a third of them comments: [planner/bt.py](../planner/bt.py).

## Inputs and outputs: why there is no blackboard any more
A classic behaviour tree shares one *blackboard*: a dict that every node can read *and write*. Earlier versions of this robot did that. The sensor readings and the motor command lived in the same dict, so any node could change anything. A drive action wrote `bb["cmd"] = (v, w)`, and a hand-over wrote `bb["cargo_cmd"]` in one method and read `bb["cargo"]` in another.

Now the planner's inputs and outputs are kept apart:

| | What | Where |
|---|---|---|
| **Input** | `Percepts`: a snapshot of the newest tag sightings, the cargo reading and the newest skill status. *Frozen*: `p.cargo = "red"` raises an error. | [planner/percepts.py](../planner/percepts.py) |
| **Output** | The goal of the one Skill leaf that is RUNNING: `{goal_id, skill, params}`. The loop asks the tree for it after the tick (`running_leaf()`) and sends it on `skills/goal`. | [planner/\_\_main\_\_.py](../planner/__main__.py) |

A condition can only read. A Skill leaf only holds its own goal. Nothing a node does can change what another node sees in the same tick.

## The tree

```mermaid
flowchart TD
    R(["↻ Repeat: forever"]) --> M["→* Sequence: mission"]

    M --> G0{"? GoTo ROCKS"}
    M --> L["▭ Load a stone<br/>skill: load"]
    M --> D{"? Deliver the stone"}

    D --> DR["→* Deliver RED"]
    D --> DG["→* Deliver GREEN"]
    D --> DB["→* Deliver BLUE"]

    DR --> CR(["⬭ Carrying RED?"])
    DR --> GR{"? GoTo RED"}
    DR --> UR["▭ Unload the RED stone<br/>skill: unload"]

    DG --> CG(["⬭ Carrying GREEN?"])
    DG --> GG{"? GoTo GREEN"}
    DG --> UG["▭ Unload the GREEN stone<br/>skill: unload"]

    DB --> CB(["⬭ Carrying BLUE?"])
    DB --> GB{"? GoTo BLUE"}
    DB --> UB["▭ Unload the BLUE stone<br/>skill: unload"]
```

Every **GoTo** is the same small subtree, here for the rocks:

```mermaid
flowchart TD
    G{"? GoTo ROCKS"} --> C(["⬭ At ROCKS? (≤ 1.25 m)"])
    G --> A["→ Approach ROCKS"]
    G --> S["▭ Search for ROCKS<br/>skill: search_turn"]
    A --> V(["⬭ See ROCKS?"])
    A --> DR["▭ Drive to ROCKS<br/>skill: approach_tag(tag=1, stop_at=1.25)"]
```

It reads as one sentence: *"Am I there? If not: can I see it? Then drive to it. If not: turn around until I see it."*

The *reactive* part stays in the tree. The search skill never stops by itself when the tag shows up. The tree sees "See ROCKS?" turn true on its next tick, and the higher-priority Approach branch takes over. That replaces the search goal with an approach goal.

**Why the Deliver branches have memory (→\*):** "Carrying RED?" is only true until the stone is unloaded. Without memory, the branch would re-check it on the next tick, see "not carrying RED any more", and fail just as the unload finishes. With memory, a check that has passed isn't asked again until the branch starts over.

## How a Skill leaf talks to tier 2
```
start()   new goal: {goal_id: 5, skill: "approach_tag", params: {tag: 4, stop_at: 0.8}}
          (every start gets a goal_id no earlier goal had)
run()     the newest skills/status for goal_id 5?  ->  its status (RUNNING / SUCCESS / FAILURE)
          only status reports for older goals?      ->  RUNNING (they're ignored)
          no report for 5 within 2 s?               ->  FAILURE: the skills process is gone
```
The planner sends the running leaf's goal **every tick**, even when nothing changed. That's a *lease*: if the planner dies, the goals stop, and the skills stop the robot within 0.5 s. When no Skill leaf runs (between two laps, or after the mission failed), it sends `stand_still`.

## What gets logged
The planner doesn't print every tick. It logs a line **only when a node's status changes**, with the node's path from the top of the tree (the `forever` root is left out):

```
[planner] mission › GoTo ROCKS › Approach ROCKS › Drive to ROCKS: start → RUNNING
```

`start` means the node had no status yet, either because it's the first tick or because it was reset (a new lap, or a higher-priority branch took over). One exception: a condition that answers "no" the first time it is asked isn't logged, because a first "no" isn't news.

The skills process adds one line when a goal starts and one when it ends, with *why* it ended:
```
[skills] goal 5: approach_tag(tag=4, stop_at=0.8)
[skills] goal 5: approach_tag SUCCESS (0.80 m from tag 4)
```

So every decision traces to one tree node (`[planner]`). How it went traces to one goal (`[skills]`), and what the world did to one driver (`[gripper]`, `[cargo_sensor]`). The planner also prints the whole tree as text (`BehaviorTree.ascii()`) to its terminal when it starts.

## A walk through one lap
These are real log lines from a run. They appear in CoppeliaSim's log window. The paths are shortened here: the real lines start with `mission ›`.

| What happens | What the tree does | Log |
|---|---|---|
| Start, facing the pile | "At ROCKS?" and "See ROCKS?" fail (no image yet), so the Fallback falls through to **Search**. | `GoTo ROCKS › Search for ROCKS: start → RUNNING`, `[skills] goal 1: search_turn()` |
| Tag 1 appears | "See ROCKS?" succeeds, so **Approach** takes over. Its goal replaces the search goal. | `See ROCKS?: FAILURE → SUCCESS`, `Drive to ROCKS: start → RUNNING`, `[skills] goal 2: approach_tag(tag=1, stop_at=1.25)` |
| 1.25 m from the ROCKS sign, bumper ~35 cm from the rocks | GoTo ROCKS succeeds, and the mission moves on to **Load a stone**. | `At ROCKS? (≤ 1.25 m): FAILURE → SUCCESS`, `Load a stone: start → RUNNING`, `[skills] goal 3: load()` |
| The load skill asks the gripper; the gripper hands over a random stone | The cargo *sensor* sees a BLUE stone. After 3 s the skill reports SUCCESS. | `[gripper] loaded a BLUE stone (11 left in the pile)`, `[cargo_sensor] sees a BLUE stone on the robot`, `[skills] goal 3: load SUCCESS (cargo sensor: blue)` |
| "Deliver the stone" starts | Deliver RED and Deliver GREEN fail silently (a first "no"). "Carrying BLUE?" succeeds, so that branch runs. The BLUE tag is behind the robot, so it **searches**. | `Carrying BLUE?: start → SUCCESS`, `GoTo BLUE › Search for BLUE: start → RUNNING` |
| The BLUE tag is seen through the door | **Drive to BLUE** (the RED and GREEN tags are in view too, and are ignored). | `See BLUE?: FAILURE → SUCCESS`, `[skills] goal 5: approach_tag(tag=4, stop_at=0.8)` |
| 0.80 m from the BLUE tag | **Unload**: the skill asks the gripper, and the world drops the stone into the nearest bucket. | `[skills] goal 5: approach_tag SUCCESS (0.80 m from tag 4)`, `Unload the BLUE stone: start → RUNNING`, `[gripper] dropped the BLUE stone into the BLUE bucket (right bucket)` |
| The cargo sensor says "nothing" | Unload succeeds, then Deliver BLUE, then the mission. **Repeat** starts it again with GoTo ROCKS. For that one tick no Skill leaf runs, so the planner sends `stand_still`. | `[skills] goal 6: unload SUCCESS (cargo sensor: nothing)`, `mission: RUNNING → SUCCESS`, `[skills] goal 0: stand_still()` |

**When a skill fails, the tree recovers.** On one run the robot lost sight of the GREEN tag in the doorway. The skill reported `approach_tag FAILURE (tag 3 not seen for 1.0 s)`. "See GREEN?" was false as well, so the GoTo Fallback moved on to **Search**. The robot turned, found the tag again, and delivered the stone.

**When things go wrong:**
- **A tag never shows up:** the `search_turn` skill fails after a little more than a full turn (1.1 × 2π / 0.5 rad/s ≈ 14 s). Then the mission fails, and the log says `Search for X: RUNNING → FAILURE`.
- **No stone comes** (e.g. the pile is empty after 12 stones, or the robot stopped too far from the pile): the `load` skill fails after 8 s. The gripper's log line says why, e.g. `not loading: there are no stones left in the pile`.
- **The unload is refused** (no bucket within 1.2 m): the cargo sensor still sees the stone, so `unload` fails after 8 s.
- **The skills process is gone:** no status for the running goal for 2 s, so that Skill leaf fails.

Once the mission fails, the planner logs `mission FAILED (the line above says which node gave up); standing still`. It stops ticking the tree and sends `stand_still` on every tick. To try again, restart the planner (or `run.py`). To refill the pile, stop and restart the simulation.

## How it knows it's close enough

![How the robot knows it's close enough: the closer the tag, the bigger it looks in the camera](images/how_close.svg)

The robot has no map and no position. The only thing it can measure is **how big a tag looks**, and a tag looks bigger the closer it is.

1. **Perception** finds the tag's four corners and measures how tall it looks, in pixels: the average of its left and right edges ([perception/\_\_main\_\_.py](../perception/__main__.py)).
2. It turns that into a distance with the pinhole-camera rule:
   ```
   distance = f × 0.30 m / tag height in pixels
   f        = (640 px / 2) / tan(60° / 2) ≈ 554 px     the Pioneer camera's focal length in pixels
   ```
   The camera sends its resolution and field of view with every image, so this works for any camera (the DR20's 512 px, 75° camera gives f ≈ 334 px).
3. The newest distance for each tag arrives in the planner's `Percepts`. On every tick, the condition at the top of the GoTo subtree asks `distance ≤ stop_at`. The `approach_tag` skill makes the same check on its own copy of the same message, and reports SUCCESS there.

| Target | Condition | Stop distance | Tag looks this tall (Pioneer) | Next step |
|---|---|---|---|---|
| Rock pile | `At ROCKS? (≤ 1.25 m)` | `STOP_AT_ROCKS = 1.25` | ~133 px | `Load a stone` |
| A bucket | `At RED? (≤ 0.80 m)`, `At GREEN? …`, `At BLUE? …` | `STOP_AT_BUCKET = 0.80` | ~208 px | `Unload the … stone` |

While the condition says *no*, the GoTo Fallback moves on to **Approach** (drive at the tag) or **Search** (turn to find it). On the first tick it says *yes*, GoTo succeeds. The mission Sequence then starts the hand-over in that same tick, and the hand-over skill holds the robot still.

**Where 1.25 m and 0.80 m come from:** they were chosen when the world was designed, not measured by the robot. The ROCKS sign stands about 0.55 m behind the pile's centre, so 1.25 m from the sign puts the Pioneer right at the pile with room to turn. Each bucket's tag hangs directly above its bucket, so 0.80 m from the tag puts the robot right in front of it. These two numbers depend on where the tags hang *and* on the robot's size. That makes them the planner's one real tie to the robot: see [porting.md](porting.md).

The robot can't check that it really is close enough. It asks for the hand-over and waits for the cargo sensor. The simulated gripper ([hardware/gripper.py](../hardware/gripper.py)) only works if the robot is really within 1.2 m of the pile or bucket.

## How the skills steer
Moved out of the tree: this is tier 2 now, in [skills/skills.py](../skills/skills.py). Every number below comes from the `[skills]` section of the robot profile (here the Pioneer's).

![How the robot steers to the tag: keep the tag in the middle of the image, slow down when close](images/how_steer.svg)

- **approach_tag:** turn rate `w = −1.0 · x_err`, where `x_err` is −1 at the left image edge, 0 in the centre and +1 at the right edge. If the tag is right of centre, the robot turns right. `w` is kept within ±`max_turn`.
- **Forward speed:** `v = 0.8 · (distance − stop_at)`, kept between 0.05 and 0.35 m/s, then multiplied by `max(0, 1 − |x_err| / 0.5)`. The robot drives at full speed when the tag is centred, slower as the tag moves off-centre, and only turns when the tag is more than halfway to the image edge. So it turns first and then drives.
- **Arriving:** the skill reports SUCCESS at `distance ≤ stop_at` and holds still. The tree's "At X?" condition usually notices on the same tick.
- **search_turn:** `v = 0, w = 0.5 rad/s` (turning left on the spot), FAILURE after 1.1 turns.
- **load / unload:** `v = 0, w = 0`. Send `load` or `unload` on `robot/cmd/gripper` once, then wait until the cargo sensor confirms (and at least 3 s have passed).
- The base ([hardware/base.py](../hardware/base.py)) turns `(v, w)` into wheel speeds, and caps them at the robot's own wheel-speed limit, whoever sent them.

## Known limitations
- **No obstacle avoidance.** The robot drives straight at the tag it sees. The world is laid out so these lines are clear:
  - the ROCKS sign, the pile and the door are on one line;
  - the door is 1.6 m wide, so the lines to the outer buckets pass through it too.

  In test runs the robot stayed at least 15 cm from the rocks, walls and buckets.
- **It turns on the spot at the pile**, and the Pioneer's rear swings out about 20 cm further than its bumper. That's why `STOP_AT_ROCKS` leaves 35 cm in front of the bumper.
- **It always searches by turning left,** even when the tag is just to its right.
