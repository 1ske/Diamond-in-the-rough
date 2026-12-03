"""Draws the sequence diagrams of docs/message_flow.md into docs/images/seq_*.svg.

    .venv/bin/python docs/images/make_sequences.py

Kept simple on purpose: one arrow per message, labelled in plain words, with its topic as a small
yellow tag. Topic names come from common/topics.py, the few numbers from the planner and the
Pioneer profile, so re-run it after changing those.
"""
import pathlib
import sys
from xml.sax.saxutils import escape

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from common import profile, topics                                   # noqa: E402
from planner.mission import (BATTERY_FULL, BATTERY_LOW, CHARGER_TAG,  # noqa: E402
                             SKILL_ANSWER_TIMEOUT, STOP_AT_BUCKET)

OUT = pathlib.Path(__file__).resolve().parent
P = profile.load("pioneer_p3dx")

# ----------------------------------------------------------------------------- style
MARGIN, LANE_W = 28, 196
INK, MUTED, FADED, NAVY = "#1f2937", "#4b5563", "#94a3b8", "#2d4a6e"
SANS, MONO = "Helvetica, Arial, sans-serif", "Menlo, Consolas, monospace"
KINDS = {          # fill, stroke, legend
    "sim":    ("#fdf1e7", "#c0582a", "the simulator"),
    "tier1":  ("#e9f5ec", "#3d8b4f", "tier 1 · hardware"),
    "perc":   ("#f1ecfa", "#7a5cc0", "perception"),
    "tier2":  ("#e7f0fb", "#3a6fb5", "tier 2 · skills"),
    "tier3":  ("#fbe9ef", "#b5476b", "tier 3 · planner"),
    "broker": ("#fef7e0", "#d99a1e", "a topic on the MQTT broker"),
}
SIM_CALL = KINDS["sim"][1]
LANES = {          # key: (kind, title, subtitle); left to right = bottom tier to top tier
    "sim":     ("sim", "CoppeliaSim", "the simulator"),
    "camera":  ("tier1", "camera", "sensor"),
    "range":   ("tier1", "range sensors", "sensor"),
    "imu":     ("tier1", "IMU", "sensor"),
    "cargo":   ("tier1", "cargo sensor", "sensor"),
    "battery": ("tier1", "battery", "sensor"),
    "gripper": ("tier1", "gripper", "actuator"),
    "base":    ("tier1", "base", "actuator: wheels"),
    "console": ("tier1", "sim_console", "log window"),
    "perc":    ("perc", "perception", "image → tags"),
    "skills":  ("tier2", "skills", "works out how"),
    "planner": ("tier3", "planner", "decides what"),
}
ORDER = list(LANES)


def text_w(s, size, mono=False):
    return len(s) * size * (0.61 if mono else 0.56)


def t(x, y, s, size=13, fill=INK, anchor="middle", weight="normal", mono=False):
    return (f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" fill="{fill}" text-anchor="{anchor}" '
            f'font-weight="{weight}" font-family="{MONO if mono else SANS}">{escape(s)}</text>')


def pill(out, cx, cy, s, size=11.5):
    """A topic on the broker: a small yellow tag."""
    w, h = text_w(s, size, True) + 14, size + 9
    out.append(f'<rect x="{cx - w / 2:.1f}" y="{cy - h / 2:.1f}" width="{w:.1f}" height="{h}" rx="{h / 2}" '
               f'fill="{KINDS["broker"][0]}" stroke="{KINDS["broker"][1]}" stroke-width="1.4"/>')
    out.append(t(cx, cy + size * 0.36, s, size, INK, mono=True))


def head(out, x, y, d, colour):
    """An arrowhead at (x, y), pointing in direction d = (dx, dy), each -1, 0 or 1."""
    dx, dy = d
    px, py = -dy, dx
    out.append(f'<path d="M{x},{y} l{-11 * dx + 6 * px},{-11 * dy + 6 * py} l{-12 * px},{-12 * py} z" fill="{colour}"/>')


def wrap_lines(text, max_chars):
    words, line, lines = text.split(), "", []
    for wd in words:
        if line and len(line) + len(wd) + 1 > max_chars:
            lines.append(line)
            line = wd
        else:
            line = f"{line} {wd}".strip()
    return lines + [line]


def footer(out, width, y, caption, legend):
    """A caption of a sentence or two, then a legend: [(kind, shape)] with shape "box", "pill" or "line"."""
    for s in wrap_lines(caption, int((width - 2 * MARGIN - 40) / (15 * 0.53))):
        out.append(t(width / 2, y, s, 15, MUTED))
        y += 23
    y += 10
    items = [(KINDS[k][0], KINDS[k][1], KINDS[k][2], shape) if k in KINDS else (None, SIM_CALL, k, shape)
             for k, shape in legend]
    rows, row = [], []
    for it in items:                                  # as many per row as fit
        if row and sum(30 + text_w(s, 12.5) + 24 for _, _, s, _ in row + [it]) > width - 2 * MARGIN:
            rows.append(row)
            row = []
        row.append(it)
    rows.append(row)
    for i, row in enumerate(rows):
        if i:
            y += 24
        y = legend_row(out, width, y, row)
    return y + 26


def legend_row(out, width, y, items):
    total = sum(30 + text_w(s, 12.5) + 24 for _, _, s, _ in items)
    lx = width / 2 - total / 2
    for fill, stroke, s, shape in items:
        if shape == "line":
            out.append(f'<line x1="{lx}" y1="{y - 4}" x2="{lx + 22}" y2="{y - 4}" stroke="{stroke}" stroke-width="2.2"/>')
        else:
            rx = 7 if shape == "pill" else 3
            out.append(f'<rect x="{lx:.1f}" y="{y - 11}" width="22" height="14" rx="{rx}" fill="{fill}" '
                       f'stroke="{stroke}" stroke-width="1.5"/>')
        out.append(t(lx + 30, y, s, 12.5, MUTED, anchor="start"))
        lx += 30 + text_w(s, 12.5) + 24
    return y


def save(name, width, height, out):
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" width="{width}" '
           f'height="{height}" font-family="{SANS}">\n'
           f'<!-- generated by docs/images/{pathlib.Path(sys.argv[0]).name}: edit that, not this -->\n'
           f'<rect x="1" y="1" width="{width - 2}" height="{height - 2}" rx="14" fill="#f8fafc" stroke="#dfe3e8" stroke-width="1.5"/>\n'
           + "\n".join(out) + "\n</svg>\n")
    (OUT / f"{name}.svg").write_text(svg)
    print(f"wrote docs/images/{name}.svg ({width}×{height})")


# ----------------------------------------------------------------------------- steps
def msg(src, dst, words, topic=None):
    """A message: plain words above the arrow, the topic as a tag on it. No topic: a call into the simulator."""
    return ("msg", src, dst, words, topic)


def note(lane, text):
    return ("note", lane, text)


def gap(text):
    return ("gap", text)


def kill(lane):
    return ("kill", lane)


def draw(name, lanes, steps, caption):
    lanes = sorted(lanes, key=ORDER.index)
    width = MARGIN * 2 + LANE_W * len(lanes)
    x = {k: MARGIN + LANE_W * (i + 0.5) for i, k in enumerate(lanes)}
    HEAD_Y, HEAD_H = 24, 58
    body, y, killed, sim_used = [], HEAD_Y + HEAD_H + 26, {}, False

    for step in steps:
        kind = step[0]
        if kind == "msg":
            _, a, b, words, topic = step
            colour = NAVY if topic else SIM_CALL
            sim_used |= topic is None
            cx = (x[a] + x[b]) / 2
            body.append(t(cx, y + 14, words, 14, INK))
            ya = y + 32
            d = 1 if x[b] > x[a] else -1
            body.append(f'<line x1="{x[a] + 3 * d:.1f}" y1="{ya}" x2="{x[b] - 13 * d:.1f}" y2="{ya}" '
                        f'stroke="{colour}" stroke-width="2.2"/>')
            head(body, x[b] - 3 * d, ya, (d, 0), colour)
            if topic:
                pill(body, cx, ya, topic)
            y = ya + 22
        elif kind == "note":
            _, lane, text = step
            w, h = text_w(text, 13) + 22, 30
            cx = min(max(x[lane], MARGIN + w / 2), width - MARGIN - w / 2)
            body.append(f'<rect x="{cx - w / 2:.1f}" y="{y}" width="{w:.1f}" height="{h}" rx="7" '
                        f'fill="#ffffff" stroke="#cbd5e1"/>')
            body.append(t(cx, y + 20, text, 13, MUTED))
            y += h + 16
        elif kind == "gap":
            _, text = step
            body.append(f'<line x1="{MARGIN}" y1="{y + 10}" x2="{width - MARGIN}" y2="{y + 10}" '
                        f'stroke="{FADED}" stroke-dasharray="2 5"/>')
            w = text_w(text, 13) + 18
            body.append(f'<rect x="{width / 2 - w / 2:.1f}" y="{y}" width="{w:.1f}" height="20" fill="#f8fafc"/>')
            body.append(t(width / 2, y + 14.5, text, 13, MUTED, weight="bold"))
            y += 34
        elif kind == "kill":
            _, lane = step
            cx, r = x[lane], 10
            body.append(f'<path d="M{cx - r},{y} l{2 * r},{2 * r} m0,{-2 * r} l{-2 * r},{2 * r}" '
                        f'stroke="#c0392b" stroke-width="4" stroke-linecap="round"/>')
            killed[lane] = y
            y += 34

    bottom = y + 4
    out = []
    for k in lanes:
        out.append(f'<line x1="{x[k]:.1f}" y1="{HEAD_Y + HEAD_H}" x2="{x[k]:.1f}" y2="{killed.get(k, bottom)}" '
                   f'stroke="#cbd5e1" stroke-width="1.5" stroke-dasharray="5 5"/>')
    for k in lanes:
        kind, title, sub = LANES[k]
        fill, stroke, _ = KINDS[kind]
        bw = LANE_W - 26
        out.append(f'<rect x="{x[k] - bw / 2:.1f}" y="{HEAD_Y}" width="{bw}" height="{HEAD_H}" rx="10" '
                   f'fill="{fill}" stroke="{stroke}" stroke-width="2"/>')
        out.append(t(x[k], HEAD_Y + 25, title, 16, INK, weight="bold"))
        out.append(t(x[k], HEAD_Y + 44, sub, 12, MUTED))
    out += body

    used = []
    for k in lanes:
        if LANES[k][0] not in used:
            used.append(LANES[k][0])
    legend = [(kd, "box") for kd in used if kd != "sim"] + [("broker", "pill")]
    if sim_used:
        legend.append(("call into the simulator", "line"))
    height = footer(out, width, bottom + 26, caption, legend)
    save(name, width, height, out)


# ----------------------------------------------------------------------------- the diagrams
def steering():
    draw("seq_steering", ["sim", "camera", "perc", "skills", "base"], [
        msg("camera", "sim", "take a picture"),
        msg("camera", "perc", "image", topics.CAMERA),
        note("perc", "tag 2: a bit to the right, 1.9 m away"),
        msg("perc", "skills", "tag 2: right, 1.9 m", topics.TAGS),
        note("skills", "turn right a little, keep going"),
        msg("skills", "base", "forward 0.22 m/s, turn right", topics.TWIST),
        note("base", "work out both wheel speeds"),
        msg("base", "sim", "set the wheel speeds"),
    ], "The fast loop, about 20 times a second: an image becomes wheel speeds. "
       "The planner is not in it.")


def deciding():
    draw("seq_deciding", ["perc", "cargo", "skills", "planner"], [
        msg("cargo", "skills", "carrying a red stone", topics.CARGO),
        msg("perc", "skills", "tag 2 in view, 1.9 m", topics.TAGS),
        msg("skills", "planner", "red stone, tag 2 at 1.9 m", topics.SKILL_STATE),
        note("planner", "carrying red → go to the RED bucket"),
        msg("planner", "skills", f"approach tag 2, stop at {STOP_AT_BUCKET} m", topics.SKILL_GOAL),
        msg("skills", "planner", "running", topics.SKILL_STATUS),
        msg("planner", "skills", "same goal again: I'm still here", topics.SKILL_GOAL),
        gap("… a few seconds of driving …"),
        msg("skills", "planner", "done: 0.79 m from tag 2", topics.SKILL_STATUS),
        msg("planner", "skills", "unload", topics.SKILL_GOAL),
    ], "The slow loop, 10 times a second. The planner hears only from the skills and answers with a goal: "
       "what to do, never how fast.")


def loading():
    draw("seq_loading", ["sim", "cargo", "gripper", "skills", "planner"], [
        msg("planner", "skills", "load a stone", topics.SKILL_GOAL),
        msg("skills", "gripper", "load", topics.GRIPPER_CMD),
        msg("gripper", "sim", "put a stone on the robot"),
        note("gripper", "answers nobody"),
        msg("cargo", "sim", "what is on the robot's back?"),
        msg("cargo", "skills", "a red stone", topics.CARGO),
        msg("skills", "planner", "done, carrying red", topics.SKILL_STATUS),
    ], "The command goes down to the gripper; the proof comes back up from a separate sensor. "
       "If the grab fails, the sensor never says \"red\" and the skill reports a failure.")


def safety():
    draw("seq_safety", ["sim", "base", "skills", "planner"], [
        msg("planner", "skills", "goal (every 0.1 s)", topics.SKILL_GOAL),
        msg("skills", "base", "drive (every 0.05 s)", topics.TWIST),
        kill("planner"),
        note("skills", "no goal for 0.5 s: stop"),
        msg("skills", "base", "stop", topics.TWIST),
        msg("base", "sim", "wheels to zero"),
    ], "A · The planner dies: the goals stop coming, so the skills stop the robot.")
    draw("seq_safety_b", ["sim", "base", "skills", "planner"], [
        msg("planner", "skills", "goal (every 0.1 s)", topics.SKILL_GOAL),
        msg("skills", "base", "drive (every 0.05 s)", topics.TWIST),
        kill("skills"),
        note("base", f"no drive command for {P['base']['watchdog']} s: stop"),
        msg("base", "sim", "wheels to zero"),
        note("planner", f"no answer for {SKILL_ANSWER_TIMEOUT:.0f} s: mission failed"),
    ], "B · The skills die: the base stops by itself, and the planner gives up because nobody answers.")


def logging():
    draw("seq_logging", ["sim", "console", "skills", "planner"], [
        msg("planner", "console", "Drive to RED: SUCCESS", topics.LOG.format("planner")),
        msg("skills", "console", "goal 17: approach_tag SUCCESS", topics.LOG.format("skills")),
        msg("console", "sim", "write both lines in the log window"),
    ], "Log lines travel like any other message. Only sim_console writes into the simulator.")


def obstacle():
    draw("seq_obstacle", ["range", "imu", "perc", "skills", "planner"], [
        msg("planner", "skills", "approach tag 2", topics.SKILL_GOAL),
        msg("perc", "skills", "tag 2 ahead", topics.TAGS),
        msg("range", "skills", "something close, ahead", topics.RANGE),
        note("skills", "curve round it"),
        msg("perc", "skills", "no tags in view", topics.TAGS),
        msg("imu", "skills", "turned 0.7 rad left", topics.IMU),
        note("skills", "steer back to where tag 2 was"),
        msg("skills", "planner", "tag 2 seen 3 s ago", topics.SKILL_STATE),
        note("planner", "still fine: keep the same goal"),
        msg("perc", "skills", "tag 2 ahead again", topics.TAGS),
        msg("skills", "planner", "done", topics.SKILL_STATUS),
    ], "Avoiding is a reflex inside one skill. The planner never sees the obstacle: "
       "it keeps the same goal the whole way.")


def charging():
    secs = (BATTERY_FULL - 0.23) / P["battery"]["charge_rate"]
    draw("seq_charging", ["battery", "base", "skills", "planner"], [
        msg("battery", "skills", "battery at 24 %", topics.BATTERY),
        msg("skills", "planner", "battery at 24 %", topics.SKILL_STATE),
        note("planner", f"below {BATTERY_LOW:.0%}: charging comes first"),
        msg("planner", "skills", f"approach tag {CHARGER_TAG}, the charger", topics.SKILL_GOAL),
        gap("… drives to the charger …"),
        msg("battery", "skills", "charging", topics.BATTERY),
        msg("skills", "planner", "charging", topics.SKILL_STATE),
        msg("planner", "skills", f"charge until {BATTERY_FULL:.0%}", topics.SKILL_GOAL),
        msg("skills", "base", "stand still", topics.TWIST),
        gap(f"… about {secs:.0f} s on the pad …"),
        msg("battery", "skills", f"battery at {BATTERY_FULL * 100:.0f} %", topics.BATTERY),
        msg("skills", "planner", "done", topics.SKILL_STATUS),
    ], "Every message goes between neighbouring tiers: the battery tells the skills, the skills tell "
       "the planner. The planner decides when to charge, the skills how.")


if __name__ == "__main__":
    steering()
    deciding()
    loading()
    safety()
    logging()
    obstacle()
    charging()
