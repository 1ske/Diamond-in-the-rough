"""Put the robot into the world: a stock Pioneer P3DX with one forward camera.

Usage (after world/build_world.py):
    python world/add_robot.py --save world/diamond_world.ttt

Changes to the stock model:
  * its demo script (Braitenberg obstacle avoidance) is removed: our software drives it;
  * its 16 ultrasonic sensors are removed: the robot only uses its camera;
  * a camera (vision sensor) is mounted on the front, with a small script that opens a floating
    view of the camera image whenever the simulation runs.
Re-running replaces the previous robot.
"""
import argparse
import math
import os
import sys

from coppeliasim_zmqremoteapi_client import RemoteAPIClient

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import config as C  # noqa: E402

# Shows the camera in a floating view (bottom right of the scene window) while the sim runs.
FLOATING_VIEW_LUA = """
sim = require('sim')

function sysCall_init()
    local cam = sim.getObject('..')
    view = sim.floatingViewAdd(0.78, 0.25, 0.42, 0.45, 0)
    sim.adjustView(view, cam, 64)   -- 64: remove the floating view when the sim stops
end
"""


def add_robot(sim):
    old = sim.getObject("/PioneerP3DX", {"noError": True})
    if old != -1:
        sim.removeModel(old)
    bot = sim.loadModel(sim.getStringParam(sim.stringparam_resourcesdir) + "/" + C.ROBOT_MODEL)

    # strip the demo script and the sonars
    for h in sim.getObjectsInTree(bot, sim.handle_all, 0):
        alias = sim.getObjectAlias(h)
        if alias == "Script" or alias.startswith("ultrasonicSensor"):
            sim.removeObjects([h])

    # spawn pose: the model's forward axis is +x, so the heading is a plain rotation about z
    x, y, heading = C.ROBOT_SPAWN
    z = sim.getObjectPosition(bot, sim.handle_world)[2]
    sim.setObjectPosition(bot, [x, y, z], sim.handle_world)
    sim.setObjectOrientation(bot, [0, 0, heading], sim.handle_world)

    # camera: a vision sensor looks along its own +z axis, with +y up in the image
    w, h = C.CAMERA_RES
    cam = sim.createVisionSensor(2, [w, h, 0, 0],             # 2 = perspective projection
                                 [0.05, 10.0, C.CAMERA_FOV, 0.04, 0, 0, 0, 0, 0, 0, 0])
    sim.setObjectAlias(cam, "camera")
    sim.setObjectParent(cam, bot, False)
    # columns = the sensor's x, y, z axes in the robot frame: x -> robot left (+y),
    # y -> up (+z), z -> forward (+x); last column = position
    sim.setObjectMatrix(cam, [0, 0, 1, C.CAMERA_FORWARD,
                              1, 0, 0, 0,
                              0, 1, 0, C.CAMERA_HEIGHT - z], bot)

    script = sim.createScript(sim.scripttype_simulation, FLOATING_VIEW_LUA, 0, "lua")
    sim.setObjectAlias(script, "FloatingView")
    sim.setObjectParent(script, cam, False)
    print(f"robot added at ({x}, {y}), heading {math.degrees(heading):.0f} deg; camera {w}x{h}")
    return bot


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--save", default=None, help="path of the .ttt to write")
    args = ap.parse_args()
    sim = RemoteAPIClient(port=int(os.environ.get("SIM_PORT", "23000"))).require("sim")
    if sim.getSimulationState() != sim.simulation_stopped:
        sim.stopSimulation()
    add_robot(sim)
    if args.save:
        path = os.path.abspath(args.save)
        sim.saveScene(path)
        print("saved", path)


if __name__ == "__main__":
    main()
