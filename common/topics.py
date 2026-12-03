"""Every MQTT topic in one place: this is the contract between the processes.

A process only knows the topics it uses, never the other processes. Every message goes between
neighbouring tiers: commands go down one tier, readings come up one tier. No tier skips another:

    tier 3  planner      hears only tier 2 (skills/state, skills/status), sends skill goals
    tier 2  skills       reads the sensors + perception + goals, sends twist / gripper commands,
                         its status, and a summary of what the robot senses (skills/state)
    tier 1  hardware     sensor drivers publish, actuator drivers obey

    topic                 from           to                    data
    robot/camera/rgb      camera         perception            JPEG image + {width, height, fov}
    perception/tags       perception     skills                {tags: [{id, x_err, bearing, distance}], image_seq}
    robot/sensors/cargo   cargo_sensor   skills                {stone: "red" | "green" | "blue" | null} (retained)
    robot/sensors/range   range_sensor   skills                {angles: [rad, + = left], ranges: [m | null], max_range}
    robot/sensors/imu     imu            skills                {yaw: rad since the simulation started, + = left}
    robot/sensors/battery battery        skills, base          {level: 0..1, charging: bool} (retained)
    skills/goal           planner        skills                {goal_id, skill, params}; re-sent every tick (a lease)
    skills/status         skills         planner               {goal_id, skill, status: RUNNING | SUCCESS | FAILURE, text}
    skills/state          skills         planner               {tags: {id: {age, x_err, distance}}, cargo, battery}; every tick
    robot/cmd/twist       skills         base                  {v: m/s forward, w: rad/s, + = left turn}
    robot/cmd/gripper     skills         gripper               {action: "load" | "unload"}
    log/<process>         anyone         sim_console           {text}; shown in CoppeliaSim's log window

Swap the simulator for a real robot and only tier 1 (hardware/) changes: see docs/porting.md.
"""
CAMERA = "robot/camera/rgb"
TAGS = "perception/tags"
CARGO = "robot/sensors/cargo"
RANGE = "robot/sensors/range"
IMU = "robot/sensors/imu"
BATTERY = "robot/sensors/battery"
SKILL_GOAL = "skills/goal"
SKILL_STATUS = "skills/status"
SKILL_STATE = "skills/state"
TWIST = "robot/cmd/twist"
GRIPPER_CMD = "robot/cmd/gripper"
LOG = "log/{}"            # LOG.format(process)
LOG_ALL = "log/#"

# Part of the tags contract: a sighting counts as current for this long after it arrives.
# Camera frames can be 0.2-0.5 s apart when the computer is busy. The skills ("tag lost?") and
# the planner ("See X?", from skills/state) must use the same window, or they would disagree.
TAG_FRESH_S = 1.0
# A tag out of view for less than this is still driven to, by where it was last seen (the skills'
# tag memory). The planner's "Seen X?" and the skills' approach_tag must agree on it, like TAG_FRESH_S.
TAG_MEMORY_S = 10.0
# The same for the range sensors: a sweep older than this says nothing about what is near now.
# (As long as a tag's: on a busy computer a sweep can come a second late, like a camera image.)
RANGE_FRESH_S = 1.0
