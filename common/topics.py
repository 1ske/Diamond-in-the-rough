"""Every MQTT topic in one place: this is the contract between the processes.

A process only knows the topics it uses, never the other processes. Swap the simulator for a
real robot and only tier 1 (hardware/) changes.

    topic                 from           to                    data
    robot/camera/rgb      camera         perception            JPEG image + {width, height, fov}
    agent/tags            perception     skills, behavior      {tags: [{id, x_err, distance}], image_seq}
    robot/sensors/cargo   cargo_sensor   skills, behavior      {stone: "red" | "green" | "blue" | null} (retained)
    skills/goal           behavior       skills                {goal_id, skill, params}, re-sent every tick (a lease)
    skills/status         skills         behavior              {goal_id, skill, status: RUNNING | SUCCESS | FAILURE, text}
    robot/cmd/twist       skills         base                  {v: m/s forward, w: rad/s left turn}
    robot/cmd/gripper     skills         gripper               {action: "load" | "unload"}
    log/<service>         anyone         sim_console           {text}; shown in CoppeliaSim's log window
"""
CAMERA = "robot/camera/rgb"
TAGS = "agent/tags"
CARGO = "robot/sensors/cargo"
SKILL_GOAL = "skills/goal"
SKILL_STATUS = "skills/status"
TWIST = "robot/cmd/twist"
GRIPPER_CMD = "robot/cmd/gripper"
LOG = "log/{}"            # LOG.format(service)
LOG_ALL = "log/#"

# Part of the tags contract: a sighting counts as current for this long after it arrives.
# Camera frames can be 0.2-0.5 s apart when the computer is busy. The skills ("tag lost?") and
# the planner ("See X?") must use the same window, or they would disagree about what is visible.
TAG_FRESH_S = 1.0
