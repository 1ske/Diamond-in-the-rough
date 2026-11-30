"""The decoupling rules, checked on the source code."""
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parents[1]


def sources(folder):
    return [(p, p.read_text()) for p in (ROOT / folder).rglob("*.py")]


def test_only_the_hardware_talks_to_the_simulator():
    for folder in ("agent", "common"):
        for path, src in sources(folder):
            assert "coppeliasim_zmqremoteapi_client" not in src, f"{path} uses the simulator API"


def test_the_robot_software_knows_no_map():
    """agent/ must not read the world layout (world/config.py has every coordinate)."""
    for path, src in sources("agent"):
        assert not re.search(r"^\s*(from|import)\s+world\b", src, re.M), f"{path} imports world/"
        assert "world/config" not in src and "world.config" not in src, f"{path} reads world/config"
