"""Build presentation/diamond_in_the_rough.pptx: the project, from the idea down to the wheels.

    .venv/bin/pip install python-pptx pillow
    .venv/bin/python presentation/make_slides.py

Everything is drawn with PowerPoint shapes, so it stays editable in PowerPoint / Keynote.
On macOS it also writes diamond_in_the_rough.pdf next to it, for viewing without PowerPoint.

All positions are in inches on a 13.333 x 7.5 in (16:9) slide. The numbers on the slides come
from the code: world/config.py, planner/mission.py, robots/pioneer_p3dx.toml, skills/skills.py.
"""

import math
from pathlib import Path

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.dml import MSO_LINE
from pptx.enum.shapes import MSO_CONNECTOR, MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.oxml.ns import qn
from pptx.util import Emu, Inches, Pt

OUT = Path(__file__).with_name("diamond_in_the_rough.pptx")

# --- colours -----------------------------------------------------------------
INK = RGBColor(0x1F, 0x24, 0x2B)
MUTED = RGBColor(0x6B, 0x72, 0x80)
LINE = RGBColor(0xC9, 0xCE, 0xD6)
PAPER = RGBColor(0xFF, 0xFF, 0xFF)
FLOOR = RGBColor(0xF3, 0xF4, 0xF6)
ROCK = RGBColor(0x9C, 0xA3, 0xAF)
ROCK_DARK = RGBColor(0x7B, 0x82, 0x8E)
RED = RGBColor(0xD9, 0x1A, 0x1A)
GREEN = RGBColor(0x1E, 0x9E, 0x3A)
BLUE = RGBColor(0x1A, 0x40, 0xD9)
ORANGE = RGBColor(0xF2, 0x8C, 0x28)
YELLOW = RGBColor(0xF2, 0xCC, 0x1A)
ROBOT = RGBColor(0xC8, 0x3A, 0x2E)  # Pioneer red-ish body
WALL = RGBColor(0x4B, 0x55, 0x63)
CYL = RGBColor(0x4D, 0x4D, 0x59)

# one colour per tier, as in docs/images/arch_*.svg
T3, T3_BG = RGBColor(0xB8, 0x3B, 0x5E), RGBColor(0xFC, 0xE8, 0xEE)   # planner
T2, T2_BG = RGBColor(0x2F, 0x6D, 0xB5), RGBColor(0xE8, 0xF0, 0xFB)   # skills
T1, T1_BG = RGBColor(0x2E, 0x7D, 0x3E), RGBColor(0xE9, 0xF5, 0xEC)   # hardware
PER, PER_BG = RGBColor(0x7B, 0x5C, 0xC4), RGBColor(0xF1, 0xEC, 0xFA)  # perception
SIM, SIM_BG = RGBColor(0xC4, 0x55, 0x2B), RGBColor(0xFD, 0xEF, 0xE6)  # CoppeliaSim
BUS, BUS_BG = RGBColor(0xD9, 0x9A, 0x1A), RGBColor(0xFF, 0xF7, 0xDD)  # MQTT topic

FONT = "Helvetica Neue"
MONO = "Menlo"

prs = Presentation()
prs.slide_width = Inches(13.333)
prs.slide_height = Inches(7.5)
BLANK = prs.slide_layouts[6]
I = Inches


# --- helpers (all coordinates in inches) --------------------------------------
def _runs(p, s, size, color, bold, font):
    r = p.add_run()
    r.text = s
    r.font.size = Pt(size)
    r.font.bold = bold
    r.font.color.rgb = color
    r.font.name = font


def text(slide, x, y, w, h, s, size=18, color=INK, bold=False, align=PP_ALIGN.LEFT,
         anchor=MSO_ANCHOR.TOP, font=FONT, space_after=0):
    """A text box. `s` may hold several paragraphs separated by '\n'."""
    tb = slide.shapes.add_textbox(I(x), I(y), I(w), I(h))
    tf = tb.text_frame
    tf.word_wrap = True
    tf.vertical_anchor = anchor
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    for i, line in enumerate(s.split("\n")):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = align
        p.space_after = Pt(space_after)
        _runs(p, line, size, color, bold, font)
    return tb


def rich(slide, x, y, w, h, paragraphs, size=18, space_after=10, align=PP_ALIGN.LEFT):
    """paragraphs: list of lists of runs; a run is (text, bold, color) or (text, bold, color, font)."""
    tb = slide.shapes.add_textbox(I(x), I(y), I(w), I(h))
    tf = tb.text_frame
    tf.word_wrap = True
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    for i, runs in enumerate(paragraphs):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.space_after = Pt(space_after)
        p.alignment = align
        for run in runs:
            t, bold, color = run[:3]
            _runs(p, t, size, color, bold, run[3] if len(run) > 3 else FONT)
    return tb


def shape(slide, kind, x, y, w, h, fill=None, line=None, line_w=1.0, dash=False, alpha=None):
    sp = slide.shapes.add_shape(kind, I(x), I(y), I(w), I(h))
    if fill is None:
        sp.fill.background()
    else:
        sp.fill.solid()
        sp.fill.fore_color.rgb = fill
        if alpha is not None:
            clr = sp.fill._xPr.find(qn("a:solidFill")).find(qn("a:srgbClr"))
            clr.append(clr.makeelement(qn("a:alpha"), {"val": str(int(alpha * 100000))}))
    if line is None:
        sp.line.fill.background()
    else:
        sp.line.color.rgb = line
        sp.line.width = Pt(line_w)
        if dash:
            sp.line.dash_style = MSO_LINE.DASH
    sp.shadow.inherit = False
    return sp


def box(slide, x, y, w, h, fill=None, line=None, line_w=1.0, radius=0.12, dash=False):
    b = shape(slide, MSO_SHAPE.ROUNDED_RECTANGLE, x, y, w, h, fill=fill, line=line,
              line_w=line_w, dash=dash)
    b.adjustments[0] = radius
    return b


def label(sp, s, size=14, color=PAPER, bold=True, font=FONT, align=PP_ALIGN.CENTER):
    tf = sp.text_frame
    tf.margin_left = tf.margin_right = Emu(Inches(0.04))
    tf.margin_top = tf.margin_bottom = Emu(0)
    tf.vertical_anchor = MSO_ANCHOR.MIDDLE
    tf.word_wrap = True
    for i, line in enumerate(s.split("\n")):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = align
        _runs(p, line, size, color, bold, font)
    return sp


def _head(line_fmt):
    ln = line_fmt._get_or_add_ln()
    ln.append(ln.makeelement(qn("a:tailEnd"), {"type": "triangle", "w": "med", "len": "med"}))


def seg(slide, x1, y1, x2, y2, color=MUTED, width=2.25, dash=False, head=False):
    c = slide.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, I(x1), I(y1), I(x2), I(y2))
    c.line.color.rgb = color
    c.line.width = Pt(width)
    if dash:
        c.line.dash_style = MSO_LINE.DASH
    if head:
        _head(c.line)
    return c


def arrow(slide, x1, y1, x2, y2, color=MUTED, width=2.25, dash=False):
    return seg(slide, x1, y1, x2, y2, color, width, dash, head=True)


def path(slide, pts, color=MUTED, width=2.25, dash=False, head=False):
    """An open polyline through pts (inches). With head, the last segment carries an arrowhead
    (drawn as a connector: Quick Look ignores arrowheads on freeforms)."""
    if head:
        seg(slide, *pts[-2], *pts[-1], color=color, width=width, dash=dash, head=True)
        pts = pts[:-1]
        if len(pts) < 2:
            return None
    fb = slide.shapes.build_freeform(I(pts[0][0]), I(pts[0][1]), scale=1.0)
    fb.add_line_segments([(I(x), I(y)) for x, y in pts[1:]], close=False)
    sp = fb.convert_to_shape()
    sp.fill.background()
    sp.line.color.rgb = color
    sp.line.width = Pt(width)
    if dash:
        sp.line.dash_style = MSO_LINE.DASH
    sp.shadow.inherit = False
    return sp


def chip(slide, x, y, w, h, s, size=12, fill=BUS_BG, line=BUS, color=INK, font=MONO, bold=False):
    """A small rounded label, e.g. an MQTT topic or a goal."""
    c = box(slide, x, y, w, h, fill=fill, line=line, line_w=1.25, radius=0.5)
    label(c, s, size=size, color=color, bold=bold, font=font)
    return c


def dot(slide, cx, cy, d, s, fill=INK, size=12):
    b = shape(slide, MSO_SHAPE.OVAL, cx - d / 2, cy - d / 2, d, d, fill=fill)
    label(b, s, size=size)
    return b


def header(slide, title, kicker):
    text(slide, 0.7, 0.45, 8, 0.35, kicker.upper(), size=13, color=ORANGE, bold=True)
    text(slide, 0.7, 0.8, 12, 0.9, title, size=36, bold=True)


def new_slide(title=None, kicker=None):
    s = prs.slides.add_slide(BLANK)
    if title:
        header(s, title, kicker)
    return s


def pile(slide, cx, cy, scale=1.0, gems=True):
    """A heap of grey rocks with a few coloured stones, centred on (cx, cy)."""
    rocks = [(-0.9, 0.25, 0.42), (-0.5, 0.3, 0.46), (-0.05, 0.32, 0.44), (0.4, 0.3, 0.46),
             (0.82, 0.26, 0.4), (-0.7, -0.05, 0.42), (-0.28, -0.02, 0.46), (0.18, -0.03, 0.44),
             (0.6, -0.04, 0.42), (-0.45, -0.34, 0.42), (0.0, -0.36, 0.44), (0.42, -0.32, 0.4),
             (-0.2, -0.64, 0.4), (0.22, -0.62, 0.38)]
    colours = {2: RED, 7: GREEN, 10: BLUE, 4: BLUE, 12: RED} if gems else {}
    for i, (dx, dy, d) in enumerate(rocks):
        d *= scale
        fill = colours.get(i, ROCK if i % 3 else ROCK_DARK)
        shape(slide, MSO_SHAPE.OVAL, cx + dx * scale - d / 2, cy + dy * scale - d / 2, d, d,
              fill=fill, line=PAPER, line_w=1.25)


def bucket(slide, x, y, w, h, colour):
    """A bucket seen from the side: a trapezoid, wide at the top."""
    b = shape(slide, MSO_SHAPE.TRAPEZOID, x, y, w, h, fill=colour)
    b.rotation = 180  # the trapezoid is wide at the bottom by default
    shape(slide, MSO_SHAPE.ROUNDED_RECTANGLE, x - 0.06, y - 0.04, w + 0.12, 0.12, fill=colour)


def robot_side(slide, x, y, w=1.3, h=0.7, cargo=None):
    """A side view of a small wheeled robot with a camera mast."""
    body = shape(slide, MSO_SHAPE.ROUNDED_RECTANGLE, x, y, w, h, fill=ROBOT)
    body.adjustments[0] = 0.25
    wd = h * 0.62
    for fx in (0.12, 0.88):
        shape(slide, MSO_SHAPE.OVAL, x + w * fx - wd / 2, y + h - wd * 0.45, wd, wd,
              fill=INK, line=PAPER, line_w=1.5)
    shape(slide, MSO_SHAPE.RECTANGLE, x + w * 0.72, y - 0.38, 0.07, 0.38, fill=WALL)
    shape(slide, MSO_SHAPE.ROUNDED_RECTANGLE, x + w * 0.66, y - 0.55, 0.32, 0.2, fill=INK)
    if cargo is not None:
        shape(slide, MSO_SHAPE.OVAL, x + w * 0.2, y - 0.3, 0.34, 0.34, fill=cargo,
              line=PAPER, line_w=1.25)


def robot_top(slide, cx, cy, size, facing=1):
    """A top view: body, two wheels, camera dot at the front. facing=1: right, -1: left."""
    w, h = size, size * 0.8
    body = shape(slide, MSO_SHAPE.ROUNDED_RECTANGLE, cx - w / 2, cy - h / 2, w, h, fill=ROBOT)
    body.adjustments[0] = 0.3
    ww, wh = w * 0.42, h * 0.16
    for sy in (-1, 1):
        shape(slide, MSO_SHAPE.ROUNDED_RECTANGLE, cx - ww / 2, cy + sy * (h / 2 + wh * 0.1) - wh / 2,
              ww, wh, fill=INK)
    cam = size * 0.16
    shape(slide, MSO_SHAPE.OVAL, cx + facing * (w / 2 - cam * 0.2) - cam / 2, cy - cam / 2, cam, cam,
          fill=PAPER, line=INK, line_w=1)


def cone(slide, sx, sy, angle_deg, length, width, colour, alpha=0.22):
    """A sensor cone from (sx, sy), pointing at angle_deg (0 = right, + = up/left)."""
    a = math.radians(angle_deg)
    cx, cy = sx + math.cos(a) * length / 2, sy - math.sin(a) * length / 2
    t = shape(slide, MSO_SHAPE.ISOSCELES_TRIANGLE, cx - width / 2, cy - length / 2, width, length,
              fill=colour, alpha=alpha)
    t.rotation = (270 - angle_deg) % 360  # apex at the sensor, base outwards
    return t


def apriltag(slide, x, y, size, border=None):
    """A stylised AprilTag: black square, white inner field, a few black cells."""
    s = size
    if border is not None:
        pad = s * 0.14
        shape(slide, MSO_SHAPE.RECTANGLE, x - pad, y - pad, s + 2 * pad, s + 2 * pad, fill=border)
    shape(slide, MSO_SHAPE.RECTANGLE, x, y, s, s, fill=INK)
    cell = s / 8
    shape(slide, MSO_SHAPE.RECTANGLE, x + cell, y + cell, cell * 6, cell * 6, fill=PAPER)
    pattern = ["101100", "011010", "110001", "001110", "100101", "010011"]
    for r, row in enumerate(pattern):
        for c, bit in enumerate(row):
            if bit == "1":
                shape(slide, MSO_SHAPE.RECTANGLE, x + cell * (c + 1), y + cell * (r + 1), cell, cell,
                      fill=INK)


def battery(slide, x, y, w, h, level, colour):
    """A battery icon lying down, filled to `level` (0..1)."""
    shape(slide, MSO_SHAPE.ROUNDED_RECTANGLE, x, y, w, h, fill=PAPER, line=INK, line_w=2.5)
    shape(slide, MSO_SHAPE.RECTANGLE, x + w, y + h * 0.3, w * 0.06, h * 0.4, fill=INK)
    pad = h * 0.14
    if level > 0:
        shape(slide, MSO_SHAPE.RECTANGLE, x + pad, y + pad, (w - 2 * pad) * level, h - 2 * pad,
              fill=colour)


# =============================================================================
# 1 — the idea in one picture
# =============================================================================
s = new_slide()
text(s, 0.7, 0.45, 8, 0.35, "PROJECT IDEA", size=13, color=ORANGE, bold=True)
text(s, 0.7, 0.8, 12, 1.0, "Diamond in the rough", size=48, bold=True)
text(s, 0.7, 1.75, 11.5, 0.6, "A robot that sorts a pile of rocks into buckets by colour.",
     size=24, color=MUTED)

shape(s, MSO_SHAPE.RECTANGLE, 0.7, 5.35, 11.9, 0.04, fill=LINE)  # the ground
pile(s, 2.4, 4.75, scale=1.15)
text(s, 1.2, 5.55, 2.4, 0.4, "a pile of rocks", size=16, color=MUTED, align=PP_ALIGN.CENTER)
arrow(s, 3.9, 4.6, 5.1, 4.6)
robot_side(s, 5.4, 4.38, w=1.5, h=0.75, cargo=GREEN)
text(s, 5.0, 5.55, 2.3, 0.4, "picks one up", size=16, color=MUTED, align=PP_ALIGN.CENTER)

bx = [8.75, 9.95, 11.15]
for xb, colour in zip(bx, (RED, GREEN, BLUE)):
    bucket(s, xb, 4.45, 0.7, 0.9, colour)
gx = bx[1] + 0.35
sx = 5.4 + 1.5 * 0.2 + 0.17  # the stone on the robot's back
path(s, [(sx, 3.95), (sx, 3.6), (gx, 3.6)], color=GREEN, dash=True)
arrow(s, gx, 3.6, gx, 4.25, color=GREEN, dash=True)
shape(s, MSO_SHAPE.OVAL, gx - 0.17, 3.43, 0.34, 0.34, fill=GREEN, line=PAPER, line_w=1.25)
text(s, 8.6, 5.55, 3.4, 0.4, "drops it in the matching bucket", size=16, color=MUTED,
     align=PP_ALIGN.CENTER)
text(s, 0.7, 6.35, 12, 0.4,
     "…and repeats until the pile is empty.  No map: it finds its way using AprilTags and one camera.",
     size=16)


# =============================================================================
# 2 — the task, step by step
# =============================================================================
s = new_slide("The task: one stone at a time", "What the robot does")
steps = [("1", "Drive to\nthe pile"), ("2", "Pick up\na stone"), ("3", "Check its\ncolour"),
         ("4", "Take it to the\nright bucket"), ("5", "Drop it in")]
x0, y0, cw, ch, gap = 0.7, 2.25, 2.0, 1.35, 0.48
for i, (n, t) in enumerate(steps):
    x = x0 + i * (cw + gap)
    box(s, x, y0, cw, ch, fill=FLOOR, line=LINE)
    dot(s, x + 0.37, y0 + 0.37, 0.38, n, fill=ORANGE, size=13)
    text(s, x + 0.18, y0 + 0.62, cw - 0.3, 0.7, t, size=17, bold=True)
    if i < len(steps) - 1:
        arrow(s, x + cw + 0.05, y0 + ch / 2, x + cw + gap - 0.05, y0 + ch / 2)
for j, colour in enumerate((RED, GREEN, BLUE)):
    shape(s, MSO_SHAPE.OVAL, x0 + 2 * (cw + gap) + 1.2 + j * 0.24, y0 + 0.24, 0.2, 0.2, fill=colour)
ly = y0 + ch + 0.35
right, left = x0 + 4 * (cw + gap) + cw / 2, x0 + cw / 2
path(s, [(right, y0 + ch), (right, ly), (left, ly), (left, y0 + ch + 0.02)], color=ORANGE, head=True)
text(s, 4.2, ly + 0.1, 5, 0.4, "repeat until the pile is empty", size=15, color=ORANGE, bold=True,
     align=PP_ALIGN.CENTER)
rich(s, 0.7, 4.75, 11.9, 2.0, [
    [("The pile: ", True, INK), ("12 coloured stones (4 red, 4 green, 4 blue) mixed in with 70 grey rocks.", False, INK)],
    [("The buckets: ", True, INK), ("red, green and blue, inside a building; the robot has to go through the door.", False, INK)],
    [("The catch: ", True, INK), ("the robot does not know which colour it will get until the stone is on board, "
                                  "so it decides where to go after loading.", False, INK)],
])


# =============================================================================
# 3 — the world as it is now: tags, cylinder, charger
# =============================================================================
s = new_slide("The world", "Where it all happens")

# top-down map, to scale from world/config.py
MX, MY, MW = 0.7, 1.95, 6.6
WX0, WX1, WY0, WY1 = -3.4, 4.4, -3.35, 1.7
k = MW / (WX1 - WX0)
MH = (WY1 - WY0) * k


def P(wx, wy):
    """World metres -> slide inches (y up)."""
    return MX + (wx - WX0) * k, MY + (WY1 - wy) * k


shape(s, MSO_SHAPE.RECTANGLE, MX, MY, MW, MH, fill=FLOOR)
t = 0.08  # walls; the door is the gap in the west wall, y in [-0.8, 0.8]
for (x0w, y0w, x1w, y1w) in [(1.0, 1.4, 4.0, 1.4 + t), (1.0, -1.4 - t, 4.0, -1.4),
                             (4.0, -1.4 - t, 4.0 + t, 1.4 + t),
                             (1.0 - t, 0.8, 1.0, 1.4 + t), (1.0 - t, -1.4 - t, 1.0, -0.8)]:
    x, y = P(x0w, y1w)
    shape(s, MSO_SHAPE.RECTANGLE, x, y, (x1w - x0w) * k, (y1w - y0w) * k, fill=WALL)
x, y = P(1.1, 1.3)
text(s, x, y, 1.5, 0.3, "building", size=11, color=MUTED)
x, y = P(1.12, -0.45)
text(s, x, y, 1.0, 0.3, "door", size=11, color=MUTED)

# a typical trip: from the pile, round the cylinder, through the door to GREEN
trip = [P(-1.5 + i * 0.1, 0.42 * math.exp(-((-1.5 + i * 0.1 - 0.3) / 0.42) ** 2)) for i in range(48)]
path(s, trip, color=GREEN, width=2, dash=True, head=True)

cx, cy = P(-2.2, 0.0)  # pile
for dx, dy, d, col in [(-0.12, 0.1, 0.2, ROCK), (0.1, 0.12, 0.2, ROCK_DARK), (0.0, -0.08, 0.22, ROCK),
                       (-0.16, -0.12, 0.16, RED), (0.16, -0.08, 0.16, GREEN), (0.02, 0.2, 0.15, BLUE),
                       (0.2, 0.2, 0.15, ROCK)]:
    shape(s, MSO_SHAPE.OVAL, cx + (dx - d / 2) * k, cy - (dy + d / 2) * k, d * k, d * k, fill=col,
          line=PAPER, line_w=0.75)
x, y = P(-2.7, -0.3)
text(s, x, y, 1.0 * k, 0.3, "pile", size=11, color=MUTED, align=PP_ALIGN.CENTER)

for wy, col in [(0.75, RED), (0.0, GREEN), (-0.75, BLUE)]:  # buckets
    x, y = P(3.5 - 0.15, wy + 0.15)
    shape(s, MSO_SHAPE.RECTANGLE, x, y, 0.3 * k, 0.3 * k, fill=col)

x, y = P(0.25, 0.0)  # the cylinder: 0.30 m across
shape(s, MSO_SHAPE.OVAL, x - 0.15 * k, y - 0.15 * k, 0.3 * k, 0.3 * k, fill=CYL)
x, y = P(-0.2, -0.22)
text(s, x, y, 1.0, 0.3, "cylinder", size=11, color=MUTED)

x, y = P(-1.0, -2.2)  # the charging pad: 1.1 m across
shape(s, MSO_SHAPE.OVAL, x - 0.55 * k, y - 0.55 * k, 1.1 * k, 1.1 * k, fill=YELLOW, alpha=0.8)
x, y = P(-0.35, -2.05)
text(s, x, y, 1.6, 0.3, "charging pad", size=11, color=MUTED)

x, y = P(-0.4, 0.0)  # robot at its start, facing the pile
robot_top(s, x, y, 0.42, facing=-1)
x, y = P(-0.9, 0.55)
text(s, x, y, 1.0 * k, 0.3, "robot", size=11, color=MUTED, align=PP_ALIGN.CENTER)

TAG = 0.3
tags = [(1, -2.75, 0.0, ORANGE, (-0.6, 0.12)), (2, 3.85, 0.75, RED, (0.22, 0.12)),
        (3, 3.85, 0.0, GREEN, (0.22, 0.12)), (4, 3.85, -0.75, BLUE, (0.22, 0.12)),
        (5, -1.0, -3.0, YELLOW, (0.25, 0.12))]
for n, wx, wy, border, (ox, oy) in tags:
    x, y = P(wx - TAG / 2, wy + TAG / 2)
    apriltag(s, x, y, TAG * k, border=border)
    bx_, by_ = P(wx + ox, wy + oy)
    dot(s, bx_ + 0.14, by_ + 0.14, 0.28, str(n), size=11)

text(s, MX, MY + MH + 0.1, MW, 0.3, "Top view, to scale.  Dashed: a typical trip to the green bucket.",
     size=12, color=MUTED)

RX = 8.0
text(s, RX, 1.95, 4.7, 0.4, "Five tags, one obstacle", size=20, bold=True)
rows = [("1", "ROCKS", "behind the pile", ORANGE), ("2", "RED", "above the red bucket", RED),
        ("3", "GREEN", "above the green bucket", GREEN), ("4", "BLUE", "above the blue bucket", BLUE),
        ("5", "CHARGER", "behind the charging pad", RGBColor(0xC9, 0x9A, 0x00))]
for i, (n, name, where, col) in enumerate(rows):
    y = 2.55 + i * 0.52
    dot(s, RX + 0.18, y + 0.18, 0.36, n, size=13)
    rich(s, RX + 0.55, y + 0.03, 4.3, 0.4, [[(name + "  ", True, col), (where, False, INK)]],
         size=16, space_after=0)
y = 2.55 + 5 * 0.52 + 0.1
shape(s, MSO_SHAPE.OVAL, RX + 0.02, y + 0.02, 0.32, 0.32, fill=CYL)
rich(s, RX + 0.55, y + 0.03, 4.3, 0.4, [[("Cylinder  ", True, INK), ("in front of the door, no tag", False, INK)]],
     size=16, space_after=0)
rich(s, RX, 5.85, 4.7, 0.9, [
    [("No map: ", True, INK), ("every trip is ", False, INK), ("“drive to tag N”.", True, INK)],
], size=16)


# =============================================================================
# 4 — the two extra challenges: an obstacle and a battery
# =============================================================================
s = new_slide("Two things get in the way", "The challenges")

# left: an obstacle on the straight line to the tag
L0 = 0.7
text(s, L0, 1.95, 5.8, 0.4, "An obstacle on the path", size=20, bold=True)
box(s, L0, 2.5, 5.8, 3.1, fill=FLOOR, radius=0.05)
rx, ry = 1.45, 4.05
for a in (75, 45, 20, -20, -45, -75):  # six range sensors
    cone(s, rx + 0.22 * math.cos(math.radians(a)), ry - 0.18 * math.sin(math.radians(a)), a, 0.9, 0.42,
         T2, alpha=0.18)
robot_top(s, rx, ry, 0.55)
shape(s, MSO_SHAPE.OVAL, 3.35, 3.7, 0.7, 0.7, fill=CYL)
apriltag(s, 5.75, 3.83, 0.44, border=GREEN)
seg(s, rx + 0.35, ry, 5.6, ry, color=MUTED, width=1.5, dash=True)
arc = [(rx + 0.35 + i * 0.1, ry - 0.95 * math.exp(-((rx + 0.35 + i * 0.1 - 3.7) / 0.9) ** 2))
       for i in range(40)]
path(s, arc, color=ORANGE, width=3, head=True)
text(s, L0 + 0.2, 2.62, 3, 0.3, "seen from above", size=11, color=MUTED)
text(s, L0, 5.75, 5.8, 0.9, "The camera only reads tags. Six range sensors feel the cylinder, "
     "and the robot curves round it.", size=16)

# right: a battery that runs out
R0 = 7.0
text(s, R0, 1.95, 5.6, 0.4, "A battery that runs out", size=20, bold=True)
box(s, R0, 2.5, 5.6, 3.1, fill=FLOOR, radius=0.05)
cells = [(1.0, GREEN, "working", "drains as it\ndrives and turns"),
         (0.22, RED, "below 25 %", "drops the job,\ngoes to the charger"),
         (0.95, YELLOW, "on the pad", "charges to 95 %,\nthen carries on")]
for i, (lvl, col, head_, sub) in enumerate(cells):
    x = R0 + 0.35 + i * 1.8
    battery(s, x, 2.95, 1.3, 0.62, lvl, col)
    text(s, x - 0.2, 3.8, 1.7, 0.35, head_, size=15, bold=True, align=PP_ALIGN.CENTER)
    text(s, x - 0.25, 4.15, 1.8, 0.7, sub, size=12, color=MUTED, align=PP_ALIGN.CENTER)
    if i < 2:
        arrow(s, x + 1.42, 3.26, x + 1.72, 3.26)
path(s, [(R0 + 4.1, 4.95), (R0 + 4.1, 5.2), (R0 + 1.0, 5.2), (R0 + 1.0, 4.98)], color=MUTED,
     width=1.5, head=True)
text(s, R0 + 1.8, 5.24, 1.5, 0.3, "and again", size=12, color=MUTED, align=PP_ALIGN.CENTER)
text(s, R0, 5.75, 5.6, 0.9, "Full to low takes one or two laps. Charging always comes first.",
     size=16)


# =============================================================================
# a break for the live demo
# =============================================================================
def title_slide(kicker, title, sub, sub_color=MUTED):
    """A slide with one big centred word or two, for breaks in the talk."""
    sl = new_slide()
    text(sl, 0.7, 2.35, 11.93, 0.4, kicker.upper(), size=16, color=ORANGE, bold=True,
         align=PP_ALIGN.CENTER)
    text(sl, 0.7, 2.8, 11.93, 1.4, title, size=80, bold=True, align=PP_ALIGN.CENTER)
    text(sl, 0.7, 4.3, 11.93, 0.6, sub, size=28, color=sub_color, align=PP_ALIGN.CENTER)
    return sl


title_slide("Live", "Demo", "The robot in CoppeliaSim")


# =============================================================================
# 5 — the architecture: three tiers, one broker
# =============================================================================
s = new_slide("Three tiers that only talk through messages", "Architecture")

BX, BW, BH = 1.75, 4.6, 0.78
tiers = [(1.95, "planner", "decides WHAT to do next", T3, T3_BG, "tier 3"),
         (3.4, "skills", "works out HOW: steering, waiting, handing over", T2, T2_BG, "tier 2"),
         (4.85, "hardware", "sensors and motors: one process each", T1, T1_BG, "tier 1")]
for y, name, sub, col, bg, tier in tiers:
    b = box(s, BX, y, BW, BH, fill=bg, line=col, line_w=2)
    text(s, BX, y + 0.1, BW, 0.35, name, size=18, bold=True, align=PP_ALIGN.CENTER)
    text(s, BX, y + 0.43, BW, 0.3, sub, size=13, color=MUTED, align=PP_ALIGN.CENTER)
    text(s, 0.7, y + 0.25, 0.95, 0.3, tier, size=14, bold=True, color=col)
sim = box(s, BX, 6.15, BW, 0.5, fill=SIM_BG, line=SIM, line_w=2)
label(sim, "CoppeliaSim: the robot's body and world", size=13, color=INK)
arrow(s, BX + BW / 2, 5.63, BX + BW / 2, 6.13, color=SIM, width=2)
seg(s, BX + BW / 2, 5.65, BX + BW / 2, 5.63, color=SIM)

dx, ux = BX + 1.3, BX + BW - 1.3
for ytop, ybot, down_lbl, down_topic, up_lbl, up_topic in [
        (2.73, 3.4, "goal", "skills/goal", "status", "skills/status"),
        (4.18, 4.85, "drive, grip", "robot/cmd/…", "readings", "robot/sensors/…")]:
    arrow(s, dx, ytop, dx, ybot - 0.02, color=INK, width=2)
    arrow(s, ux, ybot, ux, ytop + 0.02, color=INK, width=2)
    mid = (ytop + ybot) / 2
    chip(s, dx - 0.72, mid - 0.15, 1.44, 0.3, down_topic, size=10)
    chip(s, ux - 0.78, mid - 0.15, 1.56, 0.3, up_topic, size=10)
    text(s, dx - 2.0, mid - 0.13, 1.2, 0.3, down_lbl, size=13, bold=True, align=PP_ALIGN.RIGHT)
    text(s, ux + 0.88, mid - 0.13, 1.4, 0.3, up_lbl, size=13, bold=True)

# perception: beside the stack, also only through topics (camera images in, tags out)
PX, PY, PW, PH = 7.85, 3.6, 1.6, 1.1
box(s, PX, PY, PW, PH, fill=PER_BG, line=PER, line_w=2)
text(s, PX, PY + 0.17, PW, 0.35, "perception", size=15, bold=True, align=PP_ALIGN.CENTER)
text(s, PX, PY + 0.52, PW, 0.5, "finds the AprilTags\nin each image", size=11, color=MUTED,
     align=PP_ALIGN.CENTER)
E = BX + BW
arrow(s, PX - 0.02, 3.8, E + 0.02, 3.8, color=PER, width=2)            # tags -> skills
chip(s, E + 0.1, 3.42, 1.38, 0.3, "perception/tags", size=10)
text(s, E + 0.1, 3.88, 1.4, 0.3, "id, side, distance", size=11, color=PER, align=PP_ALIGN.CENTER)
path(s, [(E, 5.24), (PX + PW / 2, 5.24), (PX + PW / 2, PY + PH + 0.02)], color=PER, width=2,
     head=True)                                                           # images -> perception
chip(s, E + 0.15, 5.33, 1.65, 0.3, "robot/camera/rgb", size=10)
text(s, E + 1.9, 5.33, 1.2, 0.3, "images", size=11, color=PER)

RX = 9.75
rich(s, RX, 2.0, 3.0, 4.6, [
    [("Each tier talks only to the next one.", True, INK)],
    [("Commands go down, readings come up.", False, MUTED)],
    [("No process calls another.", True, INK)],
    [("Every arrow is a topic on an MQTT broker.", False, MUTED)],
    [("A crash stays local.", True, INK)],
    [("Kill any process and the one below stops the robot.", False, MUTED)],
], size=16, space_after=6)
chip(s, RX, 6.2, 1.25, 0.3, "a topic", size=11)
text(s, RX + 1.4, 6.22, 1.6, 0.3, "on the broker", size=12, color=MUTED)


# =============================================================================
# 5b — the broker: every topic, and how we use MQTT (common/topics.py, common/bus.py)
# =============================================================================
s = new_slide("One broker, twelve topics", "Architecture · MQTT")

PC = {"camera": T1, "range_sensor": T1, "imu": T1, "cargo_sensor": T1, "battery": T1, "base": T1,
      "gripper": T1, "sim_console": T1, "perception": PER, "skills": T2, "planner": T3, "everyone": MUTED}
COLS = [0.7, 3.05, 5.45, 7.35]          # topic | from → to | carries | how
CW = [2.25, 2.3, 1.85, 1.15]
ROWS = [  # (topic, from, [to, ...], carries, how); groups: sensors, planner ⇄ skills, commands, logs
    [("robot/camera/rgb", "camera", ["perception"], "JPEG image", "20 / s"),
     ("perception/tags", "perception", ["skills"], "id, side, distance", "per image"),
     ("robot/sensors/range", "range_sensor", ["skills"], "6 gaps", "10 / s"),
     ("robot/sensors/imu", "imu", ["skills"], "heading", "20 / s"),
     ("robot/sensors/cargo", "cargo_sensor", ["skills"], "stone colour", "retained"),
     ("robot/sensors/battery", "battery", ["skills", "base"], "level, charging", "retained")],
    [("skills/goal", "planner", ["skills"], "approach_tag(3)", "10 / s, lease"),
     ("skills/status", "skills", ["planner"], "RUNNING / SUCCESS…", "20 / s"),
     ("skills/state", "skills", ["planner"], "what it senses", "20 / s")],
    [("robot/cmd/twist", "skills", ["base"], "{v, w}", "20 / s"),
     ("robot/cmd/gripper", "skills", ["gripper"], "load / unload", "QoS 1")],
    [("log/<process>", "everyone", ["sim_console"], "a log line", "QoS 1")],
]
RH, y = 0.28, 1.9
for x, w, h in zip(COLS, CW, ["topic", "from → to", "carries", "how"]):
    text(s, x, y, w, 0.3, h.upper(), size=10, bold=True, color=MUTED)
y += 0.32
for g, group in enumerate(ROWS):
    if g:
        seg(s, COLS[0], y + 0.04, COLS[3] + CW[3], y + 0.04, color=LINE, width=1)
        y += 0.1
    for topic, src, dst, carries, how in group:
        chip(s, COLS[0], y + 0.02, CW[0] - 0.1, RH - 0.05, topic, size=10)
        runs = [(src, True, PC[src]), ("  →  ", False, MUTED)]
        for i, d in enumerate(dst):
            runs += ([(", ", False, MUTED)] if i else []) + [(d, True, PC[d])]
        rich(s, COLS[1], y + 0.05, CW[1], RH, [runs], size=11, space_after=0)
        text(s, COLS[2], y + 0.05, CW[2], RH, carries, size=11, color=INK)
        flag = how in ("retained", "QoS 1") or "lease" in how
        text(s, COLS[3], y + 0.05, CW[3], RH, how, size=11, bold=flag, color=ORANGE if flag else MUTED)
        y += RH + 0.03
text(s, COLS[0], y + 0.1, 7.8, 0.3, "Every topic is listed in common/topics.py: "
     "the only contract between the processes.", size=12, color=MUTED)

RX, RW = 8.95, 3.75
rich(s, RX, 1.9, RW, 4.2, [
    [("One connection per process. ", True, INK),
     ("Mosquitto on localhost:1883, started by run.py.", False, MUTED)],
    [("Same envelope on every message. ", True, INK),
     ("{t_wall, seq, src, data}", False, INK, MONO),
     (": seq spots a lost message. No simulation time.", False, MUTED)],
    [("Retained readings. ", True, INK),
     ("Cargo and battery stay on the broker: a restarted process knows them at once.",
      False, MUTED)],
    [("QoS 1 only where a loss matters. ", True, INK),
     ("Gripper commands and log lines. Streams are QoS 0: the next one is 50 ms away.", False, MUTED)],
    [("Goals are a lease. ", True, INK),
     ("Re-sent every tick; 0.5 s of silence stops the robot.", False, MUTED)],
    [("Newest wins. ", True, INK),
     ("A callback only stores the latest message; nothing queues up.", False, MUTED)],
], size=13, space_after=7)
text(s, RX, 6.15, RW, 0.3, "mosquitto_pub -t skills/goal …", size=11, color=BUS, font=MONO)
text(s, RX, 6.4, RW, 0.3, "drives the robot by hand, no planner needed", size=11, color=MUTED)


# =============================================================================
# 6 — two loops: a fast one that steers, a slow one that decides
# =============================================================================
s = new_slide("Deciding is slow, steering is fast", "Architecture")
ROW_Y, BWD, BHT = 4.15, 2.2, 0.95
loop = [(0.9, "camera", "an image", T1, T1_BG), (3.85, "perception", "tags: id, side, distance", PER, PER_BG),
        (6.8, "skills", "steer to the tag", T2, T2_BG), (9.75, "base", "turn the wheels", T1, T1_BG)]
for i, (x, name, sub, col, bg) in enumerate(loop):
    box(s, x, ROW_Y, BWD, BHT, fill=bg, line=col, line_w=2)
    text(s, x, ROW_Y + 0.17, BWD, 0.35, name, size=18, bold=True, align=PP_ALIGN.CENTER)
    text(s, x, ROW_Y + 0.55, BWD, 0.3, sub, size=12, color=MUTED, align=PP_ALIGN.CENTER)
    if i < 3:
        arrow(s, x + BWD + 0.05, ROW_Y + BHT / 2, loop[i + 1][0] - 0.05, ROW_Y + BHT / 2, color=INK, width=2)
for x, t in [(3.12, "image"), (6.07, "tags"), (9.02, "{v, w}")]:
    text(s, x - 0.1, ROW_Y + 0.1, 0.9, 0.3, t, size=11, color=MUTED, align=PP_ALIGN.CENTER, font=MONO)
yb = ROW_Y + BHT + 0.55
path(s, [(9.75 + BWD / 2, ROW_Y + BHT), (9.75 + BWD / 2, yb), (0.9 + BWD / 2, yb), (0.9 + BWD / 2, ROW_Y + BHT + 0.03)],
     color=T2, width=2.5, head=True)
text(s, 3.0, yb + 0.3, 7.3, 0.35, "the robot moves, so the next image changes", size=14,
     color=MUTED, align=PP_ALIGN.CENTER)
c = box(s, 5.4, yb - 0.2, 2.5, 0.4, fill=T2, radius=0.5)
label(c, "20× per second", size=14)

pl = box(s, 6.8, 2.0, BWD, BHT, fill=T3_BG, line=T3, line_w=2)
text(s, 6.8, 2.17, BWD, 0.35, "planner", size=18, bold=True, align=PP_ALIGN.CENTER)
text(s, 6.8, 2.55, BWD, 0.3, "the behaviour tree", size=12, color=MUTED, align=PP_ALIGN.CENTER)
arrow(s, 7.45, 2.97, 7.45, ROW_Y - 0.03, color=T3, width=2)
arrow(s, 8.35, ROW_Y, 8.35, 2.98, color=T3, width=2)
text(s, 6.2, 3.4, 1.15, 0.3, "goal", size=13, bold=True, color=T3, align=PP_ALIGN.RIGHT)
text(s, 8.5, 3.4, 1.3, 0.3, "status", size=13, bold=True, color=T3)
c = box(s, 9.6, 2.27, 2.5, 0.4, fill=T3, radius=0.5)
label(c, "10× per second", size=14)
rich(s, 0.9, 2.0, 5.5, 1.6, [
    [("The planner is not in the steering loop.", True, INK)],
    [("It changes the goal, never the speed.", False, MUTED)],
], size=18, space_after=6)


# =============================================================================
# 7 — the behaviour tree
# =============================================================================
s = new_slide("The behaviour tree", "Tier 3 · planner")

NH = 0.46
LV = {0: 1.8, 1: 2.5, 2: 3.25, 3: 4.05, 4: 4.85, 5: 5.65}


def node(cx, lv, w, s_, kind, fill=None):
    """kind: 'ctrl' (sequence / fallback / repeat), 'cond', 'skill', 'goto'."""
    y = LV[lv]
    if kind == "ctrl":
        b = box(s, cx - w / 2, y, w, NH, fill=fill or INK, radius=0.2)
        label(b, s_, size=12)
    elif kind == "cond":
        b = box(s, cx - w / 2, y, w, NH, fill=PAPER, line=INK, line_w=1.5, radius=0.5)
        label(b, s_, size=11, color=INK, bold=False)
    elif kind == "skill":
        b = box(s, cx - w / 2, y, w, NH, fill=T2_BG, line=T2, line_w=1.5, radius=0.05)
        label(b, s_, size=11, color=INK)
    else:  # goto: a subtree, shown on the next slide
        b = box(s, cx - w / 2, y, w, NH, fill=PAPER, line=ORANGE, line_w=1.75, radius=0.2, dash=True)
        label(b, s_, size=11, color=INK)
    return cx, y


def edge(parent, child):
    seg(s, parent[0], parent[1] + NH, child[0], child[1], color=LINE, width=1.5)


root = node(6.67, 0, 1.4, "↻  forever", "ctrl")
pri = node(6.67, 1, 1.6, "?  priorities", "ctrl")
rec = node(2.75, 2, 1.6, "→  Recharge", "ctrl")
mis = node(9.0, 2, 1.6, "→  mission", "ctrl")
low = node(1.3, 3, 1.35, "Battery < 25 %?", "cond")
gch = node(2.75, 3, 1.35, "GoTo CHARGER", "goto")
chg = node(4.2, 3, 1.35, "Charge to 95 %", "skill")
hav = node(6.9, 3, 1.6, "?  Have a stone", "ctrl")
dlv = node(10.9, 3, 1.6, "?  Deliver it", "ctrl")
car = node(5.6, 4, 1.6, "Carrying a stone?", "cond")
fet = node(7.9, 4, 1.25, "→  Fetch", "ctrl")
reds = [node(cx, 4, 1.0, "→  " + n, "ctrl", fill=c) for cx, n, c in
        [(9.75, "RED", RED), (10.9, "GREEN", GREEN), (12.05, "BLUE", BLUE)]]
gro = node(7.2, 5, 1.4, "GoTo ROCKS", "goto")
lod = node(8.75, 5, 1.3, "Load a stone", "skill")
for p_, cs in [(root, [pri]), (pri, [rec, mis]), (rec, [low, gch, chg]), (mis, [hav, dlv]),
               (hav, [car, fet]), (dlv, reds), (fet, [gro, lod])]:
    for c_ in cs:
        edge(p_, c_)
text(s, 9.25, LV[4] + 0.6, 3.4, 0.6, "each: Carrying RED? → GoTo RED\n→ Unload", size=12,
     color=MUTED, align=PP_ALIGN.CENTER)
text(s, 7.65, LV[1] + 0.07, 4.5, 0.35, "← left wins: a low battery interrupts the mission",
     size=13, color=ORANGE, bold=True)

# legend
ly = 6.35
lx = 0.7
for kind, name in [("ctrl", "→ do in order   ? first that works"), ("cond", "question"),
                   ("skill", "asks a skill"), ("goto", "GoTo (next slide)")]:
    if kind == "ctrl":
        b = box(s, lx, ly, 0.5, 0.3, fill=INK, radius=0.2)
    elif kind == "cond":
        b = box(s, lx, ly, 0.5, 0.3, fill=PAPER, line=INK, line_w=1.5, radius=0.5)
    elif kind == "skill":
        b = box(s, lx, ly, 0.5, 0.3, fill=T2_BG, line=T2, line_w=1.5, radius=0.05)
    else:
        b = box(s, lx, ly, 0.5, 0.3, fill=PAPER, line=ORANGE, line_w=1.75, radius=0.2, dash=True)
    w_ = 3.2 if kind == "ctrl" else 1.9
    text(s, lx + 0.6, ly + 0.03, w_, 0.3, name, size=12, color=MUTED)
    lx += 0.6 + w_ + 0.15


# =============================================================================
# 8 — every GoTo: there? seen it? search
# =============================================================================
s = new_slide("Every GoTo asks the same three things", "Tier 3 · planner")
LV = {0: 2.05, 1: 3.3, 2: 4.6}
NH = 0.62
gt = node(3.9, 0, 2.0, "?  GoTo X", "ctrl")
at = node(1.55, 1, 1.9, "At X?\n≤ stop distance", "cond")
ap = node(3.9, 1, 1.9, "→  Approach X", "ctrl")
se = node(6.25, 1, 1.9, "Search for X", "skill")
sn = node(2.85, 2, 1.9, "Seen X?\nin the last 10 s", "cond")
dr = node(4.95, 2, 1.9, "Drive to X", "skill")
for p_, cs in [(gt, [at, ap, se]), (ap, [sn, dr])]:
    for c_ in cs:
        edge(p_, c_)
for cx, lv, n in [(1.55, 1, "1"), (3.9, 1, "2"), (6.25, 1, "3")]:
    dot(s, cx - 0.95, LV[lv] - 0.02, 0.32, n, fill=ORANGE, size=12)

RX = 8.0
qs = [("1", "Am I there?", "then this step is done"),
      ("2", "Seen it in the last 10 s?", "drive to it"),
      ("3", "Otherwise", "turn and look for it")]
for i, (n, q, a) in enumerate(qs):
    y = 2.05 + i * 0.78
    dot(s, RX + 0.18, y + 0.18, 0.36, n, fill=ORANGE, size=13)
    rich(s, RX + 0.55, y + 0.02, 4.3, 0.7, [[(q + "  ", True, INK), ("→ " + a, False, MUTED)]],
         size=16, space_after=0)
text(s, RX, 4.55, 4.7, 0.35, "What the planner sends:", size=14, color=MUTED)
chip(s, RX, 4.95, 4.6, 0.42, "approach_tag(tag=3, stop_at=0.80)", size=13)
rich(s, RX, 5.6, 4.7, 1.0, [
    [("A goal, never a speed. ", True, INK), ("Obstacles are not in the tree: "
                                              "the drive goes round them by itself.", False, INK)],
], size=14)
text(s, 0.7, 5.6, 6.8, 0.6, "Used for the rocks, the three buckets and the charger.",
     size=14, color=MUTED)


# =============================================================================
# 9 — perception: from an image to tags
# =============================================================================
s = new_slide("Perception: an image becomes a list of tags", "Perception")
FX, FY, FW = 0.7, 2.0, 5.4
FH = FW * 0.75
box(s, FX, FY, FW, FH, fill=RGBColor(0xEE, 0xE9, 0xDD), line=WALL, line_w=1.5, radius=0.02)
shape(s, MSO_SHAPE.RECTANGLE, FX, FY + FH * 0.7, FW, FH * 0.3, fill=RGBColor(0xD8, 0xCF, 0xBF))
text(s, FX + 0.15, FY + 0.1, 3, 0.3, "what the camera sees (640 × 480)", size=11, color=MUTED)
mid = FX + FW / 2
seg(s, mid, FY, mid, FY + FH, color=MUTED, width=1.25, dash=True)
TS = 0.95
tcx = mid + 0.4 * FW / 2
ty0 = FY + FH * 0.38
apriltag(s, tcx - TS / 2, ty0, TS, border=GREEN)
arrow(s, mid, ty0 - 0.35, tcx, ty0 - 0.35, color=T2, width=2.5)
text(s, mid + 0.1, ty0 - 0.75, 2, 0.3, "x_err = +0.4", size=13, bold=True, color=T2, font=MONO)
hx = tcx + TS / 2 + 0.3
seg(s, hx, ty0 - 0.13, hx, ty0 + TS + 0.13, color=ORANGE, width=2)
for yy in (ty0 - 0.13, ty0 + TS + 0.13):
    seg(s, hx - 0.08, yy, hx + 0.08, yy, color=ORANGE, width=2)
text(s, hx + 0.12, ty0 + TS / 2 - 0.15, 1.2, 0.3, "h = 80 px", size=13, bold=True, color=ORANGE, font=MONO)
yt = FY + FH + 0.12
seg(s, FX, yt, FX + FW, yt, color=MUTED, width=1.25)
for fx, t in [(0, "−1"), (0.5, "0"), (1, "+1")]:
    seg(s, FX + fx * FW, yt - 0.06, FX + fx * FW, yt + 0.06, color=MUTED, width=1.25)
    text(s, FX + fx * FW - 0.3, yt + 0.08, 0.6, 0.3, t, size=11, color=MUTED, align=PP_ALIGN.CENTER)

arrow(s, FX + FW + 0.15, FY + 1.0, 6.95, FY + 1.0, color=PER, width=2.5)
ob = box(s, 7.05, 2.0, 5.6, 1.55, fill=PER_BG, line=PER, line_w=2, radius=0.06)
rich(s, 7.3, 2.12, 5.2, 1.4, [
    [("perception/tags", True, PER, MONO)],
    [("id ", False, MUTED, MONO), ("3", True, INK, MONO), ("      which tag", False, MUTED)],
    [("x_err ", False, MUTED, MONO), ("+0.4", True, INK, MONO), ("  right of centre", False, MUTED)],
    [("distance ", False, MUTED, MONO), ("2.1 m", True, INK, MONO)],
], size=14, space_after=2)
text(s, 7.05, 3.85, 5.6, 0.35, "How far: a tag looks smaller the further away it is", size=14, color=MUTED)
chip(s, 7.05, 4.25, 5.6, 0.5, "distance = 554 px × 0.30 m ÷ h  =  2.1 m", size=14, bold=True)
for i, (n, t) in enumerate([("1", "find dark\nsquares"), ("2", "read the\n6 × 6 bits"),
                            ("3", "look up\nthe ID")]):
    x = 7.05 + i * 1.93
    box(s, x, 5.1, 1.75, 0.95, fill=FLOOR, line=LINE)
    dot(s, x + 0.27, 5.37, 0.3, n, fill=PER, size=12)
    text(s, x + 0.5, 5.2, 1.2, 0.8, t, size=12, bold=True)
text(s, 7.05, 6.2, 5.6, 0.35, "Classic computer vision (OpenCV). Nothing is trained.", size=13, color=MUTED)


# =============================================================================
# 10 — skills: goal in, status out
# =============================================================================
s = new_slide("Skills: a goal comes in, wheel speeds go out", "Tier 2 · skills")
fy = 2.15
pl = box(s, 0.7, fy, 1.9, 0.9, fill=T3_BG, line=T3, line_w=2)
label(pl, "planner", size=17, color=INK)
sk = box(s, 4.95, fy - 0.1, 3.0, 1.1, fill=T2_BG, line=T2, line_w=2)
label(sk, "skills\n20× per second", size=17, color=INK)
for yy, name in [(fy - 0.1, "base"), (fy + 0.55, "gripper")]:
    b = box(s, 10.75, yy, 1.9, 0.5, fill=T1_BG, line=T1, line_w=2)
    label(b, name, size=15, color=INK)
arrow(s, 2.62, fy + 0.3, 4.93, fy + 0.3, color=T3, width=2)
chip(s, 2.75, fy - 0.12, 2.05, 0.3, "approach_tag(3)", size=11)
arrow(s, 4.93, fy + 0.7, 2.62, fy + 0.7, color=T3, width=2)
chip(s, 3.15, fy + 0.86, 1.25, 0.3, "RUNNING", size=11)
arrow(s, 7.97, fy + 0.15, 10.73, fy + 0.15, color=T2, width=2)
chip(s, 8.5, fy - 0.27, 1.7, 0.3, "{v, w}", size=11)
arrow(s, 7.97, fy + 0.8, 10.73, fy + 0.8, color=T2, width=2)
chip(s, 8.5, fy + 0.37, 1.7, 0.3, "load / unload", size=11)
text(s, 0.7, fy + 1.3, 12, 0.35, "The planner repeats its goal 10× per second. "
     "If it goes quiet for 0.5 s, the skills stop the robot.", size=14, color=MUTED)

cards = [("approach_tag", "drive to a tag,\nround obstacles"), ("search", "turn and look,\nthen wander"),
         ("load · unload", "ask the gripper,\ncheck the cargo sensor"), ("charge", "stand on the pad\nuntil 95 %"),
         ("stand_still", "hold still")]
CW_, GAP = 2.25, 0.16
for i, (name, sub) in enumerate(cards):
    x = 0.7 + i * (CW_ + GAP)
    box(s, x, 4.3, CW_, 1.55, fill=FLOOR, line=LINE)
    text(s, x + 0.18, 4.45, CW_ - 0.3, 0.35, name, size=15, bold=True, color=T2, font=MONO)
    text(s, x + 0.18, 4.9, CW_ - 0.3, 0.9, sub, size=14)
text(s, 0.7, 6.1, 12, 0.35, "Each skill reports back: RUNNING, SUCCESS or FAILURE. "
     "None of them knows what a tag means.", size=14, color=MUTED)


# =============================================================================
# 11 — the Braitenberg drive
# =============================================================================
s = new_slide("The drive: the tag pulls, obstacles push", "Tier 2 · skills")
box(s, 0.7, 1.95, 6.9, 4.55, fill=FLOOR, radius=0.03)
text(s, 0.9, 2.05, 3, 0.3, "seen from above", size=11, color=MUTED)
rx, ry = 1.75, 4.45
cyl_x, cyl_y, cyl_r = 3.95, 4.15, 0.42
path(s, [(rx + 0.4 + i * 0.12, ry + 0.95 * math.exp(-((rx + 0.4 + i * 0.12 - 4.0) / 1.0) ** 2) - 0.0)
         for i in range(39)], color=ORANGE, width=3, dash=True, head=True)
for a in (75, 45, 20, -20, -45, -75):
    near = a in (20, 45)
    cone(s, rx + 0.25 * math.cos(math.radians(a)), ry - 0.2 * math.sin(math.radians(a)), a, 1.5, 0.95,
         RED if near else T2, alpha=0.35 if near else 0.13)
robot_top(s, rx, ry, 0.62)
shape(s, MSO_SHAPE.OVAL, cyl_x - cyl_r, cyl_y - cyl_r, 2 * cyl_r, 2 * cyl_r, fill=CYL)
apriltag(s, 6.65, 4.2, 0.5, border=GREEN)
arrow(s, rx + 0.4, ry, rx + 1.6, ry, color=GREEN, width=3.5)
text(s, rx + 0.55, ry - 0.4, 1.5, 0.3, "tag pulls", size=14, bold=True, color=GREEN)
arrow(s, rx + 0.1, ry + 0.3, rx + 0.4, ry + 1.05, color=RED, width=3.5)
text(s, 0.85, ry + 1.2, 2.0, 0.3, "obstacle pushes", size=14, bold=True, color=RED)
text(s, 3.6, 5.85, 3.9, 0.5, "one smooth arc round the cylinder,\nthen back on course", size=12,
     color=ORANGE, align=PP_ALIGN.CENTER)

RX = 8.1
fb = box(s, RX, 1.95, 4.55, 1.35, fill=BUS_BG, line=BUS, line_w=1.25, radius=0.08)
rich(s, RX + 0.2, 2.1, 4.2, 1.1, [
    [("turn ", True, INK, MONO), ("= ", False, MUTED, MONO), ("pull", True, GREEN, MONO),
     (" × (1 − front)", False, INK, MONO)],
    [("       + ", False, MUTED, MONO), ("push", True, RED, MONO)],
    [("speed", True, INK, MONO), (" = to tag × (1 − front)", False, INK, MONO)],
], size=14, space_after=3)
rich(s, RX, 3.55, 4.6, 2.9, [
    [("Crossed wires. ", True, INK), ("Left sensors turn it right, right sensors turn it left.", False, INK)],
    [("No modes, no plan. ", True, INK), ("The same sum on every tick, 20× per second.", False, INK)],
    [("Tag out of sight? ", True, INK), ("It steers by where the tag was (IMU heading) for up to 10 s.", False, INK)],
], size=15, space_after=10)
text(s, RX, 5.95, 4.6, 0.6, "A Braitenberg vehicle: sensors wired straight to the steering.",
     size=13, color=MUTED)


# =============================================================================
# 12 — hardware: one small process per device
# =============================================================================
s = new_slide("Hardware: one small process per device", "Tier 1 · hardware")
text(s, 0.7, 1.95, 3.3, 0.35, "Sensors publish", size=17, bold=True, color=T1)
sensors = [("camera", "images, 20/s"), ("range × 6", "gaps, 10/s"), ("IMU", "heading, 20/s"),
           ("cargo sensor", "stone colour"), ("battery", "level, charging")]
for i, (name, sub) in enumerate(sensors):
    y = 2.45 + i * 0.68
    b = box(s, 0.7, y, 3.0, 0.54, fill=T1_BG, line=T1, line_w=1.5, radius=0.2)
    rich(s, 0.88, y + 0.13, 2.8, 0.3, [[(name + "  ", True, INK), (sub, False, MUTED)]], size=13,
         space_after=0)
    arrow(s, 3.72, y + 0.27, 4.35, y + 0.27, color=T1, width=1.75)
def broker_bar(x, y, h):
    b = box(s, x, y, 0.72, h, fill=BUS_BG, line=BUS, line_w=1.25, radius=0.25)
    label(b, "broker", size=11, color=INK)


broker_bar(4.37, 2.45, 3.26)
broker_bar(7.25, 2.45, 1.22)
for i in range(2):
    arrow(s, 7.99, 2.72 + i * 0.68, 8.33, 2.72 + i * 0.68, color=T1, width=1.75)

robot_side(s, 5.6, 3.9, w=1.7, h=0.85, cargo=GREEN)
text(s, 5.25, 5.0, 2.4, 0.3, "Pioneer P3DX", size=13, color=MUTED, align=PP_ALIGN.CENTER)

text(s, 8.35, 1.95, 3.3, 0.35, "Actuators obey", size=17, bold=True, color=T1)
for i, (name, sub) in enumerate([("base", "{v, w} → two wheel speeds"), ("gripper", "load / unload a stone")]):
    y = 2.45 + i * 0.68
    box(s, 8.35, y, 3.4, 0.54, fill=T1_BG, line=T1, line_w=1.5, radius=0.2)
    rich(s, 8.53, y + 0.13, 3.2, 0.3, [[(name + "  ", True, INK), (sub, False, MUTED)]], size=13,
         space_after=0)
wd = box(s, 8.35, 3.95, 4.3, 1.05, fill=PAPER, line=RED, line_w=1.75, radius=0.1)
rich(s, 8.55, 4.07, 3.95, 0.9, [
    [("Watchdog: ", True, RED), ("no command for 0.5 s → the base stops the wheels.", False, INK)],
    [("Empty battery → the wheels stop too.", False, MUTED)],
], size=13, space_after=4)
rich(s, 8.35, 5.25, 4.35, 1.0, [
    [("Another robot = one profile file. ", True, INK),
     ("The DR20 runs the same code with ", False, INK), ("robots/dr20.toml", False, T1, MONO), (".", False, INK)],
], size=13)

simb = box(s, 0.7, 6.05, 7.0, 0.5, fill=SIM_BG, line=SIM, line_w=2)
label(simb, "CoppeliaSim: only tier 1 talks to the simulator", size=13, color=INK)
for x in (2.2, 6.45):
    arrow(s, x, 5.75, x, 6.03, color=SIM, width=2)
    arrow(s, x, 6.03, x, 5.75, color=SIM, width=2)


# =============================================================================
# the end
# =============================================================================
title_slide("The end", "Thank you", "Questions?", sub_color=ORANGE)


# =============================================================================
# footers: page numbers on every slide, the title on all but the first
# =============================================================================
N = len(prs.slides)
for i, sl in enumerate(prs.slides, start=1):
    text(sl, 12.1, 6.95, 0.6, 0.3, f"{i} / {N}", size=11, color=MUTED, align=PP_ALIGN.RIGHT)
    if i > 1:
        text(sl, 0.7, 6.95, 6, 0.3, "Diamond in the rough", size=11, color=MUTED)

prs.save(OUT)
print(f"wrote {OUT}")


# --- PDF for viewing without PowerPoint (macOS: rendered with Quick Look) -----
def export_pdf(pptx_path, pdf_path, px=2400):
    """Render every slide to an image with `qlmanage` and join them into one PDF.

    Quick Look only draws a file's first slide, so each slide is saved on its own first.
    The pages are images: fine for viewing, but the text can't be selected.
    """
    import shutil
    import subprocess
    import tempfile

    from PIL import Image

    if shutil.which("qlmanage") is None:
        print("no qlmanage (not macOS?): skipping the PDF")
        return
    n = len(Presentation(pptx_path).slides)
    pages = []
    with tempfile.TemporaryDirectory() as tmp:
        for i in range(n):
            one = Presentation(pptx_path)
            ids = one.slides._sldIdLst
            for j, sid in reversed(list(enumerate(list(ids)))):
                if j != i:
                    ids.remove(sid)
            single = Path(tmp) / f"slide{i + 1}.pptx"
            one.save(single)
            subprocess.run(["qlmanage", "-t", "-s", str(px), "-o", tmp, str(single)],
                           check=True, capture_output=True)
            pages.append(Image.open(f"{single}.png").convert("RGB"))
    pages[0].save(pdf_path, save_all=True, append_images=pages[1:], resolution=180)
    print(f"wrote {pdf_path}")
    return pages


if __name__ == "__main__":
    import sys

    pages = export_pdf(OUT, OUT.with_suffix(".pdf"))
    if pages and len(sys.argv) > 1:  # e.g. `make_slides.py /tmp/preview`: also save each page as PNG
        d = Path(sys.argv[1])
        d.mkdir(parents=True, exist_ok=True)
        for i, im in enumerate(pages, start=1):
            im.resize((im.width // 2, im.height // 2)).save(d / f"slide{i:02d}.png")
