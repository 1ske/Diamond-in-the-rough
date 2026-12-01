# Diamond in the rough

A Pioneer P3DX robot in CoppeliaSim that finds its way **without a map**, using only AprilTags seen by one camera. It drives to the rock pile, gets a random stone (red, green or blue), takes it through the door to the bucket of that colour, and repeats until the pile is empty.

The goal is **understandability**. Every decision can be traced to one node in a small behaviour tree and to one line in CoppeliaSim's log window.

- **The order** (rocks, load, deliver) is the mission Sequence in `build_tree()` in [planner/mission.py](planner/mission.py).
- **The bucket** is chosen by the tree's "Carrying RED? / GREEN? / BLUE?" checks against the cargo sensor.
- **The decisions** come from a behaviour tree ([docs/behavior_tree.md](docs/behavior_tree.md)). Every change in the tree is written to CoppeliaSim's log window.
- **The parts** are three tiers of small processes that only talk through an MQTT broker ([docs/architecture.md](docs/architecture.md)). Sensing and acting are separate, and the behaviour tree only decides; it never steers.
- **Another robot** needs only a profile file and a scene: [docs/porting.md](docs/porting.md). Proven with a second robot, the DR20.

This is a simplified restart of `Logistics-Env-Robotics`, which uses the same world layout.

**Contents:** [How it works](#how-it-works) · [The world](#the-world) · [How it reads a tag](#how-it-reads-a-tag-nothing-is-trained) · [How it steers](#how-it-steers-to-a-tag) · [How it knows it's close enough](#how-it-knows-its-close-enough) · [Setup](#setup) · [Run it](#run-it) · [Another robot](#another-robot) · [Configuration](#configuration) · [Tuning](#tuning) · [Rebuilding the world](#rebuilding-the-world) · [Tests](#tests) · [Troubleshooting](#troubleshooting) · [Files](#files)

## How it works

```mermaid
flowchart TB
    planner["<b>tier 3 · planner</b><br/>behaviour tree: <i>what</i> to do"]
    skills["<b>tier 2 · skills</b><br/>approach a tag, search, load, unload: <i>how</i>"]
    perception["<b>perception</b><br/>image → AprilTags"]
    subgraph hw["tier 1 · hardware (the robot; here: CoppeliaSim)"]
        direction LR
        camera["camera"]
        cargo["cargo sensor"]
        base["base<br/>(wheels)"]
        gripper["gripper"]
    end

    planner -- "goal: approach tag 1, stop at 1.25 m" --> skills
    skills -- "status: RUNNING / SUCCESS / FAILURE" --> planner
    skills -- "drive: v, w" --> base
    skills -- "load / unload" --> gripper
    camera -- "image" --> perception
    perception -- "tags: id, left/right, distance" --> skills & planner
    cargo -- "what the robot carries" --> skills & planner
```

Three tiers, one kind of job each. Sensing flows up, commands flow down, and nothing talks directly: every arrow is an MQTT topic.

| Tier | Processes | Job | Knows |
|---|---|---|---|
| **3 · planner** ([planner/](planner/)) | `planner` | Ticks the behaviour tree 10× per second and sends one *skill goal*, e.g. "approach tag 1, stop at 1.25 m". It never computes a speed. | what each tag ID means and how close to stop. **No coordinates, no robot numbers.** |
| **2 · skills** ([skills/](skills/)) | `skills` | Runs the goal 20× per second: turns tag sightings into `{v, w}` for the wheels, or asks the gripper and waits for the cargo sensor. Reports back RUNNING / SUCCESS / FAILURE. | how to steer, search and hand over; the robot's speed limits (from its profile) |
| — ([perception/](perception/)) | `perception` | Turns each camera image into a list of AprilTags: ID, how far left/right of centre, and how far away. | the tag family and printed size |
| **1 · hardware** ([hardware/](hardware/)) | `camera`, `cargo_sensor` (sensors); `base`, `gripper` (actuators); `sim_console` | The only code that touches CoppeliaSim. Sensors publish what they measure; actuators obey, and publish nothing. The base stops the wheels if commands stop coming. | the simulator, the robot's geometry (from its profile) |

The mission, read straight off the tree:

```
↻ forever
  →* mission
       1. GoTo ROCKS          search (turn on the spot) until tag 1 is in view, then approach it
       2. Load a stone        skill "load": ask the gripper, wait for the cargo sensor
       3. Deliver the stone   the branch for the carried colour: GoTo <its tag> → Unload
```

The full tree, the node types, and a lap with real log lines: [docs/behavior_tree.md](docs/behavior_tree.md). The tiers, topics, message formats, timing and crash behaviour: [docs/architecture.md](docs/architecture.md). Single messages followed step by step, as sequence diagrams: [docs/message_flow.md](docs/message_flow.md).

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
- **The stones** are the 12 coloured gems in the pile (4 of each colour), among 70 grey rocks. There's no real gripper. When the robot asks at the pile, the simulated gripper puts a random gem on its back; when it asks at a bucket, it drops the gem into the nearest bucket ([hardware/gripper.py](hardware/gripper.py)). The robot learns what it carries from the cargo sensor, which looks at the stone ([hardware/cargo_sensor.py](hardware/cargo_sensor.py)).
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

All tags are 0.30 m wide, from the `36h11` AprilTag family. The Pioneer's camera is 640 × 480 with a 60° field of view, 0.30 m above the ground and 0.20 m ahead of the robot's centre ([robots/pioneer_p3dx.toml](robots/pioneer_p3dx.toml)).

## How it reads a tag (nothing is trained)
No machine learning is involved. Reading an AprilTag is a fixed, classic computer-vision algorithm (OpenCV's `ArucoDetector`):
1. Find dark four-sided outlines in the grey image (edges → straight lines → quadrilaterals).
2. Un-distort each one into a square and read its inner 6 × 6 grid of black and white cells: 36 bits.
3. Look the bits up in the tag family's code book (`36h11`: 587 codes, chosen so they differ by at least 11 bits). A few misread cells are corrected, and anything else is rejected. This is why a rock or a wall pattern is practically never mistaken for a tag.

The result is an **ID** plus the tag's four corners in the image. Everything after that is written by us:
- **What the ID means:** `TAG_NAMES = {1: "ROCKS", 2: "RED", 3: "GREEN", 4: "BLUE"}` in [planner/mission.py](planner/mission.py). Perception and the skills don't know this.
- **Left or right:** how far the tag's centre is from the image centre (`x_err`, −1 at the left edge to +1 at the right edge).
- **How far away:** a tag of known size (0.30 m) looks smaller the further away it is: `distance = focal length in pixels × 0.30 m / tag height in pixels`, with `focal length = (image width / 2) / tan(FOV / 2)`. The height is used because, unlike the width, it doesn't shrink when the tag is seen from the side. The camera sends its width and FOV with every image, so this works for any camera.

## How it steers to a tag

![How the robot steers to the tag: keep the tag in the middle of the image, slow down when close](docs/images/how_steer.svg)

Steering is the `approach_tag` skill (tier 2, [skills/skills.py](skills/skills.py)). The behaviour tree only asks for it: "approach tag 1, stop at 1.25 m". The robot steers using only where the tag appears in the image, with no map:

1. **Turn:** `turn rate = −1.0 × x_err`. If the tag is right of the middle of the image, the robot turns right. The further off it is, the harder it turns.
2. **Speed:** `0.8 × (distance − stop distance)`, kept between 0.05 and 0.35 m/s. It slows down as it gets close.
3. **Turn first:** the speed is also multiplied by `(1 − |x_err| ÷ 0.5)`. If the tag is far off to the side, the robot turns on the spot before it drives, so the tag stays in view.

Each new camera image measures the error again and corrects it. This is a proportional controller (image-based visual servoing). The numbers are the Pioneer's, from the `[skills]` section of its profile. More detail: [docs/behavior_tree.md](docs/behavior_tree.md#how-the-skills-steer).

## How it knows it's close enough

![How the robot knows it's close enough: the closer the tag, the bigger it looks in the camera](docs/images/how_close.svg)

The robot never knows where it is. It only knows **how big the tag looks** in the camera image:

1. Perception measures how tall the tag looks, in pixels.
2. It turns that into a distance: `distance = 554 × 0.30 m ÷ tag height in pixels` (554 px is the Pioneer camera's focal length).
3. In the behaviour tree, the condition **"At RED? (≤ 0.80 m)"** checks that distance on every tick. While the answer is *no*, the robot keeps approaching (or searching). As soon as it's *yes*, the next step, **Unload**, starts. The `approach_tag` skill makes the same check and holds the robot still.

At the rocks it's the same, with **"At ROCKS? (≤ 1.25 m)"**: the robot stops once the ROCKS tag looks about 133 px tall, then **Load a stone** starts. The two stop distances (`STOP_AT_ROCKS`, `STOP_AT_BUCKET` in [planner/mission.py](planner/mission.py)) were chosen so the robot ends up right at the pile or right in front of the bucket. More detail: [docs/behavior_tree.md](docs/behavior_tree.md#how-it-knows-its-close-enough).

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
2. Run `.venv/bin/python run.py`. It starts the broker if needed, then every process, bottom tier first (`sim_console`, which starts the simulation, then `base`, `gripper`, `cargo_sensor`, `camera`, `perception`, `skills`, `planner`). Ctrl-C stops everything.

You'll see:
- the robot moving in CoppeliaSim, with a **floating view** of its camera in the bottom right of the scene;
- **CoppeliaSim's log window** filling with one line per decision and per result, e.g.
  ```
  [planner] mission › Deliver the stone › Deliver RED › GoTo RED › Approach RED › Drive to RED: start → RUNNING
  [skills] goal 11: approach_tag(tag=2, stop_at=0.8)
  [skills] goal 11: approach_tag SUCCESS (0.80 m from tag 2)
  [gripper] dropped the RED stone into the RED bucket (right bucket)
  [cargo_sensor] sees no stone on the robot
  ```
- the same lines in the terminal, plus perception's `tag 1 in view at 2.43 m` and the camera's frame rate every 10 s.

After 12 deliveries the pile is empty, the load fails after 8 s, the log says `mission FAILED`, and the robot stands still. To go again, stop the simulation (CoppeliaSim puts every stone back in the pile and the robot back at its start) and restart `run.py`.

### Watching the messages
```bash
mosquitto_sub -v -t 'perception/#' -t 'skills/#' -t 'robot/cmd/#' -t 'robot/sensors/#' -t 'log/#'
```
This shows every message except the camera images, which are binary. The topics and their contents are listed in [docs/architecture.md](docs/architecture.md#who-talks-to-whom).

### Running the parts by hand
Each process can run on its own, which is handy for experiments:

```bash
.venv/bin/python -m hardware.sim_console     # add --no-start to wait for you to press play
.venv/bin/python -m hardware.base
.venv/bin/python -m hardware.gripper
.venv/bin/python -m hardware.cargo_sensor
.venv/bin/python -m hardware.camera
.venv/bin/python -m perception
.venv/bin/python -m skills
.venv/bin/python -m planner
```

**Drive the robot without the planner.** Run everything except `planner`, then be the planner yourself. A goal must keep coming (it's a lease), so repeat it:
```bash
mosquitto_pub -t skills/goal --repeat 150 --repeat-delay 0.1 \
  -m '{"src": "me", "data": {"goal_id": 1, "skill": "approach_tag", "params": {"tag": 1, "stop_at": 1.25}}}'
mosquitto_pub -t skills/goal --repeat 70 --repeat-delay 0.1 \
  -m '{"src": "me", "data": {"goal_id": 2, "skill": "load", "params": {}}}'
```
The robot drives to the ROCKS sign, stops at 1.25 m, and loads a stone. When the goals stop, the skills stop the robot.

Things to try:
- **Kill the planner** while the robot drives: the skills notice that no goal is coming and stop the robot within 0.5 s (`no goal for 0.5 s`).
- **Kill the skills:** the base's watchdog stops the wheels within 0.5 s, and the planner's running leaf fails 2 s later.
- **Start the planner again:** the mission starts over from step 1, and the retained cargo message tells it at once whether it is carrying a stone.
- **Kill perception:** no tags arrive, so after 1 s every "See X?" fails and the robot starts searching. After a full turn without a tag, the mission fails.
- **Stop the simulation while it carries a stone:** the stone goes back to the pile, and the cargo sensor reports "no stone" on its next reading.

## Another robot
The same software also drives a **DR20**, a smaller differential-drive robot with a different camera (512 × 384, 75°):

```bash
# open world/diamond_world_dr20.ttt in CoppeliaSim, then
ROBOT=dr20 .venv/bin/python run.py
```

The whole port is one data file, [robots/dr20.toml](robots/dr20.toml), plus the scene built from it. No code changed. What would change for a real Pioneer, a legged or holonomic base, or another gripper, and where coupling remains: [docs/porting.md](docs/porting.md).

## Configuration
Environment variables, read by every script:

| Variable | Default | Used for |
|---|---|---|
| `ROBOT` | `pioneer_p3dx` | which robot profile in [robots/](robots/) the hardware drivers, the skills and `world/add_robot.py` use |
| `SIM_PORT` | `23000` | CoppeliaSim's ZMQ remote API port (hardware drivers, world builders) |
| `MQTT_HOST` | `localhost` | where the broker is (every process) |
| `MQTT_PORT` | `1883` | the broker's port |

**Running a second, separate copy** (e.g. to test next to a stack that's already running): start a second CoppeliaSim with a different remote-API port, and a second broker yourself, because the broker that `run.py` starts always listens on 1883:

```bash
mosquitto -p 1884 &
SIM_PORT=23010 MQTT_PORT=1884 .venv/bin/python run.py
```

## Tuning
Robot numbers are in the robot's profile, [robots/pioneer_p3dx.toml](robots/pioneer_p3dx.toml). Mission numbers are at the top of [planner/mission.py](planner/mission.py).

| What | Name | Value | Where |
|---|---|---|---|
| Stop distance at the ROCKS sign | `STOP_AT_ROCKS` | 1.25 m | [planner/mission.py](planner/mission.py) |
| Stop distance at a bucket tag | `STOP_AT_BUCKET` | 0.80 m | 〃 |
| Planner ticks per second | `TICK_HZ` | 10 | [planner/\_\_main\_\_.py](planner/__main__.py) |
| Top / minimum driving speed | `max_speed` / `min_speed` | 0.35 / 0.05 m/s | profile `[skills]` |
| Slow-down gain | `slow_down` | 0.8 | 〃 |
| Steering gain, turn limit | `turn_gain` / `max_turn` | 1.0 rad/s per unit `x_err` / 1.0 rad/s | 〃 |
| Turn first when the tag is this far off-centre | `turn_first` | 0.5 | 〃 |
| Search turn rate | `search_turn` | 0.5 rad/s, left | 〃 |
| Hand-over time / time-out | `handover_time` / `handover_timeout` | 3 s / 8 s | 〃 |
| Skills ticks per second | `TICK_HZ` | 20 | [skills/\_\_main\_\_.py](skills/__main__.py) |
| How long a sighting counts | `TAG_FRESH_S` | 1.0 s | [common/topics.py](common/topics.py) |
| Wheel radius / base / speed limit | `wheel_radius` / `wheel_base` / `max_wheel_speed` | 0.0975 m / 0.331 m / 8 rad/s | profile `[base]` |
| Watchdog | `watchdog` | 0.5 s | 〃 |
| Camera rate | `rate_hz` | 20 images/s at most | profile `[camera]` |
| Load / drop range | `reach` | 1.2 m | profile `[gripper]` |
| Printed tag size | `TAG_SIZE` | 0.30 m | [perception/\_\_main\_\_.py](perception/__main__.py) |

If you change the tag size, change it in both [perception/\_\_main\_\_.py](perception/__main__.py) and [world/config.py](world/config.py), and rebuild the world.

## Rebuilding the world
The scene is generated by two scripts that drive a running CoppeliaSim. With CoppeliaSim open on an empty scene:

```bash
.venv/bin/python world/build_world.py --seed 42                                   # ground, building, buckets, pile, tags
.venv/bin/python world/add_robot.py --save world/diamond_world.ttt                 # the Pioneer + camera + floating view
.venv/bin/python world/add_robot.py --robot dr20 --save world/diamond_world_dr20.ttt   # or: the DR20 instead
```

- `build_world.py` drops the rocks and gems in layers, lets them settle under physics, then freezes them, so only the robot costs physics time. The seed fixes the pile's shape. Everything lives under a `/World` object, so re-running replaces the previous world.
- `add_robot.py` loads the robot model named in the profile, removes its scripts and its own sensors, mounts the camera where the profile says, and adds the floating camera view. Re-running replaces the robot (one robot per scene).

All world dimensions are in [world/config.py](world/config.py). The robot software never reads that file.

> If the scene is also open in a CoppeliaSim window, close it **without saving** after rebuilding, then reopen the `.ttt`. Otherwise the old scene can be saved over the new one.

## Tests
```bash
.venv/bin/pytest
```
- [tests/test_bt.py](tests/test_bt.py): the behaviour-tree engine (Sequence with and without memory, Fallback, Repeat, status-change reporting, the running leaf), the read-only percepts, and the mission itself, ticked with a fake clock, fake sightings and a fake skills process. The tests check that the planner asks to search when it sees nothing, asks to approach a visible tag (and sends a goal, never a speed), waits for a stone, ignores status reports for older goals, picks the bucket of the colour it carries, starts a new lap after unloading, and gives up if a skill fails or the skills process goes silent.
- [tests/test_skills.py](tests/test_skills.py): every skill with fake percepts (steering direction, slowing down, turning first, the turn limit, arriving, losing the tag, search time-out, load / unload confirmed by the sensor or timed out), and the goal handling: preemption, holding still after a goal ends, and stopping when the lease runs out.
- [tests/test_hardware.py](tests/test_hardware.py): the wheel maths and its speed limit, and how the cargo sensor names a measured colour.
- [tests/test_rules.py](tests/test_rules.py): the tiering rules, read from the source code. Only `hardware/` touches the simulator; the planner imports no skill or driver code, sends only skill goals and never reads the robot profile; only the skills send motor and gripper commands; every topic comes from `common/topics.py`; every robot profile is complete.

## Troubleshooting
| Symptom | Cause / fix |
|---|---|
| `camera: no /PioneerP3DX/camera in the open scene` (or another driver) | The open scene doesn't match `ROBOT`. Open `world/diamond_world.ttt` (or `diamond_world_dr20.ttt` with `ROBOT=dr20`), then restart. |
| `no MQTT broker at localhost:1883` | No broker is running and `run.py` couldn't start one. Install Mosquitto, or start it yourself. |
| The robot doesn't move, and no log lines appear | Is the simulation running? Are `skills` and `planner` running? (Without them, the watchdog keeps the wheels at 0.) |
| The robot turns forever, then `Search for X: RUNNING → FAILURE` | The tag never came into view. Check the floating camera view, and check that perception is running (`tag N in view` lines in the terminal). |
| `Drive to X: RUNNING → FAILURE` and nothing from `[skills]` | The skills process isn't running: the planner got no status for 2 s. |
| `not loading: the robot is 1.4 m from the pile` | It stopped too far away. Lower `STOP_AT_ROCKS` (keep enough room for it to turn). |
| `dropped the … stone into the … bucket (WRONG bucket)` | The robot stopped closer to another bucket than to the right one. |
| Frame rate well under 10/s | The computer is busy. The 1 s `TAG_FRESH_S` window absorbs short gaps. |

## Files
| Path | What |
|---|---|
| [run.py](run.py) | starts the broker (if needed) and every process, bottom tier first; Ctrl-C stops them all |
| [planner/mission.py](planner/mission.py) | tier 3: what the tags mean, the tree (`build_tree`), its leaves (conditions and skill requests) |
| [planner/\_\_main\_\_.py](planner/__main__.py) | tier 3: the 10 Hz sense → decide → send loop |
| [planner/percepts.py](planner/percepts.py) | the planner's read-only input: tag sightings, cargo, skill status |
| [planner/bt.py](planner/bt.py) | the behaviour-tree engine: Sequence, Fallback, Repeat, Condition, Action, with status-change reporting |
| [skills/skills.py](skills/skills.py) | tier 2: the skills (approach_tag, search_turn, stand_still, load, unload) and the goal handling, all pure |
| [skills/\_\_main\_\_.py](skills/__main__.py) | tier 2: the 20 Hz process (goal in; twist, gripper command and status out) |
| [perception/\_\_main\_\_.py](perception/__main__.py) | camera image → AprilTags with position in the image and distance |
| [hardware/](hardware/) | tier 1, one process per device: `base.py` (wheels, watchdog), `gripper.py` (stone hand-over), `camera.py`, `cargo_sensor.py`, `sim_console.py` (starts the sim, log window), `sim.py` (shared helper) |
| [robots/](robots/) | robot profiles: every robot-specific number (`pioneer_p3dx.toml`, `dr20.toml`) |
| [common/topics.py](common/topics.py) | every MQTT topic: the contract between the processes |
| [common/bus.py](common/bus.py) | the MQTT wrapper: `publish`, `subscribe`, `log` |
| [common/msg.py](common/msg.py) | the message envelope (JSON, and binary for images) |
| [common/profile.py](common/profile.py) | loads the robot profile named by `ROBOT` |
| [world/config.py](world/config.py) | every world dimension and position |
| [world/build_world.py](world/build_world.py), [world/add_robot.py](world/add_robot.py) | the scripts that build the scene |
| [world/diamond_world.ttt](world/diamond_world.ttt), [world/diamond_world_dr20.ttt](world/diamond_world_dr20.ttt) | the built scenes (Pioneer, DR20), ready to open |
| [broker/mosquitto.conf](broker/mosquitto.conf) | the broker config `run.py` uses (local only, port 1883) |
| [tests/](tests/) | behaviour-tree, skill, hardware and tiering-rule tests |
| [docs/architecture.md](docs/architecture.md) | the tiers, processes, topics, messages, timing, hand-over, safety layers |
| [docs/behavior_tree.md](docs/behavior_tree.md) | the tree, node types, a lap in log lines, how it knows it's close enough, how the skills steer, known limitations |
| [docs/message_flow.md](docs/message_flow.md) | sequence diagrams: one image to the wheels, a goal and its status, a load, a crash, a log line |
| [docs/porting.md](docs/porting.md) | moving to another robot: what changes, before vs. after the refactor |
| [docs/images/](docs/images/) | pictures used in the docs; `make_sequences.py` draws the `seq_*.svg` diagrams from the code |

The diagrams in `docs/` are Mermaid. GitHub draws them. In VS Code, install the *Markdown Preview Mermaid Support* extension and open the preview (⇧⌘V).
