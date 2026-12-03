"""IMU driver (tier 1, sensor): which way is the robot facing? -> robot/sensors/imu

    python -m hardware.imu

Publishes {"yaw": 1.234}, rate_hz times per second: how far the robot has turned since the
simulation started, in radians (+ = left). Like a real IMU's heading, it is relative to where the
robot faced when it was switched on, not to any map, and it is unwrapped (two full left turns
read 4*pi), so a reader can subtract two readings without worrying about +-pi.

The skills use it to remember where a tag was after it went out of view (skills/skills.py,
TagMemory). When the simulation restarts, the yaw starts again from 0.
"""
import math
import time

from common import profile, topics
from common.bus import Bus

from . import sim as simlib

STATE_CHECK = 0.5          # s between "is the simulation running?" checks


def unwrap(previous, angle):
    """The angle (in -pi..pi) moved by whole turns to be nearest to the previous unwrapped reading."""
    return angle + 2 * math.pi * round((previous - angle) / (2 * math.pi))


def main():
    simlib.stop_on_sigterm()
    p = profile.load()
    sim = simlib.connect()
    robot = simlib.handle(sim, p["sim"]["robot"], "imu")

    def heading():
        m = sim.getObjectMatrix(robot, sim.handle_world)
        return math.atan2(m[4], m[0])                    # where the robot's x axis (forward) points

    bus = Bus("imu").start()
    bus.log(f"heading since the simulation started, {p['imu']['rate_hz']}/s on {topics.IMU}")
    period = 1.0 / p["imu"]["rate_hz"]
    is_running, t_state = False, 0.0
    start = yaw = None
    try:
        while True:
            t0 = time.time()
            if t0 - t_state > STATE_CHECK:
                was_running, is_running, t_state = is_running, simlib.running(sim), t0
                if is_running and not was_running:
                    start = yaw = None                   # (re)started: the heading starts at 0 again
            if is_running:
                h = heading()
                if start is None:
                    start, yaw = h, 0.0
                yaw = unwrap(yaw, h - start)
                bus.publish(topics.IMU, {"yaw": round(yaw, 4)})
            time.sleep(max(0.0, period - (time.time() - t0)))
    except KeyboardInterrupt:
        pass
    finally:
        bus.stop()


if __name__ == "__main__":
    main()
