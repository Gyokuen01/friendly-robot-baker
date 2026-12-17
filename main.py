#!/usr/bin/env python3
"""A friendly robot baker, drawn with nothing but the standard library.

The scene is rasterised by hand at twice the final resolution (simple
scanline fills for ellipses and polygons), box-downsampled to 1024x1024,
and written out with a tiny hand-rolled PNG encoder (zlib + struct).
No third-party packages, no external binaries, no network, and fully
deterministic: two runs produce byte-identical files.
"""

import math
import os
import struct
import zlib

SIZE = 1024          # final image is SIZE x SIZE
SS = 2               # supersampling factor while drawing
W = SIZE * SS        # internal canvas width/height

# ---------------------------------------------------------------- palette
INK = (38, 50, 56)          # soft dark-teal outline
WALL_TOP = (252, 224, 174)
WALL_BOT = (240, 172, 112)
ARCH = (43, 105, 100)       # deep teal alcove behind the robot
ARCH_IN = (63, 133, 126)
ARCH_RIM = (255, 240, 210)
FLOOR = (150, 90, 54)
FLOOR_DARK = (122, 70, 40)
RUG = (196, 84, 66)
RUG_IN = (224, 124, 84)
ENAMEL = (252, 248, 238)    # robot shell
ENAMEL_SHADE = (205, 219, 214)
TEAL = (34, 128, 128)
TEAL_DARK = (22, 92, 96)
ORANGE = (246, 142, 60)
FACE = (22, 47, 54)         # face screen
CHEEK = (250, 150, 140)
APRON = (255, 252, 242)
APRON_SHADE = (232, 222, 200)
RED = (212, 70, 62)
CRUST = (198, 118, 44)      # sourdough
CRUST_DARK = (140, 72, 26)
CRUST_LIGHT = (236, 168, 86)
SCORE = (252, 226, 172)     # pale scoring slashes
FLOUR = (255, 253, 246)
TRAY = (176, 188, 192)
TRAY_DARK = (110, 128, 134)
SACK = (222, 192, 146)
SACK_DARK = (182, 148, 102)
CREAM = (255, 244, 214)


# ---------------------------------------------------------------- canvas
class Canvas:
    """An RGB framebuffer with scanline shape fills.

    All public coordinates are in final-image space (0..1024); they are
    scaled by SS internally so edges antialias on downsampling.
    """

    def __init__(self):
        self.px = bytearray(W * W * 3)

    # -- low level ------------------------------------------------------
    def _span(self, y, x0, x1, color, alpha):
        """Fill one horizontal run on internal row y."""
        if y < 0 or y >= W:
            return
        x0 = max(0, x0)
        x1 = min(W - 1, x1)
        if x1 < x0:
            return
        base = (y * W + x0) * 3
        n = x1 - x0 + 1
        if alpha >= 1.0:
            self.px[base:base + n * 3] = bytes(color) * n
        else:
            r, g, b = color
            ia = 1.0 - alpha
            px = self.px
            for i in range(base, base + n * 3, 3):
                px[i] = int(r * alpha + px[i] * ia)
                px[i + 1] = int(g * alpha + px[i + 1] * ia)
                px[i + 2] = int(b * alpha + px[i + 2] * ia)

    # -- shapes ---------------------------------------------------------
    def rect(self, x, y, w, h, color, alpha=1.0):
        y0, y1 = int(y * SS), int((y + h) * SS) - 1
        x0, x1 = int(x * SS), int((x + w) * SS) - 1
        for yy in range(y0, y1 + 1):
            self._span(yy, x0, x1, color, alpha)

    def ellipse(self, cx, cy, rx, ry, color, alpha=1.0):
        cx, cy, rx, ry = cx * SS, cy * SS, rx * SS, ry * SS
        y0, y1 = int(cy - ry), int(cy + ry)
        for yy in range(y0, y1 + 1):
            t = (yy + 0.5 - cy) / ry
            if abs(t) >= 1.0:
                continue
            half = rx * math.sqrt(1.0 - t * t)
            self._span(yy, int(cx - half), int(cx + half), color, alpha)

    def circle(self, cx, cy, r, color, alpha=1.0):
        self.ellipse(cx, cy, r, r, color, alpha)

    def poly(self, pts, color, alpha=1.0):
        """Scanline polygon fill (even-odd), points in image space."""
        sp = [(x * SS, y * SS) for x, y in pts]
        ys = [p[1] for p in sp]
        y0, y1 = int(min(ys)), int(max(ys))
        n = len(sp)
        for yy in range(y0, y1 + 1):
            yc = yy + 0.5
            nodes = []
            for i in range(n):
                x1, y1p = sp[i]
                x2, y2p = sp[(i + 1) % n]
                if (y1p <= yc < y2p) or (y2p <= yc < y1p):
                    nodes.append(x1 + (yc - y1p) * (x2 - x1) / (y2p - y1p))
            nodes.sort()
            for i in range(0, len(nodes) - 1, 2):
                self._span(yy, int(nodes[i]), int(nodes[i + 1]), color, alpha)

    def capsule(self, x1, y1, x2, y2, r, color, alpha=1.0):
        """Thick line segment with round caps, stamped with circles."""
        dist = math.hypot(x2 - x1, y2 - y1)
        steps = max(2, int(dist / max(1.0, r * 0.35)))
        for i in range(steps + 1):
            t = i / steps
            self.circle(x1 + (x2 - x1) * t, y1 + (y2 - y1) * t, r, color, alpha)

    def curve(self, pts, r, color, alpha=1.0):
        """Smooth thick curve through points (Catmull-Rom sampling)."""
        samples = catmull(pts, closed=False, per=14)
        for x, y in samples:
            self.circle(x, y, r, color, alpha)

    def rounded_rect(self, x, y, w, h, rad, color, alpha=1.0):
        self.rect(x + rad, y, w - 2 * rad, h, color, alpha)
        self.rect(x, y + rad, w, h - 2 * rad, color, alpha)
        for cx, cy in ((x + rad, y + rad), (x + w - rad, y + rad),
                       (x + rad, y + h - rad), (x + w - rad, y + h - rad)):
            self.circle(cx, cy, rad, color, alpha)


def catmull(pts, closed=True, per=12):
    """Sample a Catmull-Rom spline through pts."""
    if closed:
        ext = [pts[-1]] + list(pts) + [pts[0], pts[1]]
    else:
        ext = [pts[0]] + list(pts) + [pts[-1]]
    out = []
    for i in range(len(ext) - 3):
        p0, p1, p2, p3 = ext[i:i + 4]
        for j in range(per):
            t = j / per
            t2, t3 = t * t, t * t * t
            out.append((
                0.5 * ((2 * p1[0]) + (-p0[0] + p2[0]) * t
                       + (2 * p0[0] - 5 * p1[0] + 4 * p2[0] - p3[0]) * t2
                       + (-p0[0] + 3 * p1[0] - 3 * p2[0] + p3[0]) * t3),
                0.5 * ((2 * p1[1]) + (-p0[1] + p2[1]) * t
                       + (2 * p0[1] - 5 * p1[1] + 4 * p2[1] - p3[1]) * t2
                       + (-p0[1] + 3 * p1[1] - 3 * p2[1] + p3[1]) * t3),
            ))
    if closed:
        out.append(out[0])
    else:
        out.append(pts[-1])
    return out


def rot(pts, cx, cy, deg):
    """Rotate points around (cx, cy) by deg degrees."""
    a = math.radians(deg)
    ca, sa = math.cos(a), math.sin(a)
    return [(cx + (x - cx) * ca - (y - cy) * sa,
             cy + (x - cx) * sa + (y - cy) * ca) for x, y in pts]


def blob_pts(cx, cy, rx, ry, wobbles):
    """A wobbly closed outline: radius modulated by a few sine terms."""
    pts = []
    for i in range(72):
        a = 2 * math.pi * i / 72
        m = 1.0
        for freq, amp, phase in wobbles:
            m += amp * math.sin(freq * a + phase)
        pts.append((cx + rx * m * math.cos(a), cy + ry * m * math.sin(a)))
    return pts


def lerp_color(c1, c2, t):
    return tuple(int(a + (b - a) * t) for a, b in zip(c1, c2))


# ---------------------------------------------------------------- scene
def draw_background(cv):
    # warm wall, vertical gradient
    for y in range(SIZE):
        t = y / SIZE
        cv.rect(0, y, SIZE, 1, lerp_color(WALL_TOP, WALL_BOT, t))
    # teal alcove arch behind the robot so the silhouette pops
    cv.rounded_rect(120, 70, 784, 800, 392, ARCH_RIM)
    cv.rounded_rect(140, 90, 744, 780, 372, ARCH)
    cv.rounded_rect(168, 118, 688, 752, 344, ARCH_IN)
    # soft glow high in the arch
    for i in range(9, 0, -1):
        cv.ellipse(512, 330, 60 * i, 46 * i, (255, 226, 170), alpha=0.022)
    # wooden floor with plank seams
    cv.rect(0, 852, SIZE, SIZE - 852, FLOOR)
    cv.rect(0, 852, SIZE, 8, FLOOR_DARK)
    for x in range(64, SIZE, 128):
        cv.rect(x, 860, 5, SIZE - 860, FLOOR_DARK, alpha=0.55)
    cv.rect(0, 936, SIZE, 5, FLOOR_DARK, alpha=0.45)
    # round rug under the robot
    cv.ellipse(512, 930, 360, 62, RUG)
    cv.ellipse(512, 930, 300, 48, RUG_IN)
    cv.ellipse(512, 930, 220, 34, RUG)
    # string lights swooping across the top corners
    for side in (-1, 1):
        pts = [(512 + side * 512, 6), (512 + side * 380, 66),
               (512 + side * 250, 40), (512 + side * 140, 78)]
        cv.curve(pts, 3, INK, alpha=0.65)
        for i in range(1, 9):
            t = i / 9
            # point on the swoop, roughly
            x = 512 + side * (512 - 372 * t)
            y = 6 + 62 * math.sin(math.pi * t) + 10 * t
            cv.circle(x, y + 12, 11, (255, 196, 92))
            cv.circle(x - 3, y + 8, 4, CREAM)
    # two little jars on wall shelves, kept quiet at the edges
    for sx, jar in ((58, TEAL), (966, RED)):
        cv.rect(sx - 52, 470, 104, 12, FLOOR_DARK)
        cv.rounded_rect(sx - 30, 396, 60, 76, 14, jar)
        cv.rect(sx - 34, 386, 68, 16, FLOOR_DARK)
        cv.ellipse(sx - 12, 424, 9, 22, FLOUR, alpha=0.35)


def draw_shadow(cv):
    cv.ellipse(530, 922, 285, 40, (60, 34, 20), alpha=0.30)
    cv.ellipse(530, 918, 225, 30, (60, 34, 20), alpha=0.25)


def draw_flour_sack(cv):
    """Tipped flour sack at the robot's feet, spilling a white puddle."""
    # spill first (under everything)
    cv.poly(blob_pts(806, 928, 150, 30, [(3, 0.16, 1.0), (5, 0.08, 0.0)]),
            FLOUR, alpha=0.95)
    cv.poly(blob_pts(742, 940, 90, 20, [(4, 0.18, 2.0)]), FLOUR, alpha=0.8)
    # sack body, leaning
    body = [(788, 806), (866, 792), (900, 852), (892, 922),
            (806, 934), (764, 884), (768, 832)]
    cv.poly(catmull(body), INK)
    inner = [(x + (838 - x) * 0.055, y + (866 - y) * 0.055) for x, y in body]
    cv.poly(catmull(inner), SACK)
    shade = [(866, 792), (900, 852), (892, 922), (848, 930), (852, 848)]
    cv.poly(catmull(shade), SACK_DARK, alpha=0.75)
    # folded-open mouth with flour heaped inside
    cv.ellipse(828, 800, 52, 20, INK)
    cv.ellipse(828, 798, 46, 16, SACK_DARK)
    cv.ellipse(824, 794, 38, 14, FLOUR)
    cv.circle(806, 788, 13, FLOUR)
    cv.circle(840, 786, 11, FLOUR)
    # red stripe + a simple wheat mark so it reads as a flour sack
    cv.poly([(778, 858), (896, 848), (898, 884), (780, 894)], RED)
    draw_text(cv, "FLOUR", 838, 870, 3.1, CREAM)
    cv.capsule(838, 884, 838, 922, 4, SACK_DARK)
    for dy in (0, 12, 24):
        cv.capsule(838, 892 + dy, 820, 882 + dy, 4, SACK_DARK)
        cv.capsule(838, 892 + dy, 856, 882 + dy, 4, SACK_DARK)
    # flour dusting down the front
    for x, y, r in ((800, 830, 16), (862, 836, 12), (818, 906, 14)):
        cv.circle(x, y, r, FLOUR, alpha=0.55)


def draw_robot_body(cv):
    cx = 566
    # stubby legs and big boots
    for lx in (cx - 88, cx + 88):
        cv.rounded_rect(lx - 34, 812, 68, 74, 26, INK)
        cv.rounded_rect(lx - 28, 818, 56, 62, 22, TEAL_DARK)
        cv.ellipse(lx, 902, 66, 30, INK)
        cv.ellipse(lx, 896, 60, 27, ORANGE)
        cv.ellipse(lx - 16, 886, 26, 10, (255, 196, 130))
        cv.circle(lx + 30, 884, 9, FLOUR, alpha=0.8)   # flour on the boot
    # round enamel body (outline pass, then shell, then shading)
    cv.ellipse(cx, 672, 196, 212, INK)
    cv.ellipse(cx, 672, 188, 204, ENAMEL)
    cv.ellipse(cx + 96, 700, 104, 178, ENAMEL_SHADE, alpha=0.32)
    cv.ellipse(cx - 104, 590, 62, 104, FLOUR, alpha=0.5)   # shell highlight
    # teal belly band peeking at the sides
    cv.ellipse(cx - 168, 706, 34, 96, TEAL)
    cv.ellipse(cx + 168, 706, 34, 96, TEAL)
    # apron: bib, skirt, straps, pocket, red trim
    apron = [(cx - 118, 540), (cx + 118, 540), (cx + 148, 700),
             (cx + 128, 838), (cx - 128, 838), (cx - 148, 700)]
    cv.poly(catmull(apron), INK)
    inner = [(x + (cx - x) * 0.045, y + (690 - y) * 0.045) for x, y in apron]
    cv.poly(catmull(inner), APRON)
    cv.poly([(cx - 140, 700), (cx + 140, 700), (cx + 132, 838),
             (cx - 132, 838)], APRON_SHADE, alpha=0.35)
    cv.capsule(cx - 104, 548, cx - 58, 478, 13, RED)       # neck straps
    cv.capsule(cx + 104, 548, cx + 58, 478, 13, RED)
    cv.rect(cx - 126, 686, 252, 14, RED)                   # waistband
    # apron pocket
    cv.rounded_rect(cx - 64, 738, 128, 84, 16, INK)
    cv.rounded_rect(cx - 58, 744, 116, 72, 13, APRON_SHADE)
    cv.rect(cx - 58, 744, 116, 12, RED)
    # flour handprint low on the apron: palm + four finger dots
    cv.ellipse(cx - 104, 796, 19, 23, FLOUR, alpha=0.85)
    for dx, dy in ((-19, -29), (-7, -37), (7, -37), (19, -29)):
        cv.ellipse(cx - 104 + dx, 796 + dy, 7, 12, FLOUR, alpha=0.85)
    # little red heart stitched on the pocket
    cv.circle(cx - 13, 778, 14, RED)
    cv.circle(cx + 13, 778, 14, RED)
    cv.poly([(cx - 25, 784), (cx + 25, 784), (cx, 816)], RED)
    # scattered flour smudges
    for x, y, r in ((cx + 96, 612, 18), (cx - 40, 806, 15), (cx + 112, 788, 12)):
        cv.circle(x, y, r, FLOUR, alpha=0.6)
    # neck ring + chest light
    cv.rounded_rect(cx - 62, 452, 124, 42, 18, INK)
    cv.rounded_rect(cx - 56, 458, 112, 30, 14, TEAL_DARK)
    cv.circle(cx, 556, 15, INK)
    cv.circle(cx, 556, 11, (255, 196, 92))
    cv.circle(cx - 4, 552, 4, CREAM)


def draw_robot_head(cv):
    cx, cy = 566, 322
    # ear knobs
    for ex in (cx - 196, cx + 196):
        cv.circle(ex, cy + 16, 40, INK)
        cv.circle(ex, cy + 16, 33, ORANGE)
        cv.circle(ex, cy + 16, 16, TEAL_DARK)
        cv.circle(ex - 10, cy + 2, 8, (255, 205, 150))
    # head shell: big rounded dome
    cv.rounded_rect(cx - 192, cy - 162, 384, 324, 150, INK)
    cv.rounded_rect(cx - 184, cy - 154, 368, 308, 144, ENAMEL)
    cv.ellipse(cx + 118, cy + 66, 78, 120, ENAMEL_SHADE, alpha=0.5)
    cv.ellipse(cx - 118, cy - 96, 66, 44, FLOUR, alpha=0.55)
    # face screen
    cv.rounded_rect(cx - 152, cy - 108, 304, 238, 104, INK)
    cv.rounded_rect(cx - 145, cy - 101, 290, 224, 98, FACE)
    cv.ellipse(cx - 84, cy - 58, 74, 34, (120, 190, 200), alpha=0.20)
    # raised proud eyebrows
    cv.curve([(cx - 118, cy - 66), (cx - 76, cy - 88), (cx - 34, cy - 70)],
             7, CREAM)
    cv.curve([(cx + 34, cy - 70), (cx + 76, cy - 88), (cx + 118, cy - 66)],
             7, CREAM)
    # huge eyes, pupils glancing up-left at the loaf
    for ex in (cx - 76, cx + 76):
        cv.ellipse(ex, cy - 6, 47, 58, INK)
        cv.ellipse(ex, cy - 6, 42, 53, FLOUR)
        cv.ellipse(ex - 13, cy - 22, 23, 30, (30, 36, 44))
        cv.circle(ex - 20, cy - 36, 10, FLOUR)
        cv.circle(ex - 4, cy - 10, 5, FLOUR)
    # rosy cheeks, one dusted with flour
    cv.ellipse(cx - 112, cy + 62, 30, 19, CHEEK, alpha=0.9)
    cv.ellipse(cx + 112, cy + 62, 30, 19, CHEEK, alpha=0.9)
    cv.circle(cx + 104, cy + 54, 13, FLOUR, alpha=0.85)
    cv.circle(cx + 122, cy + 68, 9, FLOUR, alpha=0.8)
    # tiny nose dot + wide open proud grin
    cv.circle(cx, cy + 34, 7, ORANGE)
    mouth = [(cx - 52, cy + 58), (cx + 52, cy + 58),
             (cx + 34, cy + 104), (cx - 34, cy + 104)]
    cv.poly(catmull(mouth), INK)
    inner = [(x + (cx - x) * 0.10, y + (cy + 78 - y) * 0.10) for x, y in mouth]
    cv.poly(catmull(inner), (146, 52, 48))
    cv.ellipse(cx, cy + 94, 26, 12, (240, 128, 120))       # tongue
    cv.rect(cx - 40, cy + 60, 80, 13, FLOUR)               # top teeth
    # flour splodge on the shell + a stray puff on the chin
    cv.poly(blob_pts(cx - 150, cy + 108, 34, 24, [(3, 0.25, 0.5)]),
            FLOUR, alpha=0.9)
    cv.circle(cx + 148, cy - 118, 12, FLOUR, alpha=0.85)
    # a stray flour puff clinging to the shell by the ear
    cv.circle(cx - 168, cy - 52, 11, FLOUR, alpha=0.85)


def draw_chef_hat(cv):
    """A chef hat worn at a jaunty, slipping tilt."""
    cx, cy, tilt = 452, 168, -16
    # puffy crown: overlapping circles, outlined then filled
    puffs = [(-96, -34, 58), (-34, -72, 72), (38, -70, 68),
             (98, -30, 54), (0, -26, 78)]
    for dx, dy, r in puffs:
        x, y = rot([(cx + dx, cy + dy)], cx, cy, tilt)[0]
        cv.circle(x, y, r + 7, INK)
    for dx, dy, r in puffs:
        x, y = rot([(cx + dx, cy + dy)], cx, cy, tilt)[0]
        cv.circle(x, y, r, FLOUR)
    for dx, dy, r in ((58, -18, 44), (104, -8, 34)):
        x, y = rot([(cx + dx, cy + dy)], cx, cy, tilt)[0]
        cv.circle(x, y, r, (226, 230, 228), alpha=0.8)
    # band
    band = [(cx - 128, cy + 6), (cx + 128, cy + 6),
            (cx + 118, cy + 66), (cx - 118, cy + 66)]
    cv.poly(rot(band, cx, cy, tilt), INK)
    band_in = [(cx - 120, cy + 13), (cx + 120, cy + 13),
               (cx + 111, cy + 59), (cx - 111, cy + 59)]
    cv.poly(rot(band_in, cx, cy, tilt), FLOUR)
    stripe = [(cx - 118, cy + 44), (cx + 118, cy + 44),
              (cx + 115, cy + 58), (cx - 115, cy + 58)]
    cv.poly(rot(stripe, cx, cy, tilt), (226, 230, 228))
    # flour dust + a smudge of dough on the crown
    for dx, dy, r in ((-70, -70, 20), (26, -96, 15)):
        x, y = rot([(cx + dx, cy + dy)], cx, cy, tilt)[0]
        cv.circle(x, y, r, (255, 255, 255), alpha=0.9)
    x, y = rot([(cx - 118, cy - 44)], cx, cy, tilt)[0]
    cv.circle(x, y, 10, (255, 255, 255), alpha=0.9)


def draw_arms_behind(cv):
    """Arms reaching forward to the tray (drawn before the loaf)."""
    # left arm stretched long, right arm short: the tray is heavy!
    for pts in ([(404, 566), (300, 612), (196, 646)],
                [(724, 566), (706, 620), (664, 650)]):
        cv.curve(pts, 34, INK)
        cv.curve(pts, 27, TEAL)
        cv.curve([(x - 6, y - 8) for x, y in pts], 10, (86, 176, 170),
                 alpha=0.8)
    # shoulder joints
    for sx, sy in ((404, 566), (724, 566)):
        cv.circle(sx, sy, 44, INK)
        cv.circle(sx, sy, 37, ORANGE)
        cv.circle(sx - 12, sy - 14, 12, (255, 205, 150))


def draw_loaf(cv):
    """The star: one side ballooned huge, the other sadly deflated."""
    outline = [(196, 636), (184, 528), (224, 444), (296, 402),
               (394, 390), (472, 424), (522, 492), (566, 562),
               (600, 622), (556, 652), (420, 662), (282, 658)]
    cv.poly(catmull(outline), INK)
    inner = [(x + (400 - x) * 0.035, y + (545 - y) * 0.045)
             for x, y in outline]
    cv.poly(catmull(inner), CRUST)
    # baked shading: dark base, glowing crown, deflated grey-brown side
    cv.ellipse(400, 648, 205, 42, CRUST_DARK, alpha=0.55)
    cv.ellipse(330, 472, 138, 76, CRUST_LIGHT, alpha=0.85)
    cv.ellipse(300, 448, 88, 46, (248, 196, 116), alpha=0.9)
    cv.ellipse(552, 580, 66, 52, (168, 116, 72), alpha=0.85)
    # the sagging fold where the loaf gave up
    cv.curve([(492, 470), (528, 532), (540, 598)], 9, CRUST_DARK, alpha=0.8)
    cv.curve([(516, 486), (552, 542), (566, 600)], 7, CRUST_DARK, alpha=0.6)
    # proud scoring slashes across the giant dome
    for sx, sy, ang in ((262, 500, -32), (338, 452, -26), (420, 462, -18)):
        slash = [(sx - 48, sy), (sx, sy - 12), (sx + 48, sy), (sx, sy + 10)]
        cv.poly(rot(catmull(slash, per=8), sx, sy, ang), SCORE)
        lip = [(sx - 46, sy + 12), (sx, sy + 24), (sx + 46, sy + 12),
               (sx, sy + 30)]
        cv.poly(rot(catmull(lip, per=8), sx, sy, ang), CRUST_DARK, alpha=0.55)
    # flour dusting on the crust
    for x, y, r in ((238, 560, 26), (452, 528, 20), (356, 424, 17),
                    (520, 612, 15)):
        cv.poly(blob_pts(x, y, r, r * 0.62, [(3, 0.28, x)]),
                FLOUR, alpha=0.75)
    # steam curls rising off the hot loaf, kept clear of the face
    for sx, sway in ((238, -14), (318, 12)):
        pts = [(sx, 384), (sx + sway, 344), (sx - sway, 312), (sx + sway, 286)]
        cv.curve(pts, 10, FLOUR, alpha=0.50)
        cv.curve(pts, 5, FLOUR, alpha=0.70)


def draw_tray_and_hands(cv):
    # forearms supporting the tray from below, in front of the apron
    for pts in ([(196, 682), (300, 716), (430, 734)],
                [(648, 686), (596, 714), (540, 728)]):
        cv.curve(pts, 27, INK)
        cv.curve(pts, 20, TEAL)
        cv.curve([(x, y - 9) for x, y in pts], 8, (86, 176, 170), alpha=0.8)
    # tray: rim ellipse, inner surface, front lip
    cv.ellipse(408, 668, 268, 44, INK)
    cv.ellipse(408, 664, 260, 40, TRAY_DARK)
    cv.ellipse(408, 658, 244, 34, TRAY)
    cv.ellipse(330, 650, 130, 18, (216, 228, 232), alpha=0.8)
    # the deflated end of the loaf flops sadly over the tray's front edge
    flap = [(542, 612), (612, 618), (630, 678), (596, 730),
            (556, 700), (538, 652)]
    cv.poly(catmull(flap), INK)
    flap_in = [(x + (586 - x) * 0.09, y + (672 - y) * 0.09) for x, y in flap]
    cv.poly(catmull(flap_in), (198, 134, 80))
    cv.poly(blob_pts(578, 656, 20, 12, [(3, 0.28, 2.0)]), FLOUR, alpha=0.7)
    cv.ellipse(584, 700, 26, 20, (168, 116, 72), alpha=0.8)
    cv.curve([(566, 634), (588, 672), (592, 706)], 6, CRUST_DARK, alpha=0.7)
    cv.curve([(594, 632), (610, 664), (610, 694)], 5, CRUST_DARK, alpha=0.55)
    # crumbs that escaped
    for x, y, r in ((238, 664, 8), (596, 658, 7), (520, 674, 6),
                    (316, 678, 6)):
        cv.circle(x, y, r, CRUST)
    # mitten hands gripping the tray rim, fingers curled over the top
    for hx, hy, flip in ((168, 656, 1), (664, 660, -1)):
        cv.ellipse(hx, hy, 42, 36, INK)
        cv.ellipse(hx, hy, 35, 29, ENAMEL)
        cv.ellipse(hx + flip * 12, hy + 12, 20, 14, ENAMEL_SHADE, alpha=0.7)
        for i in range(3):
            fx = hx + flip * (6 + i * 17)
            cv.ellipse(fx, hy - 26, 12, 17, INK)
            cv.ellipse(fx, hy - 27, 9, 14, ENAMEL)
        cv.circle(hx - flip * 14, hy - 8, 10, FLOUR, alpha=0.9)


# tiny 5x7 bitmap font, just the glyphs the speech burst needs
FONT = {
    "T": ["#####", "..#..", "..#..", "..#..", "..#..", "..#..", "..#.."],
    "A": [".###.", "#...#", "#...#", "#####", "#...#", "#...#", "#...#"],
    "D": ["####.", "#...#", "#...#", "#...#", "#...#", "#...#", "####."],
    "-": [".....", ".....", ".....", "#####", ".....", ".....", "....."],
    "!": ["..#..", "..#..", "..#..", "..#..", "..#..", ".....", "..#.."],
    "F": ["#####", "#....", "#....", "####.", "#....", "#....", "#...."],
    "L": ["#....", "#....", "#....", "#....", "#....", "#....", "#####"],
    "O": [".###.", "#...#", "#...#", "#...#", "#...#", "#...#", ".###."],
    "U": ["#...#", "#...#", "#...#", "#...#", "#...#", "#...#", ".###."],
    "R": ["####.", "#...#", "#...#", "####.", "#.#..", "#..#.", "#...#"],
}


def draw_text(cv, text, cx, cy, scale, color, tilt=0):
    w = len(text) * 6 * scale - scale
    x0, y0 = cx - w / 2, cy - 7 * scale / 2
    for ci, ch in enumerate(text):
        glyph = FONT[ch]
        for row in range(7):
            for col in range(5):
                if glyph[row][col] == "#":
                    px = x0 + (ci * 6 + col) * scale
                    py = y0 + row * scale
                    cell = [(px, py), (px + scale + 1, py),
                            (px + scale + 1, py + scale + 1),
                            (px, py + scale + 1)]
                    cv.poly(rot(cell, cx, cy, tilt), color)


def draw_burst(cv):
    """Comic 'TA-DA!' starburst, top right."""
    cx, cy = 818, 168
    pts = []
    for i in range(24):
        a = math.pi * i / 12
        r = 142 if i % 2 == 0 else 108
        pts.append((cx + r * 1.18 * math.cos(a), cy + r * 0.78 * math.sin(a)))
    cv.poly(rot(pts, cx, cy, -7), INK)
    inner = [(x + (cx - x) * 0.055, y + (cy - y) * 0.055) for x, y in pts]
    cv.poly(rot(inner, cx, cy, -7), CREAM)
    draw_text(cv, "TA-DA!", cx, cy, 6.0, RED, tilt=-7)


def draw_flour_air(cv):
    """Flour still floating in the air from the great bake."""
    motes = [(150, 300, 9), (210, 210, 7), (118, 440, 8), (700, 250, 8),
             (770, 360, 10), (880, 470, 7), (648, 150, 6), (300, 140, 7),
             (150, 760, 8), (700, 780, 7), (880, 640, 8), (96, 620, 6),
             (540, 120, 6), (420, 250, 6), (760, 560, 6), (240, 820, 7)]
    for x, y, r in motes:
        cv.circle(x, y, r, FLOUR, alpha=0.75)
        cv.circle(x - r * 0.3, y - r * 0.3, r * 0.45, (255, 255, 255),
                  alpha=0.9)
    # a few four-point sparkles of pride
    for x, y, r in ((196, 372, 20), (724, 430, 17), (640, 300, 14)):
        star = [(x, y - r), (x + r * 0.28, y - r * 0.28), (x + r, y),
                (x + r * 0.28, y + r * 0.28), (x, y + r),
                (x - r * 0.28, y + r * 0.28), (x - r, y),
                (x - r * 0.28, y - r * 0.28)]
        cv.poly(star, (255, 214, 110), alpha=0.95)


def render():
    cv = Canvas()
    draw_background(cv)
    draw_shadow(cv)
    draw_flour_sack(cv)
    draw_arms_behind(cv)
    draw_robot_body(cv)
    draw_robot_head(cv)
    draw_chef_hat(cv)
    draw_loaf(cv)
    draw_tray_and_hands(cv)
    draw_flour_air(cv)
    draw_burst(cv)
    return downsample(cv)


def downsample(cv):
    """Box-downsample the supersampled canvas to SIZE x SIZE RGB rows."""
    src = cv.px
    rows = []
    for y in range(SIZE):
        row = bytearray(SIZE * 3)
        top = (2 * y) * W * 3
        bot = (2 * y + 1) * W * 3
        for x in range(SIZE):
            i = top + 6 * x
            j = bot + 6 * x
            o = 3 * x
            row[o] = (src[i] + src[i + 3] + src[j] + src[j + 3] + 2) >> 2
            row[o + 1] = (src[i + 1] + src[i + 4] + src[j + 1]
                          + src[j + 4] + 2) >> 2
            row[o + 2] = (src[i + 2] + src[i + 5] + src[j + 2]
                          + src[j + 5] + 2) >> 2
        rows.append(bytes(row))
    return rows


# ---------------------------------------------------------------- PNG out
def png_bytes(rows):
    def chunk(tag, data):
        return (struct.pack(">I", len(data)) + tag + data
                + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))

    raw = b"".join(b"\x00" + row for row in rows)
    ihdr = struct.pack(">IIBBBBB", SIZE, SIZE, 8, 2, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", ihdr)
            + chunk(b"IDAT", zlib.compress(raw, 9))
            + chunk(b"IEND", b""))


def main():
    out_dir = os.environ.get("MAKEFUN_OUTPUT_DIR") or "/output"
    os.makedirs(out_dir, exist_ok=True)
    data = png_bytes(render())
    with open(os.path.join(out_dir, "entry.png"), "wb") as fh:
        fh.write(data)


if __name__ == "__main__":
    main()
