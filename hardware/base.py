"""Base driver (tier 1, actuator): robot/cmd/twist -> the two wheel motors.

    python -m hardware.base

It plays the robot's motor board. It takes "forward speed v (m/s) + turn rate w (rad/s, + = left)",
the twist, and turns it into wheel speeds for a differential drive:

    left  = (v - w * wheel_base / 2) / wheel_radius
    right = (v + w * wheel_base / 2) / wheel_radius        (each clipped to max_wheel_speed)

The base doesn't know who sends the twist (the skills, a joystick, a test) and it doesn't know
about tags or stones. It enforces two safety rules itself, whoever is commanding:
  * limits: no wheel ever turns faster than max_wheel_speed from the robot profile;
  * watchdog: if no twist arrives for `watchdog` seconds, the wheels stop. If whatever drives
    the robot crashes or hangs, the robot halts instead of driving on blindly.
And it obeys physics: when the battery (hardware/battery.py) reads empty, the motors get no power
and the wheels stop, whatever is commanded.

Loop: rate_hz (50) times per second, apply the newest twist. Wheel geometry and limits come from
the robot profile ([base] in robots/<robot>.toml).
"""
import threading
import time

import numpy as np

from common import profile, topics
from common.bus import Bus

from . import sim as simlib

STATE_CHECK = 0.5          # s between "is the simulation running?" checks (each call costs sim time)


def wheel_speeds(v, w, cfg):
    """Differential drive: twist -> (left, right) wheel speeds in rad/s.
    Turning left (w > 0) means the right wheel runs faster."""
    half = w * cfg["wheel_base"] / 2
    left = (v - half) / cfg["wheel_radius"]
    right = (v + half) / cfg["wheel_radius"]
    m = cfg["max_wheel_speed"]
    return float(np.clip(left, -m, m)), float(np.clip(right, -m, m))


def main():
    simlib.stop_on_sigterm()
    p = profile.load()
    cfg = p["base"]
    sim = simlib.connect()
    motors = (simlib.handle(sim, p["sim"]["left_motor"], "base"),
              simlib.handle(sim, p["sim"]["right_motor"], "base"))

    lock = threading.Lock()
    newest = {"v": 0.0, "w": 0.0, "t": 0.0, "empty": False}   # the MQTT thread writes, the loop reads

    def on_twist(topic, env, blob):
        with lock:
            newest.update(v=env["data"]["v"], w=env["data"]["w"], t=time.time())

    def on_battery(topic, env, blob):
        with lock:
            newest["empty"] = env["data"]["level"] <= 0.0

    bus = Bus("base")
    bus.subscribe(topics.TWIST, on_twist)
    bus.subscribe(topics.BATTERY, on_battery)
    bus.start()
    bus.log(f"{p['name']} base: listening on {topics.TWIST}, watchdog {cfg['watchdog']} s")

    applied = None            # wheel speeds the motors are set to (None: unknown, send again)
    driving = False           # True while twists keep coming (for the watchdog's log line)
    powered = True            # False while the battery is empty
    is_running, t_state = False, 0.0
    period = 1.0 / cfg["rate_hz"]
    try:
        while True:
            t0 = time.time()
            if t0 - t_state > STATE_CHECK:
                was_running, is_running, t_state = is_running, simlib.running(sim), t0
                if is_running and not was_running:
                    applied = None                     # (re)started: set the motors again
            with lock:
                v, w, t_twist, empty = newest["v"], newest["w"], newest["t"], newest["empty"]
            if empty == powered:
                powered = not empty
                bus.log("battery empty: no power, wheels stopped" if empty else "battery has power again")
            if empty:
                target = (0.0, 0.0)
            elif t0 - t_twist > cfg["watchdog"]:
                target = (0.0, 0.0)
                if driving:
                    bus.log(f"watchdog: no twist for {cfg['watchdog']} s, wheels stopped")
                    driving = False
            else:
                target = wheel_speeds(v, w, cfg)
                if not driving:
                    bus.log("twist commands arriving, wheels follow them")
                    driving = True
            if is_running and target != applied:
                for m, speed in zip(motors, target):
                    sim.setJointTargetVelocity(m, speed)
                applied = target
            time.sleep(max(0.0, period - (time.time() - t0)))
    except KeyboardInterrupt:
        pass
    finally:
        if simlib.running(sim):
            for m in motors:
                sim.setJointTargetVelocity(m, 0.0)
        bus.stop()


if __name__ == "__main__":
    main()
