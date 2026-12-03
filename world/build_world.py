"""Build the world inside a running CoppeliaSim: ground, building with door, 3 buckets,
the rock pile with 12 gems (the stones the robot delivers), the 5 AprilTags the robot
navigates by, the charging pad, and the obstacles (a cylinder in front of the door).

Usage (CoppeliaSim open, then):
    python world/build_world.py --seed 42
    python world/add_robot.py --save world/diamond_world.ttt

Everything lives under a `/World` dummy, so re-running replaces the previous world.
The robot's range sensors detect every shape except the floors, the tag cards and the charging
pad (the "detectable" property): they see walls, buckets, rocks, signs and obstacles.
Rocks and gems are dropped, allowed to settle under physics, then frozen (made static), so
only the robot costs physics time. A gem only gets physics again when the gripper drops it into
a bucket (hardware/gripper.py).
Reconstructed from Logistics-Env-Robotics/scene/build_world.py and add_markers.py.
"""
import argparse
import math
import os
import sys
import tempfile
import time

import cv2
import numpy as np
from coppeliasim_zmqremoteapi_client import RemoteAPIClient

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import config as C  # noqa: E402


# --------------------------------------------------------------------------- helpers
def set_color(sim, h, rgb, emission=0.0):
    sim.setShapeColor(h, None, sim.colorcomponent_ambient_diffuse, list(rgb))
    sim.setShapeColor(h, None, sim.colorcomponent_specular, [0.1, 0.1, 0.1])
    if emission > 0:
        sim.setShapeColor(h, None, sim.colorcomponent_emission, [c * emission for c in rgb])


def make_static(sim, h, respondable=True):
    sim.setObjectInt32Param(h, sim.shapeintparam_static, 1)
    sim.setObjectInt32Param(h, sim.shapeintparam_respondable, 1 if respondable else 0)


def set_friction(sim, h, mu):
    """Bullet 2.83 in CoppeliaSim 4.10 reads "bullet.frictionOld"; the API call writes
    "bullet.friction", which it ignores. Set both (found in the old project)."""
    for p in ("bullet_body_friction", "ode_body_friction", "newton_body_staticfriction",
              "newton_body_kineticfriction", "mujoco_body_friction1"):
        sim.setEngineFloatParam(getattr(sim, p), h, mu)
    sim.setFloatProperty(h, "bullet.frictionOld", mu)


def make_dynamic(sim, h, density, friction):
    sim.setObjectInt32Param(h, sim.shapeintparam_static, 0)
    sim.setObjectInt32Param(h, sim.shapeintparam_respondable, 1)
    sim.computeMassAndInertia(h, density)
    set_friction(sim, h, friction)


def not_detectable(sim, h):
    """The robot's range sensors don't see it (floors, tag cards, the charging pad)."""
    sim.setBoolProperty(h, "detectable", False)


def box(sim, name, size, pos, parent, rgb, respondable=True, detectable=True):
    h = sim.createPrimitiveShape(sim.primitiveshape_cuboid, list(size), 0)
    sim.setObjectAlias(h, name)
    sim.setObjectPosition(h, list(pos), sim.handle_world)
    set_color(sim, h, rgb)
    make_static(sim, h, respondable)
    if not detectable:
        not_detectable(sim, h)
    sim.setObjectParent(h, parent, True)
    return h


def dummy(sim, name, parent=None, pos=(0, 0, 0)):
    h = sim.createDummy(0.05)
    sim.setObjectAlias(h, name)
    sim.setObjectPosition(h, list(pos), sim.handle_world)
    if parent is not None:
        sim.setObjectParent(h, parent, True)
    return h


def hull_shape(sim, pts):
    verts, idx = sim.getQHull([float(v) for v in np.asarray(pts).ravel()])
    return sim.createMeshShape(0, math.radians(20), verts, idx)


# --------------------------------------------------------------------------- world parts
def clear_previous(sim):
    old = sim.getObject("/World", {"noError": True})
    if old != -1:
        sim.removeObjects(sim.getObjectsInTree(old, sim.handle_all, 0))
    floor = sim.getObject("/Floor", {"noError": True})
    if floor != -1:  # the default 5x5 floor is too small; we build our own ground
        sim.removeModel(floor)


def build_ground(sim, world):
    gx, gy = C.GROUND_SIZE
    g = box(sim, "Ground", (gx, gy, C.GROUND_THICKNESS), (0, 0, -C.GROUND_THICKNESS / 2),
            world, C.GROUND_COLOR, detectable=False)
    set_friction(sim, g, C.GROUND_FRICTION)


def build_building(sim, world):
    b = dummy(sim, "Building", world)
    x0, x1, hy = C.BUILDING_MIN_X, C.BUILDING_MAX_X, C.BUILDING_HALF_Y
    t, H = C.WALL_THICKNESS, C.WALL_HEIGHT
    zc = H / 2
    length_x = x1 - x0 + t
    cx = (x0 + x1) / 2
    box(sim, "Wall_North", (length_x, t, H), (cx, hy, zc), b, C.WALL_COLOR)
    box(sim, "Wall_South", (length_x, t, H), (cx, -hy, zc), b, C.WALL_COLOR)
    box(sim, "Wall_East", (t, 2 * hy, H), (x1, 0, zc), b, C.WALL_COLOR)
    # west wall split around the doorway (centred on y = 0)
    seg = hy - C.DOOR_WIDTH / 2
    box(sim, "Wall_West_N", (t, seg, H), (x0, C.DOOR_WIDTH / 2 + seg / 2, zc), b, C.WALL_COLOR)
    box(sim, "Wall_West_S", (t, seg, H), (x0, -(C.DOOR_WIDTH / 2 + seg / 2), zc), b, C.WALL_COLOR)
    box(sim, "Interior_Floor", (x1 - x0, 2 * hy, 0.002), (cx, 0, 0.001), b,
        C.INTERIOR_FLOOR_COLOR, respondable=False, detectable=False)
    for color, spec in C.BUCKETS.items():
        build_bucket(sim, b, color, spec)


def build_bucket(sim, parent, color, spec):
    sx, sy = C.BUCKET_SIZE
    H, w = C.BUCKET_HEIGHT, C.BUCKET_WALL
    cx = C.BUILDING_MAX_X - C.WALL_THICKNESS / 2 - C.BUCKET_GAP_FROM_WALL - sx / 2
    cy = spec["y"]
    rgb = spec["rgb"]
    parts = [
        box(sim, "b", (sx, sy, w), (cx, cy, w / 2), parent, rgb),                         # base
        box(sim, "b", (sx, w, H), (cx, cy + sy / 2 - w / 2, H / 2), parent, rgb),         # +y
        box(sim, "b", (sx, w, H), (cx, cy - sy / 2 + w / 2, H / 2), parent, rgb),         # -y
        box(sim, "b", (w, sy - 2 * w, H), (cx + sx / 2 - w / 2, cy, H / 2), parent, rgb),  # +x
        box(sim, "b", (w, sy - 2 * w, H), (cx - sx / 2 + w / 2, cy, H / 2), parent, rgb),  # -x
    ]
    for p in parts:
        sim.setObjectParent(p, -1, True)
    bucket = sim.groupShapes(parts, False)
    sim.setObjectAlias(bucket, f"Bucket_{color}")
    make_static(sim, bucket, True)
    sim.setObjectParent(bucket, parent, True)
    # drop point: the centre of the opening (the bucket shape's own origin is off-centre)
    dummy(sim, f"Drop_{color}", bucket, (cx, cy, H))
    # coloured panel on the east wall, above the bucket
    mw, mh = C.PANEL_SIZE
    mx = C.BUILDING_MAX_X - C.WALL_THICKNESS / 2 - 0.005
    box(sim, f"Panel_{color}", (0.01, mw, mh), (mx, cy, C.PANEL_BOTTOM_Z + mh / 2), parent,
        rgb, respondable=False)


def random_rock_points(rng, diameter):
    """Random points on a squashed, noisy ellipsoid -> its convex hull looks like a rock."""
    r = diameter / 2
    axes = r * np.array([1.0, rng.uniform(0.65, 1.0), rng.uniform(0.55, 0.9)])
    d = rng.normal(size=(C.ROCK_HULL_POINTS, 3))
    d /= np.linalg.norm(d, axis=1, keepdims=True)
    d *= rng.uniform(0.75, 1.0, size=(C.ROCK_HULL_POINTS, 1))
    return d * axes


def surface_height(settled, x, y, r):
    """Top of the settled pile under a sphere of radius r at (x, y).
    settled: list of (x, y, z, radius) of rocks already at rest."""
    top = 0.0
    for a, b, c, q in settled:
        if (a - x) ** 2 + (b - y) ** 2 < (r + q) ** 2:
            top = max(top, c + q)
    return top


def sample_batch(rng, n, foot_radius, settled):
    """Non-overlapping spawn spheres, each a little above the local pile surface."""
    px, py = C.PILE_CENTER
    placed = []  # (x, y, z, r)
    for tries in range(200000):
        if len(placed) == n:
            return placed
        drop = C.ROCK_BATCH_DROP * (1 + tries / 2000)  # widen the band if crowded
        r = rng.uniform(*C.ROCK_DIAMETER) / 2
        rmax = foot_radius - r
        if rmax <= 0:
            continue
        ang = rng.uniform(0, 2 * math.pi)
        rad = rmax * math.sqrt(rng.uniform())
        x, y = px + rad * math.cos(ang), py + rad * math.sin(ang)
        z = surface_height(settled, x, y, r) + r + 0.01 + rng.uniform(0, drop)
        if all((x - a) ** 2 + (y - b) ** 2 + (z - c) ** 2 > (r + q + 0.005) ** 2
               for a, b, c, q in placed):
            placed.append((x, y, z, r))
    raise RuntimeError("could not place rock batch; lower PILE_TAPER or add batches")


def build_rocks(sim, rng, pile):
    """Build the pile in batches; each batch settles before the next is dropped on top.
    The footprint shrinks batch by batch, which gives a cone-shaped mound."""
    rocks, radius = [], {}
    nb = C.ROCK_BATCHES
    per = math.ceil(C.ROCK_COUNT / nb)
    for b in range(nb):
        count = min(per, C.ROCK_COUNT - len(rocks))
        foot = C.PILE_RADIUS * (1.0 - C.PILE_TAPER * b / max(nb - 1, 1))
        settled = [(*sim.getObjectPosition(h, sim.handle_world), radius[h]) for h in rocks]
        for (x, y, z, r) in sample_batch(rng, count, foot, settled):
            h = hull_shape(sim, random_rock_points(rng, 2 * r))
            sim.setObjectAlias(h, f"Rock_{len(rocks)}")
            sim.setObjectPosition(h, [x, y, z], sim.handle_world)
            sim.setObjectOrientation(h, [float(a) for a in rng.uniform(-math.pi, math.pi, 3)],
                                     sim.handle_world)
            base = np.array(C.ROCK_COLORS[rng.integers(len(C.ROCK_COLORS))])
            set_color(sim, h, np.clip(base * rng.uniform(0.9, 1.1), 0, 1).tolist())
            make_dynamic(sim, h, C.ROCK_DENSITY, C.ROCK_FRICTION)
            sim.setObjectParent(h, pile, True)
            rocks.append(h)
            radius[h] = r
        settle(sim, rocks, f"rocks batch {b + 1}/{nb}")
    return rocks, radius


def gem_points():
    """Brilliant-ish cut: hexagonal table, girdle, pointed pavilion (convex)."""
    R = C.GEM_RADIUS
    pts = []
    for k in range(6):
        a = k * math.pi / 3
        pts.append((0.55 * R * math.cos(a + math.pi / 6), 0.55 * R * math.sin(a + math.pi / 6), 0.45 * R))
        pts.append((R * math.cos(a), R * math.sin(a), 0.0))
    pts.append((0.0, 0.0, -0.9 * R))
    return pts


def build_gems(sim, rng, pile, rocks, radius):
    px, py = C.PILE_CENTER
    gems, placed = [], []
    settled = [(*sim.getObjectPosition(h, sim.handle_world), radius[h]) for h in rocks]
    for color, rgb in C.GEM_COLORS.items():
        for i in range(C.GEMS_PER_COLOR):
            for _ in range(1000):
                ang = rng.uniform(0, 2 * math.pi)
                rad = C.PILE_RADIUS * C.GEM_SPAWN_RADIUS_FRAC * math.sqrt(rng.uniform())
                x, y = px + rad * math.cos(ang), py + rad * math.sin(ang)
                if all((x - a) ** 2 + (y - b) ** 2 > (3 * C.GEM_RADIUS) ** 2 for a, b in placed):
                    break
            placed.append((x, y))
            z = surface_height(settled, x, y, C.GEM_RADIUS) + C.GEM_DROP_CLEARANCE
            h = hull_shape(sim, gem_points())
            sim.setObjectAlias(h, f"Gem_{color}_{i}")
            sim.setObjectPosition(h, [x, y, z], sim.handle_world)
            sim.setObjectOrientation(h, [float(rng.uniform(-0.6, 0.6)), float(rng.uniform(-0.6, 0.6)),
                                         float(rng.uniform(-math.pi, math.pi))], sim.handle_world)
            set_color(sim, h, rgb, C.GEM_EMISSION)
            make_dynamic(sim, h, C.GEM_DENSITY, C.GEM_FRICTION)
            sim.setObjectParent(h, pile, True)
            gems.append(h)
    return gems


# --------------------------------------------------------------------------- AprilTags
def tag_image(dictionary, tag_id, cell=32):
    """The tag (8 x 8 cells for 36h11: 6 data + 1 black border each side) on a white card
    with a 1-cell white margin, so the detector can find the outer black square."""
    img = cv2.aruco.generateImageMarker(dictionary, tag_id, 8 * cell)
    return cv2.copyMakeBorder(img, cell, cell, cell, cell, cv2.BORDER_CONSTANT, value=255)


def card_matrix(centre, faces):
    """Plane z = the direction the tag faces, plane y = world up: the tag reads upright from the front."""
    z = np.array([faces[0], faces[1], 0.0])
    z /= np.linalg.norm(z)
    y = np.array([0.0, 0.0, 1.0])
    x = np.cross(y, z)
    m = np.column_stack([x, y, z, centre])
    return [float(v) for v in m.ravel()]


def build_tags(sim, world):
    group = dummy(sim, "Tags", world)
    dictionary = cv2.aruco.getPredefinedDictionary(getattr(cv2.aruco, C.TAG_FAMILY))
    card = C.TAG_SIZE * 10 / 8                      # 8 cells of tag + 1 white cell each side
    with tempfile.TemporaryDirectory() as tmp:
        for t in C.TAGS:
            cx, cy, cz = t["centre"]
            fx, fy = t["faces"]
            if t["post"]:                           # a free-standing sign board behind the card
                top = cz + card / 2 + 0.02
                bx, by = cx - fx * 0.012, cy - fy * 0.012
                board = box(sim, f"Sign_{t['label']}", (0.02, card + 0.02, top), (bx, by, top / 2),
                            group, C.TAG_POST_COLOR)
                sim.setObjectOrientation(board, [0, 0, math.atan2(fy, fx)], sim.handle_world)
            path = os.path.join(tmp, f"tag_{t['id']}.png")
            cv2.imwrite(path, tag_image(dictionary, t["id"]))
            plane = sim.createTexture(path, 1, [card, card])[0]      # 1 = no texture smoothing
            sim.setObjectAlias(plane, f"Tag_{t['id']}_{t['label']}")
            sim.setObjectMatrix(plane, card_matrix(t["centre"], t["faces"]), sim.handle_world)
            make_static(sim, plane, respondable=False)
            not_detectable(sim, plane)          # the sign board behind it is what a sensor sees
            sim.setShapeColor(plane, None, sim.colorcomponent_ambient_diffuse, [1, 1, 1])
            sim.setObjectParent(plane, group, True)


# --------------------------------------------------------------------------- charger, obstacles
def build_charger(sim, world):
    """A flat yellow pad in front of the CHARGER tag, and a dummy at its centre: the battery
    driver (hardware/battery.py) charges the robot while it stands within reach of the dummy."""
    cx, cy = C.CHARGER_CENTER
    r = C.CHARGER_RADIUS
    pad = sim.createPrimitiveShape(sim.primitiveshape_cylinder, [2 * r, 2 * r, 0.004], 0)
    sim.setObjectAlias(pad, "Charger_Pad")
    sim.setObjectPosition(pad, [cx, cy, 0.002], sim.handle_world)
    set_color(sim, pad, C.CHARGER_COLOR)
    make_static(sim, pad, respondable=False)     # flat: the robot drives onto it
    not_detectable(sim, pad)
    sim.setObjectParent(pad, world, True)
    dummy(sim, "Charger", world, (cx, cy, 0.0))


def build_obstacles(sim, world):
    """Static cylinders the robot must drive around (seen by its range sensors, not by the camera's
    tag detector)."""
    group = dummy(sim, "Obstacles", world)
    for o in C.OBSTACLES:
        d, hgt = 2 * o["radius"], o["height"]
        h = sim.createPrimitiveShape(sim.primitiveshape_cylinder, [d, d, hgt], 0)
        sim.setObjectAlias(h, o["name"])
        sim.setObjectPosition(h, [o["centre"][0], o["centre"][1], hgt / 2], sim.handle_world)
        set_color(sim, h, o["rgb"])
        make_static(sim, h, respondable=True)
        sim.setObjectParent(h, group, True)


# --------------------------------------------------------------------------- physics settle
def wait_state(sim, state, timeout=10.0):
    t0 = time.time()
    while sim.getSimulationState() != state:
        if time.time() - t0 > timeout:
            raise TimeoutError(f"simulation did not reach state {state}")
        time.sleep(0.05)


def settle(sim, objs, label):
    """Run physics until objs are at rest, then bake their poses into the stopped scene.
    Returns the largest displacement (m) any object made during this run."""
    start = {h: np.array(sim.getObjectPosition(h, sim.handle_world)) for h in objs}
    sim.setStepping(True)
    sim.startSimulation()
    dt = sim.getFloatParam(sim.floatparam_simulation_time_step)
    steps = int(C.SETTLE_MAX_TIME / dt)
    check_every = max(1, int(0.25 / dt))
    still, vmax = 0, float("inf")
    for k in range(steps):
        sim.step()
        if k < int(1.0 / dt) or k % check_every:
            continue
        vmax = max(np.linalg.norm(sim.getObjectVelocity(h)[0]) for h in objs)
        still = still + 1 if vmax < C.SETTLE_LIN_VEL else 0
        if still >= 2:                               # two checks in a row (0.5 s) at rest
            break
    poses = {h: sim.getObjectPose(h, sim.handle_world) for h in objs}
    sim.stopSimulation()
    wait_state(sim, sim.simulation_stopped)
    sim.setStepping(False)
    for h, p in poses.items():
        sim.setObjectPose(h, p, sim.handle_world)
        sim.resetDynamicObject(h)
    moved = max(float(np.linalg.norm(np.array(poses[h][:3]) - start[h])) for h in objs)
    print(f"[{label}] {(k + 1) * dt:.1f}s sim, max lin vel {vmax:.4f} m/s, "
          f"max displacement {moved * 1000:.1f} mm")
    return moved


def settle_until_stable(sim, objs, label, rounds=5):
    """Repeat settle + bake until a run barely moves anything."""
    for i in range(rounds):
        if settle(sim, objs, f"{label} #{i + 1}") < C.STABLE_DRIFT:
            return
    print(f"[{label}] warning: still moving more than {C.STABLE_DRIFT * 1000:.0f} mm")


# --------------------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--save", default=None, help="path of the .ttt to write")
    args = ap.parse_args()

    rng = np.random.default_rng(args.seed)
    sim = RemoteAPIClient(port=int(os.environ.get("SIM_PORT", "23000"))).require("sim")
    if sim.getSimulationState() != sim.simulation_stopped:
        sim.stopSimulation()
        wait_state(sim, sim.simulation_stopped)

    clear_previous(sim)
    world = dummy(sim, "World")
    build_ground(sim, world)
    build_building(sim, world)
    build_tags(sim, world)
    build_charger(sim, world)
    build_obstacles(sim, world)

    pile = dummy(sim, "Pile", world, (C.PILE_CENTER[0], C.PILE_CENTER[1], 0))
    rocks, radius = build_rocks(sim, rng, pile)
    gems = build_gems(sim, rng, pile, rocks, radius)
    settle_until_stable(sim, rocks + gems, "rocks+gems")
    for h in rocks + gems:                           # scenery from now on: no physics cost
        sim.setObjectInt32Param(h, sim.shapeintparam_static, 1)
    print(f"world built: seed={args.seed}, {len(rocks)} rocks, {len(gems)} gems (frozen), "
          f"{len(C.TAGS)} tags, charger, {len(C.OBSTACLES)} obstacle(s)")

    if args.save:
        path = os.path.abspath(args.save)
        sim.saveScene(path)
        print("saved", path)


if __name__ == "__main__":
    main()
