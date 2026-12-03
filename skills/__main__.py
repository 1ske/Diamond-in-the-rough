"""Skills process (tier 2): goal in, commands and status out, 20 times per second.

    python -m skills

    subscribes  skills/goal            {goal_id, skill, params}  from the planner, every tick (a lease)
                perception/tags        tag sightings, for approach_tag and the tag memory
                robot/sensors/cargo    what the robot carries, for load / unload
                robot/sensors/range    the range sweep: approach_tag and search steer round obstacles
                robot/sensors/imu      the heading, for the tag memory (approach_tag, search)
                robot/sensors/battery  the battery, for charge
    publishes   skills/status        {goal_id, skill, status, text}, every tick while a goal is live
                skills/state         {tags, cargo, battery}: what the robot senses, for the planner, every tick
                robot/cmd/twist      {v, w}, every tick while a goal is live
                robot/cmd/gripper    {action}, once per load / unload

It is the only process that sends twist and gripper commands, and the planner's only source: the
planner reads no sensor itself, it gets skills/state. The planner says *what* to do ("approach tag 1,
stop at 1.25 m"); this process works out *how* (v, w) and reports back.
Try it without the planner, by sending goals by hand (they must keep coming, it's a lease):

    mosquitto_pub -t skills/goal --repeat 300 --repeat-delay 0.1 \\
      -m '{"src": "me", "data": {"goal_id": 1, "skill": "approach_tag", "params": {"tag": 1, "stop_at": 1.25}}}'
"""
import threading
import time

from common import profile, topics
from common.bus import Bus

from .skills import SKILLS, Executor, View, state

TICK_HZ = 20


def main():
    limits = profile.load()["skills"]
    executor = Executor(limits)
    lock = threading.Lock()
    seen = {}                                                      # the MQTT thread writes
    inbox = {"cargo": None, "goal": None, "t_goal": 0.0, "ranges": None, "battery": None, "yaw": None}

    def on_tags(topic, env, blob):
        now = time.time()
        with lock:
            for t in env["data"]["tags"]:
                seen[t["id"]] = {"t": now, "x_err": t["x_err"], "bearing": t.get("bearing", 0.0),
                                 "distance": t["distance"]}

    def on_range(topic, env, blob):
        with lock:
            inbox["ranges"] = dict(env["data"], t=time.time())

    def on_imu(topic, env, blob):
        with lock:
            inbox["yaw"] = env["data"]["yaw"]

    def on_battery(topic, env, blob):
        with lock:
            inbox["battery"] = env["data"]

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
    bus.subscribe(topics.RANGE, on_range)
    bus.subscribe(topics.IMU, on_imu)
    bus.subscribe(topics.BATTERY, on_battery)
    bus.start()
    bus.log(f"ready: {', '.join(SKILLS)}; "
            f"max {limits['max_speed']} m/s, {limits['max_turn']} rad/s")

    period = 1.0 / TICK_HZ
    while True:
        t0 = time.time()
        with lock:
            view = View(now=t0, tags={k: dict(v) for k, v in seen.items()}, cargo=inbox["cargo"],
                        ranges=inbox["ranges"], battery=inbox["battery"], yaw=inbox["yaw"])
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
        bus.publish(topics.SKILL_STATE, state(view))
        time.sleep(max(0.0, period - (time.time() - t0)))


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
