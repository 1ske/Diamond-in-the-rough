"""Simulator console (tier 1, simulator-only): starts the simulation and shows every log line in
CoppeliaSim's log window.

    python -m hardware.sim_console            # add --no-start to wait for you to press play

Every process logs with bus.log(text), which publishes on log/<process>. This process subscribes
to log/# and writes each line into CoppeliaSim's log with sim.addLog, so the robot's reasoning
shows up next to the simulation: "[planner] … › Drive to ROCKS: start → RUNNING".

On a real robot this process doesn't exist: there is no simulation to start, and the log lines
go to a terminal or a dashboard instead (`mosquitto_sub -t 'log/#'` already shows them).
"""
import argparse
import queue

from common import topics
from common.bus import Bus

from . import sim as simlib


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--no-start", action="store_true", help="don't start the simulation, wait for it")
    args = ap.parse_args()
    simlib.stop_on_sigterm()

    sim = simlib.connect()
    lines = queue.Queue()                  # the MQTT thread puts, the main thread (sim calls) gets
    bus = Bus("sim")
    bus.subscribe(topics.LOG_ALL, lambda t, env, blob: lines.put((env["src"], env["data"]["text"])))
    bus.start()

    if sim.getSimulationState() == sim.simulation_stopped and not args.no_start:
        sim.setBoolParam(sim.boolparam_realtime_simulation, True)   # sim time = wall time
        sim.startSimulation()
    bus.log("simulation running; log/# is shown here" if not args.no_start else "waiting for you to press play")
    try:
        while True:
            try:
                src, text = lines.get(timeout=1.0)
            except queue.Empty:
                continue
            sim.addLog(sim.verbosity_scriptinfos, f"[{src}] {text}")
    except KeyboardInterrupt:
        pass
    finally:
        bus.stop()


if __name__ == "__main__":
    main()
