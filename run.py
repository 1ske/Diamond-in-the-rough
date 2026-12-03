"""Start the whole robot software: broker (if needed), then every process, bottom tier first.

    python run.py                    CoppeliaSim must be open with world/diamond_world.ttt
    python run.py --no-start         don't start the simulation, wait for you to press play

Each part is its own process; they only talk through the MQTT broker (see common/topics.py).
Start order: actuators before whatever commands them, producers before their consumers, the
decision-maker last. Ctrl-C stops everything, in reverse order, so the base stops the wheels last.
If one process dies, the others keep running: try killing the planner (the skills' lease stops
the robot) or the skills (the base's watchdog stops the wheels).
"""
import argparse
import os
import shutil
import signal
import socket
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.abspath(__file__))
MQTT_PORT = int(os.environ.get("MQTT_PORT", "1883"))   # a broker started by run.py always uses 1883
PROCESSES = [                       # (name, module); started in this order
    # tier 1: hardware drivers (each its own CoppeliaSim client)
    ("sim_console", "hardware.sim_console"),     # starts the simulation, shows log/# in it
    ("base", "hardware.base"),                   # actuator: twist -> wheels, watchdog
    ("gripper", "hardware.gripper"),             # actuator: load / unload
    ("cargo_sensor", "hardware.cargo_sensor"),   # sensor: what the robot carries
    ("imu", "hardware.imu"),                     # sensor: which way the robot faces
    ("range_sensor", "hardware.range_sensor"),   # sensor: how far the nearest things are
    ("battery", "hardware.battery"),             # sensor + simulated physics: battery level, charging
    ("camera", "hardware.camera"),               # sensor: images
    # perception: images -> tag sightings
    ("perception", "perception"),
    # tier 2: skills (goal in, twist / gripper commands out)
    ("skills", "skills"),
    # tier 3: the planner (behaviour tree), last: it needs everything below it
    ("planner", "planner"),
]


def broker_running(host="localhost", port=MQTT_PORT):
    with socket.socket() as s:
        s.settimeout(0.5)
        return s.connect_ex((host, port)) == 0


def stop_like_ctrl_c(signum, frame):
    raise KeyboardInterrupt


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--no-start", action="store_true", help="don't start the simulation, wait for play")
    args = ap.parse_args()
    signal.signal(signal.SIGTERM, stop_like_ctrl_c)   # `kill` stops everything too

    procs = {}
    if broker_running():
        print(f"run: using the MQTT broker already running on localhost:{MQTT_PORT}")
    else:
        exe = shutil.which("mosquitto") or "/opt/homebrew/sbin/mosquitto"
        procs["broker"] = subprocess.Popen([exe, "-c", os.path.join(ROOT, "broker", "mosquitto.conf")])
        for _ in range(50):
            if broker_running():
                break
            time.sleep(0.1)
        print("run: started mosquitto")

    env = dict(os.environ, PYTHONUNBUFFERED="1")
    for name, module in PROCESSES:
        extra = ["--no-start"] if args.no_start and name == "sim_console" else []
        procs[name] = subprocess.Popen([sys.executable, "-m", module, *extra], cwd=ROOT, env=env)
        time.sleep(0.5)             # give each one time to connect before its consumers start
    print("run: started " + ", ".join(procs) + " (Ctrl-C stops all)")

    try:
        while True:
            for name, p in list(procs.items()):
                if p.poll() is not None:
                    print(f"run: {name} exited with code {p.returncode}; the others keep running")
                    del procs[name]
            time.sleep(0.5)
    except KeyboardInterrupt:
        pass
    finally:
        for name, p in reversed(list(procs.items())):
            p.terminate()
        for p in procs.values():
            try:
                p.wait(timeout=5)
            except subprocess.TimeoutExpired:
                p.kill()


if __name__ == "__main__":
    main()
