# Architecture: three tiers, small processes, one broker

The robot software is split into three **tiers**. Each tier has one kind of job, and each part of a tier is its own small program (process):

| Tier | Folder | Job | Reads | Sends | Rate |
|---|---|---|---|---|---|
| **3 · planner** | [planner/](../planner/) | Decides *what* to do next (a behaviour tree) | skill status, `skills/state` (what the robot senses) | skill goals | 10 Hz |
| **2 · skills** | [skills/](../skills/) | Works out *how*: turns a goal plus percepts into motor and gripper commands | tags, range sweeps, heading, cargo, battery, goals | twist, gripper commands, skill status, `skills/state` | 20 Hz |
| **1 · hardware** | [hardware/](../hardware/) | Is the robot: sensor drivers publish readings, actuator drivers obey commands | the robot (here: CoppeliaSim) | camera images, cargo, range, heading and battery readings | each its own |

Next to the tiers is **perception** ([perception/](../perception/)), which turns camera images into tag sightings. It is pure processing and belongs to no tier; only tier 2 reads what it publishes.

**The processes never call each other.** Each one publishes messages on named *topics* and subscribes to the topics it needs. The broker (Mosquitto, MQTT) delivers them. The full topic list is in [common/topics.py](../common/topics.py), which is the contract between all of them.

Why it's built this way:
- **Sensing and acting are separate.** A sensor driver only publishes, an actuator driver only obeys. What the robot *believes* always comes from a sensor, never from an actuator's memory of what it did.
- **Each tier can be understood alone.** The planner has no speeds or gains. The skills don't know what a tag means or what the mission is. The base doesn't know who is driving it.
- **Each tier can be replaced alone.** Another robot changes tier 1 and its profile. A real robot replaces tier 1. Both are worked through file by file in [porting.md](porting.md).
- **A crash stays local, and every layer stops the robot safely.** Kill the planner, and the skills stop the robot. Kill the skills, and the base stops the wheels.

To follow single messages through the system step by step (an image becoming wheel speeds, a goal and its status, a load, a crash, a charge), see the sequence diagrams in [message_flow.md](message_flow.md).

## How the tiers are decoupled

![Planner, skills, hardware and the simulator stacked. Each tier talks only to the next one, through topics on the broker.](images/arch_layers.svg)

One rule: **each tier talks only to the tier next to it, and only through topics.**
- **Down:** the planner sends a goal to the skills; the skills send drive and grip commands to the hardware.
- **Up:** the hardware sends readings to the skills; the skills send the planner their status and a summary of what the robot senses (`skills/state`). The planner reads no sensor itself.
- **Perception** sits beside the stack: it turns camera images into tags, for the skills.
- **No process calls another.** Each publishes on a topic and subscribes to the topics it needs. No folder imports another tier's code. [tests/test_rules.py](../tests/test_rules.py) checks both.

The one thing all tiers share is the list of topics and message formats in [common/topics.py](../common/topics.py). That file is the contract between them.

### Inside every process

![Every process: a message is stored in an inbox; the process's own loop senses, decides and acts.](images/arch_process.svg)

A process never waits for another. If a message is late, it uses the newest one it has; if a sender dies, the silence is noticed (the skills' lease, the base's watchdog) and the robot stops.

### Example: charging

![Charging through the tiers: the planner decides to charge, the skills drive and wait, the battery measures.](images/arch_charging.svg)

Charging is one piece per tier, each doing only its own job:

| Tier | Does | Change it here, and only here |
|---|---|---|
| planner | battery below 25 %? go to the charger, charge to 95 % | charge at 30 % instead: `planner/mission.py` |
| skills | drive to tag 5, stand still until the battery is full | a dock that needs exact alignment: `skills/skills.py` |
| battery | measures the level, charges on the pad | a real battery: `hardware/battery.py` |

The step by step version is [diagram 7 in message_flow.md](message_flow.md#7-charging).

The figures are drawn by [images/make_architecture.py](images/make_architecture.py) and [images/make_sequences.py](images/make_sequences.py); re-run them after changing a topic.

## Who talks to whom

The picture at the top of the previous section shows the directions; this table is every topic. Every arrow goes through the broker, and so do the `log/<process>` lines that every process sends to `sim_console`.

| Topic | From → to | Contents (`data` in the envelope) | When |
|---|---|---|---|
| `robot/camera/rgb` | camera → perception | JPEG image + `{width, height, fov}` (binary message, see below) | at most once per simulation step |
| `perception/tags` | perception → skills | `{tags: [{id, x_err, bearing, distance}], image_seq}`. `bearing` is `x_err` as an angle (rad, + = left). `tags` is empty if nothing is seen; `image_seq` is the `seq` of the camera image it came from | once per image |
| `robot/sensors/cargo` | cargo_sensor → skills | `{stone: "red", "green", "blue" or null}`. *Retained*, so a process that (re)starts gets the current value at once | on change, and every 1 s |
| `robot/sensors/range` | range_sensor → skills | `{angles: [rad, + = left], ranges: [m or null], max_range}`: the gap from the body to the nearest thing in each sensor's direction | ≤ 10 per s |
| `robot/sensors/imu` | imu → skills | `{yaw}`: rad turned since the simulation started, + = left, unwrapped | 20 per s |
| `robot/sensors/battery` | battery → skills, base | `{level: 0..1, charging: bool}`. *Retained*. The base stops the wheels when it reads empty (the simulator's physics) | 5 per s |
| `skills/goal` | planner → skills | `{goal_id, skill, params}`, e.g. `{goal_id: 5, skill: "approach_tag", params: {tag: 4, stop_at: 0.8}}` | every planner tick: a lease |
| `skills/status` | skills → planner | `{goal_id, skill, status: "RUNNING" / "SUCCESS" / "FAILURE", text}` | every skills tick while a goal is live |
| `skills/state` | skills → planner | `{tags: {id: {age, x_err, distance}}, cargo, battery}`: what the robot senses, the planner's only view of the sensors. Ages, not times, so the two clocks don't matter | every skills tick |
| `robot/cmd/twist` | skills → base | `{v, w}`: forward speed (m/s), turn rate (rad/s, + = left) | every skills tick while a goal is live |
| `robot/cmd/gripper` | skills → gripper | `{action: "load" or "unload"}` (QoS 1) | once per load / unload |
| `log/<process>` | everyone → sim_console | `{text}`: one line for CoppeliaSim's log window (QoS 1) | on events |

Two more numbers are part of the contract: `TAG_FRESH_S = 1.0`. A sighting counts as current for 1 s after it arrives. The skills ("tag lost?") and the planner ("See X?", from the ages in `skills/state`) use the same value, so they can't disagree about what is visible. `RANGE_FRESH_S = 1.0` does the same for range sweeps: an older sweep says nothing about what is near now. And `TAG_MEMORY_S = 10.0`: a tag out of view for less than this is still driven to by where it was last seen (the skills) and still counts as "Seen X?" (the planner), so the same drive goal keeps running.

### The message envelope
Every message has the same envelope ([common/msg.py](../common/msg.py)):

```json
{"t_wall": 1731670000.12, "seq": 42, "src": "skills", "data": {...}}
```

| Field | Meaning |
|---|---|
| `t_wall` | wall-clock time when the message was created (Unix s), for latency measurements |
| `seq` | a per-topic counter of the sender, to spot dropped messages |
| `src` | name of the sending process |

The envelope deliberately carries no simulation time: a real robot can't read the simulator's clock, so the robot's code only uses its own clock.

Camera images are binary: the same envelope as a JSON header, then the JPEG.

```
b"BIN1" | uint32 big-endian header length | header JSON (envelope, data = {width, height, fov}) | JPEG bytes
```

[common/bus.py](../common/bus.py) wraps all of this: `Bus("name").start()`, `bus.subscribe(topic, callback)`, `bus.publish(topic, data)`, `bus.log(text)`. Each process has one MQTT connection. Callbacks run on the MQTT thread, so they only store the newest message, and the process's own loop does the work.

## What each process knows

| Process | Knows | Doesn't know |
|---|---|---|
| **planner** | what each tag means, which tag belongs to which colour, how close to stop, when the battery is low | speeds, gains, the robot, any coordinate: **there is no map** |
| **skills** | how to steer to a tag and round obstacles on the way (a Braitenberg reflex), drive on by memory or search for a lost tag, hand over a stone, charge; where each tag was last seen (a direction, not a position); the robot's speed limits and gains (from its profile) | what a tag means, the mission |
| **perception** | the tag family (`36h11`), the printed tag size (0.30 m) | what the tags mean, the mission, the robot |
| **base** | wheel radius, wheel base, wheel-speed limit (from the profile) | who drives it, tags, stones |
| **gripper** | how to load and unload in the simulated world | the mission; it publishes nothing |
| **battery** | how fast the battery drains and charges, where the charging pad is (ground truth, kept inside) | the mission |
| **camera, cargo_sensor, range_sensor, imu** | how to read their sensor | everything else |
| **sim_console** | how to start the simulation and write to its log window | everything else |

The world's coordinates are only in [world/config.py](../world/config.py), which only the world builders read.

## The robot profile
Every number that depends on *which robot* this is lives in one TOML file: [robots/pioneer_p3dx.toml](../robots/pioneer_p3dx.toml) (or [robots/dr20.toml](../robots/dr20.toml)), picked with `ROBOT=…`. Tier 1 reads its sections (`[sim]` object paths, `[base]`, `[camera]`, `[gripper]`, `[cargo_sensor]`, `[range_sensor]`, `[imu]`, `[battery]`). Tier 2 reads `[skills]` (speed limits, gains, hand-over times). The scene builder reads `[scene]`. **The planner reads none of it.** Loader: [common/profile.py](../common/profile.py).

## Tier 2: skills as goal-based actions
A skill is a small controller with a goal in and a status out, modelled on a ROS action but without ROS:

![The planner sends a goal, the skills answer with a status, until the goal is done and the next one comes](images/seq_deciding.svg)

The rules, in [skills/skills.py](../skills/skills.py) (`Executor`):
- **A new `goal_id` starts a new skill**, and drops the one before it (*preemption*). This is how the planner switches from search to approach the moment it sees the tag.
- **The same `goal_id` again** just renews the *lease*. If no goal arrives for 0.5 s, the planner is gone. The skills send one `(0, 0)`, log `no goal for 0.5 s`, and go quiet.
- **A finished skill holds still** and keeps reporting its final status until the next goal arrives.
- **Status reports carry the `goal_id`.** The planner ignores reports for older goals, so a late "SUCCESS" from the search can't be mistaken for the approach finishing.

The controllers themselves are pure classes (no MQTT, no clock, no simulator), tested with fake percepts in [tests/test_skills.py](../tests/test_skills.py).

The `Executor` also keeps a **tag memory** (`TagMemory`) up to date on every tick, whatever skill runs: for each tag, the direction it was last seen in (the IMU's heading plus the tag's bearing). It survives a change of goal, so `approach_tag` (driving on while the tag is out of view) and `search` know where it was. It is tier 2's only state between goals.

## Tier 3: inputs are read-only, the output is returned
Each tick, the planner builds a frozen `Percepts` snapshot ([planner/percepts.py](../planner/percepts.py)), ticks the tree with it, and then asks the tree for its running leaf. That leaf's goal is what gets sent. No node can write into the percepts, and no node publishes anything. See [behavior_tree.md](behavior_tree.md#inputs-and-outputs-why-there-is-no-blackboard-any-more).

## Sensing vs. acting: the stone hand-over
The robot has no real gripper. In simulation, [hardware/gripper.py](../hardware/gripper.py) stands in for one *and* for the physics that decides whether a grab or a drop works:
- **load:** only if the robot is within 1.2 m of the pile centre and holds nothing. A random gem from the pile is moved onto the robot's back and attached to it.
- **unload:** the stone is dropped into the *nearest* bucket (within 1.2 m of its centre) from 35 cm up, and falls in. If the robot went to the wrong bucket, the stone lands in the wrong bucket, and the log says `WRONG bucket`.

The gripper **publishes nothing and remembers nothing.** Whether a load worked, the robot learns from [hardware/cargo_sensor.py](../hardware/cargo_sensor.py). That driver looks at the world: is a stone attached to the robot, and what colour is it? It reads the colour from the shape, not from the stone's name or from the gripper. If the two ever disagreed, the robot would believe the sensor. And because nothing is stored, a simulation restart needs no special case: the next reading is simply "nothing".

The gripper does use ground truth (where the pile and buckets are) to decide if the robot is close enough. That is the simulator playing physics; a real gripper just grabs or misses. That knowledge never leaves the gripper process, except in its log lines, which are for the operator and are read by no robot software.

The behaviour tree decides **when** to load and unload. The load / unload skill does it and checks the sensor. The world decides **which** stone the robot gets.

## Timing
| Process | Rate | Why |
|---|---|---|
| camera | ≤ 20 Hz: one image per 50 ms simulation step | paced to the simulation step (see below) |
| perception | once per image, newest only | if it falls behind, older images are dropped, never queued |
| cargo_sensor | 5 readings/s, published on change and every 1 s | a stone changes rarely |
| range_sensor | ≤ 10 sweeps/s (measured 7–8 next to a busy GUI simulator) | one remote-API call per sensor, 6 per sweep |
| imu | 20 readings/s | one call per reading |
| battery | 5 readings/s | the level changes slowly |
| skills | 20 Hz | the fast control loop: newest tags → twist |
| planner | 10 Hz | decisions only; it is not in the control loop |
| base | 50 Hz loop; watchdog 0.5 s | applies the newest twist; checks "is the sim running?" only twice a second |
| gripper, sim_console | when a message arrives | |

The control loop is camera → perception → skills → base, two MQTT hops after perception. The planner sits *above* that loop: it changes the goal, not the speed. Before the split, the 10 Hz tree tick was part of every steering update.

### Effect of splitting the hardware: measurements
Before, one *bridge* process did everything in one loop: camera, wheels, cargo and log lines, all over a single CoppeliaSim connection. Measured on a headless simulator on a MacBook:

| | One bridge loop (before) | Separate drivers (after) |
|---|---|---|
| Camera images per second | 10.8 | 17–19 |
| Time a wheel command waits for the simulator (median) | ~57 ms (one whole loop) | 28 ms |

The JPEG encoding was *not* the problem (about 2 ms). The problem was that **every remote-API call is a round trip to CoppeliaSim's main thread** (about 15 ms in real-time mode), and one loop made all of them one after the other.

**Caveat:** in simulation, CoppeliaSim still serves *all* connections from that one main thread, so it remains a shared "hardware bus". A camera driver fetching images flat out made the base's motor calls wait 50 ms (vs. under 1 ms alone). That's why the camera is paced to one image per simulation step. On a real robot, the camera and the motor board are separate devices, and the split decouples them completely.

## Starting, stopping, crashing
- **[run.py](../run.py)** starts Mosquitto if no broker is listening on `MQTT_PORT`, then the processes 0.5 s apart, **bottom tier first**: `sim_console` (starts the sim) → `base` → `gripper` → `cargo_sensor` → `imu` → `range_sensor` → `battery` → `camera` → `perception` → `skills` → `planner`. Actuators come before whatever commands them, producers before their consumers, and the decision-maker last. Ctrl-C (or `kill`) stops them in reverse order, so the base, which stops the wheels on exit, goes last. If one process exits, the others keep running.
- **The simulation is started by `sim_console`** if it is stopped, in real-time mode, so sim time runs at wall-clock speed. `run.py --no-start` makes it wait for you to press play.
- **Stopping the simulation** makes CoppeliaSim restore the saved scene, so every stone goes back into the pile and the robot goes back to its start. The cargo sensor's next reading is "nothing", with no special code anywhere. The planner keeps its place in the tree, so restart it too if you want the mission to begin again from step 1.

### Safety: three layers
| If this dies… | …this notices | …within | and the robot |
|---|---|---|---|
| planner | skills: no goal (the lease runs out) | 0.5 s | stops; `[skills] goal N: no goal for 0.5 s, stopping and waiting` |
| skills | base: no twist (the watchdog) | 0.5 s | stops; `[base] watchdog: no twist for 0.5 s, wheels stopped` |
| skills (seen from above) | planner: no status for its goal | 2 s | the Skill leaf fails, so the tree knows, e.g. `Drive to ROCKS: RUNNING → FAILURE` |

On top of that, the base caps every wheel at the profile's `max_wheel_speed`, and every skill caps its turn rate at `max_turn`, whoever is commanding. And the base stops the wheels while the battery reads empty.

If the **range sensor** dies, its last sweep stops counting after 1 s, so the drive feels nothing and the robot no longer avoids anything. That is the one sensor whose loss isn't safe by itself; the log shows it (`sweeps/s` stops appearing).

## The rules, checked by tests
[tests/test_rules.py](../tests/test_rules.py) reads the source code and fails if a rule is broken:
- only `hardware/` (and the world builders) import the CoppeliaSim API;
- `hardware/` imports no higher tier;
- `skills/` imports no driver and no planner, and `skills/skills.py` stays pure (no MQTT, no clock);
- only the skills send twist or gripper commands;
- the planner imports no skill internals and no driver, talks only to tier 2 (`skills/state`, `skills/status`, `skills/goal`), and never reads the robot profile;
- nobody but the skills sends the planner anything;
- perception imports no tier;
- nobody but the world builders reads the world layout;
- every topic comes from `common/topics.py`, none is a hard-coded string;
- every robot profile has every section.
