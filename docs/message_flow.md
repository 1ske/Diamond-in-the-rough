# Message flow, step by step

Each diagram follows a few messages through the system. Time runs downward.

- **Columns** are processes, coloured by tier: green tier 1 (hardware), purple perception, blue tier 2 (skills), pink tier 3 (planner), orange the simulator.
- **A navy arrow** is a message. The words say what it means; the yellow tag is its topic on the MQTT broker. No process calls another: every navy arrow goes through the broker.
- **An orange arrow** is a call into the simulator. Only tier 1 makes them.
- **White boxes** are what a process thinks at that moment.

The diagrams are drawn by [images/make_sequences.py](images/make_sequences.py) (`.venv/bin/python docs/images/make_sequences.py`), with the topic names from [common/topics.py](../common/topics.py).

| # | Diagram | Shows |
|---|---|---|
| 1 | [Steering](#1-steering) | an image becomes wheel speeds, without the planner |
| 2 | [Deciding](#2-deciding) | the planner hears from the skills and sends a goal |
| 3 | [Loading](#3-loading-a-stone) | the command goes down one path, the proof comes up another |
| 4 | [Crashes](#4-when-a-process-dies) | silence stops the robot |
| 5 | [Logging](#5-log-lines) | log lines reach the simulator's window |
| 6 | [An obstacle](#6-an-obstacle-and-a-lost-tag) | avoiding is a reflex inside one skill |
| 7 | [Charging](#7-charging) | one piece per tier, each talking to its neighbour |

## 1. Steering

![Camera image to perception, tags to skills, drive command to the base, wheel speeds into the simulator](images/seq_steering.svg)

Each step changes one thing: pixels become a tag, a tag becomes a motion, a motion becomes wheel speeds. The planner is not in this loop, so its slower pace never slows the steering.

## 2. Deciding

![The skills tell the planner what the robot senses; the planner sends a goal; status comes back](images/seq_deciding.svg)

The planner only ever talks to the skills. It sends the same goal again every tick, which tells the skills it is still alive (a *lease*).

## 3. Loading a stone

![Planner asks to load, skills ask the gripper, the cargo sensor reports the stone, skills report success](images/seq_loading.svg)

The gripper answers nobody. The robot believes it carries a stone only when the cargo sensor says so.

## 4. When a process dies

![The planner dies: the skills stop the robot](images/seq_safety.svg)

![The skills die: the base stops the wheels, the planner gives up](images/seq_safety_b.svg)

Every command is repeated all the time, so silence means "the sender is gone", and the receiver stops the robot.

## 5. Log lines

![Planner and skills send log lines, sim_console writes them into the simulator](images/seq_logging.svg)

On a real robot there is no simulator window: read the same lines with `mosquitto_sub -t 'log/#'`.

## 6. An obstacle, and a lost tag

![The skills curve round an obstacle, lose the tag, steer back by memory; the planner keeps the same goal](images/seq_obstacle.svg)

The planner never hears about the obstacle. Avoiding it, and steering back to where the tag was last seen, both happen inside `approach_tag`.

## 7. Charging

![The battery reports low to the skills, the skills tell the planner, the planner sends the robot to charge](images/seq_charging.svg)

The battery talks to the skills, the skills talk to the planner. The planner decides *when* to charge; the skills decide *how* (drive to tag 5, then stand still); only the battery knows where the pad is.
