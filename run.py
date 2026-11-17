"""Start the whole robot software: broker (if needed), bridge, perception, behavior.

    python run.py                    CoppeliaSim must be open with world/diamond_world.ttt

Each part is its own process; they only talk through the MQTT broker (see common/topics.py).
Ctrl-C stops everything. If one process dies, the others keep running: try killing
behavior (the bridge's watchdog stops the wheels) and starting it again.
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
    ("bridge", "bridge"),
    ("perception", "agent.perception"),
    ("behavior", "agent.behavior"),
]


def broker_running(host="localhost", port=MQTT_PORT):
    with socket.socket() as s:
        s.settimeout(0.5)
        return s.connect_ex((host, port)) == 0


def stop_like_ctrl_c(signum, frame):
    raise KeyboardInterrupt


def main():
    argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter).parse_args()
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
        procs[name] = subprocess.Popen([sys.executable, "-m", module], cwd=ROOT, env=env)
        time.sleep(0.5)             # bridge first, so the camera is streaming when the others start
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
