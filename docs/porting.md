# Moving to another robot: what changes, before and after the three-tier refactor

This page answers one question for four scenarios: **which files would you edit?** Each scenario compares:
- **Before:** the original layout, commit `84d7667`. One `bridge/` process did all the hardware; `agent/behavior.py` held the behaviour tree *and* the steering law; there were no robot profiles.
- **After:** the three tiers ([architecture.md](architecture.md)), with robot numbers in `robots/<robot>.toml`.

The pattern to look for: before, robot details were spread across the hardware code, the scene builder *and the decision-making code*. After, they sit in tier 1 and one profile file.

| | Before | After |
|---|---|---|
| Robot geometry and limits | constants in `bridge/__main__.py`, `bridge/cargo.py` | `[base]`, `[gripper]` in the profile |
| Speeds, gains, hand-over times | constants in `agent/behavior.py`, next to the tree | `[skills]` in the profile |
| Object names in the scene | hard-coded `"/PioneerP3DX/…"` in the bridge and the scene builder | `[sim]` in the profile |
| Model and camera mount | `world/config.py` | `[scene]`, `[camera]` in the profile |
| Steering law | `agent/behavior.py` (the BT's leaves) | `skills/skills.py` |
| Range sensors: where they sit, how far they see | (didn't exist) | `[range_sensor]` in the profile (also read by `world/add_robot.py`, which mounts them) |
| Battery: drain and charge rates | (didn't exist) | `[battery]` in the profile |
| Avoidance, heading-back and search gains | (didn't exist) | `[skills]` in the profile |

---

## a) Another differential-drive robot: different wheels, different camera

**Verified in simulation.** The DR20 ships with CoppeliaSim. It has a 0.255 m wheel base vs 0.331 m and 0.043 m wheels vs 0.0975 m. It was also given a different camera: 512 × 384 at 75° instead of 640 × 480 at 60°, mounted 0.20 m high instead of 0.30 m. Commit `b5dc9bd` is the whole port:

```
 robots/dr20.toml             |  50 +++++++++++
 world/diamond_world_dr20.ttt | Bin 0 -> 2079628 bytes      (built by world/add_robot.py --robot dr20)
 2 files changed, 50 insertions(+)
```

With `ROBOT=dr20 python run.py` it delivered BLUE → BLUE bucket and GREEN → GREEN bucket. On the way to GREEN it lost and re-found the tag, and the tree recovered without intervention.

| File | Before | After |
|---|---|---|
| `bridge/__main__.py` → `hardware/base.py` | edit `WHEEL_RADIUS`, `WHEEL_BASE`, `MAX_WHEEL_SPEED`; edit the `"/PioneerP3DX/leftMotor"` paths | **unchanged** (`[base]`, `[sim]`) |
| `bridge/__main__.py` → `hardware/camera.py` | edit the camera path | **unchanged** (`[sim]`) |
| `bridge/cargo.py` → `hardware/gripper.py` | edit `CARRY_POSITION` | **unchanged** (`[gripper]`) |
| `agent/behavior.py` → `planner/mission.py` | edit `MAX_SPEED`, `TURN_GAIN`, … *in the decision-making file* (a slower robot needs other limits) | **unchanged** |
| `skills/skills.py` | (didn't exist) | **unchanged** (`[skills]`) |
| `agent/perception.py` → `perception/` | unchanged: the camera sends its resolution and FOV with every image | **unchanged** |
| `world/config.py`, `world/add_robot.py` | edit `ROBOT_MODEL`, `CAMERA_*`; edit the hard-coded removal of `/PioneerP3DX` and of `ultrasonicSensor*` | **unchanged** (`[scene]`, `[camera]`; sensors are stripped by type) |
| `robots/<robot>.toml` | (didn't exist) | **new file** |
| the scene `.ttt` | rebuild | build with `add_robot.py --robot <robot>` |

**Before: 5 files edited, 3 of them outside the hardware code, one of them the behaviour tree. After: 1 new data file and a generated scene.**

When this *wouldn't* be enough: a robot that is much **bigger** than the Pioneer, or that turns in a wider circle, needs other stop distances. Those are in `planner/mission.py` (see "Where coupling remains" below). The DR20 is smaller, so the Pioneer's distances were safe.

---

## b) The same software on a real Pioneer (real camera, real motor board, no simulator)

Tier 1 is replaced, driver by driver. Each new driver keeps its topic and message format, so nothing above it notices.

| File | Before | After |
|---|---|---|
| hardware | **rewrite `bridge/__main__.py` and `bridge/cargo.py` as a whole.** Camera, wheels, cargo and log lines were one loop, so a blocking USB camera read would also delay the wheels | **replace one driver at a time:** |
| ↳ camera | | `hardware/camera.py` → read a USB camera (e.g. OpenCV `VideoCapture`) and publish JPEG + `{width, height, fov}`, with the FOV from a calibration |
| ↳ base | | `hardware/base.py` → send `(v, w)` to the Pioneer's motor board. Its firmware already takes "forward + turn" velocity commands, so `wheel_speeds()` isn't even needed. Keep the watchdog and the speed limit |
| ↳ gripper | | `hardware/gripper.py` → drive the real gripper. No reach check: physics decides if a grab works |
| ↳ cargo sensor | the cargo "sensor" was the gripper's memory, re-sent after every command. A real robot has no such echo, so the code that relied on that republish timing would have to be reworked | `hardware/cargo_sensor.py` → a real sensor (a colour sensor, or a small camera looking into the tray) that publishes the same `{stone}` |
| ↳ simulator | the bridge started the sim and wrote to its log | delete `hardware/sim_console.py` and `hardware/sim.py`; read logs with `mosquitto_sub -t 'log/#'` or a dashboard |
| `run.py` | new process list | new process list (the driver names) |
| profile | (didn't exist) | `robots/pioneer_real.toml`: no `[sim]`/`[scene]`; real `[gripper]` values. `tests/test_rules.py`'s "every profile has every section" check must then allow robots without a simulator |
| perception | unchanged | **unchanged**, if the FOV is right. A real lens has distortion: for good distances at the image edge, undistort first (a perception change) |
| `skills/` | (the steering law was in the BT) | **unchanged code.** Real motors lag and slip, so expect to retune `[skills]` gains: data, not code |
| planner | unchanged, *but* it also held the speeds and gains you'd be retuning | **unchanged** |

This is where the split pays off. Before, the one "hardware" file mixed four devices, and the robot's idea of its cargo came from the actuator. After, you swap one device at a time and can test each with `mosquitto_sub`. The cargo belief always comes from a sensor, in the simulator and on the real robot alike.

---

## c) A different kind of base: holonomic (mecanum wheels) or legged, where "forward + turn" still works

As long as the new base can follow a twist `{v, w}`, only the base driver changes.

| File | Before | After |
|---|---|---|
| base driver | rewrite the wheel maths inside the bridge loop | **new `hardware/base.py` (or a second file run instead of it):** mecanum: twist → four wheel speeds; legged: pass `(v, w)` on to the walking controller, which takes velocity commands |
| profile | — | new `[base]`; slower `[skills]` limits for a legged robot (it accelerates and turns slower) |
| `skills/` | the steering law was in `agent/behavior.py`, so tuning it meant editing the BT file | **unchanged code**, retuned in `[skills]`. If a robot needs a *different* controller (e.g. "stop, turn, then walk" for a legged robot), write another skills process that keeps the same `skills/goal` / `skills/status` contract |
| planner | the BT file held the control law: editing it risked the mission | **unchanged** |
| perception | unchanged | unchanged. On a legged robot the camera bobs, so distances get noisier: maybe a longer `TAG_FRESH_S` or a filter |

**What the twist contract can't express:** a holonomic base could *strafe* (move sideways) to centre the tag. `{v, w}` has no sideways speed. Using it means adding `vy` to the contract (`common/topics.py`), teaching `approach_tag` to use it, and having the base obey it. That's a tier 1 + tier 2 change. The planner still doesn't change, because "approach tag 4, stop at 0.8 m" means the same thing.

---

## d) A different gripper or cargo sensor

| File | Before | After |
|---|---|---|
| gripper | edit `bridge/cargo.py`, which was **also the cargo sensor**: changing how stones are grabbed changed how they were "sensed" | **replace `hardware/gripper.py`** only. It still takes `{action: "load" / "unload"}`; any extra steps (open, lower, close, lift) stay inside the driver |
| cargo sensor | (part of the same file: `colour()` returned the gripper's memory) | **replace `hardware/cargo_sensor.py`** only. It still publishes `{stone}` |
| hand-over timing | `HANDOVER_TIME` in `agent/behavior.py` | `handover_time`, `handover_timeout` in `[skills]` |
| `skills/` load / unload | (the BT's HandOver action) | **unchanged**: "ask once, wait for the sensor" works for any gripper |
| planner | unchanged *if* the colour still arrived | **unchanged**, *if* the new sensor can still tell the colour |

The limit: the planner's "Carrying RED?" needs a *colour*. A cargo sensor that only senses "something is there" (weight, a light barrier) breaks that. The colour would then have to come from somewhere else, e.g. perception looking at the stone with the main camera. That is a new percept: a contract change in `common/topics.py`, and a change in the planner's condition.

---

## Where coupling remains

The following couplings remain. Each is a deliberate choice, listed here so it is easy to find:

1. **The stop distances tie the planner to the robot's size.** `STOP_AT_ROCKS = 1.25` and `STOP_AT_BUCKET = 0.80` in [planner/mission.py](../planner/mission.py) mix two things: where the tags hang (site knowledge) and how much room *this* robot needs to turn and reach (robot knowledge). A bigger robot needs larger values, and that is a tier-3 edit. The clean fix would split them: a `standoff` in the profile, plus "the ROCKS tag stands 0.55 m behind the pile" in the planner, with the skill adding them up. That's not done, because the goal `approach_tag(tag, stop_at)` is easier to read in the log, and the stop distances were tuned for the Pioneer, not derived.
2. **The simulated gripper's reach (1.2 m) is generous.** It makes the stop distances forgiving. A real gripper reaches maybe 0.3 m, so on a real robot the stop distances, and the steering precision, would matter far more.
3. **Tag distance assumes the printed tag size.** `TAG_SIZE = 0.30` in [perception/\_\_main\_\_.py](../perception/__main__.py) must match the tags in the world, and it's written twice (also in [world/config.py](../world/config.py)). It's site knowledge, not robot knowledge, but a robot moved to another arena with other tags needs it changed.
4. **"A sighting counts for 1 s"** (`TAG_FRESH_S` in [common/topics.py](../common/topics.py)) was chosen for a simulator that sometimes delivers images 0.2–0.5 s apart. A real 30 fps camera could use a shorter window, and the robot would react faster to losing a tag.
5. **`approach_tag` assumes the camera is fixed to the body, facing forward,** so "tag right of centre" means "turn right". A camera on a pan-tilt head, or mounted sideways, breaks that assumption: that's a tier 2 change.
6. **The simulated drivers know the world builder's names**: `Gem_*` stones, `/World/Pile`, `Drop_*` dummies. That's fine inside tier 1, which is "the robot plus the simulated physics", but a differently built world needs the drivers to follow.
7. **In simulation, all drivers share CoppeliaSim's main thread.** Splitting them made each driver independent in the project's code, but they still queue at the simulator: a busy camera slows the wheels a little (measured in [architecture.md](architecture.md#effect-of-splitting-the-hardware-measurements)). On a real robot this coupling disappears.
8. **The planner still assumes there *is* a cargo colour and that search means turning on the spot.** Both are fine for wheeled and legged robots alike, but a robot that can't turn in place would need a different `search` skill. The planner's goal names stay the same.
9. **`avoid_range` (0.65 m) is a gap from the body**, because the range sensors sit on the body's edge (`body_half_length`, `body_half_width` in `[range_sensor]`). So it means about the same on the Pioneer and the DR20. A much faster or heavier robot needs a bigger range, to start curving away earlier.
10. **The range sensors are simulated cones on an ellipse, tilted down, and the simulated floor is invisible to them.** A real robot's sonars or IR sensors sit where they sit: list their angles in `[range_sensor]` and make `hardware/range_sensor.py` read them. The message (`angles` + `ranges`) stays the same, so the skills and the planner don't change. Real sonars are noisy and see things a cone doesn't (and the other way round): expect to retune `avoid_range` and `avoid_min`.
11. **The battery is simulated physics.** On a real robot, `hardware/battery.py` would read the real battery's voltage or charge and the charger's "charging" line, and publish the same `{level, charging}`. The drain numbers in `[battery]` would go away.
