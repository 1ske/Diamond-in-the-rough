# Architecture: processes that only talk through a message broker

The robot software is split into three small programs (processes): **bridge**, **perception** and **behavior**. **They never call each other.** Each one publishes messages on named *topics* and subscribes to the topics it needs. The broker (Mosquitto, MQTT) delivers them. The full topic list is in [common/topics.py](../common/topics.py).

Why it's built this way:
- **Each part can be understood alone.** Perception only turns images into tag sightings, and it doesn't know there is a mission.
- **Each part can be replaced alone.** To move to a real robot, only the bridge changes, because the rest only sees topics.
- **A crash stays local.** Kill behavior and the bridge's watchdog stops the wheels within 0.5 s. Start it again and the mission starts over.

## Who talks to whom

```mermaid
flowchart LR
    subgraph SIM["CoppeliaSim"]
        cam["camera<br/>(vision sensor)"]
        wheels["left / right<br/>wheel motors"]
        logwin["log window<br/>+ floating camera view"]
        stones["stones<br/>(pile, robot's back, buckets)"]
    end

    bridge["<b>bridge</b><br/>the only process that<br/>touches the simulator"]
    perception["<b>perception</b><br/>image → AprilTags"]
    behavior["<b>behavior</b><br/>behaviour tree"]

    cam -- "image" --> bridge
    bridge -- "wheel speeds" --> wheels
    bridge -- "sim.addLog" --> logwin
    bridge -- "load / unload" --> stones

    bridge -- "robot/camera/rgb" --> perception
    perception -- "agent/tags" --> behavior
    behavior -- "robot/cmd/twist" --> bridge
    behavior -- "robot/cmd/cargo" --> bridge
    bridge -- "robot/sensors/cargo" --> behavior
    behavior -- "log/behavior" --> bridge
    perception -- "log/perception" --> bridge
```

Every arrow between the processes goes through the broker; it is left out of the picture to keep it readable.

| Topic | From → to | Contents (`data` in the envelope) |
|---|---|---|
| `robot/camera/rgb` | bridge → perception | JPEG image + `{width, height, fov}` (binary message, see below) |
| `agent/tags` | perception → behavior | `{tags: [{id, x_err, distance}], image_seq}`, sent for every image, `tags` empty if nothing is seen. `image_seq` is the `seq` of the camera image it came from |
| `robot/cmd/twist` | behavior → bridge | `{v, w}`: forward speed (m/s), turn rate (rad/s, + = left). Sent every tick, `(0, 0)` included |
| `robot/cmd/cargo` | behavior → bridge | `{action: "load" or "unload"}`, sent once per hand-over (QoS 1) |
| `robot/sensors/cargo` | bridge → behavior | `{stone: "red", "green", "blue" or null}`: what the robot carries. *Retained* by the broker, so a process that (re)starts gets the current value at once |
| `log/<process>` | perception, behavior → bridge | `{text}`: a line of text, shown in CoppeliaSim's log (QoS 1) |

The bridge writes its own log lines straight into CoppeliaSim's log; they don't go through the broker.

### The message envelope
Every message has the same envelope ([common/msg.py](../common/msg.py)):

```json
{"t_wall": 1731670000.12, "seq": 42, "src": "bridge", "data": {...}}
```

| Field | Meaning |
|---|---|
| `t_wall` | wall-clock time when the message was created (Unix s), for latency measurements |
| `seq` | a per-topic counter of the sender, to spot dropped messages |
| `src` | name of the sending process |

There is no simulation time in the envelope on purpose: a real robot can't read the simulator's clock, so the robot's code only uses its own clock.

Camera images are binary: the same envelope as a JSON header, then the JPEG.

```
b"BIN1" | uint32 big-endian header length | header JSON (envelope, data = {width, height, fov}) | JPEG bytes
```

[common/bus.py](../common/bus.py) wraps all of this: `Bus("name").start()`, `bus.subscribe(topic, callback)`, `bus.publish(topic, data)`, `bus.log(text)`. Each process has one MQTT connection. Callbacks run on the MQTT thread, so they only store the newest message, and the process's own loop does the work.

## What each process knows

| Process | Knows | Doesn't know |
|---|---|---|
| bridge | the simulator, the wheel size (radius 0.0975 m), the wheel base (0.331 m), how to hand over a stone ([bridge/cargo.py](../bridge/cargo.py)) | tags, the mission |
| perception | the tag family (`36h11`), the printed tag size (0.30 m) | what the tags mean, the mission |
| behavior | what each tag means, which tag belongs to which stone colour, how close to stop | any coordinate: **there is no map** |

The world's coordinates are only in [world/config.py](../world/config.py), which only the world builders read. [tests/test_rules.py](../tests/test_rules.py) checks two rules: no robot code (`agent/`) imports the world, and no code in `agent/` or `common/` imports the simulator API.

## One cycle: from a camera image to the wheels

```mermaid
sequenceDiagram
    participant S as CoppeliaSim
    participant B as bridge
    participant P as perception
    participant H as behavior (tree)

    B->>S: getVisionSensorImg
    S-->>B: image
    B->>P: robot/camera/rgb (JPEG)
    P->>P: detect AprilTags,<br/>distance = f · 0.30 m / height_px
    P->>H: agent/tags {tags: [{id 1, x_err -0.1, 1.8 m}]}
    Note over H: every 0.1 s:<br/>sense → tick the tree → act
    H->>B: robot/cmd/twist {v 0.35, w 0.1}
    H->>B: log/behavior "… › Drive to ROCKS: start → RUNNING"
    B->>S: setJointTargetVelocity(left, right)
    B->>S: sim.addLog(...)
```

The processes run on their own clocks:
- **bridge** runs as fast as the simulator answers. It sends one camera image per simulation step, about 10–20 images per second, and prints the real rate every 10 s.
- **perception** handles only the newest image. If it falls behind, older images are dropped, never queued.
- **behavior** ticks 10 times per second and always uses the newest sightings it has. A tag counts as "visible" if it was seen in the last 1.0 s. Frames can arrive 0.2–0.5 s apart when the computer is busy, and a shorter window made the robot start searching while the tag was still in view.

The bridge turns `{v, w}` into wheel speeds the way a differential-drive motor board would:

```
left  = (v − w · wheel_base / 2) / wheel_radius
right = (v + w · wheel_base / 2) / wheel_radius      (each clipped to ±8 rad/s)
```

## The stone hand-over: why the bridge does it
The robot has no gripper, so something in the simulated world has to put a stone on the robot and take it off. That is [bridge/cargo.py](../bridge/cargo.py), run by the bridge because it is the only process that may change the simulation.
- **load:** only if the robot is within 1.2 m of the pile centre and carries nothing. A random gem from the pile is moved onto the robot's back and attached to it.
- **unload:** the stone is dropped into the *nearest* bucket (within 1.2 m of its centre) from 35 cm up, and falls in. If the robot went to the wrong bucket, the stone lands in the wrong bucket, and the log says `WRONG bucket`.

After every load or unload request, the bridge publishes `robot/sensors/cargo` again. If the request was refused (too far away, pile empty, already carrying), the bridge logs why, and the value stays the same.

The behaviour tree decides **when** to load and unload. The world decides **which** stone the robot gets.

## Starting, stopping, crashing
- **[run.py](../run.py)** starts Mosquitto if no broker is listening on `MQTT_PORT`, then bridge, perception and behavior, in that order, 0.5 s apart. If one process exits, the others keep running. Ctrl-C (or `kill`) stops them all.
- **The bridge starts the simulation** if it is stopped, in real-time mode, so sim time runs at wall-clock speed. Start it with `--no-start` to make it wait for you to press play.
- **Stopping the simulation** makes CoppeliaSim restore the saved scene, so every stone goes back into the pile and the robot goes back to its start. The bridge notices the restart and publishes "carrying nothing". Behavior keeps its place in the tree, so restart behavior too if you want the mission to begin again from step 1.

## Safety: the watchdog
The bridge stops the wheels if no `robot/cmd/twist` arrives for 0.5 s. Behavior sends one every tick, `(0, 0)` included, so silence means behavior is gone (crashed, hung, or killed). The robot halts instead of driving on blindly.
