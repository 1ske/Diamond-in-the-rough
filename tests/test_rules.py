"""The tiering rules, checked on the source code (no simulator needed).

    tier 3  planner/      decides: hears only tier 2 (skills/state, skills/status), sends skill goals
    tier 2  skills/       controls: percepts + goal -> twist / gripper commands
    tier 1  hardware/     drivers: the only code that touches the robot (here: the simulator)
            perception/   images -> tag sightings (pure processing, no tier above or below)
            common/       the contract (topics), the bus, the profile loader: used by all

Each rule below is one sentence of docs/architecture.md, made checkable.
"""
import ast
import pathlib
import re

import pytest

from common import profile, topics

ROOT = pathlib.Path(__file__).resolve().parents[1]
SIM_API = "coppeliasim_zmqremoteapi_client"
PACKAGES = ["hardware", "perception", "skills", "planner", "common"]


def sources(folder):
    return [(p, p.read_text()) for p in sorted((ROOT / folder).rglob("*.py"))]


def imports(src):
    """Top-level names of every module a file imports ('from .skills import X' inside skills/ -> 'skills')."""
    names = set()
    for node in ast.walk(ast.parse(src)):
        if isinstance(node, ast.Import):
            names |= {a.name.split(".")[0] for a in node.names}
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            names.add(node.module.split(".")[0])
    return names


def topics_used(src):
    """Every topics.<NAME> a file refers to."""
    return set(re.findall(r"\btopics\.([A-Z_]+)\b", src))


# --------------------------------------------------------------------------------- tier 1
@pytest.mark.parametrize("folder", ["perception", "skills", "planner", "common"])
def test_only_tier_1_talks_to_the_simulator(folder):
    for path, src in sources(folder):
        assert SIM_API not in imports(src), f"{path} imports the simulator API"


def test_hardware_doesnt_know_the_tiers_above_it():
    for path, src in sources("hardware"):
        assert not imports(src) & {"perception", "skills", "planner"}, f"{path} imports a higher tier"


# --------------------------------------------------------------------------------- tier 2
def test_skills_import_no_driver_and_no_planner():
    for path, src in sources("skills"):
        assert not imports(src) & {"hardware", "planner", "perception"}, f"{path} imports another tier's code"


def test_the_skills_are_pure():
    """skills/skills.py: percepts in, commands out. No MQTT, no clock, no profile file reading."""
    src = (ROOT / "skills" / "skills.py").read_text()
    assert not imports(src) & {"paho", "time", "threading"}, "skills.py must stay pure"
    assert "Bus(" not in src


def test_only_the_skills_command_the_actuators():
    for folder in ["perception", "planner", "common"]:
        for path, src in sources(folder):
            if path.name == "topics.py":
                continue
            assert not topics_used(src) & {"TWIST", "GRIPPER_CMD"}, f"{path} sends actuator commands"


# --------------------------------------------------------------------------------- tier 3
def test_the_planner_imports_no_skill_internals_and_no_driver():
    for path, src in sources("planner"):
        assert not imports(src) & {"skills", "hardware", "perception"}, f"{path} imports another tier's code"


def test_the_planner_only_talks_to_tier_2():
    """Strict layers: tier 3 hears only tier 2 (skills/state, skills/status) and only speaks to it
    (skills/goal). No sensor, perception or actuator topic: those belong to the tiers below."""
    used = set().union(*(topics_used(src) for _, src in sources("planner")))
    assert used <= {"SKILL_STATE", "SKILL_STATUS", "SKILL_GOAL", "TAG_FRESH_S", "TAG_MEMORY_S"}, used


def test_only_the_skills_tell_the_planner_anything():
    for folder in ["hardware", "perception", "common"]:
        for path, src in sources(folder):
            if path.name == "topics.py":
                continue
            assert not topics_used(src) & {"SKILL_STATE", "SKILL_STATUS"}, f"{path} talks to the planner"


def test_the_planner_doesnt_depend_on_the_robot():
    """No robot profile in tier 3: what it decides is the same on every robot."""
    for path, src in sources("planner"):
        assert "profile" not in imports(src) and "import profile" not in src, f"{path} reads the robot profile"


# --------------------------------------------------------------------------------- everyone
def test_perception_knows_no_tier():
    for path, src in sources("perception"):
        assert not imports(src) & {"hardware", "skills", "planner"}, f"{path} imports a tier"


def test_the_robot_software_knows_no_map():
    """Only the world builders read the world layout (world/config.py has every coordinate)."""
    for folder in PACKAGES:
        for path, src in sources(folder):
            assert "world" not in imports(src) and "world/config" not in src, f"{path} reads world/"


def test_every_topic_is_declared_in_the_contract():
    """No process invents a topic string of its own: they all come from common/topics.py."""
    declared = {v for k, v in vars(topics).items() if k.isupper() and isinstance(v, str)}
    for folder in PACKAGES:
        for path, src in sources(folder):
            if path.name == "topics.py":
                continue
            assert topics_used(src) <= {k for k in vars(topics) if k.isupper()}, f"{path} uses an undeclared topic"
            for literal in re.findall(r"[\"']((?:robot|skills|perception|log)/[a-z/#{}]+)[\"']", src):
                assert literal in declared, f"{path} hard-codes the topic {literal!r}"


def test_every_robot_profile_has_every_section():
    sections = {"sim", "scene", "base", "camera", "gripper", "cargo_sensor", "range_sensor", "imu", "battery", "skills"}
    for path in sorted(profile.ROBOTS.glob("*.toml")):
        p = profile.load(path.stem)
        assert sections <= set(p), f"{path.name} lacks {sections - set(p)}"
        assert set(p["skills"]) == set(profile.load("pioneer_p3dx")["skills"]), f"{path.name} [skills] keys differ"
