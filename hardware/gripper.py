"""Gripper driver (tier 1, actuator): robot/cmd/gripper -> load / unload a stone.

    python -m hardware.gripper

The robot has no real gripper. In simulation, this driver stands in for one *and* for the
physics that decides whether a grab or a drop works:

    load    The robot must be within `reach` of the pile and hold nothing. Then a random gem from
            the pile is moved onto the robot's back. The robot doesn't choose the colour; the pile does.
    unload  The stone is dropped into the *nearest* bucket within `reach` and falls in. Right or wrong
            bucket, the world doesn't stop it; it only says so in the log.

What makes this an actuator and nothing more:
  * it publishes no data. Whether a load worked, the robot learns from the cargo *sensor*
    (hardware/cargo_sensor.py), which looks at the world, not at this driver;
  * it stores nothing. "What am I holding?" is looked up in the scene each time (the stone
    attached to the robot), so a simulation restart needs no special case.

It uses ground truth (where the pile and buckets are) to decide if the robot is close enough.
That is the simulator playing physics: a real gripper has no such check, it just grabs or misses.
The ground truth never leaves this process, except in the log lines, which are the simulator's
narration for you. No robot software reads them.
"""
import math
import queue
import random

from common import profile, topics
from common.bus import Bus

from . import sim as simlib


class Gripper:
    def __init__(self, sim, robot, cfg):
        self.sim, self.robot, self.cfg = sim, robot, cfg
        self.pile = sim.getObject("/World/Pile")
        self.building = sim.getObject("/World/Building")
        self.buckets = {}                                  # 'red' -> the bucket's drop point
        for h in sim.getObjectsInTree(self.building, sim.sceneobject_dummy, 1):
            alias = sim.getObjectAlias(h)
            if alias.startswith("Drop_"):                   # centre of each bucket's opening
                self.buckets[alias.split("_")[1].lower()] = h

    def holding(self):
        """The stone attached to the robot, or None (looked up in the scene, not remembered)."""
        for h in self.sim.getObjectsInTree(self.robot, self.sim.sceneobject_shape, 3):
            if simlib.is_stone(self.sim.getObjectAlias(h)):
                return h
        return None

    def name(self, stone):
        """'Gem_Red_2' -> 'RED' (for the log only)."""
        return self.sim.getObjectAlias(stone).split("_")[1].upper()

    def distance_to(self, h):
        p = self.sim.getObjectPosition(self.robot, self.sim.handle_world)
        q = self.sim.getObjectPosition(h, self.sim.handle_world)
        return math.hypot(p[0] - q[0], p[1] - q[1])

    def load(self):
        """Put a random stone from the pile on the robot. Returns a log line."""
        sim, reach = self.sim, self.cfg["reach"]
        held = self.holding()
        if held is not None:
            return f"not loading: already holding a {self.name(held)} stone"
        d = self.distance_to(self.pile)
        if d > reach:
            return f"not loading: the robot is {d:.2f} m from the pile (must be within {reach} m)"
        stones = [h for h in sim.getObjectsInTree(self.pile, sim.sceneobject_shape, 1)
                  if simlib.is_stone(sim.getObjectAlias(h))]
        if not stones:
            return "not loading: there are no stones left in the pile"
        stone = random.choice(stones)
        # static and not respondable: it rides along on the robot without physics
        sim.setObjectInt32Param(stone, sim.shapeintparam_static, 1)
        sim.setObjectInt32Param(stone, sim.shapeintparam_respondable, 0)
        sim.setObjectPosition(stone, self.cfg["carry_position"], self.robot)   # move it, then attach it
        sim.setObjectOrientation(stone, [0, 0, 0], self.robot)
        sim.setObjectParent(stone, self.robot, True)
        return f"loaded a {self.name(stone)} stone ({len(stones) - 1} left in the pile)"

    def unload(self):
        """Drop the held stone into the nearest bucket. Returns a log line."""
        sim, reach = self.sim, self.cfg["reach"]
        stone = self.holding()
        if stone is None:
            return "not unloading: holding nothing"
        bucket_name, bucket = min(self.buckets.items(), key=lambda item: self.distance_to(item[1]))
        d = self.distance_to(bucket)
        if d > reach:
            return f"not unloading: no bucket within {reach} m (nearest: {bucket_name.upper()}, {d:.2f} m)"
        colour = self.name(stone)
        x, y, _ = sim.getObjectPosition(bucket, sim.handle_world)
        sim.setObjectParent(stone, self.building, True)
        sim.setObjectPosition(stone, [x, y, self.cfg["drop_height"]], sim.handle_world)
        sim.setObjectInt32Param(stone, sim.shapeintparam_static, 0)     # now it falls in
        sim.setObjectInt32Param(stone, sim.shapeintparam_respondable, 1)
        sim.resetDynamicObject(stone)
        verdict = "right bucket" if bucket_name.upper() == colour else "WRONG bucket"
        return f"dropped the {colour} stone into the {bucket_name.upper()} bucket ({verdict})"


def main():
    simlib.stop_on_sigterm()
    p = profile.load()
    sim = simlib.connect()
    robot = simlib.handle(sim, p["sim"]["robot"], "gripper")
    gripper = Gripper(sim, robot, p["gripper"])

    commands = queue.Queue()               # the MQTT thread puts, the main thread (sim calls) gets
    bus = Bus("gripper")
    bus.subscribe(topics.GRIPPER_CMD, lambda t, env, blob: commands.put(env["data"]["action"]))
    bus.start()
    bus.log(f"listening on {topics.GRIPPER_CMD} (load / unload, reach {p['gripper']['reach']} m)")
    try:
        while True:
            try:
                action = commands.get(timeout=1.0)
            except queue.Empty:
                continue
            if not simlib.running(sim):
                bus.log(f"ignored '{action}': the simulation isn't running")
            elif action == "load":
                bus.log(gripper.load())
            elif action == "unload":
                bus.log(gripper.unload())
            else:
                bus.log(f"ignored unknown action '{action}'")
    except KeyboardInterrupt:
        pass
    finally:
        bus.stop()


if __name__ == "__main__":
    main()
