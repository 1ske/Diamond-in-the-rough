# The behaviour tree: how the robot decides what to do

## The mission in one sentence
Go to the rocks, get a stone, take it to the bucket of its colour, repeat.

That sentence *is* the tree, built in `build_tree()` in [agent/behavior.py](../agent/behavior.py):

```python
def build_tree():
    return Repeat("forever", Sequence("mission", [
        go_to(ROCKS_TAG, STOP_AT_ROCKS),
        HandOver("Load a stone", "load"),
        Fallback("Deliver the stone", [deliver(colour) for colour in BUCKET_TAGS]),
    ], memory=True))
```

**Why does it go to the rocks first?** Because `go_to(ROCKS)` is the first step of the mission Sequence, which runs its steps in order.

**How does it know which bucket?** Two pieces work together:
- **The cargo sensor** reports the colour of the stone the robot carries.
- **"Deliver the stone"** has one branch per colour. Only the branch whose "Carrying <colour>?" check matches can run.

**Who picks the colour?** Not the robot. At the rocks the robot asks for a stone, and the world (the bridge, see below) puts a random one from the pile on its back. The robot finds out what it got by reading the cargo sensor, just as it finds tags by reading the camera.

What the robot knows, all at the top of `behavior.py`:
```python
TAG_NAMES = {1: "ROCKS", 2: "RED", 3: "GREEN", 4: "BLUE"}   # what each printed tag means
BUCKET_TAGS = {"red": 2, "green": 3, "blue": 4}            # stone colour -> the tag of its bucket
STOP_AT_ROCKS = 1.25      # the ROCKS sign stands behind the pile
STOP_AT_BUCKET = 0.80     # the bucket tags hang above the buckets
HANDOVER_TIME = 3.0       # s standing still while a stone is loaded / unloaded
HANDOVER_TIMEOUT = 8.0    # s: no confirmation from the cargo sensor by then -> FAILURE
```

## Behaviour trees in 1 minute
The tree is *ticked* 10 times per second, starting at the root. Every node answers **SUCCESS**, **FAILURE** or **RUNNING** (not done yet, tick me again).

| Node | Symbol | Rule |
|---|---|---|
| **Sequence** | → | Do these in order. Ticks children left to right and stops at the first one that doesn't succeed. With *memory* (→\*), children that already succeeded are skipped on the next tick. |
| **Fallback** | ? | Try these in order. Ticks children left to right and stops at the first one that doesn't fail. Without memory, it starts at the first child on every tick, so a higher-priority child takes over as soon as it can. |
| **Condition** | ⬭ | A yes/no question about what the robot senses. SUCCESS or FAILURE, never RUNNING. |
| **Action** | ▭ | Does something (sets the wheel command, asks for a stone). Usually RUNNING, until it is done. |
| **Repeat** | ↻ | When its child succeeds, start it again. |

The engine is under 200 lines, a third of them comments: [agent/bt.py](../agent/bt.py).

## The tree

```mermaid
flowchart TD
    R(["↻ Repeat: forever"]) --> M["→* Sequence: mission"]

    M --> G0{"? GoTo ROCKS"}
    M --> L["▭ Load a stone<br/>(ask, wait for the cargo sensor)"]
    M --> D{"? Deliver the stone"}

    D --> DR["→* Deliver RED"]
    D --> DG["→* Deliver GREEN"]
    D --> DB["→* Deliver BLUE"]

    DR --> CR(["⬭ Carrying RED?"])
    DR --> GR{"? GoTo RED"}
    DR --> UR["▭ Unload the RED stone"]

    DG --> CG(["⬭ Carrying GREEN?"])
    DG --> GG{"? GoTo GREEN"}
    DG --> UG["▭ Unload the GREEN stone"]

    DB --> CB(["⬭ Carrying BLUE?"])
    DB --> GB{"? GoTo BLUE"}
    DB --> UB["▭ Unload the BLUE stone"]
```

Every **GoTo** is the same small subtree, here for the rocks:

```mermaid
flowchart TD
    G{"? GoTo ROCKS"} --> C(["⬭ At ROCKS? (≤ 1.25 m)"])
    G --> A["→ Approach ROCKS"]
    G --> S["▭ Search for ROCKS<br/>(turn on the spot)"]
    A --> V(["⬭ See ROCKS?"])
    A --> DR["▭ Drive to ROCKS<br/>(keep tag centred)"]
```

It reads as one sentence: *"Am I there? If not: can I see it? Then drive to it. If not: turn around until I see it."*

**Why the Deliver branches have memory (→\*):** "Carrying RED?" is only true until the stone is unloaded. Without memory, the branch would re-check it on the next tick, see "not carrying RED any more", and fail just as the unload finishes. With memory, a check that has passed isn't asked again until the branch starts over.

## What gets logged
Behavior doesn't print every tick. It logs a line **only when a node's status changes**, with the node's path from the top of the tree (the `forever` root is left out):

```
[behavior] mission › GoTo ROCKS › Approach ROCKS › Drive to ROCKS: start → RUNNING
```

`start` means the node had no status yet, either because it's the first tick or because it was reset (a new lap, or a higher-priority branch took over). One exception: a condition that answers "no" the first time it is asked isn't logged, because a first "no" isn't news.

Behavior also prints the whole tree as text (`BehaviorTree.ascii()`) to its terminal when it starts.

## A walk through one lap
These are real log lines from a run. They appear in CoppeliaSim's log window, and the bridge's lines show what the world did. The paths are shortened here: the real lines start with `mission ›`.

| What happens | What the tree does | Log |
|---|---|---|
| Start, facing the pile | "At ROCKS?" and "See ROCKS?" fail (no image yet), so the Fallback falls through to **Search**. | `GoTo ROCKS › Search for ROCKS: start → RUNNING` |
| Tag 1 appears | "See ROCKS?" succeeds, so **Approach** takes over and the search stops. | `See ROCKS?: FAILURE → SUCCESS`, `Drive to ROCKS: start → RUNNING` |
| 1.25 m from the ROCKS sign, bumper ~35 cm from the rocks | GoTo ROCKS succeeds, and the mission moves on to **Load a stone**: stand still and ask for a stone. | `At ROCKS? (≤ 1.25 m): FAILURE → SUCCESS`, `Load a stone: start → RUNNING` |
| The world hands over a random stone | The cargo sensor now says "red"; after 3 s the load succeeds. | `[bridge] loaded a RED stone (11 left in the pile)`, `Load a stone: RUNNING → SUCCESS` |
| "Deliver the stone" starts | The Fallback tries Deliver RED first: "Carrying RED?" succeeds, so this branch runs. The RED tag is behind the robot, so it **searches**. | `Carrying RED?: start → SUCCESS`, `GoTo RED › Search for RED: start → RUNNING` |
| The RED tag is seen through the door | **Drive to RED** (the GREEN and BLUE tags are in view too, and are ignored). | `See RED?: FAILURE → SUCCESS` |
| 0.80 m from the RED tag | **Unload**: ask the world to take the stone; it drops it into the nearest bucket. | `Unload the RED stone: start → RUNNING`, `[bridge] dropped the RED stone into the RED bucket (right bucket)` |
| The cargo sensor says "nothing" | Unload succeeds, then Deliver RED, then the mission. **Repeat** starts it again with GoTo ROCKS. | `mission: RUNNING → SUCCESS` |

If the robot were carrying GREEN, "Carrying RED?" would fail without a log line (a first "no" isn't news). The Fallback would then try Deliver GREEN.

**When things go wrong:**
- **A tag never shows up:** "Search for X" fails after a little more than a full turn (1.1 × 2π / 0.5 rad/s ≈ 14 s). Then the mission fails, and the log says `Search for X: RUNNING → FAILURE`.
- **No stone comes** (e.g. the pile is empty after 12 stones, or the robot stopped too far from the pile): "Load a stone" fails after 8 s. The bridge's log line says why, e.g. `not loading: there are no stones left in the pile`.
- **The unload is refused** (no bucket within 1.2 m): the cargo sensor still says the robot is carrying, so "Unload" fails after 8 s.

Either way, once the mission fails, behavior logs `mission FAILED (the line above says which node gave up); standing still`. It then sends `(0, 0)` on every tick and stops ticking the tree. To try again, restart behavior (or `run.py`). To refill the pile, stop and restart the simulation.

## How it knows it's close enough

![How the robot knows it's close enough: the closer the tag, the bigger it looks in the camera](images/how_close.svg)

The robot has no map and no position. The only thing it can measure is **how big a tag looks**, and a tag looks bigger the closer it is.

1. **Perception** finds the tag's four corners and measures how tall it looks, in pixels: the average of its left and right edges ([agent/perception.py](../agent/perception.py)).
2. It turns that into a distance with the pinhole-camera rule:
   ```
   distance = f × 0.30 m / tag height in pixels
   f        = (640 px / 2) / tan(60° / 2) ≈ 554 px     the camera's focal length in pixels
   ```
3. **Behavior** keeps the newest distance for each tag on its blackboard. On every tick, the condition at the top of the GoTo subtree asks `distance ≤ stop_at`:

| Target | Condition | Stop distance | Tag looks this tall | Next step |
|---|---|---|---|---|
| Rock pile | `At ROCKS? (≤ 1.25 m)` | `STOP_AT_ROCKS = 1.25` | ~133 px | `Load a stone` |
| A bucket | `At RED? (≤ 0.80 m)`, `At GREEN? …`, `At BLUE? …` | `STOP_AT_BUCKET = 0.80` | ~208 px | `Unload the … stone` |

While the condition says *no*, the GoTo Fallback moves on to **Approach** (drive at the tag) or **Search** (turn to find it). On the first tick it says *yes*, GoTo succeeds. The mission Sequence then starts the hand-over in that same tick, and the hand-over sets the wheels to 0.

**Where 1.25 m and 0.80 m come from:** they were chosen when the world was designed, not measured by the robot. The ROCKS sign stands about 0.55 m behind the pile's centre, so 1.25 m from the sign puts the robot right at the pile with room to turn. Each bucket's tag hangs directly above its bucket, so 0.80 m from the tag puts the robot right in front of it.

The robot can't check that it really is close enough. It asks for the hand-over and waits for the cargo sensor. The world ([bridge/cargo.py](../bridge/cargo.py)) only goes along if the robot is really within 1.2 m of the pile or bucket.

## How the actions steer

![How the robot steers to the tag: keep the tag in the middle of the image, slow down when close](images/how_steer.svg)

- **Drive to tag:** turn rate `w = −1.0 · x_err`, where `x_err` is −1 at the left image edge, 0 in the centre and +1 at the right edge. If the tag is right of centre, the robot turns right.
- **Forward speed:** `v = 0.8 · (distance − stop_at)`, kept between 0.05 and 0.35 m/s, then multiplied by `max(0, 1 − |x_err| / 0.5)`. The robot drives at full speed when the tag is centred, slower as the tag moves off-centre, and only turns when the tag is more than halfway to the image edge. So it turns first and then drives.
- **Arriving** is not the action's job: "Drive to X" stays RUNNING, and the "At X?" condition above it succeeds once `distance ≤ stop_at`. The Fallback then stops ticking the drive.
- **Search:** `v = 0, w = 0.5 rad/s` (turning left on the spot).
- **Load / Unload:** `v = 0, w = 0`. Send `load` or `unload` on `robot/cmd/cargo` once, then wait until the cargo sensor confirms (and at least 3 s have passed).
- **Distance** comes from perception: `f · 0.30 m / tag height in pixels`. It uses the height because, unlike the width, it doesn't shrink when the tag is seen from the side.

All gains and speeds are constants at the top of [agent/behavior.py](../agent/behavior.py).

## Known limitations
- **No obstacle avoidance.** The robot drives straight at the tag it sees. The world is laid out so these lines are clear:
  - the ROCKS sign, the pile and the door are on one line;
  - the door is 1.6 m wide, so the lines to the outer buckets pass through it too.

  In test runs the robot stayed at least 15 cm from the rocks, walls and buckets.
- **It turns on the spot at the pile**, and its rear swings out about 20 cm further than its bumper. That's why `STOP_AT_ROCKS` leaves 35 cm in front of the bumper.
- **It always searches by turning left,** even when the tag is just to its right.
