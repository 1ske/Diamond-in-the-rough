"""Draws the sequence diagrams of docs/message_flow.md into docs/images/seq_*.svg.

    .venv/bin/python docs/images/make_sequences.py

The pictures are not drawn by hand, so they can't drift from the code:
  * topic names come from common/topics.py;
  * the worked example (tag 2 seen 87 px tall, 64 px right of centre) is pushed through the real
    code: perception's formula with its TAG_SIZE, skills.ApproachTag, hardware.base.wheel_speeds,
    hardware.cargo_sensor.classify, with the Pioneer profile.
Re-run it after changing a topic, a profile number or the steering law.
"""
import math
import pathlib
import sys
from xml.sax.saxutils import escape

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from common import profile, topics                                   # noqa: E402
from hardware.base import wheel_speeds                               # noqa: E402
from hardware.cargo_sensor import classify                           # noqa: E402
from perception.__main__ import TAG_SIZE                             # noqa: E402
from planner.mission import STOP_AT_BUCKET, SKILL_ANSWER_TIMEOUT     # noqa: E402
from skills.skills import ApproachTag, View                          # noqa: E402

OUT = pathlib.Path(__file__).resolve().parent

# ----------------------------------------------------------------------------- the worked example
P = profile.load("pioneer_p3dx")
SK, BASE, CAM = P["skills"], P["base"], P["camera"]
W_PX, H_PX = CAM["resolution"]
F_PX = (max(W_PX, H_PX) / 2) / math.tan(CAM["fov"] / 2)              # as in perception.detect()
TAG, CX, TAG_PX = 2, 384, 87                                          # tag 2 = the RED bucket
X_ERR = round((CX - W_PX / 2) / (W_PX / 2), 3)
DIST = round(F_PX * TAG_SIZE / TAG_PX, 2)
_out = ApproachTag(SK, tag=TAG, stop_at=STOP_AT_BUCKET)
_out.start(0.0)
V, W = _out.step(View(now=0.0, tags={TAG: {"t": 0.0, "x_err": X_ERR, "distance": DIST}}, cargo=None)).twist
V, W = round(V, 2), round(W, 2)
LEFT, RIGHT = (round(s, 2) for s in wheel_speeds(V, W, BASE))
GEM_RGB = (0.95, 0.05, 0.10)                                          # world/config.py GEM_COLORS["Red"]
STONE = classify(GEM_RGB)

# ----------------------------------------------------------------------------- style
LANE_W, MARGIN, HEAD_Y, HEAD_H = 182, 28, 26, 64
INK, MUTED, FADED, NAVY, MONO_INK = "#1f2937", "#4b5563", "#94a3b8", "#2d4a6e", "#1d4e89"
SANS = "Helvetica, Arial, sans-serif"
MONO = "Menlo, Consolas, monospace"
KINDS = {          # fill, stroke, legend
    "sim":      ("#fdf1e7", "#c0582a", "the simulator"),
    "tier1":    ("#e9f5ec", "#3d8b4f", "tier 1 · hardware/"),
    "broker":   ("#fef7e0", "#d99a1e", "MQTT broker"),
    "perc":     ("#f1ecfa", "#7a5cc0", "perception/"),
    "tier2":    ("#e7f0fb", "#3a6fb5", "tier 2 · skills/"),
    "tier3":    ("#fbe9ef", "#b5476b", "tier 3 · planner/"),
}
LANES = {          # key: (kind, title, line 2, line 3)
    "sim":     ("sim", "CoppeliaSim", "the simulator", "one step = 50 ms"),
    "camera":  ("tier1", "camera.py", "tier 1 · sensor", f"≤ {CAM['rate_hz']} images/s"),
    "cargo":   ("tier1", "cargo_sensor.py", "tier 1 · sensor", f"looks {P['cargo_sensor']['rate_hz']}×/s"),
    "base":    ("tier1", "base.py", "tier 1 · actuator", f"{BASE['rate_hz']}×/s, watchdog {BASE['watchdog']} s"),
    "gripper": ("tier1", "gripper.py", "tier 1 · actuator", "on command"),
    "console": ("tier1", "sim_console.py", "tier 1 · simulator only", "on each log line"),
    "mq":      ("broker", "Mosquitto", "MQTT broker", "routes by topic"),
    "perc":    ("perc", "perception/", "tags from images", "once per image"),
    "skills":  ("tier2", "skills/", "tier 2 · skills", "20×/s"),
    "planner": ("tier3", "planner/", "tier 3 · planner", "10×/s"),
}


def text_w(s, size, mono=False):
    return len(s) * size * (0.61 if mono else 0.56)


def t(x, y, s, size=13, fill=INK, anchor="middle", weight="normal", mono=False, halo=True):
    h = ' stroke="#ffffff" stroke-width="5" stroke-linejoin="round" paint-order="stroke"' if halo else ""
    return (f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" fill="{fill}" text-anchor="{anchor}" '
            f'font-weight="{weight}" font-family="{MONO if mono else SANS}"{h}>{escape(s)}</text>')


# ----------------------------------------------------------------------------- steps
def msg(src, dst, label, payload=None, reply=False, faded=False):
    return ("msg", src, dst, label, payload, reply, faded)


def note(lane, *lines, mono=True):
    return ("note", lane, lines, mono)


def divider(text):
    return ("divider", text)


def kill(lane, text):
    return ("kill", lane, text)


def draw(name, lanes, steps, caption):
    width = MARGIN * 2 + LANE_W * len(lanes)
    x = {k: MARGIN + LANE_W * (i + 0.5) for i, k in enumerate(lanes)}
    body, y = [], HEAD_Y + HEAD_H + 30
    killed = {}

    def clamp(cx, w):
        return min(max(cx, MARGIN + w / 2), width - MARGIN - w / 2)

    for step in steps:
        kind = step[0]
        if kind == "msg":
            _, a, b, label, payload, reply, faded = step
            colour = FADED if faded else NAVY
            lines = [(label, 13, False, INK if not faded else FADED)]
            if payload:
                lines.append((payload, 12, True, MONO_INK if not faded else FADED))
            widest = max(text_w(s, sz, m) for s, sz, m, _ in lines)
            cx = clamp((x[a] + x[b]) / 2, widest)
            for i, (s, sz, m, fill) in enumerate(lines):
                tw = text_w(s, sz, m)                     # a white card, so lifelines don't cross the text
                body.append(f'<rect x="{cx - tw / 2 - 4:.1f}" y="{y + 13 + 16 * i - sz + 1}" width="{tw + 8:.1f}" '
                            f'height="{sz + 5}" fill="#ffffff"/>')
                body.append(t(cx, y + 13 + 16 * i, s, sz, fill, mono=m))
            ya = y + 16 * len(lines) + 8
            d = 1 if x[b] > x[a] else -1
            x1, x2 = x[a] + 3 * d, x[b] - 4 * d
            dash = ' stroke-dasharray="6 4"' if reply else ""
            body.append(f'<line x1="{x1:.1f}" y1="{ya}" x2="{x2 - 9 * d:.1f}" y2="{ya}" stroke="{colour}" '
                        f'stroke-width="2"{dash}/>')
            body.append(f'<path d="M{x2:.1f},{ya} l{-11 * d},-6 l0,12 z" fill="{colour}"/>')
            y = ya + 16
        elif kind == "note":
            _, lane, lines, mono = step
            size = 12
            w = max(text_w(s, size, mono) for s in lines) + 20
            h = 18 * len(lines) + 10
            cx = clamp(x[lane], w)
            body.append(f'<rect x="{cx - w / 2:.1f}" y="{y}" width="{w:.1f}" height="{h}" rx="6" '
                        f'fill="#f3f4f6" stroke="#d1d5db"/>')
            for i, s in enumerate(lines):
                body.append(t(cx - w / 2 + 10, y + 18 + 18 * i, s, size, MUTED if i else INK,
                              anchor="start", mono=mono, halo=False))
            y += h + 14
        elif kind == "divider":
            _, s = step
            body.append(f'<line x1="{MARGIN}" y1="{y + 12}" x2="{width - MARGIN}" y2="{y + 12}" '
                        f'stroke="{FADED}" stroke-dasharray="2 5"/>')
            tw = text_w(s, 13) + 16
            body.append(f'<rect x="{width / 2 - tw / 2:.1f}" y="{y + 2}" width="{tw:.1f}" height="20" fill="#ffffff"/>')
            body.append(t(width / 2, y + 16, s, 13, MUTED, weight="bold"))
            y += 36
        elif kind == "kill":
            _, lane, s = step
            cx, r = x[lane], 9
            body.append(f'<path d="M{cx - r},{y + 4 - r + 9} l{2 * r},{2 * r} m0,{-2 * r} l{-2 * r},{2 * r}" '
                        f'stroke="#c0392b" stroke-width="3.5" stroke-linecap="round"/>')
            body.append(t(cx - 16, y + 18, s, 13, "#c0392b", anchor="end", weight="bold"))
            killed[lane] = y + 4
            y += 34

    bottom = y + 6
    out = []
    for k in lanes:                                                        # lifelines, then heads
        out.append(f'<line x1="{x[k]:.1f}" y1="{HEAD_Y + HEAD_H}" x2="{x[k]:.1f}" y2="{killed.get(k, bottom)}" '
                   f'stroke="#9ca3af" stroke-width="1.5" stroke-dasharray="5 5"/>')
    for k in lanes:
        kind, title, l2, l3 = LANES[k]
        fill, stroke, _ = KINDS[kind]
        bw = LANE_W - 22
        out.append(f'<rect x="{x[k] - bw / 2:.1f}" y="{HEAD_Y}" width="{bw}" height="{HEAD_H}" rx="9" '
                   f'fill="{fill}" stroke="{stroke}" stroke-width="2"/>')
        out.append(t(x[k], HEAD_Y + 22, title, 15, INK, weight="bold", halo=False))
        out.append(t(x[k], HEAD_Y + 40, l2, 11.5, MUTED, halo=False))
        out.append(t(x[k], HEAD_Y + 55, l3, 11.5, MUTED, halo=False))
    out += body

    y = bottom + 20                                                        # caption
    words, line, cap_lines = caption.split(), "", []
    max_chars = int((width - 2 * MARGIN - 40) / (14 * 0.53))
    for wd in words:
        if len(line) + len(wd) + 1 > max_chars:
            cap_lines.append(line)
            line = wd
        else:
            line = f"{line} {wd}".strip()
    cap_lines.append(line)
    for s in cap_lines:
        out.append(t(width / 2, y, s, 14, MUTED, halo=False))
        y += 21

    y += 8                                                                 # legend: the tiers by colour
    used = []
    for k in lanes:
        if LANES[k][0] not in used:
            used.append(LANES[k][0])
    items = [(KINDS[kd][0], KINDS[kd][1], KINDS[kd][2]) for kd in used]
    total = sum(26 + text_w(s, 12) + 22 for _, _, s in items)
    lx = width / 2 - total / 2
    for fill, stroke, s in items:
        out.append(f'<rect x="{lx:.1f}" y="{y - 11}" width="18" height="14" rx="3" fill="{fill}" stroke="{stroke}" stroke-width="1.5"/>')
        out.append(t(lx + 24, y, s, 12, MUTED, anchor="start", halo=False))
        lx += 26 + text_w(s, 12) + 22
    height = y + 24

    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" width="{width}" '
           f'height="{height}" font-family="{SANS}">\n'
           f'<!-- generated by docs/images/make_sequences.py: edit that, not this -->\n'
           f'<rect x="1" y="1" width="{width - 2}" height="{height - 2}" rx="14" fill="#ffffff" stroke="#dfe3e8" stroke-width="1.5"/>\n'
           + "\n".join(out) + "\n</svg>\n")
    (OUT / f"{name}.svg").write_text(svg)
    print(f"wrote docs/images/{name}.svg ({width}×{height})")


# ----------------------------------------------------------------------------- 1 · steering
def steering():
    draw("seq_steering", ["sim", "camera", "base", "mq", "perc", "skills", "planner"], [
        msg("camera", "sim", "getSimulationTime()"),
        msg("sim", "camera", "12.35 s: a new step, so a new image", reply=True),
        msg("camera", "sim", "getVisionSensorImg(camera)"),
        msg("sim", "camera", f"{W_PX} × {H_PX} RGB pixels", reply=True),
        note("camera", "flip, cv2.imencode('.jpg')", f"quality {CAM['jpeg_quality']}, ~2 ms"),
        msg("camera", "mq", f"publish {topics.CAMERA}",
            f"JPEG + {{width: {W_PX}, height: {H_PX}, fov: {CAM['fov']}}}"),
        msg("mq", "perc", "deliver → on_image()", "keeps only the newest image"),
        note("perc", f"detect(): tag {TAG} found, centre {CX} px, {TAG_PX} px tall",
             f"x_err    = ({CX} − {W_PX // 2}) ÷ {W_PX // 2} = {X_ERR:+.2f}",
             f"distance = {F_PX:.0f} × {TAG_SIZE:.2f} m ÷ {TAG_PX} px = {DIST:.2f} m"),
        msg("perc", "mq", f"publish {topics.TAGS}",
            f"{{tags: [{{id: {TAG}, x_err: {X_ERR}, distance: {DIST}}}]}}"),
        msg("mq", "skills", "deliver → on_tags()", "stored with its arrival time"),
        msg("mq", "planner", "deliver → on_tags()", "same sighting, read on its next tick", faded=True),
        note("skills", f"next tick (≤ 50 ms later): ApproachTag.step(), goal: tag {TAG}, stop_at {STOP_AT_BUCKET}",
             f"w = −{SK['turn_gain']} × {X_ERR:.2f} = {W:+.2f} rad/s          (tag right of centre: turn right)",
             f"v = min({SK['slow_down']} × ({DIST:.2f} − {STOP_AT_BUCKET}), {SK['max_speed']})"
             f" × (1 − {X_ERR:.2f} ÷ {SK['turn_first']}) = {V:.2f} m/s"),
        msg("skills", "mq", f"publish {topics.TWIST}", f"{{v: {V}, w: {W}}}"),
        msg("mq", "base", "deliver → on_twist()", "kept as the newest twist"),
        note("base", f"next loop (≤ 20 ms later): wheel_speeds(v, w)",
             f"left  = ({V} + {abs(W)} × {BASE['wheel_base']} ÷ 2) ÷ {BASE['wheel_radius']} = {LEFT} rad/s",
             f"right = ({V} − {abs(W)} × {BASE['wheel_base']} ÷ 2) ÷ {BASE['wheel_radius']} = {RIGHT} rad/s"),
        msg("base", "sim", "setJointTargetVelocity() × 2", f"left {LEFT}, right {RIGHT}"),
        note("sim", "next step: the robot drives on", "and curves right, toward the tag", mono=False),
    ], "The fast loop: one camera image becomes two wheel speeds. It runs tier 1 → perception → "
       "tier 2 → tier 1 and crosses the broker three times. Each process waits for its own next tick, "
       "so the delay is a few of those waits added up, not the slowest process. The planner gets the "
       "same sighting but is not in this loop: it only decides which tag to approach (next diagram), "
       "so its slower pace doesn't make the steering slower.")


# ----------------------------------------------------------------------------- 2 · deciding
def deciding():
    draw("seq_deciding", ["perc", "cargo", "mq", "skills", "planner"], [
        msg("perc", "mq", f"publish {topics.TAGS}", f"{{tags: [{{id: {TAG}, x_err: {X_ERR}, distance: {DIST}}}]}}"),
        msg("mq", "planner", "deliver → on_tags()"),
        msg("cargo", "mq", f"publish {topics.CARGO}  (retained)", f'{{stone: "{STONE}"}}'),
        msg("mq", "planner", "deliver → on_cargo()"),
        note("planner", "tick (every 100 ms): p = Percepts.snapshot(…)",
             "read-only: tags, cargo, newest skill status"),
        note("planner", "tree.tick(p):",
             f"Carrying RED? ✓  At RED? (≤ {STOP_AT_BUCKET:.2f} m) ✗  See RED? ✓",
             "→ leaf 'Drive to RED' starts: goal_id 17"),
        msg("planner", "mq", f"publish {topics.SKILL_GOAL}",
            f'{{goal_id: 17, skill: "approach_tag", params: {{tag: {TAG}, stop_at: {STOP_AT_BUCKET}}}}}'),
        msg("mq", "skills", "deliver → on_goal()"),
        note("skills", "Executor.tick(): new goal_id → start ApproachTag",
             f"log: goal 17: approach_tag(tag={TAG}, stop_at={STOP_AT_BUCKET})"),
        msg("skills", "mq", f"publish {topics.SKILL_STATUS}  (+ a twist: diagram 1)",
            '{goal_id: 17, status: "RUNNING"}'),
        msg("mq", "planner", "deliver → on_status()"),
        note("planner", "next tick: 'Drive to RED' is RUNNING",
             "→ send goal 17 again (every tick: the lease)"),
        msg("planner", "mq", f"publish {topics.SKILL_GOAL}", "{goal_id: 17, …}  same goal"),
        msg("mq", "skills", "deliver → on_goal()", "same goal_id: carry on"),
        divider("… a few seconds of steering: diagram 1, 20 times a second …"),
        note("skills", f"ApproachTag.step(): 0.79 m ≤ {STOP_AT_BUCKET} → SUCCESS",
             "latched: holds still until a new goal comes"),
        msg("skills", "mq", f"publish {topics.SKILL_STATUS}",
            f'{{goal_id: 17, status: "SUCCESS", text: "0.79 m from tag {TAG}"}}'),
        msg("mq", "planner", "deliver → on_status()"),
        note("planner", "tick: 'Drive to RED' → SUCCESS, At RED? ✓",
             "→ next leaf 'Unload the RED stone': goal_id 18"),
        msg("planner", "mq", f"publish {topics.SKILL_GOAL}", '{goal_id: 18, skill: "unload", params: {}}'),
        msg("mq", "skills", "deliver → on_goal()", "new goal_id: stop approach_tag, start unload"),
    ], "The slow loop: the planner reads a frozen snapshot of the percepts, picks one goal, and says "
       "what to do, never how fast. It re-sends the goal every tick, so the skills know it is still "
       "alive. Every status carries its goal_id, so a late report about an old goal can't be mistaken "
       "for the current one.")


# ----------------------------------------------------------------------------- 3 · loading
def loading():
    draw("seq_loading", ["sim", "gripper", "cargo", "mq", "skills", "planner"], [
        note("planner", "tick: At ROCKS? ✓", "→ leaf 'Load a stone': goal_id 9"),
        msg("planner", "mq", f"publish {topics.SKILL_GOAL}", '{goal_id: 9, skill: "load", params: {}}'),
        msg("mq", "skills", "deliver → on_goal()"),
        note("skills", "Load.step(): ask the gripper once,", "then hold still and watch the cargo sensor"),
        msg("skills", "mq", f"publish {topics.GRIPPER_CMD}  (QoS 1)", '{action: "load"}'),
        msg("mq", "gripper", "deliver → command queue"),
        note("gripper", f"Gripper.load(): pile within reach ({P['gripper']['reach']} m)? ✓",
             "pick a random Gem_* from the pile"),
        msg("gripper", "sim", "setObjectPosition(stone, carry_position)", "setObjectParent(stone, robot)"),
        note("gripper", "answers nobody: no topic back,", "only a log line: 'loaded a RED stone'"),
        divider(f"Sensing is a separate path: the cargo sensor looks again ({P['cargo_sensor']['rate_hz']}× a second)"),
        msg("cargo", "sim", "getObjectsInTree(robot)"),
        msg("sim", "cargo", "a child shape named Gem_Red_2", reply=True),
        msg("cargo", "sim", "getShapeColor(stone)"),
        msg("sim", "cargo", f"{GEM_RGB}", reply=True),
        note("cargo", f"classify(): strongest channel → \"{STONE}\""),
        msg("cargo", "mq", f"publish {topics.CARGO}  (retained)", f'{{stone: "{STONE}"}}'),
        msg("mq", "skills", "deliver → on_cargo()"),
        msg("mq", "planner", "deliver → on_cargo()"),
        note("skills", f"Load.step(): sensor says {STONE} ✓ and ≥ {SK['handover_time']} s passed",
             "→ SUCCESS"),
        msg("skills", "mq", f"publish {topics.SKILL_STATUS}",
            f'{{goal_id: 9, status: "SUCCESS", text: "cargo sensor: {STONE}"}}'),
        msg("mq", "planner", "deliver → on_status()"),
        note("planner", "tick: 'Load a stone' → SUCCESS", "Deliver RED: Carrying RED? ✓ → GoTo RED"),
    ], "Acting and sensing take different paths. The command goes down: planner → skills → gripper → "
       "simulator. The belief comes back up through a sensor that looks at the robot, never from the "
       "gripper's memory. If the grab had failed, the sensor would keep saying nothing and the skill "
       f"would report FAILURE after {SK['handover_timeout']} s.")


# ----------------------------------------------------------------------------- 4 · safety
def safety():
    draw("seq_safety", ["sim", "base", "mq", "skills", "planner"], [
        divider("A · the planner crashes"),
        msg("planner", "mq", f"publish {topics.SKILL_GOAL}", "{goal_id: 17, …}  every 100 ms"),
        msg("mq", "skills", "deliver → on_goal()"),
        msg("skills", "mq", f"publish {topics.TWIST}", f"{{v: {V}, w: {W}}}  every 50 ms"),
        msg("mq", "base", "deliver → on_twist()"),
        kill("planner", "planner killed"),
        note("skills", "Executor.tick(): no goal for 0.5 s → the lease ran out",
             "log: goal 17: no goal for 0.5 s, stopping and waiting"),
        msg("skills", "mq", f"publish {topics.TWIST}", "{v: 0, w: 0}  once, then silence"),
        msg("mq", "base", "deliver → on_twist()"),
        msg("base", "sim", "setJointTargetVelocity(0) × 2", "stopped ~0.5 s after the crash"),
        note("base", f"{BASE['watchdog']} s later, still no twist: the watchdog takes over",
             f"log: watchdog: no twist for {BASE['watchdog']} s, wheels stopped"),
    ], "A · If the planner dies, the skills notice that the goal stopped coming (the lease), stop the "
       "robot once, and go quiet. Then the base's watchdog keeps the wheels stopped.")
    draw("seq_safety_b", ["sim", "base", "mq", "skills", "planner"], [
        divider("B · the skills process crashes"),
        msg("planner", "mq", f"publish {topics.SKILL_GOAL}", "{goal_id: 17, …}  every 100 ms"),
        msg("mq", "skills", "deliver → on_goal()"),
        msg("skills", "mq", f"publish {topics.TWIST}", f"{{v: {V}, w: {W}}}  every 50 ms"),
        msg("mq", "base", "deliver → on_twist()"),
        kill("skills", "skills killed"),
        note("base", f"no twist for {BASE['watchdog']} s → watchdog: wheels to (0, 0)",
             f"log: watchdog: no twist for {BASE['watchdog']} s, wheels stopped"),
        msg("base", "sim", "setJointTargetVelocity(0) × 2", f"stopped {BASE['watchdog']} s after the crash"),
        note("planner", f"no status for goal 17 for {SKILL_ANSWER_TIMEOUT:.0f} s → 'Drive to RED' FAILURE",
             f"'Search for RED' (goal 18): no answer for {SKILL_ANSWER_TIMEOUT:.0f} s → FAILURE",
             "→ log: mission FAILED …; standing still"),
        msg("planner", "mq", f"publish {topics.SKILL_GOAL}  (every tick from now on)",
            '{goal_id: 0, skill: "stand_still", params: {}}'),
    ], "B · If the skills die, the base stops by itself: it doesn't need to know who was driving. The "
       "planner notices separately because no status comes back, fails the mission, and from then on "
       "asks only to stand still, so a restarted skills process won't drive off.")


# ----------------------------------------------------------------------------- 5 · logging
def logging():
    draw("seq_logging", ["sim", "console", "mq", "skills", "planner"], [
        note("planner", "a node changes status → on_change()"),
        msg("planner", "mq", f"publish {topics.LOG.format('planner')}  (QoS 1)",
            "{text: \"… › Drive to RED: RUNNING → SUCCESS\"}"),
        msg("skills", "mq", f"publish {topics.LOG.format('skills')}  (QoS 1)",
            f"{{text: \"goal 17: approach_tag SUCCESS (0.79 m from tag {TAG})\"}}"),
        msg("mq", "console", f"deliver both (subscribed to {topics.LOG_ALL})"),
        msg("console", "sim", "sim.addLog(…) × 2", "[skills] goal 17: approach_tag SUCCESS …"),
        note("sim", "both lines appear in", "CoppeliaSim's log window", mono=False),
    ], "Every process logs the same way, with bus.log(text) on log/<process>. Only the console, a tier 1 "
       "process, writes them into the simulator. On a real robot there is no simulator window: "
       "read the same lines with  mosquitto_sub -t 'log/#'.")


if __name__ == "__main__":
    steering()
    deciding()
    loading()
    safety()
    logging()
