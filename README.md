# Diamond in the rough

A Pioneer P3DX robot in CoppeliaSim that finds its way **without a map**, using only AprilTags seen by one camera. It drives to the rock pile, gets a random stone (red, green or blue), takes it through the door to the bucket of that colour, and repeats until the pile is empty.

The goal is **understandability**. Every decision can be traced to one node in a small behaviour tree and to one line in CoppeliaSim's log window.

- **The order** (rocks, load, deliver) is the mission Sequence in `build_tree()` in [agent/behavior.py](agent/behavior.py).
- **The bucket** is chosen by the tree's "Carrying RED? / GREEN? / BLUE?" checks against the cargo sensor.
- **The decisions** come from a behaviour tree ([docs/behavior_tree.md](docs/behavior_tree.md)). Every change in the tree is written to CoppeliaSim's log window.
- **The parts** are separate processes that only talk through an MQTT broker ([docs/architecture.md](docs/architecture.md)).

This is a simplified restart of `Logistics-Env-Robotics`, which uses the same world layout.

**Contents:** [How it works](#how-it-works) · [The world](#the-world) · [How it reads a tag](#how-it-reads-a-tag-nothing-is-trained) · [How it knows it's close enough](#how-it-knows-its-close-enough) · [Setup](#setup) · [Run it](#run-it) · [Configuration](#configuration) · [Tuning](#tuning) · [Rebuilding the world](#rebuilding-the-world) · [Tests](#tests) · [Troubleshooting](#troubleshooting) · [Files](#files)

## How it works

```mermaid
flowchart LR
    sim["CoppeliaSim<br/>(robot, camera, world)"]
    bridge["<b>bridge</b><br/>camera out,<br/>wheels + stones in"]
    perception["<b>perception</b><br/>image → AprilTags"]
    behavior["<b>behavior</b><br/>behaviour tree"]

    sim <--> bridge
    bridge -- "camera image" --> perception
    perception -- "tags: id, left/right, distance" --> behavior
    behavior -- "drive: v, w<br/>load / unload" --> bridge
    bridge -- "what the robot carries" --> behavior
```

Three processes, one job each. They only talk through MQTT topics, never directly:

| Process | Job | Knows |
|---|---|---|
| **bridge** ([bridge/](bridge/)) | Plays the robot's hardware. It is the only process that touches CoppeliaSim: it streams the camera, turns `{v, w}` into wheel speeds, hands stones over, and writes every log line into the sim's log window. | the simulator, the wheel geometry |
| **perception** ([agent/perception.py](agent/perception.py)) | Turns each camera image into a list of AprilTags: ID, how far left/right of centre, and how far away. | the tag family and printed size |
| **behavior** ([agent/behavior.py](agent/behavior.py)) | Ticks the behaviour tree 10× per second and sends the drive and cargo commands. | what each tag ID means and how close to stop. **No coordinates.** |

The mission, read straight off the tree:

```
↻ forever
  →* mission
       1. GoTo ROCKS          search (turn on the spot) until tag 1 is in view, then drive at it
       2. Load a stone        stand still, ask for a stone, wait for the cargo sensor
       3. Deliver the stone   the branch for the carried colour: GoTo <its tag> → Unload
```

The full tree, the node types, and a lap with real log lines: [docs/behavior_tree.md](docs/behavior_tree.md). The topics, message format, and crash behaviour: [docs/architecture.md](docs/architecture.md).

## The world

```
  y
  ^
  |                                          +--------- building ---------+
  |                                          |                  [R] tag 2 RED
  |   tag 1   pile                            |                            |
  |   ROCKS  (oooo)  <-- robot starts  door                      [G] tag 3 GREEN
  +-------------------------------------------                            |
  |                                          |                  [B] tag 4 BLUE
                                              +-----------------------------+
```

- **Tag 1, ROCKS**, is a sign on an orange board standing *behind* the rock pile. Driving at the sign leads the robot to the pile, and the distance to the sign says how close it is to the rocks. The robot stops 1.25 m from the sign, leaving its bumper about 35 cm from the rocks (room to turn around).
- **Tags 2–4** hang on the building's back wall above the red, green and blue buckets, each framed in its bucket's colour. The robot stops 0.80 m from them.
- **The stones** are the 12 coloured gems in the pile (4 of each colour), among 70 grey rocks. There's no gripper: when the robot asks at the pile, the world puts a random gem on its back, and when it asks at a bucket, the world drops the gem into the nearest bucket ([bridge/cargo.py](bridge/cargo.py)).
- **No obstacle avoidance:** the robot drives straight at the tag it's looking for. The ROCKS sign, the pile and the door are on one line, and the door is 1.6 m wide, so every straight line between the pile and a bucket passes through it.

Key positions (from [world/config.py](world/config.py); x to the right, metres):

| Thing | Where |
|---|---|
| Ground | 10 × 7 m, centred on the origin |
| Rock pile | centre (−2.2, 0), radius ~0.3 m |
| ROCKS tag (1) | (−2.75, 0), 0.40 m up, facing the building |
| Robot start | (−0.4, 0), facing the pile |
| Building | x 1.0 to 4.0, y −1.4 to 1.4, walls 0.8 m high, no roof |
| Door | in the west wall at x = 1.0, centred on y = 0, 1.6 m wide |
| Buckets | against the east wall, y = +0.75 (red), 0 (green), −0.75 (blue) |
| Bucket tags (2–4) | on the east wall above each bucket, 0.45 m up |

All tags are 0.30 m wide, from the `36h11` AprilTag family. The camera is 640 × 480 with a 60° field of view, 0.30 m above the ground and 0.20 m ahead of the robot's centre.

## How it reads a tag (nothing is trained)
No machine learning is involved. Reading an AprilTag is a fixed, classic computer-vision algorithm (OpenCV's `ArucoDetector`):
1. Find dark four-sided outlines in the grey image (edges → straight lines → quadrilaterals).
2. Un-distort each one into a square and read its inner 6 × 6 grid of black and white cells: 36 bits.
3. Look the bits up in the tag family's code book (`36h11`: 587 codes, chosen so they differ by at least 11 bits). A few misread cells are corrected, and anything else is rejected. This is why a rock or a wall pattern is practically never mistaken for a tag.

The result is an **ID** plus the tag's four corners in the image. Everything after that is written by us:
- **What the ID means:** `TAG_NAMES = {1: "ROCKS", 2: "RED", 3: "GREEN", 4: "BLUE"}` in [agent/behavior.py](agent/behavior.py). Perception doesn't know this.
- **Left or right:** how far the tag's centre is from the image centre (`x_err`, −1 at the left edge to +1 at the right edge).
- **How far away:** a tag of known size (0.30 m) looks smaller the further away it is: `distance = focal length in pixels × 0.30 m / tag height in pixels`, with `focal length = (image width / 2) / tan(FOV / 2)`. The height is used because, unlike the width, it doesn't shrink when the tag is seen from the side.

## How it steers to a tag

![How the robot steers to the tag: keep the tag in the middle of the image, slow down when close](docs/images/how_steer.svg)

The robot steers using only where the tag appears in the image, with no map:

1. **Turn:** `turn rate = −1.0 × x_err`. If the tag is right of the middle of the image, the robot turns right. The further off it is, the harder it turns.
2. **Speed:** `0.8 × (distance − stop distance)`, kept between 0.05 and 0.35 m/s. It slows down as it gets close.
3. **Turn first:** the speed is also multiplied by `(1 − |x_err| ÷ 0.5)`. If the tag is far off to the side, the robot turns on the spot before it drives, so the tag stays in view.

Each new camera image measures the error again and corrects it. This is a proportional controller (image-based visual servoing). More detail: [docs/behavior_tree.md](docs/behavior_tree.md#how-the-actions-steer).

## How it knows it's close enough

![How the robot knows it's close enough: the closer the tag, the bigger it looks in the camera](docs/images/how_close.svg)

The robot never knows where it is. It only knows **how big the tag looks** in the camera image:

1. Perception measures how tall the tag looks, in pixels.
2. It turns that into a distance: `distance = 554 × 0.30 m ÷ tag height in pixels`.
3. In the behaviour tree, the condition **"At RED? (≤ 0.80 m)"** checks that distance on every tick. While the answer is *no*, the robot keeps driving (or searching). As soon as it's *yes*, the robot stops and the next step, **Unload**, starts.

At the rocks it's the same, with **"At ROCKS? (≤ 1.25 m)"**: the robot stops once the ROCKS tag looks about 133 px tall, then **Load a stone** starts. The two stop distances (`STOP_AT_ROCKS`, `STOP_AT_BUCKET` in [agent/behavior.py](agent/behavior.py)) were chosen so the robot ends up right at the pile or right in front of the bucket. More detail: [docs/behavior_tree.md](docs/behavior_tree.md#how-it-knows-its-close-enough).

## Setup
You need:
- **CoppeliaSim 4.10**. Its ZMQ remote API is on by default (port 23000).
- **Python 3.12+**
- **Mosquitto**, the MQTT broker: `brew install mosquitto` on macOS. `run.py` starts it for you if no broker is running.

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/pytest                      # no simulator or broker needed
```

Python packages ([requirements.txt](requirements.txt)): `coppeliasim-zmqremoteapi-client`, `numpy`, `opencv-python` (includes the AprilTag detector), `paho-mqtt`, `pytest`.

## Run it
1. Open `world/diamond_world.ttt` in CoppeliaSim.
2. Run `.venv/bin/python run.py`. It starts the broker if needed, then the bridge, perception and behavior, and the bridge starts the simulation. Ctrl-C stops everything.

You'll see:
- the robot moving in CoppeliaSim, with a **floating view** of its camera in the bottom right of the scene;
- **CoppeliaSim's log window** filling with the behaviour tree's decisions, e.g. `[behavior] mission › Deliver the stone › Deliver RED › Carrying RED?: start → SUCCESS`, and the world's side, e.g. `[bridge] dropped the RED stone into the RED bucket (right bucket)`;
- the same lines in the terminal, plus perception's `tag 1 in view at 2.43 m` and the bridge's frame rate every 10 s.

After 12 deliveries the pile is empty, loading fails after 8 s, the log says `mission FAILED`, and the robot stands still. To go again, stop the simulation (CoppeliaSim puts every stone back in the pile and the robot back at its start) and restart `run.py`.

### Watching the messages
```bash
mosquitto_sub -v -t 'agent/#' -t 'robot/cmd/#' -t 'robot/sensors/#' -t 'log/#'
```
This shows every message except the camera images, which are binary. The topics and their contents are listed in [docs/architecture.md](docs/architecture.md#who-talks-to-whom).

### Running the parts by hand
Each process can run on its own, which is handy for experiments:

```bash
.venv/bin/python -m bridge              # add --no-start to wait for you to press play
.venv/bin/python -m agent.perception
.venv/bin/python -m agent.behavior
```

Things to try:
- **Kill behavior** while the robot drives: the bridge's watchdog stops the wheels within 0.5 s.
- **Start behavior again:** the mission starts over from step 1, and the retained cargo message tells it at once whether it is carrying a stone.
- **Kill perception:** no tags arrive, so after 1 s every "See X?" fails and the robot starts searching. After a full turn without a tag, the mission fails.

## Configuration
Environment variables, read by every script:

| Variable | Default | Used for |
|---|---|---|
| `SIM_PORT` | `23000` | CoppeliaSim's ZMQ remote API port (bridge, world builders) |
| `MQTT_HOST` | `localhost` | where the broker is (bridge, perception, behavior) |
| `MQTT_PORT` | `1883` | the broker's port |

**Running a second, separate copy** (e.g. to test next to a stack that's already running): start a second CoppeliaSim with a different remote-API port, and a second broker yourself, because the broker that `run.py` starts always listens on 1883:

```bash
mosquitto -p 1884 &
SIM_PORT=23010 MQTT_PORT=1884 .venv/bin/python run.py
```

## Tuning
Every number the robot uses is a named constant at the top of its file:

| What | Constant | Value | File |
|---|---|---|---|
| Stop distance at the ROCKS sign | `STOP_AT_ROCKS` | 1.25 m | [agent/behavior.py](agent/behavior.py) |
| Stop distance at a bucket tag | `STOP_AT_BUCKET` | 0.80 m | 〃 |
| Top / minimum driving speed | `MAX_SPEED` / `MIN_SPEED` | 0.35 / 0.05 m/s | 〃 |
| Slow-down gain | `SLOW_DOWN` | 0.8 | 〃 |
| Steering gain | `TURN_GAIN` | 1.0 rad/s per unit `x_err` | 〃 |
| Search turn rate | `SEARCH_TURN` | 0.5 rad/s, left | 〃 |
| How long a sighting counts | `SEEN_FOR` | 1.0 s | 〃 |
| Hand-over time / time-out | `HANDOVER_TIME` / `HANDOVER_TIMEOUT` | 3 s / 8 s | 〃 |
| Tree ticks per second | `TICK_HZ` | 10 | 〃 |
| Printed tag size | `TAG_SIZE` | 0.30 m | [agent/perception.py](agent/perception.py) |
| Watchdog | `WATCHDOG` | 0.5 s | [bridge/\_\_main\_\_.py](bridge/__main__.py) |
| Load / drop range | `LOAD_RADIUS` / `DROP_RADIUS` | 1.2 m / 1.2 m | [bridge/cargo.py](bridge/cargo.py) |

If you change the tag size, change it in both [agent/perception.py](agent/perception.py) and [world/config.py](world/config.py), and rebuild the world.

## Rebuilding the world
The scene is generated by two scripts that drive a running CoppeliaSim. With CoppeliaSim open on an empty scene:

```bash
.venv/bin/python world/build_world.py --seed 42                     # ground, building, buckets, pile, tags
.venv/bin/python world/add_robot.py --save world/diamond_world.ttt   # robot + camera + floating view
```

- `build_world.py` drops the rocks and gems in layers, lets them settle under physics, then freezes them, so only the robot costs physics time. The seed fixes the pile's shape. Everything lives under a `/World` object, so re-running replaces the previous world.
- `add_robot.py` loads the stock Pioneer P3DX, removes its demo script and its 16 sonars, mounts the camera, and adds the floating camera view. Re-running replaces the robot.

All world dimensions are in [world/config.py](world/config.py). The robot software never reads that file.

> If the scene is also open in a CoppeliaSim window, close it **without saving** after rebuilding, then reopen the `.ttt`. Otherwise the old scene can be saved over the new one.

## Tests
```bash
.venv/bin/pytest
```
- [tests/test_bt.py](tests/test_bt.py): the behaviour-tree engine (Sequence with and without memory, Fallback, Repeat, status-change reporting) and the mission itself, ticked with a fake clock and fake sightings. The tests check that the robot goes to the rocks first, searches when it sees nothing, steers toward a visible tag, waits for a stone, picks the bucket of the colour it carries, starts a new lap after unloading, and gives up if no stone comes.
- [tests/test_rules.py](tests/test_rules.py): the architecture rules. `agent/` and `common/` never import the simulator API, and `agent/` never reads the world layout.

## Troubleshooting
| Symptom | Cause / fix |
|---|---|
| `bridge: no /PioneerP3DX/camera in the open scene` | The open scene isn't `world/diamond_world.ttt`. Open it, then restart. |
| `no MQTT broker at localhost:1883` | No broker is running and `run.py` couldn't start one. Install Mosquitto, or start it yourself. |
| The robot doesn't move, and no log lines appear | Is the simulation running? Is behavior running? (Without behavior, the watchdog keeps the wheels at 0.) |
| The robot turns forever, then `Search for X: RUNNING → FAILURE` | The tag never came into view. Check the floating camera view, and check that perception is running (`tag N in view` lines in the terminal). |
| `not loading: the robot is 1.4 m from the pile` | It stopped too far away. Lower `STOP_AT_ROCKS` (keep enough room for it to turn). |
| `dropped the … stone into the … bucket (WRONG bucket)` | The robot stopped closer to another bucket than to the right one. |
| Frame rate well under 10/s | The computer is busy. The 1 s `SEEN_FOR` window absorbs short gaps. |

## Files
| Path | What |
|---|---|
| [run.py](run.py) | starts the broker (if needed), bridge, perception and behavior; Ctrl-C stops them all |
| [agent/behavior.py](agent/behavior.py) | what the tags mean, the tree (`build_tree`), its leaves (drive, search, load/unload), the 10 Hz sense → think → act loop |
| [agent/bt.py](agent/bt.py) | the behaviour-tree engine: Sequence, Fallback, Repeat, Condition, Action, with status-change reporting |
| [agent/perception.py](agent/perception.py) | camera image → AprilTags with position in the image and distance |
| [bridge/\_\_main\_\_.py](bridge/__main__.py) | the only link to CoppeliaSim: camera out, wheel commands in, log lines into the sim's log, the watchdog |
| [bridge/cargo.py](bridge/cargo.py) | the stone hand-over (stands in for a gripper): load at the pile, drop into the nearest bucket |
| [common/topics.py](common/topics.py) | every MQTT topic: the contract between the processes |
| [common/bus.py](common/bus.py) | the MQTT wrapper: `publish`, `subscribe`, `log` |
| [common/msg.py](common/msg.py) | the message envelope (JSON, and binary for images) |
| [world/config.py](world/config.py) | every world dimension and position |
| [world/build_world.py](world/build_world.py), [world/add_robot.py](world/add_robot.py) | the scripts that build the scene |
| [world/diamond_world.ttt](world/diamond_world.ttt) | the built scene, ready to open |
| [broker/mosquitto.conf](broker/mosquitto.conf) | the broker config `run.py` uses (local only, port 1883) |
| [tests/](tests/) | behaviour-tree and architecture-rule tests |
| [docs/architecture.md](docs/architecture.md) | the processes, topics, messages, timing, hand-over, watchdog |
| [docs/behavior_tree.md](docs/behavior_tree.md) | the tree, node types, a lap in log lines, how it knows it's close enough, how the actions steer, known limitations |
| [docs/images/](docs/images/) | pictures used in the docs |

The diagrams in `docs/` are Mermaid. GitHub draws them. In VS Code, install the *Markdown Preview Mermaid Support* extension and open the preview (⇧⌘V).
