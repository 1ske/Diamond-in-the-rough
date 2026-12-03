# The behaviour tree: how the robot decides what to do

The behaviour tree is **tier 3, the planner** ([planner/](../planner/)). It decides *what* to do next: which skill to run, with which parameters. It never decides *how* to move. Steering, speeds and the gripper belong to the skills (tier 2, [skills/skills.py](../skills/skills.py)). How the three tiers fit together: [architecture.md](architecture.md).

## The mission in two sentences
If the battery is low, charge it first. Otherwise: go to the rocks, get a stone, take it to the bucket of its colour, repeat.

Those sentences *are* the tree, built in `build_tree()` in [planner/mission.py](../planner/mission.py):

```python
def build_tree():
    return Repeat("forever", Fallback("priorities", [
        recharge(),                          # Battery low? → GoTo CHARGER → Charge to 95 %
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
```

**Why does charging come first?** Because `recharge()` is left of the mission in the top Fallback, which tries its children in order on every tick. While the battery is fine, "Battery low?" fails, so the Fallback moves on to the mission. As soon as it is low, Recharge takes over, and the Fallback resets the mission.

**Why "Have a stone"?** Because of that reset: after charging, the mission starts over. A robot that was carrying a stone when the battery ran low must not drive back to the rocks; "Carrying a stone?" sends it straight on to Deliver.

**Why does it go to the rocks first?** Because getting a stone is the first step of the mission Sequence, which runs its steps in order.

**How does it know which bucket?** Two pieces work together:
- **The cargo sensor** reports the colour of the stone the robot carries (passed on to the planner by the skills).
- **"Deliver the stone"** has one branch per colour. Only the branch whose "Carrying <colour>?" check matches can run.

**Who picks the colour?** Not the robot. At the rocks the robot asks for a stone, and the world (the simulated gripper, [hardware/gripper.py](../hardware/gripper.py)) puts a random one from the pile on its back. The robot finds out what it got by reading the cargo sensor, just as it finds tags by reading the camera.

What the planner knows, all at the top of `mission.py`:
```python
TAG_NAMES = {1: "ROCKS", 2: "RED", 3: "GREEN", 4: "BLUE", 5: "CHARGER"}   # what each printed tag means
BUCKET_TAGS = {"red": 2, "green": 3, "blue": 4}            # stone colour -> the tag of its bucket
STOP_AT_ROCKS = 1.25      # the ROCKS sign stands behind the pile
STOP_AT_BUCKET = 0.80     # the bucket tags hang above the buckets
STOP_AT_CHARGER = 0.60    # the CHARGER tag stands behind the charging pad
LOOK_FROM = (ROCKS_TAG, 2.0)   # the ROCKS sign is seen from everywhere; from 2 m in front of it, everything else is
BATTERY_LOW, BATTERY_FULL = 0.25, 0.95
```
Plus one number shared with the skills, in [common/topics.py](../common/topics.py): `TAG_MEMORY_S = 10.0`, how long a tag out of view still counts as "Seen X?" (and is driven to by memory).
Obstacles are not the planner's business at all: the drive skill steers round them by itself.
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
| **Input** | `Percepts`: a snapshot of the newest `skills/state` (tags seen, cargo, battery, as the skills report them) and the newest skill status. Everything comes from tier 2; the planner reads no sensor itself. *Frozen*: `p.cargo = "red"` raises an error. | [planner/percepts.py](../planner/percepts.py) |
| **Output** | The goal of the one Skill leaf that is RUNNING: `{goal_id, skill, params}`. The loop asks the tree for it after the tick (`running_leaf()`) and sends it on `skills/goal`. | [planner/\_\_main\_\_.py](../planner/__main__.py) |

A condition can only read. A Skill leaf only holds its own goal. Nothing a node does can change what another node sees in the same tick.

## The tree

```mermaid
flowchart TD
    R(["↻ Repeat: forever"]) --> P{"? priorities"}
    P --> RC["→* Recharge"]
    P --> M["→* Sequence: mission"]

    RC --> BL(["⬭ Battery low? (< 25%)"])
    RC --> GC{"? GoTo CHARGER<br/>(look for it from ROCKS)"}
    RC --> CH["▭ Charge to 95%<br/>skill: charge"]

    M --> H{"? Have a stone"}
    H --> CS(["⬭ Carrying a stone?"])
    H --> F["→* Fetch a stone"]
    F --> G0{"? GoTo ROCKS"}
    F --> L["▭ Load a stone<br/>skill: load"]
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
    G --> S["▭ Search for ROCKS<br/>skill: search(tag=1)"]
    A --> V(["⬭ Seen ROCKS? (in the last 10 s)"])
    A --> DR["▭ Drive to ROCKS<br/>skill: approach_tag(tag=1, stop_at=1.25)<br/>(Braitenberg: to the tag, round obstacles)"]
```

It reads as one sentence: *"Am I there? If not: have I seen it lately? Then drive to it. Otherwise look for it."*

- **There is no avoidance node.** Going round obstacles is a reflex of the drive skill, a Braitenberg vehicle: the tag pulls, obstacles push, summed on every tick. An earlier version had "Obstacle in the way? → go around it" here, switching between two skills; each switch flipped the steering, and the robot zig-zagged round the cylinder. See [README](../README.md#how-it-avoids-obstacles-braitenberg).
- **"Seen ROCKS?" looks back 10 s,** not only at the current image. When the tag leaves the camera's view while the robot goes round the cylinder, the condition stays true and the *same* drive goal keeps running, steering by where the tag was last seen. Only after 10 s does the tree move on to Search.
- **GoTo CHARGER and the bucket GoTos** have one more step in their search: `Look for CHARGER from ROCKS` = GoTo ROCKS (stop at 2.0 m), then search. The charger can't be seen from inside the building, and the buckets can't be seen from the charger; the ROCKS sign can be seen from everywhere (`LOOK_FROM` in [planner/mission.py](../planner/mission.py)).

The *reactive* part stays in the tree. The search skill never stops by itself when the tag shows up. The tree sees "Seen ROCKS?" turn true on its next tick, and the higher-priority Approach branch takes over. That replaces the search goal with a drive goal.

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
These are real log lines from a run (before the cylinder was added). They appear in CoppeliaSim's log window. The paths are shortened here: the real lines start with `priorities › mission ›`.

| What happens | What the tree does | Log |
|---|---|---|
| Start, facing the pile | "At ROCKS?" and "Seen ROCKS?" fail (no image yet), so the Fallback falls through to **Search**. | `GoTo ROCKS › Search for ROCKS: start → RUNNING`, `[skills] goal 1: search(tag=1)` |
| Tag 1 appears | "Seen ROCKS?" succeeds, so **Approach** takes over. Its goal replaces the search goal. | `Seen ROCKS? (in the last 10 s): FAILURE → SUCCESS`, `Drive to ROCKS: start → RUNNING`, `[skills] goal 2: approach_tag(tag=1, stop_at=1.25)` |
| 1.25 m from the ROCKS sign, bumper ~35 cm from the rocks | GoTo ROCKS succeeds, and the mission moves on to **Load a stone**. | `At ROCKS? (≤ 1.25 m): FAILURE → SUCCESS`, `Load a stone: start → RUNNING`, `[skills] goal 3: load()` |
| The load skill asks the gripper; the gripper hands over a random stone | The cargo *sensor* sees a BLUE stone. After 3 s the skill reports SUCCESS. | `[gripper] loaded a BLUE stone (11 left in the pile)`, `[cargo_sensor] sees a BLUE stone on the robot`, `[skills] goal 3: load SUCCESS (cargo sensor: blue)` |
| "Deliver the stone" starts | Deliver RED and Deliver GREEN fail silently (a first "no"). "Carrying BLUE?" succeeds, so that branch runs. The BLUE tag is behind the robot, so it **searches**. | `Carrying BLUE?: start → SUCCESS`, `GoTo BLUE › Search for BLUE: start → RUNNING` |
| The BLUE tag is seen through the door | **Drive to BLUE** (the RED and GREEN tags are in view too, and are ignored). | `Seen BLUE? (in the last 10 s): FAILURE → SUCCESS`, `[skills] goal 5: approach_tag(tag=4, stop_at=0.8)` |
| 0.80 m from the BLUE tag | **Unload**: the skill asks the gripper, and the world drops the stone into the nearest bucket. | `[skills] goal 5: approach_tag SUCCESS (0.80 m from tag 4)`, `Unload the BLUE stone: start → RUNNING`, `[gripper] dropped the BLUE stone into the BLUE bucket (right bucket)` |
| The cargo sensor says "nothing" | Unload succeeds, then Deliver BLUE, then the mission. **Repeat** starts it again with GoTo ROCKS. For that one tick no Skill leaf runs, so the planner sends `stand_still`. | `[skills] goal 6: unload SUCCESS (cargo sensor: nothing)`, `mission: RUNNING → SUCCESS`, `[skills] goal 0: stand_still()` |

**Going around the cylinder** doesn't show in the tree at all: it is one drive goal from the door of the pile to the bucket. The skills log it:
```
[skills] goal 9: approach_tag(tag=2, stop_at=0.8)
[skills] goal 9: steering round an obstacle
[skills] goal 9: clear of obstacles
[skills] goal 9: approach_tag SUCCESS (0.80 m from tag 2)
```

**When a skill fails, the tree recovers.** If the robot doesn't see its tag for 10 s, the drive reports `approach_tag FAILURE (tag 3 not seen for 10.0 s)`, "Seen GREEN?" is false as well, and the GoTo Fallback moves on to **Search**.

**When things go wrong:**
- **A tag never shows up:** the `search` skill turns, moves, turns again, and fails after 90 s. Then the mission fails, and the log says `Search for X: RUNNING → FAILURE`.
- **The robot isn't on the charging pad:** the battery never says "charging", so `charge` fails after 5 s. Recharge fails, and on the next tick (battery still low) it starts over.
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
| The charger | `At CHARGER? (≤ 0.60 m)` | `STOP_AT_CHARGER = 0.60` | ~277 px | `Charge to 95%` |

While the condition says *no*, the GoTo Fallback moves on to **Approach** (drive at the tag) or **Search** (turn to find it). On the first tick it says *yes*, GoTo succeeds. The mission Sequence then starts the hand-over in that same tick, and the hand-over skill holds the robot still.

**Where 1.25 m and 0.80 m come from:** they were chosen when the world was designed, not measured by the robot. The ROCKS sign stands about 0.55 m behind the pile's centre, so 1.25 m from the sign puts the Pioneer right at the pile with room to turn. Each bucket's tag hangs directly above its bucket, so 0.80 m from the tag puts the robot right in front of it. These two numbers depend on where the tags hang *and* on the robot's size. That makes them the planner's one real tie to the robot: see [porting.md](porting.md).

The robot can't check that it really is close enough. It asks for the hand-over and waits for the cargo sensor. The simulated gripper ([hardware/gripper.py](../hardware/gripper.py)) only works if the robot is really within 1.2 m of the pile or bucket.

## How the skills steer
Moved out of the tree: this is tier 2 now, in [skills/skills.py](../skills/skills.py). Every number below comes from the `[skills]` section of the robot profile (here the Pioneer's).

![How the robot steers to the tag: keep the tag in the middle of the image, slow down when close](images/how_steer.svg)

- **approach_tag**, in open space: turn rate `w = 1.5 · bearing`, where `bearing` is the angle from straight ahead to the tag (+ = left). If the tag is right of centre, the robot turns right. `w` is kept within ±`max_turn`, and changes gradually (30 % of the way to the new value each tick).
- **Forward speed:** `v = 0.8 · (distance − stop_at)`, kept between 0.05 and 0.35 m/s. In open space it is also multiplied by `max(0, 1 − |bearing| / 0.3)`: a tag more than 0.3 rad (17°) off is turned to on the spot first.
- **Near obstacles** (the same skill, the same formulas plus one term): `w = 1.5 · bearing · (1 − front) + 1.5 · push`, `v = … · (1 − front)`. Each range sensor feels 0 beyond 0.65 m and 1 at 0.2 m; crossed wires make what the left sensors feel turn the robot right, weighted by `cos(angle)`. Dead ahead it goes round on the tag's side. Within its stop distance + 0.7 m of the tag, the range sensors are ignored (the goal itself). Details: [README](../README.md#how-it-avoids-obstacles-braitenberg).
- **Tag out of view:** the drive steers by the tag memory (the IMU heading + the tag's bearing when it was last seen) for up to 10 s, then reports FAILURE.
- **Arriving:** the skill reports SUCCESS at `distance ≤ stop_at` and holds still. The tree's "At X?" condition usually notices on the same tick.
- **search:** turn a full turn on the spot (`w = ±0.5 rad/s`, towards the side the tag was last seen on), then drive across the direction it was last seen in for 4 s × the lap number, then turn again, the other way each time. FAILURE after 90 s.
- **charge:** `v = 0, w = 0`. SUCCESS when the battery reads at least `until`; FAILURE if it doesn't say "charging" within 5 s.
- **load / unload:** `v = 0, w = 0`. Send `load` or `unload` on `robot/cmd/gripper` once, then wait until the cargo sensor confirms (and at least 3 s have passed).
- The base ([hardware/base.py](../hardware/base.py)) turns `(v, w)` into wheel speeds, and caps them at the robot's own wheel-speed limit, whoever sent them.

## Known limitations
- **No line-of-sight planning.** A tall obstacle on the only line of sight through the door hid the bucket tags from the search; that's why the cylinder is low (0.15 m).
- **Avoidance is local.** Braitenberg steering has no plan: a dead end (a U-shaped wall) can trap it, pulled in by the tag and pushed out by the walls. The world has only convex obstacles.
- **Only the front half is watched.** The range sensors look out to ±75°; nothing looks backwards. The robot never reverses, but when it turns on the spot its rear corners can swing into something it can't see. That's why `STOP_AT_ROCKS` leaves 35 cm in front of the bumper.
- **The tag memory is a direction, not a position.** "The tag was 20° to the left" stays right while the robot turns on the spot, but drifts as the robot moves sideways (parallax). It is meant for seconds, while going around an obstacle, which is why it is trusted for 10 s.
- **"Not the goal itself" is a distance rule.** Within its stop distance + 0.7 m of the tag it is heading for, the drive ignores the range sensors, assuming what is ahead is the goal. An obstacle placed right in front of a bucket would be driven into.
- **The charger and the buckets have to be visible from 2 m in front of the ROCKS sign.** That's a fact about this world that the planner relies on (`LOOK_FROM`), like the stop distances.
