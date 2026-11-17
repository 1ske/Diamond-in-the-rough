"""The stone hand-over: the part of the simulated world that puts a stone on the robot at the
rocks and takes it off at a bucket. The robot has no gripper; this stands in for one.

    load    The robot must be near the pile and carry nothing. Then a random gem from the pile is
            moved onto the robot's back. The robot doesn't choose the colour; the pile does.
    unload  The robot must be near a bucket. Then the stone is dropped into the *nearest* bucket
            and falls in. Right or wrong bucket, the world doesn't stop it; it only reports it,
            so a robot that goes to the wrong bucket shows up in the log (and in the bucket).

The robot learns what it carries from robot/sensors/cargo, like reading a sensor.
"""
import math
import random

LOAD_RADIUS = 1.2          # m from the pile centre (the robot stops ~0.9 m from it)
DROP_RADIUS = 1.2          # m from a bucket centre (the robot stops ~0.7 m from it)
CARRY_POSITION = [-0.12, 0.0, 0.13]   # on the robot's back plate, in the robot's frame
DROP_HEIGHT = 0.35         # m: the stone is let go this high above the bucket


def colour_of(sim, stone):
    """'Gem_Red_2' -> 'red'."""
    return sim.getObjectAlias(stone).split("_")[1].lower()


class Cargo:
    def __init__(self, sim, robot):
        self.sim, self.robot = sim, robot
        self.pile = sim.getObject("/World/Pile")
        self.building = sim.getObject("/World/Building")
        self.buckets = {}                                  # 'red' -> the bucket's drop point
        for h in sim.getObjectsInTree(self.building, sim.sceneobject_dummy, 1):
            alias = sim.getObjectAlias(h)
            if alias.startswith("Drop_"):                   # centre of each bucket's opening
                self.buckets[alias.split("_")[1].lower()] = h
        self.stone = None                                  # handle of the stone on the robot

    def colour(self):
        """What the robot carries: 'red', 'green', 'blue' or None."""
        return None if self.stone is None else colour_of(self.sim, self.stone)

    def distance_to(self, h):
        p = self.sim.getObjectPosition(self.robot, self.sim.handle_world)
        q = self.sim.getObjectPosition(h, self.sim.handle_world)
        return math.hypot(p[0] - q[0], p[1] - q[1])

    def load(self):
        """Put a random stone from the pile on the robot. Returns a log line."""
        sim = self.sim
        if self.stone is not None:
            return f"not loading: already carrying a {self.colour().upper()} stone"
        d = self.distance_to(self.pile)
        if d > LOAD_RADIUS:
            return f"not loading: the robot is {d:.2f} m from the pile (must be within {LOAD_RADIUS} m)"
        stones = [h for h in sim.getObjectsInTree(self.pile, sim.sceneobject_shape, 1)
                  if sim.getObjectAlias(h).startswith("Gem_")]
        if not stones:
            return "not loading: there are no stones left in the pile"
        stone = random.choice(stones)
        # static and not respondable: it rides along on the robot without physics
        sim.setObjectInt32Param(stone, sim.shapeintparam_static, 1)
        sim.setObjectInt32Param(stone, sim.shapeintparam_respondable, 0)
        sim.setObjectPosition(stone, CARRY_POSITION, self.robot)   # move it first, then attach it
        sim.setObjectOrientation(stone, [0, 0, 0], self.robot)
        sim.setObjectParent(stone, self.robot, True)
        self.stone = stone
        return f"loaded a {self.colour().upper()} stone ({len(stones) - 1} left in the pile)"

    def unload(self):
        """Drop the stone into the nearest bucket. Returns a log line."""
        sim = self.sim
        if self.stone is None:
            return "not unloading: carrying nothing"
        name, bucket = min(self.buckets.items(), key=lambda item: self.distance_to(item[1]))
        d = self.distance_to(bucket)
        if d > DROP_RADIUS:
            return f"not unloading: no bucket within {DROP_RADIUS} m (nearest: {name.upper()}, {d:.2f} m)"
        colour = self.colour()
        x, y, _ = sim.getObjectPosition(bucket, sim.handle_world)
        stone, self.stone = self.stone, None
        sim.setObjectParent(stone, self.building, True)
        sim.setObjectPosition(stone, [x, y, DROP_HEIGHT], sim.handle_world)
        sim.setObjectInt32Param(stone, sim.shapeintparam_static, 0)     # now it falls in
        sim.setObjectInt32Param(stone, sim.shapeintparam_respondable, 1)
        sim.resetDynamicObject(stone)
        verdict = "right bucket" if name == colour else "WRONG bucket"
        return f"dropped the {colour.upper()} stone into the {name.upper()} bucket ({verdict})"
