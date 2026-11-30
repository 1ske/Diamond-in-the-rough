"""Shared by the tier-1 drivers: connect to CoppeliaSim and find the robot's parts.

Every driver (base, gripper, camera, cargo_sensor, sim_console) is its own process with its own
CoppeliaSim client:
  * the ZMQ remote-API client may only be used from one thread, so one client per driver;
  * a driver can crash or be restarted without the others (kill the camera: the wheels still obey
    the watchdog);
  * each runs at its own rate, so a slow camera frame never delays a motor command in *our* code.
    (CoppeliaSim still serves all clients from its one main thread; see docs/architecture.md.)

Only tier 1 (hardware/) and the world builders (world/) may import the simulator API.
"""
import os
import signal
import sys

from coppeliasim_zmqremoteapi_client import RemoteAPIClient

from common import profile

SIM_PORT = int(os.environ.get("SIM_PORT", "23000"))


def connect():
    return RemoteAPIClient(port=SIM_PORT).require("sim")


def handle(sim, path, who):
    """The scene object at `path` (from the profile's [sim] section), or a clear exit."""
    try:
        return sim.getObject(path)
    except Exception:
        sys.exit(f"{who}: no {path} in the open scene. Open the scene for ROBOT={profile.name()} "
                 "(world/diamond_world.ttt for the Pioneer).")


def running(sim):
    return sim.getSimulationState() == sim.simulation_advancing_running


def stop_on_sigterm():
    """`kill` (SIGTERM, also sent by run.py) ends the process like Ctrl-C, so `finally` runs."""
    def raise_interrupt(signum, frame):
        raise KeyboardInterrupt
    signal.signal(signal.SIGTERM, raise_interrupt)


def is_stone(alias):
    """How the drivers tell a stone from the robot's own parts: the world names them Gem_*."""
    return alias.startswith("Gem_")
