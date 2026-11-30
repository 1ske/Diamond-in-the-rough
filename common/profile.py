"""The robot profile: every number that depends on *which robot* this is, in one TOML file.

    ROBOT=pioneer_p3dx (the default)  ->  robots/pioneer_p3dx.toml

    p = profile.load()
    p["base"]["wheel_radius"]          # tier 1 reads its own sections ([sim], [base], [camera], ...)
    p["skills"]["max_speed"]           # tier 2 reads [skills]

The planner (tier 3) never reads the profile: what it decides doesn't depend on the robot.
Moving the software to another robot starts with writing a new profile (see docs/porting.md).
"""
import os
import pathlib
import tomllib

ROBOTS = pathlib.Path(__file__).resolve().parents[1] / "robots"


def name():
    return os.environ.get("ROBOT", "pioneer_p3dx")


def load(robot=None):
    path = ROBOTS / f"{robot or name()}.toml"
    if not path.exists():
        known = ", ".join(sorted(p.stem for p in ROBOTS.glob("*.toml")))
        raise SystemExit(f"no robot profile {path.name} (ROBOT={robot or name()}); known: {known}")
    with open(path, "rb") as f:
        return tomllib.load(f)
