"""Draws the architecture figures of docs/architecture.md into docs/images/arch_*.svg.

    .venv/bin/python docs/images/make_architecture.py

    arch_layers.svg     the tiers, and what goes between them
    arch_process.svg    how every process works inside
    arch_charging.svg   the same picture, for one feature: charging

Same style as the sequence diagrams (make_sequences.py). Topic names come from common/topics.py.
"""
from make_sequences import INK, KINDS, MUTED, NAVY, SIM_CALL, footer, head, pill, save, t, text_w, topics
from planner.mission import BATTERY_FULL, BATTERY_LOW


def box(out, x, y, w, h, kind, title, sub, dash=False):
    fill, stroke, _ = KINDS[kind]
    d = ' stroke-dasharray="7 5"' if dash else ""
    out.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="12" fill="{fill}" stroke="{stroke}" '
               f'stroke-width="2.2"{d}/>')
    out.append(t(x + w / 2, y + h / 2 - 3, title, 18, INK, weight="bold"))
    out.append(t(x + w / 2, y + h / 2 + 18, sub, 13.5, MUTED))


def line(out, pts, colour=NAVY, both=False):
    """An arrow along pts (horizontal / vertical segments), head at the end (and the start if both)."""
    def step(a, b):
        return ((b[0] > a[0]) - (b[0] < a[0]), (b[1] > a[1]) - (b[1] < a[1]))
    d = step(pts[-2], pts[-1])
    body = list(pts[:-1]) + [(pts[-1][0] - 10 * d[0], pts[-1][1] - 10 * d[1])]
    if both:
        d0 = step(pts[1], pts[0])
        body[0] = (pts[0][0] - 10 * d0[0], pts[0][1] - 10 * d0[1])
        head(out, *pts[0], d0, colour)
    out.append(f'<polyline points="{" ".join(f"{a},{b}" for a, b in body)}" fill="none" stroke="{colour}" '
               f'stroke-width="2.4" stroke-linejoin="round"/>')
    head(out, *pts[-1], d, colour)


def stack(name, boxes, down, up, caption, perception=False):
    """Tier 3 / tier 2 / tier 1 / the simulator, stacked. down[i], up[i]: (words, [topics]) between
    box i and box i + 1: commands on the left, going down; readings on the right, going up."""
    W, X, BW, BH = 1000, 260, 480, 66
    ys = [40, 230, 420]
    out = []
    for (kind, title, sub, tier), y in zip(boxes, ys):
        box(out, X, y, BW, BH, kind, title, sub)
        out.append(t(X - 22, y + BH / 2 + 5, tier, 14, KINDS[kind][1], anchor="end", weight="bold"))
    sim_y = 610
    box(out, X, sim_y, BW, 56, "sim", "CoppeliaSim", "the robot's body and its world")
    line(out, [(X + BW / 2, ys[2] + BH), (X + BW / 2, sim_y)], SIM_CALL, both=True)
    out.append(t(X + BW / 2 + 14, (ys[2] + BH + sim_y) / 2 + 5, "remote API: only tier 1 uses it", 13, MUTED,
                 anchor="start"))

    for i in range(2):
        top, bottom = ys[i] + BH, ys[i + 1]
        mid = (top + bottom) / 2
        for (words, names), x, anchor, d in ((down[i], X + 120, "end", 1), (up[i], X + BW - 120, "start", -1)):
            line(out, [(x, top), (x, bottom)] if d == 1 else [(x, bottom), (x, top)])
            first = mid - 13 * (len(names) - 1)
            for j, n in enumerate(names):
                pill(out, x, first + 26 * j, n, 12)
            widest = max(text_w(n, 12, True) for n in names) / 2 + 22
            out.append(t(x - widest if anchor == "end" else x + widest, mid + 5, words, 15, INK,
                         anchor=anchor, weight="bold"))

    legend = [("broker", "pill"), ("call into the simulator", "line")]
    if perception:                       # images -> perception -> tags, beside tier 1 and tier 2
        px, py = 860, 358                                       # centre of the perception box
        box(out, px - 80, py - 30, 160, 60, "perc", "perception", "image → tags")
        line(out, [(X + BW, ys[2] + 22), (px, ys[2] + 22), (px, py + 30)])
        pill(out, px, ys[2] - 8, topics.CAMERA, 12)
        line(out, [(px, py - 30), (px, ys[1] + BH / 2), (X + BW, ys[1] + BH / 2)])
        pill(out, px, ys[1] + BH + 6, topics.TAGS, 12)
        legend.insert(0, ("perc", "box"))
    h = footer(out, W, sim_y + 56 + 46, caption, legend)
    save(name, W, h, out)


def layers():
    stack("arch_layers", [
        ("tier3", "planner", "decides WHAT to do next", "tier 3"),
        ("tier2", "skills", "works out HOW: steering, waiting, handing over", "tier 2"),
        ("tier1", "hardware", "sensors and motors: the robot", "tier 1"),
    ], down=[("goal", [topics.SKILL_GOAL]), ("drive, grip", ["robot/cmd/…"])],
       up=[("status, what it senses", [topics.SKILL_STATUS, topics.SKILL_STATE]),
           ("readings", ["robot/sensors/…"])],
       caption="Each tier talks only to the tier next to it, and only through topics on the MQTT broker "
               "(yellow). Commands go down, readings come up.",
       perception=True)


def charging():
    stack("arch_charging", [
        ("tier3", "planner", f"battery below {BATTERY_LOW:.0%}? go and charge", "tier 3"),
        ("tier2", "skills", f"drive to the charger, stand still until {BATTERY_FULL:.0%}", "tier 2"),
        ("tier1", "battery", "measures the level, charges on the pad", "tier 1"),
    ], down=[("charge", [topics.SKILL_GOAL]), ("stand still", [topics.TWIST])],
       up=[("battery 23 %, charging", [topics.SKILL_STATE]), ("battery level", [topics.BATTERY])],
       caption="Charging, the same way: one piece per tier, and each piece hears only the tier next to it. "
               "The battery measures, the skills drive and wait, the planner decides.")


def process():
    W, out = 1200, []
    xs, y, w, h = [75, 295, 515, 735, 955], 100, 170, 70
    parts = [("on_message", "MQTT thread", "broker", False), ("inbox", "newest only", "tier2", True),
             ("sense()", "copy the inbox", "tier2", False), ("decide()", "the logic", "tier2", False),
             ("act()", "publish", "tier2", False)]
    pill(out, xs[0] + w / 2, y - 62, "from the broker", 12.5)
    line(out, [(xs[0] + w / 2, y - 50), (xs[0] + w / 2, y)])
    line(out, [(xs[4] + w / 2, y), (xs[4] + w / 2, y - 50)])
    pill(out, xs[4] + w / 2, y - 62, "to the broker", 12.5)
    for i, (title, sub, kind, dash) in enumerate(parts):
        box(out, xs[i], y, w, h, kind, title, sub, dash=dash)
        if i:
            line(out, [(xs[i - 1] + w + 4, y + h / 2), (xs[i] - 4, y + h / 2)])
    for i, s in enumerate(["store", "", "snapshot", "result"]):
        if s:
            out.append(t((xs[i] + w + xs[i + 1]) / 2, y + h + 22, s, 12.5, MUTED))
    for x0, x1, text, kind in ((xs[0], xs[1] + w, "the MQTT thread: only stores", "broker"),
                               (xs[2], xs[4] + w, "the process's own loop, at its own pace", "tier2")):
        fill, stroke, _ = KINDS[kind]
        out.append(f'<rect x="{x0}" y="{y + h + 44}" width="{x1 - x0}" height="40" rx="9" fill="{fill}" '
                   f'stroke="{stroke}" stroke-width="1.4"/>')
        out.append(t((x0 + x1) / 2, y + h + 69, text, 14, INK))
    hgt = footer(out, W, y + h + 130,
                 "Every process works like this. A message is only stored when it arrives; the process's own "
                 "loop picks up the newest one, decides and publishes. No process ever waits for another.",
                 [])
    save("arch_process", W, hgt, out)


if __name__ == "__main__":
    layers()
    process()
    charging()
