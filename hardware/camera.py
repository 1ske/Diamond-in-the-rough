"""Camera driver (tier 1, sensor): the robot's camera -> robot/camera/rgb.

    python -m hardware.camera

Publishes each new camera image as a JPEG, with what a reader needs to interpret it:
{width, height, fov}. Because the camera describes itself in every message, perception works
with any camera without changes.

Rate: at most one image per simulation step (rate_hz in the profile, 20 = one per 50 ms step).
The loop is paced, not flat out: CoppeliaSim serves all clients from one thread, and a camera
asking for images non-stop makes every other driver's call wait (measured: motor calls went from
<1 ms to 50 ms).
"""
import time

import cv2
import numpy as np

from common import profile, topics
from common.bus import Bus

from . import sim as simlib

STATE_CHECK = 0.5          # s between "is the simulation running?" checks


def main():
    simlib.stop_on_sigterm()
    p = profile.load()
    cfg = p["camera"]
    sim = simlib.connect()
    cam = simlib.handle(sim, p["sim"]["camera"], "camera")
    w, h = sim.getVisionSensorRes(cam)
    fov = sim.getObjectFloatParam(cam, sim.visionfloatparam_perspective_angle)

    bus = Bus("camera").start()
    bus.log(f"{w}x{h}, FOV {np.degrees(fov):.0f} deg, up to {cfg['rate_hz']} images/s on {topics.CAMERA}")

    period = 1.0 / cfg["rate_hz"]
    last_t_sim, is_running, t_state = None, False, 0.0
    frames, t_report = 0, time.time()
    try:
        while True:
            t0 = time.time()
            if t0 - t_state > STATE_CHECK:
                is_running, t_state = simlib.running(sim), t0
            if is_running:
                # the sim renders once per simulation step; its clock tells us if this image is new.
                # The sim time isn't sent on: a real robot can't read the simulator's clock.
                t_sim = sim.getSimulationTime()
                if t_sim != last_t_sim:
                    img, (iw, ih) = sim.getVisionSensorImg(cam)
                    rgb = np.frombuffer(img, np.uint8).reshape(ih, iw, 3)
                    bgr = cv2.cvtColor(cv2.flip(rgb, 0), cv2.COLOR_RGB2BGR)   # sim images are bottom-up
                    ok, jpg = cv2.imencode(".jpg", bgr, [cv2.IMWRITE_JPEG_QUALITY, cfg["jpeg_quality"]])
                    bus.publish_binary(topics.CAMERA, {"width": iw, "height": ih, "fov": fov}, jpg.tobytes())
                    last_t_sim = t_sim
                    frames += 1
            if time.time() - t_report > 10:
                print(f"[camera] {frames / (time.time() - t_report):.1f} images/s", flush=True)
                frames, t_report = 0, time.time()
            time.sleep(max(0.0, period - (time.time() - t0)))
    except KeyboardInterrupt:
        pass
    finally:
        bus.stop()


if __name__ == "__main__":
    main()
