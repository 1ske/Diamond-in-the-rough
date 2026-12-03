"""World layout: every dimension of the world in one place.

Only the world builders (world/*.py) read this file. The robot software (hardware/, perception/, skills/, planner/) never does:
the robot is mapless and knows no coordinates, only what the AprilTags mean.

Units: metres, radians. World frame: z up, ground top surface at z = 0.
Top view (x to the right):

        y
        ^
        |                                            +------- building -------+
        |                                            |                [R] tag 2 RED
        |   tag 1    pile                            |                        |
        |   ROCKS  (oooo)   <-- robot spawn  (O)  door                [G] tag 3 GREEN
        +----------------------------- cylinder -----                         |
        |                                            |                [B] tag 4 BLUE
        |              [charging pad]                +-------------------------+
        |               tag 5 CHARGER
The ROCKS tag stands *behind* the pile, so driving at it leads the robot to the pile, and the
distance to the tag says how close the robot is to the rocks. Each bucket has its own tag on the
wall above it, framed in the bucket's colour.

The door is wide enough (1.6 m) that every straight line between the rocks and a bucket passes
through it. A low cylinder stands in front of the door, right on the line from the rocks to the
GREEN bucket: the robot has to go around it (its range sensors see it), and turning to go around it,
it loses sight of its tag. The charger is a flat pad south of the start, with its own
tag on a sign behind it; the robot charges while it stands on the pad.
"""

# --- Ground ---------------------------------------------------------------
GROUND_SIZE = (10.0, 7.0)          # x, y extent, centred on the origin
GROUND_THICKNESS = 0.1
GROUND_COLOR = (0.55, 0.50, 0.42)  # dusty earth
GROUND_FRICTION = 1.0

# --- Physics (only used while the pile settles) ------------------------------
SETTLE_MAX_TIME = 8.0              # s of sim time allowed for settling, per round
SETTLE_LIN_VEL = 0.005             # m/s: below this every object counts as at rest
STABLE_DRIFT = 0.01                # m: a settle round moving less than this counts as stable

# --- Building -------------------------------------------------------------
BUILDING_MIN_X = 1.0               # west wall (has the doorway, faces the pile)
BUILDING_MAX_X = 4.0               # east wall (buckets stand against it)
BUILDING_HALF_Y = 1.4
WALL_THICKNESS = 0.1
WALL_HEIGHT = 0.8                  # low, open-roof building
DOOR_WIDTH = 1.6                   # wide enough for straight drives to the outer buckets (P3DX: 0.42 m wide)
WALL_COLOR = (0.85, 0.82, 0.74)
INTERIOR_FLOOR_COLOR = (0.70, 0.70, 0.72)

# --- Buckets (inside the building, against the east wall) -----------------
BUCKET_SIZE = (0.30, 0.30)         # outer x, y
BUCKET_HEIGHT = 0.16
BUCKET_WALL = 0.015
BUCKET_GAP_FROM_WALL = 0.15        # distance between east wall and bucket back
BUCKET_SPACING = 0.75              # centre to centre, along y
BUCKETS = {                        # north to south; colour of the bucket and of the frame around its tag
    "Red":   {"y":  BUCKET_SPACING, "rgb": (0.85, 0.10, 0.10)},
    "Green": {"y":  0.0,            "rgb": (0.10, 0.70, 0.15)},
    "Blue":  {"y": -BUCKET_SPACING, "rgb": (0.10, 0.25, 0.85)},
}
PANEL_SIZE = (0.45, 0.45)          # coloured panel on the wall above each bucket (w, h); the tag card (0.375 m) sits on it, leaving a coloured frame
PANEL_BOTTOM_Z = 0.225              # panel centred at 0.45 m, like the tag

# --- Rock pile ------------------------------------------------------------
PILE_CENTER = (-2.2, 0.0)
PILE_RADIUS = 0.30                 # footprint radius of the bottom batch
PILE_TAPER = 0.7                   # last batch footprint = PILE_RADIUS * (1 - PILE_TAPER)
ROCK_BATCHES = 5                   # the pile is built in layers, each settles before the next
ROCK_BATCH_DROP = 0.15             # max extra drop height above the local surface
ROCK_COUNT = 70
ROCK_DIAMETER = (0.05, 0.12)       # min, max bounding diameter
ROCK_DENSITY = 2600.0              # kg/m^3
ROCK_FRICTION = 1.2
ROCK_HULL_POINTS = 10              # few points -> angular rocks that do not roll
ROCK_COLORS = [
    (0.42, 0.40, 0.38), (0.50, 0.47, 0.43), (0.35, 0.33, 0.32),
    (0.48, 0.42, 0.36), (0.58, 0.55, 0.50), (0.40, 0.36, 0.31),
]

# --- Gems: the stones the robot delivers (frozen in the pile after settling) ---
GEMS_PER_COLOR = 4
GEM_RADIUS = 0.022                 # ~4.4 cm across
GEM_DENSITY = 2700.0
GEM_FRICTION = 0.8
GEM_COLORS = {
    "Red":   (0.95, 0.05, 0.10),
    "Green": (0.05, 0.85, 0.25),
    "Blue":  (0.10, 0.30, 1.00),
}
GEM_EMISSION = 0.25
GEM_SPAWN_RADIUS_FRAC = 0.8
GEM_DROP_CLEARANCE = 0.06

# --- AprilTags (the only thing the robot navigates by) ---------------------
TAG_FAMILY = "DICT_APRILTAG_36h11"
TAG_SIZE = 0.30                    # m, outer black square (perception/__main__.py uses the same value)
TAG_WALL_X = BUILDING_MAX_X - WALL_THICKNESS / 2 - 0.012   # just in front of the east wall's panels
TAGS = [
    # id, label, centre (x, y, z), direction the tag faces (x, y)
    # a sign 0.55 m behind the pile centre (~0.2 m behind its back edge), seen over the low pile
    {"id": 1, "label": "ROCKS", "centre": (PILE_CENTER[0] - 0.55, 0.0, 0.40), "faces": (1, 0), "post": True},
    # one per bucket, on the east wall above it, in front of the bucket's coloured panel
    {"id": 2, "label": "RED",   "centre": (TAG_WALL_X, BUCKETS["Red"]["y"], 0.45), "faces": (-1, 0), "post": False},
    {"id": 3, "label": "GREEN", "centre": (TAG_WALL_X, BUCKETS["Green"]["y"], 0.45), "faces": (-1, 0), "post": False},
    {"id": 4, "label": "BLUE",  "centre": (TAG_WALL_X, BUCKETS["Blue"]["y"], 0.45), "faces": (-1, 0), "post": False},
    # a sign behind the charging pad, facing north (towards the pad and the middle of the world).
    # Lower than the others: the robot stops only 0.6 m from it, and a tag higher up would leave
    # the top of the camera image just before the robot arrives.
    {"id": 5, "label": "CHARGER", "centre": (-1.0, -3.0, 0.30), "faces": (0, 1), "post": True},
]
TAG_POST_COLOR = (0.9, 0.45, 0.1)

# --- Charger: a flat pad on the ground, in front of tag 5 ---------------------
# The robot stops 0.60 m from the tag (planner/mission.py: STOP_AT_CHARGER); its centre is then
# about 0.75-0.8 m from the sign, so the pad is centred there. hardware/battery.py charges the
# robot while its centre is within the profile's charger_reach of the /World/Charger dummy.
CHARGER_CENTER = (-1.0, -2.2)
CHARGER_RADIUS = 0.55             # wide: the robot stops 0.6 m from the tag, but may come in up to ~45 deg off its front
CHARGER_COLOR = (0.95, 0.80, 0.10)    # yellow

# --- Obstacles: things in the way, seen only by the range sensors -------------
# The cylinder is lower than both robots' cameras (Pioneer 0.30 m, DR20 0.20 m), so the camera sees
# the tags over it. A taller one sat on the only line of sight from the pile through the door, and
# hid the bucket tags from where the robot looks for them. The robot still loses sight of its tag
# while it turns to go around the cylinder.
OBSTACLES = [
    {"name": "Cylinder", "centre": (0.25, 0.0), "radius": 0.15, "height": 0.15, "rgb": (0.30, 0.30, 0.35)},
]

# --- Robot ------------------------------------------------------------------
# Only where it starts: which robot, and where its camera sits, is in its profile (robots/*.toml).
ROBOT_SPAWN = (-0.4, 0.0, 3.141592653589793)   # x, y, heading (pi = facing the pile)
