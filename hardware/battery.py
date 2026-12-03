"""Battery (tier 1, sensor + simulated physics): how full is the battery? -> robot/sensors/battery

    python -m hardware.battery                   BATTERY_START=0.3 python -m hardware.battery

Publishes {"level": 0.73, "charging": false}, retained, rate_hz times per second.
  level      1.0 = full, 0.0 = empty (then the base stops the wheels: no power, no motion)
  charging   true while the robot stands on the charging pad

The simulated robot has no battery, so this driver *is* one. Like the gripper, it plays physics:
  drain    every tick the level drops by (idle_drain + drain_per_speed * |v| + drain_per_turn * |w|) * dt,
           with v and w *measured* (how fast the robot really moves and turns), not commanded.
           Driving fast drains the battery faster; standing still only costs idle_drain.
  charge   while the robot's centre is within charger_reach of the charging pad (the /World/Charger
           dummy) and it is (nearly) standing still, the level rises by charge_rate per second.
           A real charger has contacts; here the simulator checks the distance. That ground truth
           never leaves this process, except in its log lines.
The numbers are in the profile's [battery] section. The level is the battery's own state: it is
kept here, and starts again at start_level (or $BATTERY_START) when the simulation restarts.
"""
import math
import os
import time

from common import profile, topics
from common.bus import Bus

from . import sim as simlib

STATE_CHECK = 0.5          # s between "is the simulation running?" checks


def drain(level, v, w, dt, cfg):
    """The level after dt seconds of moving at v m/s and turning at w rad/s (never below 0)."""
    used = (cfg["idle_drain"] + cfg["drain_per_speed"] * abs(v) + cfg["drain_per_turn"] * abs(w)) * dt
    return max(0.0, level - used)


def charge(level, dt, cfg):
    """The level after dt seconds on the charger (never above 1)."""
    return min(1.0, level + cfg["charge_rate"] * dt)


def main():
    simlib.stop_on_sigterm()
    p = profile.load()
    cfg = p["battery"]
    start_level = float(os.environ.get("BATTERY_START", cfg["start_level"]))
    sim = simlib.connect()
    robot = simlib.handle(sim, p["sim"]["robot"], "battery")
    charger = sim.getObject("/World/Charger", {"noError": True})

    def measure():
        """-> (forward speed m/s, turn rate rad/s, on the charger?), as the simulator measures them."""
        lin, ang = sim.getObjectVelocity(robot)
        on_pad = False
        if charger != -1:
            r = sim.getObjectPosition(robot, sim.handle_world)
            c = sim.getObjectPosition(charger, sim.handle_world)
            on_pad = math.hypot(r[0] - c[0], r[1] - c[1]) <= cfg["charger_reach"]
        return math.hypot(lin[0], lin[1]), ang[2], on_pad

    bus = Bus("battery").start()
    bus.log(f"battery at {start_level:.0%}" + ("" if charger != -1 else "; no charger in this scene"))
    period = 1.0 / cfg["rate_hz"]
    level, charging, t_last = start_level, False, None
    is_running, t_state = False, 0.0
    try:
        while True:
            t0 = time.time()
            if t0 - t_state > STATE_CHECK:
                was_running, is_running, t_state = is_running, simlib.running(sim), t0
                if is_running and not was_running:
                    level, charging, t_last = start_level, False, None     # (re)started: a fresh battery
            if is_running:
                v, w, on_pad = measure()
                dt = 0.0 if t_last is None else t0 - t_last
                t_last = t0
                now_charging = on_pad and v < cfg["charge_max_speed"]
                before = level
                level = charge(level, dt, cfg) if now_charging else drain(level, v, w, dt, cfg)
                if now_charging != charging:
                    bus.log(f"charging at {level:.0%}" if now_charging else f"not charging, at {level:.0%}")
                    charging = now_charging
                elif int(level * 10) != int(before * 10) and not charging:
                    bus.log(f"{level:.0%}")                                 # every 10 % down
                if level <= 0.0 < before:
                    bus.log("EMPTY: the wheels have no power")
                if charging and level >= 1.0 > before:
                    bus.log("full")
                bus.publish(topics.BATTERY, {"level": round(level, 4), "charging": charging}, qos=1, retain=True)
            else:
                t_last = None                                               # paused: no time passes
            time.sleep(max(0.0, period - (time.time() - t0)))
    except KeyboardInterrupt:
        pass
    finally:
        bus.stop()


if __name__ == "__main__":
    main()
