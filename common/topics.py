"""Every MQTT topic in one place: this is the contract between the processes.

A process only knows the topics it uses, never the other processes. Swap the simulator for a
real robot and only the bridge changes.

    topic                 from         to                    data
    robot/camera/rgb      bridge       perception            JPEG image + {width, height, fov}
    robot/cmd/twist       behavior     bridge                {v: m/s forward, w: rad/s left turn}
    agent/tags            perception   behavior              {tags: [{id, x_err, distance}]}
    robot/cmd/cargo       behavior     bridge                {action: "load" | "unload"}
    robot/sensors/cargo   bridge       behavior              {stone: "red" | "green" | "blue" | null} (retained)
    log/<service>         anyone       bridge                {text}; the bridge shows it in CoppeliaSim
"""
CAMERA = "robot/camera/rgb"
TWIST = "robot/cmd/twist"
TAGS = "agent/tags"
CARGO_CMD = "robot/cmd/cargo"
CARGO = "robot/sensors/cargo"
LOG = "log/{}"            # LOG.format(service)
LOG_ALL = "log/#"
