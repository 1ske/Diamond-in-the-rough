# Diamond in the rough

A Pioneer P3DX robot in CoppeliaSim that finds its way **without a map**, using only AprilTags seen by one camera. It drives to the rock pile, gets a random stone (red, green or blue), takes it through the door to the bucket of that colour, and repeats until the pile is empty. On the way it **drives around obstacles** (Braitenberg avoidance with a ring of range sensors), and when its **battery** runs low it goes to the charger first.

The goal is **understandability**. Every decision can be traced to one node in a small behaviour tree and to one line in CoppeliaSim's log window.

- **The order** (rocks, load, deliver) is the mission Sequence in `build_tree()` in [planner/mission.py](planner/mission.py).
- **The priorities** are the tree's top Fallback: *Recharge* comes before the mission, so a low battery interrupts whatever the robot is doing. Obstacles are not a decision: the drive skill steers round them as a reflex.
- **The bucket** is chosen by the tree's "Carrying RED? / GREEN? / BLUE?" checks against the cargo sensor.
- **The decisions** come from a behaviour tree ([docs/behavior_tree.md](docs/behavior_tree.md)). Every change in the tree is written to CoppeliaSim's log window.
- **The parts** are three tiers of small processes that only talk through an MQTT broker ([docs/architecture.md](docs/architecture.md)). Sensing and acting are separate, and the behaviour tree only decides; it never steers.
- **Another robot** needs only a profile file and a scene: [docs/porting.md](docs/porting.md). Proven with a second robot, the DR20.

This is a simplified restart of `Logistics-Env-Robotics`, which uses the same world layout.

**Contents:** [How it works](#how-it-works) · [The world](#the-world) · [How it reads a tag](#how-it-reads-a-tag-nothing-is-trained) · [How it steers](#how-it-steers-to-a-tag) · [How it knows it's close enough](#how-it-knows-its-close-enough) · [How it avoids obstacles](#how-it-avoids-obstacles-braitenberg) · [Losing a tag](#losing-a-tag-and-finding-it-again) · [The battery](#the-battery-and-the-charger) · [Setup](#setup) · [Run it](#run-it) · [Another robot](#another-robot) · [Configuration](#configuration) · [Tuning](#tuning) · [Rebuilding the world](#rebuilding-the-world) · [Tests](#tests) · [Troubleshooting](#troubleshooting) · [Files](#files)

## How it works

![The tiers stacked: planner, skills, hardware, simulator. Only topics on the broker cross between them. Commands go down one tier at a time; readings go up, and some go straight to the planner.](docs/images/arch_layers.svg)

Three tiers, one kind of job each. Each tier talks only to the tier next to it, and only through topics on the MQTT broker (yellow): commands go down, readings come up. The planner reads no sensor; the skills tell it what the robot senses. More, with charging as an example: [docs/architecture.md](docs/architecture.md#how-the-tiers-are-decoupled).

| Tier | Processes | Job | Knows |
|---|---|---|---|
| **3 · planner** ([planner/](planner/)) | `planner` | Ticks the behaviour tree 10× per second and sends one *skill goal*, e.g. "approach tag 1, stop at 1.25 m". It never computes a speed. | what each tag ID means and how close to stop. **No coordinates, no robot numbers.** |
| **2 · skills** ([skills/](skills/)) | `skills` | Runs the goal 20× per second: turns tag sightings and range readings into `{v, w}` for the wheels, or asks the gripper and waits for the cargo sensor. Reports back RUNNING / SUCCESS / FAILURE. | how to steer to a tag and round obstacles, search, hand over and charge; where a tag was last seen; the robot's speed limits (from its profile) |
| — ([perception/](perception/)) | `perception` | Turns each camera image into a list of AprilTags: ID, how far left/right of centre, and how far away. | the tag family and printed size |
| **1 · hardware** ([hardware/](hardware/)) | `camera`, `cargo_sensor`, `range_sensor`, `imu`, `battery` (sensors); `base`, `gripper` (actuators); `sim_console` | The only code that touches CoppeliaSim. Sensors publish what they measure; actuators obey, and publish nothing. The base stops the wheels if commands stop coming, or the battery is empty. | the simulator, the robot's geometry (from its profile) |

The mission, read straight off the tree:

```
↻ forever
  ? priorities
     →* Recharge             battery low? → GoTo CHARGER → Charge to 95 %
     →* mission
          1. Have a stone     carrying one? else GoTo ROCKS → Load a stone
          2. Deliver it       the branch for the carried colour: GoTo <its tag> → Unload

  every GoTo X:  At X? / Drive to X (seen in the last 10 s) / Search for X
                 (the drive steers round obstacles by itself: a Braitenberg reflex)
```

The full tree, the node types, and a lap with real log lines: [docs/behavior_tree.md](docs/behavior_tree.md). The tiers, topics, message formats, timing and crash behaviour: [docs/architecture.md](docs/architecture.md). Single messages followed step by step, as sequence diagrams: [docs/message_flow.md](docs/message_flow.md).

## The world

```
  y
  ^
  |                                          +--------- building ---------+
  |                                          |                  [R] tag 2 RED
  |   tag 1   pile                            |                            |
  |   ROCKS  (oooo)  <-- robot starts (O) door                   [G] tag 3 GREEN
  +-------------------------------- cylinder --                           |
  |                                          |                  [B] tag 4 BLUE
  |           [charging pad]                  +-----------------------------+
  |            tag 5 CHARGER
```

- **Tag 1, ROCKS**, is a sign on an orange board standing *behind* the rock pile. Driving at the sign leads the robot to the pile, and the distance to the sign says how close it is to the rocks. The robot stops 1.25 m from the sign, leaving its bumper about 35 cm from the rocks (room to turn around).
- **Tags 2–4** hang on the building's back wall above the red, green and blue buckets, each framed in its bucket's colour. The robot stops 0.80 m from them.
- **The stones** are the 12 coloured gems in the pile (4 of each colour), among 70 grey rocks. There's no real gripper. When the robot asks at the pile, the simulated gripper puts a random gem on its back; when it asks at a bucket, it drops the gem into the nearest bucket ([hardware/gripper.py](hardware/gripper.py)). The robot learns what it carries from the cargo sensor, which looks at the stone ([hardware/cargo_sensor.py](hardware/cargo_sensor.py)).
- **The cylinder** (0.30 m across, 0.15 m tall) stands in front of the door, right on the line from the pile to the GREEN bucket, so every trip in or out has to go around it. It is lower than the camera, so the tags can be seen over it. Only the range sensors see it; there is no tag on it.
- **The charger** is a flat yellow pad south of the start, with **tag 5, CHARGER** on a sign behind it. The robot charges while it stands on the pad. The pad is wide (1.1 m across) because `approach_tag` controls how far from the tag the robot stops, not from which side it comes: arriving at up to ~45° off the front still puts it on the pad. The charger can't be seen from inside the building (the walls are in the way), and the buckets can't be seen from the charger. So a robot that can't find one first heads for the ROCKS sign, which can be seen from everywhere, and looks from there.
- The ROCKS sign, the pile and the door are on one line, and the door is 1.6 m wide, so every straight line between the pile and a bucket passes through it.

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
| Cylinder | centre (0.25, 0), radius 0.15 m, 0.15 m tall |
| Charging pad | centre (−1.0, −2.2), radius 0.55 m |
| CHARGER tag (5) | (−1.0, −3.0), 0.30 m up (lower than the others, so it stays in view at 0.60 m), facing north |

All tags are 0.30 m wide, from the `36h11` AprilTag family. The Pioneer's camera is 640 × 480 with a 60° field of view, 0.30 m above the ground and 0.20 m ahead of the robot's centre. Six range sensors (40° cones, like the real P3DX's sonars) sit on the edge of its body, 0.15 m up, looking out at ±20°, ±45° and ±75°, tilted 7° down so they also see the low rock pile (the floor itself isn't detectable), and see up to 1 m ([robots/pioneer_p3dx.toml](robots/pioneer_p3dx.toml)).

## How it reads a tag (nothing is trained)
No machine learning is involved. Reading an AprilTag is a fixed, classic computer-vision algorithm (OpenCV's `ArucoDetector`):
1. Find dark four-sided outlines in the grey image (edges → straight lines → quadrilaterals).
2. Un-distort each one into a square and read its inner 6 × 6 grid of black and white cells: 36 bits.
3. Look the bits up in the tag family's code book (`36h11`: 587 codes, chosen so they differ by at least 11 bits). A few misread cells are corrected, and anything else is rejected. This is why a rock or a wall pattern is practically never mistaken for a tag.

The result is an **ID** plus the tag's four corners in the image. Everything after that is written by us:
- **What the ID means:** `TAG_NAMES = {1: "ROCKS", 2: "RED", 3: "GREEN", 4: "BLUE", 5: "CHARGER"}` in [planner/mission.py](planner/mission.py). Perception and the skills don't know this.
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

## How it avoids obstacles (Braitenberg)
The camera only finds tags. Obstacles are found by the **range sensors** (tier 1, [hardware/range_sensor.py](hardware/range_sensor.py)): each reports the gap between the robot's body and the nearest thing in its direction.

Avoiding is not a decision in the behaviour tree. It is a **reflex** of the drive skill, `approach_tag` (tier 2, [skills/skills.py](skills/skills.py)), which is a *Braitenberg vehicle*: sensors wired straight to the steering, the same way on every tick, with no modes and no plan. It loves the tag and fears obstacles:

```
w = 1.5 × bearing of the tag × (1 − front)  +  1.5 × push        the tag pulls, obstacles push
v = speed towards the tag × (1 − front)                          slower when something is ahead
```
1. **Feel:** each range sensor feels `a = 0` when nothing is nearer than 0.65 m, rising to `a = 1` at 0.2 m.
2. **Crossed wires:** what the left sensors feel turns the robot right, and the other way round: `push = Σ right − Σ left`, each sensor weighted by `cos(angle)`. A sensor looking ahead (20°: 0.94) counts more than one looking sideways (75°: 0.26): what is beside the robot isn't in its way.
3. **Pull:** the tag's bearing turns the robot towards it. The pull fades only with what is *ahead* (`front`, the strongest feeling weighted by `cos(angle)`), so up close the obstacle always wins, and once the robot is beside the obstacle the tag pulls it back on course.
4. **Dead ahead,** left and right cancel out. Then the robot goes round on the tag's side, picked when that obstacle comes dead ahead and kept while it stays there.
5. **Smooth:** the turn rate moves 30 % of the way to the new value each tick, so a reading jumping from one sensor cone to the next doesn't jerk the robot.
6. **The goal is not an obstacle:** within its stop distance + 0.7 m of the tag, the range sensors are ignored (the pile, a bucket and the charger sign stand right behind their tags).

Far from obstacles this is the plain visual servoing from [How it steers](#how-it-steers-to-a-tag). Near the cylinder the push grows smoothly and the robot curves round it in one arc, then the pull brings it back towards the tag, all within the same skill and the same goal. The skills log one line when the drive starts steering round an obstacle and one when it is clear again:
```
[skills] goal 9: approach_tag(tag=2, stop_at=0.8)
[skills] goal 9: steering round an obstacle
[skills] goal 9: clear of obstacles
[skills] goal 9: approach_tag SUCCESS (0.80 m from tag 2)
```

**Why one reflex and not a tree branch:** an earlier version had "Obstacle in the way? → go around it" in the tree, switching between a drive skill (steer at the tag, which is at the cylinder) and an avoid skill (steer away). Every switch flipped the steering, so the robot zig-zagged round the cylinder and kept losing its tag. Summing both in one controller is what Braitenberg vehicles do, and it goes round in one arc. In test runs: about 9–10 s per pass, the body at least 10 cm from the cylinder.

## Losing a tag (and finding it again)
Going round the cylinder, the tag can leave the camera's view. Three things handle that:

1. **The tag memory** (tier 2, `TagMemory` in [skills/skills.py](skills/skills.py)). Whenever a tag is seen, the skills note its direction in the room: the robot's heading from the **IMU** ([hardware/imu.py](hardware/imu.py)) plus the tag's bearing in the image (from perception). Later, `that direction − heading now` says where the tag is now, even after the robot has turned. It's not a map, only "it was over there".
2. **Keep driving by memory.** While the tag is out of view, `approach_tag` steers by the remembered bearing, for up to 10 s (`TAG_MEMORY_S` in [common/topics.py](common/topics.py)). The tree's "Seen X? (in the last 10 s)" uses the same number, so the same drive goal keeps running: no switching.
3. **Search** (the planner, then the `search` skill), if the tag hasn't been seen for 10 s: turn a full turn, towards the side the tag was last seen on. If it is still not in view, drive across the direction the tag was last seen in for a few seconds, then look again, each time the other way and a little further. It gives up after 90 s.
   - **Look from somewhere else** (for the charger and the buckets): the charger can't be seen from inside the building, and the buckets can't be seen from the charger. So searching for them first goes to 2 m in front of the ROCKS sign, which can be seen from everywhere, and looks from there.

**Why the cylinder is low** (0.15 m, under both cameras): a tall one stood on the only line of sight from the pile through the door, and hid the bucket tags from where the robot looks for them.

## The battery and the charger
The simulated robot has no battery, so [hardware/battery.py](hardware/battery.py) is one. Like the gripper, it plays physics:
- **Drain:** every 0.2 s, the level drops by `(0.00125 + 0.015 × |speed| + 0.005 × |turn rate|) × seconds`. The speed and turn rate are *measured* in the simulator, not taken from the commands. Driving at full speed empties it about five times faster than standing still. From full, it runs low (25 %) after about one to two laps, depending on how much avoiding and searching they took.
- **Charge:** while the robot's centre is within 0.60 m of the pad's centre and it stands still, the level rises by 5 % per second.
- **Empty:** at 0 % the base stops the wheels, whatever is commanded.

It publishes `{level, charging}` on `robot/sensors/battery`; the skills pass it on to the planner in `skills/state`. **"Battery low? (< 25 %)"** is the first check in the whole tree. When it is true, *Recharge* takes over: GoTo CHARGER (stop 0.60 m from tag 5, which puts the robot on the pad; the battery saying "charging" also counts as arrived, like a real robot's charging contacts), then the `charge` skill holds still until the battery says 95 %. Recharge has memory, so the robot doesn't leave at 26 %. Afterwards the mission starts over at "Have a stone?": a robot that was carrying a stone takes it straight to its bucket.

To see it without waiting for four laps: `BATTERY_START=0.3 .venv/bin/python run.py`.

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
2. Run `.venv/bin/python run.py`. It starts the broker if needed, then every process, bottom tier first (`sim_console`, which starts the simulation, then `base`, `gripper`, `cargo_sensor`, `imu`, `range_sensor`, `battery`, `camera`, `perception`, `skills`, `planner`). Ctrl-C stops everything.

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
.venv/bin/python -m hardware.imu
.venv/bin/python -m hardware.range_sensor
.venv/bin/python -m hardware.battery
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
- **Kill perception:** no tags arrive, so after 1 s every "See X?" fails. The robot heads back to where the tag was, then searches. After 90 s without a tag, the mission fails.
- **Kill the range sensor:** after 1 s the old sweep stops counting, the drive feels nothing, and the robot drives straight into the cylinder.
- **Start with a low battery:** `BATTERY_START=0.3 .venv/bin/python run.py`. After a few metres, Recharge takes over.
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
| `BATTERY_START` | the profile's `start_level` (1.0) | the battery level when the simulation starts (`battery`) |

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
| Stop distance at the CHARGER tag | `STOP_AT_CHARGER` | 0.60 m | 〃 |
| Go and charge below / charge until | `BATTERY_LOW` / `BATTERY_FULL` | 25 % / 95 % | 〃 |
| Planner ticks per second | `TICK_HZ` | 10 | [planner/\_\_main\_\_.py](planner/__main__.py) |
| Top / minimum driving speed | `max_speed` / `min_speed` | 0.35 / 0.05 m/s | profile `[skills]` |
| Slow-down gain | `slow_down` | 0.8 | 〃 |
| The tag's pull, turn limit, turn smoothing | `bearing_gain` / `max_turn` / `turn_smoothing` | 1.5 rad/s per rad of bearing / 1.0 rad/s / 0.3 | 〃 |
| In open space, turn on the spot first when the tag is this far off | `turn_first` | 0.3 rad | 〃 |
| Obstacles: sensors start to feel / feel fully / push | `avoid_range` / `avoid_min` / `avoid_turn` | 0.65 m / 0.2 m / 1.5 rad/s | 〃 |
| Near the goal, obstacles are ignored within | `dock_margin` | stop distance + 0.7 m | 〃 |
| Search turn rate / speed / move time / time-out | `search_turn` / `search_speed` / `search_wander` / `search_timeout` | 0.5 rad/s / 0.20 m/s / 4 s × lap / 90 s | 〃 |
| Not charging after (not on the pad) | `charge_timeout` | 5 s | 〃 |
| Hand-over time / time-out | `handover_time` / `handover_timeout` | 3 s / 8 s | 〃 |
| Skills ticks per second | `TICK_HZ` | 20 | [skills/\_\_main\_\_.py](skills/__main__.py) |
| How long a sighting / a range sweep counts | `TAG_FRESH_S` / `RANGE_FRESH_S` | 1.0 s / 1.0 s | [common/topics.py](common/topics.py) |
| A tag out of view is still driven to (by memory) for | `TAG_MEMORY_S` | 10 s | 〃 |
| Wheel radius / base / speed limit | `wheel_radius` / `wheel_base` / `max_wheel_speed` | 0.0975 m / 0.331 m / 8 rad/s | profile `[base]` |
| Watchdog | `watchdog` | 0.5 s | 〃 |
| Camera rate | `rate_hz` | 20 images/s at most | profile `[camera]` |
| Load / drop range | `reach` | 1.2 m | profile `[gripper]` |
| Range sensors: angles, reach, rate | `angles` / `max_range` / `rate_hz` | ±20°, ±45°, ±75° / 1.0 m / 10 sweeps/s at most | profile `[range_sensor]` |
| Battery drain, charge rate, charger reach | `idle_drain`, `drain_per_speed`, `drain_per_turn` / `charge_rate` / `charger_reach` | 0.00125/s, 0.015 per m/s, 0.005 per rad/s / 5 %/s / 0.60 m | profile `[battery]` |
| Printed tag size | `TAG_SIZE` | 0.30 m | [perception/\_\_main\_\_.py](perception/__main__.py) |

If you change the tag size, change it in both [perception/\_\_main\_\_.py](perception/__main__.py) and [world/config.py](world/config.py), and rebuild the world.

## Rebuilding the world
The scene is generated by two scripts that drive a running CoppeliaSim. With CoppeliaSim open on an empty scene:

```bash
.venv/bin/python world/build_world.py --seed 42                                   # ground, building, buckets, pile, tags, charger, cylinder
.venv/bin/python world/add_robot.py --save world/diamond_world.ttt                 # the Pioneer + camera + range sensors + floating view
.venv/bin/python world/add_robot.py --robot dr20 --save world/diamond_world_dr20.ttt   # or: the DR20 instead
```

- `build_world.py` drops the rocks and gems in layers, lets them settle under physics, then freezes them, so only the robot costs physics time. The seed fixes the pile's shape. Everything lives under a `/World` object, so re-running replaces the previous world.
- `build_world.py` also marks what the range sensors may see: everything except the floors, the tag cards and the charging pad.
- `add_robot.py` loads the robot model named in the profile, removes its scripts and its own sensors, mounts the camera and the range sensors where the profile says, makes the robot invisible to its own sensors, and adds the floating camera view. Re-running replaces the robot (one robot per scene).

All world dimensions are in [world/config.py](world/config.py). The robot software never reads that file.

> If the scene is also open in a CoppeliaSim window, close it **without saving** after rebuilding, then reopen the `.ttt`. Otherwise the old scene can be saved over the new one.

## Tests
```bash
.venv/bin/pytest
```
- [tests/test_bt.py](tests/test_bt.py): the behaviour-tree engine (Sequence with and without memory, Fallback, Repeat, status-change reporting, the running leaf), the read-only percepts, and the mission itself, ticked with a fake clock, fake sightings, a fake battery and a fake skills process. The tests check that the planner asks to search when it sees nothing, asks to approach a visible tag (and sends a goal, never a speed), waits for a stone, ignores status reports for older goals, picks the bucket of the colour it carries, starts a new lap after unloading, and gives up if a skill fails or the skills process goes silent. They also check that a low battery interrupts the mission for the charger (looked for from the rocks if it isn't in view), that charging goes on to 95 % and the stone is then delivered, that every GoTo is just arrived / drive / search with no avoidance node, and that a tag out of view keeps the same drive goal for 10 s, then is searched for.
- [tests/test_skills.py](tests/test_skills.py): every skill with fake percepts (steering direction, slowing down, turning first, the turn limit, smoothing, arriving; the Braitenberg drive turning away from an obstacle while it keeps moving, pushing harder the nearer it is, going round on the tag's side and keeping it, the tag pulling it back, ignoring the goal itself, driving on by memory and then giving up; the search's turn direction and zig-zag; charging; load / unload confirmed by the sensor or timed out), the tag memory, and the goal handling: preemption, holding still after a goal ends, and stopping when the lease runs out.
- [tests/test_hardware.py](tests/test_hardware.py): the wheel maths and its speed limit, how the cargo sensor names a measured colour, the battery's drain and charge, and the IMU's unwrapped heading.
- [tests/test_rules.py](tests/test_rules.py): the tiering rules, read from the source code. Only `hardware/` touches the simulator; the planner imports no skill or driver code, sends only skill goals and never reads the robot profile; only the skills send motor and gripper commands; every topic comes from `common/topics.py`; every robot profile is complete.

## Troubleshooting
| Symptom | Cause / fix |
|---|---|
| `camera: no /PioneerP3DX/camera in the open scene` (or another driver) | The open scene doesn't match `ROBOT`. Open `world/diamond_world.ttt` (or `diamond_world_dr20.ttt` with `ROBOT=dr20`), then restart. |
| `no MQTT broker at localhost:1883` | No broker is running and `run.py` couldn't start one. Install Mosquitto, or start it yourself. |
| The robot doesn't move, and no log lines appear | Is the simulation running? Are `skills` and `planner` running? (Without them, the watchdog keeps the wheels at 0.) |
| The robot turns and zig-zags for 90 s, then `Search for X: RUNNING → FAILURE` | The tag never came into view. Check the floating camera view, and check that perception is running (`tag N in view` lines in the terminal). |
| The robot drives into the cylinder | Is `range_sensor` running (`sweeps/s` every 10 s in the terminal)? Was the scene rebuilt with the range sensors (`/PioneerP3DX/range_0` …)? |
| The robot swerves away from the pile or a bucket instead of stopping at it | Something is felt (nearer than `avoid_range`) before the robot is within stop distance + `dock_margin` of the tag. Raise `dock_margin` in the profile's `[skills]`. |
| `Charge to 95%: RUNNING → FAILURE` (`not charging after 5 s`) | The robot stopped beside the pad. Check `STOP_AT_CHARGER` against the pad position in [world/config.py](world/config.py), or raise `charger_reach`. |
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
| [planner/percepts.py](planner/percepts.py) | the planner's read-only input: tag sightings, cargo, battery, skill status |
| [planner/bt.py](planner/bt.py) | the behaviour-tree engine: Sequence, Fallback, Repeat, Condition, Action, with status-change reporting |
| [skills/skills.py](skills/skills.py) | tier 2: the skills (approach_tag: a Braitenberg drive to a tag, round obstacles; search, charge, stand_still, load, unload), the tag memory and the goal handling, all pure |
| [skills/\_\_main\_\_.py](skills/__main__.py) | tier 2: the 20 Hz process (goal in; twist, gripper command and status out) |
| [perception/\_\_main\_\_.py](perception/__main__.py) | camera image → AprilTags with position in the image and distance |
| [hardware/](hardware/) | tier 1, one process per device: `base.py` (wheels, watchdog), `gripper.py` (stone hand-over), `camera.py`, `cargo_sensor.py`, `range_sensor.py`, `imu.py`, `battery.py` (simulated battery and charger), `sim_console.py` (starts the sim, log window), `sim.py` (shared helper) |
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
| [docs/images/](docs/images/) | pictures used in the docs; `make_architecture.py` draws the `arch_*.svg` figures and `make_sequences.py` the `seq_*.svg` diagrams, from the code |

The diagrams in `docs/` are Mermaid. GitHub draws them. In VS Code, install the *Markdown Preview Mermaid Support* extension and open the preview (⇧⌘V).
