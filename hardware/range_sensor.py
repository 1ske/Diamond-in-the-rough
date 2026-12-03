"""Range sensor driver (tier 1, sensor): a ring of proximity sensors -> robot/sensors/range.

    python -m hardware.range_sensor

Publishes, rate_hz times per second:
    {"angles": [1.309, 0.785, ...], "ranges": [null, 0.42, ...], "max_range": 1.0}
  angles     where each sensor looks, in radians: 0 = straight ahead, + = left
  ranges     the gap to the nearest thing that sensor sees, in metres; null = nothing within max_range
The sensors sit on the edge of the robot's body (world/add_robot.py mounts them), so a range is
the gap between the body and the obstacle. Like the camera, the message describes its own sensor
layout, so whoever reads it (the skills, the planner) works with any number of sensors.

The sensors see walls, buckets, rocks, signs and obstacles, but not the floor, the tag cards or
the robot itself (world/build_world.py, world/add_robot.py).
"""
import math
import time

from common import profile, topics
from common.bus import Bus

from . import sim as simlib

STATE_CHECK = 0.5          # s between "is the simulation running?" checks


def main():
    simlib.stop_on_sigterm()
    p = profile.load()
    cfg = p["range_sensor"]
    sim = simlib.connect()
    angles = [round(math.radians(a), 4) for a in cfg["angles"]]
    sensors = [simlib.handle(sim, p["sim"]["range_sensor"].format(i), "range_sensor") for i in range(len(angles))]

    bus = Bus("range_sensor").start()
    bus.log(f"{len(sensors)} range sensors at {cfg['angles']} deg, up to {cfg['max_range']} m, "
            f"{cfg['rate_hz']} sweeps/s on {topics.RANGE}")

    period = 1.0 / cfg["rate_hz"]
    is_running, t_state = False, 0.0
    sweeps, t_report = 0, time.time()
    try:
        while True:
            t0 = time.time()
            if t0 - t_state > STATE_CHECK:
                is_running, t_state = simlib.running(sim), t0
            if is_running:
                ranges = []
                for h in sensors:
                    detected, dist, *_ = sim.readProximitySensor(h)
                    ranges.append(round(dist, 3) if detected else None)
                bus.publish(topics.RANGE, {"angles": angles, "ranges": ranges, "max_range": cfg["max_range"]})
                sweeps += 1
            if time.time() - t_report > 10:
                print(f"[range_sensor] {sweeps / (time.time() - t_report):.1f} sweeps/s", flush=True)
                sweeps, t_report = 0, time.time()
            time.sleep(max(0.0, period - (time.time() - t0)))
    except KeyboardInterrupt:
        pass
    finally:
        bus.stop()


if __name__ == "__main__":
    main()
