"""Skills process (tier 2): goal in, commands and status out, 20 times per second.

    python -m skills

    subscribes  skills/goal          {goal_id, skill, params}  from the planner, every tick (a lease)
                agent/tags           tag sightings, for approach_tag
                robot/sensors/cargo  what the robot carries, for load / unload
    publishes   skills/status        {goal_id, skill, status, text}, every tick while a goal is live
                robot/cmd/twist      {v, w}, every tick while a goal is live
                robot/cmd/gripper    {action}, once per load / unload

It is the only process that sends twist and gripper commands. The planner says *what* to do
("approach tag 1, stop at 1.25 m"); this process works out *how* (v, w) and reports back.
Try it without the planner, by sending goals by hand (they must keep coming, it's a lease):

    mosquitto_pub -t skills/goal --repeat 300 --repeat-delay 0.1 \\
      -m '{"src": "me", "data": {"goal_id": 1, "skill": "approach_tag", "params": {"tag": 1, "stop_at": 1.25}}}'
"""
import threading
import time

from common import profile, topics
from common.bus import Bus

from .skills import Executor, View

TICK_HZ = 20


def main():
    limits = profile.load()["skills"]
    executor = Executor(limits)
    lock = threading.Lock()
    seen, inbox = {}, {"cargo": None, "goal": None, "t_goal": 0.0}   # the MQTT thread writes

    def on_tags(topic, env, blob):
        now = time.time()
        with lock:
            for t in env["data"]["tags"]:
                seen[t["id"]] = {"t": now, "x_err": t["x_err"], "distance": t["distance"]}

    def on_cargo(topic, env, blob):
        with lock:
            inbox["cargo"] = env["data"]["stone"]

    def on_goal(topic, env, blob):
        with lock:
            inbox["goal"], inbox["t_goal"] = env["data"], time.time()

    bus = Bus("skills")
    bus.subscribe(topics.TAGS, on_tags)
    bus.subscribe(topics.CARGO, on_cargo)
    bus.subscribe(topics.SKILL_GOAL, on_goal)
    bus.start()
    bus.log(f"ready: {', '.join(['approach_tag', 'search_turn', 'stand_still', 'load', 'unload'])}; "
            f"max {limits['max_speed']} m/s, {limits['max_turn']} rad/s")

    period = 1.0 / TICK_HZ
    while True:
        t0 = time.time()
        with lock:
            view = View(now=t0, tags={k: dict(v) for k, v in seen.items()}, cargo=inbox["cargo"])
            goal, t_goal = inbox["goal"], inbox["t_goal"]
        status, twist, gripper, log = executor.tick(view, goal, t_goal)
        for line in log:
            bus.log(line)
        if gripper:
            bus.publish(topics.GRIPPER_CMD, {"action": gripper}, qos=1)
        if twist is not None:
            bus.publish(topics.TWIST, {"v": round(twist[0], 3), "w": round(twist[1], 3)})
        if status is not None:
            bus.publish(topics.SKILL_STATUS, status)
        time.sleep(max(0.0, period - (time.time() - t0)))


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
