"""Every MQTT topic in one place: this is the contract between the processes.

A process only knows the topics it uses, never the other processes. Swap the simulator for a
real robot and only tier 1 (hardware/) changes.

    topic                 from           to                    data
    robot/camera/rgb      camera         perception            JPEG image + {width, height, fov}
    agent/tags            perception     behavior              {tags: [{id, x_err, distance}], image_seq}
    robot/sensors/cargo   cargo_sensor   behavior              {stone: "red" | "green" | "blue" | null} (retained)
    robot/cmd/twist       behavior       base                  {v: m/s forward, w: rad/s left turn}
    robot/cmd/gripper     behavior       gripper               {action: "load" | "unload"}
    log/<service>         anyone         sim_console           {text}; shown in CoppeliaSim's log window
"""
CAMERA = "robot/camera/rgb"
TAGS = "agent/tags"
CARGO = "robot/sensors/cargo"
TWIST = "robot/cmd/twist"
GRIPPER_CMD = "robot/cmd/gripper"
LOG = "log/{}"            # LOG.format(service)
LOG_ALL = "log/#"
