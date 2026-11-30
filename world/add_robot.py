"""Put the robot into the world: a stock CoppeliaSim robot model with one forward camera.

Usage (after world/build_world.py):
    python world/add_robot.py --save world/diamond_world.ttt                          # the Pioneer
    python world/add_robot.py --robot dr20 --save world/diamond_world_dr20.ttt       # another robot

Which model, and where the camera goes, come from the robot profile (robots/<robot>.toml,
sections [sim], [scene] and [camera]). Changes to the stock model:
  * its scripts are removed (e.g. the Pioneer's Braitenberg demo): our software drives it;
  * its own sensors (sonars, infrared, cameras) are removed: the robot only uses our camera;
  * a camera (vision sensor) is mounted on the front, with a small script that opens a floating
    view of the camera image whenever the simulation runs.
The robot starts where world/config.py says (ROBOT_SPAWN): that's the world's business, not the
robot's. Re-running replaces any robot from any profile, so a scene has exactly one robot.
"""
import argparse
import math
import os
import sys
import time

from coppeliasim_zmqremoteapi_client import RemoteAPIClient

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.dirname(HERE)]
import config as C  # noqa: E402
from common import profile  # noqa: E402

# Shows the camera in a floating view (bottom right of the scene window) while the sim runs.
FLOATING_VIEW_LUA = """
sim = require('sim')

function sysCall_init()
    local cam = sim.getObject('..')
    view = sim.floatingViewAdd(0.78, 0.25, 0.42, 0.45, 0)
    sim.adjustView(view, cam, 64)   -- 64: remove the floating view when the sim stops
end
"""


def remove_old_robots(sim):
    for path in sorted(profile.ROBOTS.glob("*.toml")):
        old = sim.getObject(profile.load(path.stem)["sim"]["robot"], {"noError": True})
        if old != -1:
            sim.removeModel(old)


def add_robot(sim, p):
    remove_old_robots(sim)
    bot = sim.loadModel(sim.getStringParam(sim.stringparam_resourcesdir) + "/" + p["scene"]["model"])
    sim.setObjectAlias(bot, p["sim"]["robot"].strip("/"))

    # strip the stock model's scripts and sensors
    strip = {sim.sceneobject_script, sim.sceneobject_proximitysensor, sim.sceneobject_visionsensor}
    for h in sim.getObjectsInTree(bot, sim.handle_all, 1):
        if sim.isHandle(h) and (sim.getObjectType(h) in strip or sim.getObjectAlias(h) == "Script"):
            sim.removeObjects([h])

    # spawn pose: the model's forward axis is +x, so the heading is a plain rotation about z
    x, y, heading = C.ROBOT_SPAWN
    z = sim.getObjectPosition(bot, sim.handle_world)[2]
    sim.setObjectPosition(bot, [x, y, z], sim.handle_world)
    sim.setObjectOrientation(bot, [0, 0, heading], sim.handle_world)

    # camera: a vision sensor looks along its own +z axis, with +y up in the image
    w, h = p["camera"]["resolution"]
    cam = sim.createVisionSensor(2, [w, h, 0, 0],             # 2 = perspective projection
                                 [0.05, 10.0, p["camera"]["fov"], 0.04, 0, 0, 0, 0, 0, 0, 0])
    sim.setObjectAlias(cam, "camera")
    sim.setObjectParent(cam, bot, False)
    # columns = the sensor's x, y, z axes in the robot frame: x -> robot left (+y),
    # y -> up (+z), z -> forward (+x); last column = position
    sim.setObjectMatrix(cam, [0, 0, 1, p["scene"]["camera_forward"],
                              1, 0, 0, 0,
                              0, 1, 0, p["scene"]["camera_height"] - z], bot)

    script = sim.createScript(sim.scripttype_simulation, FLOATING_VIEW_LUA, 0, "lua")
    sim.setObjectAlias(script, "FloatingView")
    sim.setObjectParent(script, cam, False)
    for key in ("robot", "camera", "left_motor", "right_motor"):     # the profile must match the scene
        sim.getObject(p["sim"][key])
    print(f"{p['name']} added at ({x}, {y}), heading {math.degrees(heading):.0f} deg; camera {w}x{h}")
    return bot


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--robot", default=profile.name(), help="robot profile in robots/ (default: $ROBOT or pioneer_p3dx)")
    ap.add_argument("--save", default=None, help="path of the .ttt to write")
    args = ap.parse_args()
    sim = RemoteAPIClient(port=int(os.environ.get("SIM_PORT", "23000"))).require("sim")
    if sim.getSimulationState() != sim.simulation_stopped:
        sim.stopSimulation()
        while sim.getSimulationState() != sim.simulation_stopped:   # stopping restores the scene:
            time.sleep(0.1)                                         # wait, or it undoes our changes
    add_robot(sim, profile.load(args.robot))
    if args.save:
        path = os.path.abspath(args.save)
        sim.saveScene(path)
        print("saved", path)


if __name__ == "__main__":
    main()
