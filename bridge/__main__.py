"""Bridge: the only process that talks to CoppeliaSim. It plays the robot's hardware.

    python -m bridge            (CoppeliaSim open with world/diamond_world.ttt)

Every cycle (as fast as the simulator answers, ~10-20 Hz):
  1. camera  -> publish the image on robot/camera/rgb (JPEG, plus width, height, field of view)
  2. robot/cmd/twist -> wheel speeds, like a motor board that takes "forward speed + turn rate"
  3. log/#   -> CoppeliaSim's log window (sim.addLog), so the robot's reasoning shows in the sim
  4. robot/cmd/cargo -> load / unload a stone (bridge/cargo.py); what the robot carries is
     published on robot/sensors/cargo, like a sensor reading

Safety watchdog: if no twist arrives for WATCHDOG seconds, the wheels stop. If the process that
decides (behavior) crashes or hangs, the robot halts instead of driving on blindly.

MQTT callbacks only put messages in a queue; all simulator calls happen in this main loop,
because the ZMQ remote-API client must be used from one thread.
"""
import argparse
import os
import queue
import sys
import time

import cv2
import numpy as np
from coppeliasim_zmqremoteapi_client import RemoteAPIClient

from common import topics
from common.bus import Bus

from .cargo import Cargo

WHEEL_RADIUS = 0.0975      # m, Pioneer P3DX
WHEEL_BASE = 0.331         # m, distance between the two drive wheels
MAX_WHEEL_SPEED = 8.0      # rad/s (~0.8 m/s)
WATCHDOG = 0.5             # s without a twist -> stop
JPEG_QUALITY = 90


def wheel_speeds(v, w):
    """Differential drive: forward speed v (m/s) and turn rate w (rad/s, + = left)
    -> left and right wheel speeds (rad/s). Turning left means the right wheel runs faster."""
    left = (v - w * WHEEL_BASE / 2) / WHEEL_RADIUS
    right = (v + w * WHEEL_BASE / 2) / WHEEL_RADIUS
    return (float(np.clip(left, -MAX_WHEEL_SPEED, MAX_WHEEL_SPEED)),
            float(np.clip(right, -MAX_WHEEL_SPEED, MAX_WHEEL_SPEED)))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--no-start", action="store_true", help="don't start the simulation, wait for it")
    args = ap.parse_args()

    sim = RemoteAPIClient(port=int(os.environ.get("SIM_PORT", "23000"))).require("sim")
    try:
        robot = sim.getObject("/PioneerP3DX")
        cam = sim.getObject("/PioneerP3DX/camera")
        motors = (sim.getObject("/PioneerP3DX/leftMotor"), sim.getObject("/PioneerP3DX/rightMotor"))
    except Exception:
        sys.exit("bridge: no /PioneerP3DX/camera in the open scene. Open world/diamond_world.ttt in CoppeliaSim.")
    res = sim.getVisionSensorRes(cam)
    fov = sim.getObjectFloatParam(cam, sim.visionfloatparam_perspective_angle)

    inbox = queue.Queue()     # (topic, envelope) from the MQTT thread
    bus = Bus("bridge")
    bus.subscribe(topics.TWIST, lambda t, env, blob: inbox.put((t, env)))
    bus.subscribe(topics.LOG_ALL, lambda t, env, blob: inbox.put((t, env)))
    bus.subscribe(topics.CARGO_CMD, lambda t, env, blob: inbox.put((t, env)))
    bus.start()

    def log(text):
        print(f"[bridge] {text}", flush=True)
        sim.addLog(sim.verbosity_scriptinfos, f"[bridge] {text}")

    cargo = Cargo(sim, robot)

    def publish_cargo():          # retained: a process that (re)starts gets the current state
        bus.publish(topics.CARGO, {"stone": cargo.colour()}, qos=1, retain=True)

    if sim.getSimulationState() == sim.simulation_stopped and not args.no_start:
        sim.setBoolParam(sim.boolparam_realtime_simulation, True)   # sim time = wall time
        sim.startSimulation()
    print(f"bridge: camera {res[0]}x{res[1]}, FOV {np.degrees(fov):.0f} deg; publishing", flush=True)
    log("connected: camera on robot/camera/rgb, wheels on robot/cmd/twist, stones on robot/cmd/cargo")
    publish_cargo()

    last_twist = 0.0          # wall time of the last twist command
    latest = (0.0, 0.0)       # wheel speeds from the latest twist
    wheels = (0.0, 0.0)       # what the motors are set to now
    last_t_sim = -1.0
    was_running = False
    frames, t_report = 0, time.time()
    try:
        while True:
            running = sim.getSimulationState() == sim.simulation_advancing_running
            if running and not was_running:
                # (re)started: CoppeliaSim restored the saved scene, all stones are back in the pile
                cargo = Cargo(sim, robot)
                publish_cargo()
            was_running = running
            # 1. commands and log lines that arrived since the last cycle
            while not inbox.empty():
                topic, env = inbox.get()
                if topic == topics.TWIST:
                    last_twist = time.time()
                    latest = wheel_speeds(env["data"]["v"], env["data"]["w"])
                elif topic == topics.CARGO_CMD:
                    if running:
                        action = env["data"]["action"]
                        log(cargo.load() if action == "load" else cargo.unload())
                    publish_cargo()
                else:
                    sim.addLog(sim.verbosity_scriptinfos, f"[{env['src']}] {env['data']['text']}")
            if time.time() - last_twist > WATCHDOG:
                latest = (0.0, 0.0)                    # watchdog: nobody is driving -> stop
            if running and latest != wheels:
                for m, speed in zip(motors, latest):
                    sim.setJointTargetVelocity(m, speed)
                wheels = latest

            # 2. camera image (rendered by the sim once per simulation step). The sim clock is only
            #    used here, to spot a new frame; it is not sent on, the robot never sees sim time.
            if running:
                t_sim = sim.getSimulationTime()
                if t_sim != last_t_sim:
                    img, (w, h) = sim.getVisionSensorImg(cam)
                    rgb = np.frombuffer(img, np.uint8).reshape(h, w, 3)
                    bgr = cv2.cvtColor(cv2.flip(rgb, 0), cv2.COLOR_RGB2BGR)   # sim images are bottom-up
                    ok, jpg = cv2.imencode(".jpg", bgr, [cv2.IMWRITE_JPEG_QUALITY, JPEG_QUALITY])
                    bus.publish_binary(topics.CAMERA, {"width": w, "height": h, "fov": fov},
                                       jpg.tobytes())
                    last_t_sim = t_sim
                    frames += 1
            else:
                wheels = (None, None)                  # re-send motor speeds once the sim runs again
                time.sleep(0.1)
            if time.time() - t_report > 10:
                print(f"bridge: {frames / (time.time() - t_report):.1f} camera frames/s", flush=True)
                frames, t_report = 0, time.time()
    except KeyboardInterrupt:
        pass
    finally:
        if sim.getSimulationState() == sim.simulation_advancing_running:
            for m in motors:
                sim.setJointTargetVelocity(m, 0.0)
        bus.stop()


if __name__ == "__main__":
    main()
