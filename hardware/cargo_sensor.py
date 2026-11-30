"""Cargo sensor (tier 1, sensor): what is the robot carrying? -> robot/sensors/cargo

    python -m hardware.cargo_sensor

Publishes {"stone": "red" | "green" | "blue" | null}, retained (a process that starts later gets
the current value at once), whenever the reading changes and once a second.

It *observes the world*, like a colour sensor looking into the robot's tray:
  1. is a stone attached to the robot?   (a shape directly on the robot, named Gem_*)
  2. what colour is it?                  (the shape's colour, measured: its strongest channel)
It never asks the gripper what it did. If the gripper says "loaded" but no stone is there, the
sensor says null, and the robot believes the sensor. Nothing is stored between readings, so when
the simulation restarts and every stone is back in the pile, the next reading is simply null.

Rate: rate_hz (5) readings per second, from the profile's [cargo_sensor].
"""
import time

from common import profile, topics
from common.bus import Bus

from . import sim as simlib

COLOURS = ("red", "green", "blue")
REPUBLISH = 1.0           # s: publish at least this often, so listeners see the sensor is alive
STATE_CHECK = 0.5


def classify(rgb):
    """Measured colour -> its name: the strongest of the three channels."""
    return COLOURS[max(range(3), key=lambda i: rgb[i])]


def main():
    simlib.stop_on_sigterm()
    p = profile.load()
    sim = simlib.connect()
    robot = simlib.handle(sim, p["sim"]["robot"], "cargo_sensor")
    aliases = {}                                   # handle -> alias (an object's name doesn't change)

    def read():
        """-> the colour of the stone attached to the robot, or None."""
        for h in sim.getObjectsInTree(robot, sim.sceneobject_shape, 3):   # 3: only direct children
            if h not in aliases:
                aliases[h] = sim.getObjectAlias(h)
            if simlib.is_stone(aliases[h]):
                _, rgb = sim.getShapeColor(h, None, sim.colorcomponent_ambient_diffuse)
                return classify(rgb)
        return None

    bus = Bus("cargo_sensor").start()
    period = 1.0 / p["cargo_sensor"]["rate_hz"]
    last, t_pub = "unknown", 0.0
    try:
        while True:
            t0 = time.time()
            stone = read()
            if stone != last or t0 - t_pub > REPUBLISH:
                bus.publish(topics.CARGO, {"stone": stone}, qos=1, retain=True)
                if stone != last:
                    bus.log(f"sees a {stone.upper()} stone on the robot" if stone else "sees no stone on the robot")
                last, t_pub = stone, t0
            time.sleep(max(0.0, period - (time.time() - t0)))
    except KeyboardInterrupt:
        pass
    finally:
        bus.stop()


if __name__ == "__main__":
    main()
