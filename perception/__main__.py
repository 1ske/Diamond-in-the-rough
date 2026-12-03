"""Perception: camera image -> which AprilTags are in view, where in the image, how far away.

    python -m perception

Subscribes robot/camera/rgb, publishes perception/tags once per image (also when it sees nothing,
so the listener knows the information is fresh):
    {"tags": [{"id": 1, "x_err": -0.12, "bearing": 0.06, "distance": 1.84}]}

  x_err     where the tag is left/right in the image: -1 = left edge, 0 = centre, +1 = right edge
  bearing   the same as an angle: radians from straight ahead, + = left (the robot turns left by
            this much to face the tag). From the pinhole camera: bearing = -atan((cx - w/2) / f)
  distance  from the tag's apparent size (pinhole camera):
                f        = (image_width / 2) / tan(FOV / 2)       focal length in pixels
                distance = f * TAG_SIZE / height_px
            The tag's height in pixels (its vertical edges) is used because, unlike its width,
            it doesn't shrink when the robot sees the tag from the side.

Perception knows the tag family and the tag's printed size; it doesn't know what the tags mean.
"""
import math
import threading

import cv2
import numpy as np

from common import topics
from common.bus import Bus

TAG_FAMILY = cv2.aruco.DICT_APRILTAG_36h11
TAG_SIZE = 0.30            # m, outer black square, as printed


def detect(detector, bgr, fov):
    """-> list of {id, x_err, bearing, distance} for every tag in the image."""
    h, w = bgr.shape[:2]
    f = (max(w, h) / 2) / math.tan(fov / 2)        # the sim's FOV is for the larger dimension
    corners, ids, _ = detector.detectMarkers(cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY))
    tags = []
    if ids is None:
        return tags
    for c, tag_id in zip(corners, ids.ravel()):
        c = c.reshape(4, 2)                         # corners: top-left, top-right, bottom-right, bottom-left
        height_px = (np.linalg.norm(c[3] - c[0]) + np.linalg.norm(c[2] - c[1])) / 2
        cx = float(c[:, 0].mean())
        tags.append({
            "id": int(tag_id),
            "x_err": round((cx - w / 2) / (w / 2), 3),
            "bearing": round(-math.atan((cx - w / 2) / f), 4),
            "distance": round(float(f * TAG_SIZE / height_px), 3),
        })
    return tags


def main():
    detector = cv2.aruco.ArucoDetector(cv2.aruco.getPredefinedDictionary(TAG_FAMILY))
    latest = {}                                     # newest image only: old ones are dropped
    new_image = threading.Event()

    def on_image(topic, env, blob):
        latest["env"], latest["jpg"] = env, blob
        new_image.set()

    bus = Bus("perception")
    bus.subscribe(topics.CAMERA, on_image)
    bus.start()
    bus.log(f"looking for AprilTags ({TAG_SIZE * 100:.0f} cm)")
    seen = set()
    while True:
        if not new_image.wait(timeout=1.0):
            continue
        new_image.clear()
        env, jpg = latest["env"], latest["jpg"]
        bgr = cv2.imdecode(np.frombuffer(jpg, np.uint8), cv2.IMREAD_COLOR)
        tags = detect(detector, bgr, env["data"]["fov"])
        bus.publish(topics.TAGS, {"tags": tags, "image_seq": env["seq"]})
        now_seen = {t["id"] for t in tags}
        for tag_id in sorted(now_seen - seen):
            d = next(t["distance"] for t in tags if t["id"] == tag_id)
            print(f"[perception] tag {tag_id} in view at {d:.2f} m", flush=True)
        seen = now_seen


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
