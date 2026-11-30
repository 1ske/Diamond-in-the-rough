"""Every MQTT topic in one place: this is the contract between the processes.

A process only knows the topics it uses, never the other processes. Sensing flows up the tiers,
commands flow down, and no tier skips the one below it to give a command:

    tier 3  planner      reads percepts + skill status, sends skill goals
    tier 2  skills       reads percepts + goals, sends twist / gripper commands + status
    tier 1  hardware     sensor drivers publish, actuator drivers obey

    topic                 from           to                    data
    robot/camera/rgb      camera         perception            JPEG image + {width, height, fov}
    perception/tags       perception     skills, planner       {tags: [{id, x_err, distance}], image_seq}
    robot/sensors/cargo   cargo_sensor   skills, planner       {stone: "red" | "green" | "blue" | null} (retained)
    skills/goal           planner        skills                {goal_id, skill, params}; re-sent every tick (a lease)
    skills/status         skills         planner               {goal_id, skill, status: RUNNING | SUCCESS | FAILURE, text}
    robot/cmd/twist       skills         base                  {v: m/s forward, w: rad/s, + = left turn}
    robot/cmd/gripper     skills         gripper               {action: "load" | "unload"}
    log/<process>         anyone         sim_console           {text}; shown in CoppeliaSim's log window

Swap the simulator for a real robot and only tier 1 (hardware/) changes: see docs/porting.md.
"""
CAMERA = "robot/camera/rgb"
TAGS = "perception/tags"
CARGO = "robot/sensors/cargo"
SKILL_GOAL = "skills/goal"
SKILL_STATUS = "skills/status"
TWIST = "robot/cmd/twist"
GRIPPER_CMD = "robot/cmd/gripper"
LOG = "log/{}"            # LOG.format(process)
LOG_ALL = "log/#"

# Part of the tags contract: a sighting counts as current for this long after it arrives.
# Camera frames can be 0.2-0.5 s apart when the computer is busy. The skills ("tag lost?") and
# the planner ("See X?") must use the same window, or they would disagree about what is visible.
TAG_FRESH_S = 1.0
