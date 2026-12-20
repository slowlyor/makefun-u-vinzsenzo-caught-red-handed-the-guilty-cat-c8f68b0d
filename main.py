#!/usr/bin/env python3
"""Caught Red-Handed: a guilty cat, a fallen mug, and a very weak alibi.

Pure standard library. Draws the whole scene with shape primitives on a
2x supersampled canvas, box-downscales for anti-aliasing, and encodes the
PNG by hand (zlib + struct). Deterministic: no randomness, no clock.
"""
import math
import os
import struct
import sys
import zlib

OUT_W = 1024
SS = 2                      # supersample factor
W = OUT_W * SS
H = OUT_W * SS


def hx(s):
    return (int(s[1:3], 16), int(s[3:5], 16), int(s[5:7], 16))


class Canvas:
    def __init__(self):
        self.px = bytearray(W * H * 3)

    def blend(self, x, y, color, alpha=1.0):
        if 0 <= x < W and 0 <= y < H:
            i = (y * W + x) * 3
            if alpha >= 1.0:
                self.px[i:i + 3] = bytes(color)
            else:
                for k in range(3):
                    self.px[i + k] = int(self.px[i + k] * (1 - alpha)
                                         + color[k] * alpha)

    def vgrad(self, y0, y1, top, bottom):
        for y in range(int(y0 * SS), int(y1 * SS)):
            t = (y / SS - y0) / max(1.0, y1 - y0)
            c = tuple(int(top[k] + (bottom[k] - top[k]) * t) for k in range(3))
            row = bytes(c) * W
            self.px[y * W * 3:(y + 1) * W * 3] = row

    def rect(self, x0, y0, x1, y1, color, alpha=1.0):
        for y in range(int(y0 * SS), int(y1 * SS)):
            for x in range(int(x0 * SS), int(x1 * SS)):
                self.blend(x, y, color, alpha)

    def ellipse(self, cx, cy, rx, ry, color, alpha=1.0):
        cx, cy, rx, ry = cx * SS, cy * SS, rx * SS, ry * SS
        for y in range(int(cy - ry), int(cy + ry) + 1):
            dy = (y - cy) / ry
            if abs(dy) > 1:
                continue
            half = rx * math.sqrt(1 - dy * dy)
            for x in range(int(cx - half), int(cx + half) + 1):
                self.blend(x, y, color, alpha)

    def ring(self, cx, cy, rx, ry, thick, color, alpha=1.0,
             a0=0.0, a1=math.tau):
        cx, cy, rx, ry, thick = (cx * SS, cy * SS, rx * SS, ry * SS,
                                 thick * SS)
        pad = thick + 2
        for y in range(int(cy - ry - pad), int(cy + ry + pad) + 1):
            for x in range(int(cx - rx - pad), int(cx + rx + pad) + 1):
                dx, dy = (x - cx) / rx, (y - cy) / ry
                d = math.sqrt(dx * dx + dy * dy)
                if abs(d - 1.0) * min(rx, ry) <= thick / 2:
                    ang = math.atan2(dy, dx) % math.tau
                    lo, hi = a0 % math.tau, a1 % math.tau
                    inside = (lo <= ang <= hi) if lo <= hi else \
                        (ang >= lo or ang <= hi)
                    if inside:
                        self.blend(x, y, color, alpha)

    def capsule(self, x0, y0, x1, y1, r, color, alpha=1.0):
        x0, y0, x1, y1, r = x0 * SS, y0 * SS, x1 * SS, y1 * SS, r * SS
        vx, vy = x1 - x0, y1 - y0
        length2 = vx * vx + vy * vy or 1.0
        for y in range(int(min(y0, y1) - r), int(max(y0, y1) + r) + 1):
            for x in range(int(min(x0, x1) - r), int(max(x0, x1) + r) + 1):
                t = max(0.0, min(1.0, ((x - x0) * vx + (y - y0) * vy)
                                 / length2))
                dx, dy = x - (x0 + t * vx), y - (y0 + t * vy)
                if dx * dx + dy * dy <= r * r:
                    self.blend(x, y, color, alpha)

    def poly(self, pts, color, alpha=1.0):
        pts = [(x * SS, y * SS) for x, y in pts]
        ys = [p[1] for p in pts]
        for y in range(int(min(ys)), int(max(ys)) + 1):
            nodes = []
            for i in range(len(pts)):
                x0, y0 = pts[i]
                x1, y1 = pts[(i + 1) % len(pts)]
                if (y0 <= y < y1) or (y1 <= y < y0):
                    nodes.append(x0 + (y - y0) / (y1 - y0) * (x1 - x0))
            nodes.sort()
            for i in range(0, len(nodes) - 1, 2):
                for x in range(int(nodes[i]), int(nodes[i + 1]) + 1):
                    self.blend(x, y, color, alpha)

    def rrect(self, x0, y0, x1, y1, rad, color, alpha=1.0):
        for y in range(int(y0 * SS), int(y1 * SS)):
            for x in range(int(x0 * SS), int(x1 * SS)):
                px, py = x / SS, y / SS
                qx = max(x0 + rad, min(x1 - rad, px))
                qy = max(y0 + rad, min(y1 - rad, py))
                if (px - qx) ** 2 + (py - qy) ** 2 <= rad * rad:
                    self.blend(x, y, color, alpha)

    def outline_ellipse(self, cx, cy, rx, ry, thick, color):
        self.ellipse(cx, cy, rx, ry, color)
        # caller redraws the interior; this helper only stamps the rim
        self.ring(cx, cy, rx - thick / 2, ry - thick / 2, thick, color)


# ---- tiny 5x7 bitmap font, authored for the captions in this scene ----
FONT = {
    "A": [".###.", "#...#", "#...#", "#####", "#...#", "#...#", "#...#"],
    "C": [".####", "#....", "#....", "#....", "#....", "#....", ".####"],
    "D": ["####.", "#...#", "#...#", "#...#", "#...#", "#...#", "####."],
    "E": ["#####", "#....", "#....", "####.", "#....", "#....", "#####"],
    "F": ["#####", "#....", "#....", "####.", "#....", "#....", "#...."],
    "G": [".####", "#....", "#....", "#.###", "#...#", "#...#", ".###."],
    "H": ["#...#", "#...#", "#...#", "#####", "#...#", "#...#", "#...#"],
    "I": ["#####", "..#..", "..#..", "..#..", "..#..", "..#..", "#####"],
    "K": ["#...#", "#..#.", "#.#..", "##...", "#.#..", "#..#.", "#...#"],
    "M": ["#...#", "##.##", "#.#.#", "#.#.#", "#...#", "#...#", "#...#"],
    "O": [".###.", "#...#", "#...#", "#...#", "#...#", "#...#", ".###."],
    "R": ["####.", "#...#", "#...#", "####.", "#.#..", "#..#.", "#...#"],
    "S": [".####", "#....", "#....", ".###.", "....#", "....#", "####."],
    "T": ["#####", "..#..", "..#..", "..#..", "..#..", "..#..", "..#.."],
    "U": ["#...#", "#...#", "#...#", "#...#", "#...#", "#...#", ".###."],
    "W": ["#...#", "#...#", "#...#", "#.#.#", "#.#.#", "##.##", "#...#"],
    ".": [".....", ".....", ".....", ".....", ".....", ".##..", ".##.."],
    "!": ["..#..", "..#..", "..#..", "..#..", "..#..", ".....", "..#.."],
    " ": ["....."] * 7,
}


def text_width(s, scale):
    return len(s) * 6 * scale - scale


def draw_text(cv, s, cx, cy, scale, color):
    """Draw s centred at (cx, cy); scale = size of one font pixel."""
    x = cx - text_width(s, scale) / 2
    y = cy - 3.5 * scale
    for ch in s:
        glyph = FONT[ch]
        for gy, row in enumerate(glyph):
            for gx, bit in enumerate(row):
                if bit == "#":
                    cv.rect(x + gx * scale, y + gy * scale,
                            x + (gx + 1) * scale + 0.6,
                            y + (gy + 1) * scale + 0.6, color)
        x += 6 * scale


def write_png(cv, path):
    # box-downscale SS x SS -> final pixels
    raw = bytearray()
    for y in range(OUT_W):
        raw.append(0)  # filter: none
        for x in range(OUT_W):
            for k in range(3):
                total = 0
                for dy in range(SS):
                    base = ((y * SS + dy) * W + x * SS) * 3 + k
                    for dx in range(SS):
                        total += cv.px[base + dx * 3]
                raw.append(total // (SS * SS))

    def chunk(tag, data):
        return (struct.pack(">I", len(data)) + tag + data
                + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))

    png = (b"\x89PNG\r\n\x1a\n"
           + chunk(b"IHDR", struct.pack(">IIBBBBB", OUT_W, OUT_W, 8, 2,
                                        0, 0, 0))
           + chunk(b"IDAT", zlib.compress(bytes(raw), 9))
           + chunk(b"IEND", b""))
    with open(path, "wb") as fh:
        fh.write(png)
    return len(png)


# ---------------------------------------------------------------- scene
INK = hx("#33231A")
ORANGE = hx("#F59A3C")
ORANGE_L = hx("#FFC46B")
STRIPE = hx("#D96F1E")
CREAM = hx("#FFF1D6")
PINK = hx("#F28BA8")
COFFEE = hx("#4A2410")
COFFEE_L = hx("#7A3E1C")
TEAL = hx("#1F8A8C")
TEAL_D = hx("#14666B")
GOLD = hx("#FFC93C")
WHITE = hx("#FFFFFF")


def paw_print(cv, cx, cy, s, color, alpha=0.9):
    cv.ellipse(cx, cy, 16 * s, 12 * s, color, alpha)
    for dx, dy in ((-18, -12), (-6, -18), (7, -18), (18, -11)):
        cv.ellipse(cx + dx * s, cy + dy * s, 6.5 * s, 8.5 * s, color, alpha)


def sweat_drop(cv, cx, cy, s):
    blue = hx("#57B7E8")
    cv.poly([(cx, cy - 26 * s), (cx - 15 * s, cy + 8 * s),
             (cx + 15 * s, cy + 8 * s)], blue)
    cv.ellipse(cx, cy + 10 * s, 15 * s, 14 * s, blue)
    cv.ellipse(cx - 5 * s, cy + 6 * s, 4.5 * s, 7 * s, WHITE, 0.75)


def arc_line(cv, cx, cy, rx, ry, a0, a1, r, color, alpha=1.0, tilt=0.0):
    steps = 28
    prev = None
    for i in range(steps + 1):
        a = a0 + (a1 - a0) * i / steps
        p = (cx + rx * math.cos(a), cy + ry * math.sin(a)
             + tilt * rx * math.cos(a))
        if prev:
            cv.capsule(prev[0], prev[1], p[0], p[1], r, color, alpha)
        prev = p


def draw_scene(cv):
    # --- room: warm wall, wooden floor, crooked picture ---
    cv.vgrad(0, 730, hx("#F9E7BE"), hx("#F3CE93"))
    cv.vgrad(730, 1024, hx("#C07F45"), hx("#9A5E2E"))
    cv.rect(0, 716, 1024, 734, hx("#E8B877"))
    for i, y in enumerate((782, 842, 902)):
        cv.rect(0, y, 1024, y + 5, hx("#8A5227"), 0.55)
    for x in (140, 430, 720, 950):
        cv.rect(x, 734, x + 5, 918, hx("#8A5227"), 0.35)
    # picture frame, knocked crooked (the cat has been busy)
    cv.poly([(52, 84), (252, 56), (274, 196), (74, 226)], hx("#8A5227"))
    cv.poly([(70, 98), (238, 74), (256, 184), (88, 210)], CREAM)
    cv.ellipse(158, 140, 52, 26, TEAL)
    cv.poly([(204, 140), (240, 116), (240, 166)], TEAL_D)
    cv.ellipse(132, 132, 6, 6, INK)
    # rug
    cv.ellipse(500, 878, 430, 66, hx("#C7504A"))
    cv.ellipse(500, 878, 392, 52, hx("#DE7A63"))
    cv.ellipse(500, 878, 340, 40, hx("#C7504A"), 0.65)

    # --- coffee spill: one big guilty puddle, splashes, drip trail ---
    for cx, cy, rx, ry in ((700, 856, 190, 40), (580, 876, 130, 30),
                            (810, 838, 120, 30), (655, 826, 95, 24)):
        cv.ellipse(cx, cy, rx, ry, COFFEE)
    for cx, cy, rx, ry in ((690, 848, 130, 26), (600, 868, 80, 17)):
        cv.ellipse(cx, cy, rx, ry, COFFEE_L, 0.8)
    for cx, cy, r in ((512, 838, 10), (486, 866, 7), (902, 796, 9),
                      (928, 838, 7), (560, 806, 7), (838, 884, 8),
                      (468, 826, 5), (946, 780, 5)):
        cv.ellipse(cx, cy, r, r * 0.75, COFFEE)
    # paw prints in coffee, leading straight from the spill to the cat
    paw_print(cv, 664, 900, 1.05, COFFEE)
    paw_print(cv, 592, 884, 0.95, COFFEE, 0.9)
    paw_print(cv, 532, 904, 0.9, COFFEE, 0.8)

    # --- tail, curled round the side, tip still twitching ---
    tail_pts = [(232, 830), (150, 852), (104, 806), (112, 742), (152, 706)]
    for i in range(len(tail_pts) - 1):
        cv.capsule(*tail_pts[i], *tail_pts[i + 1], 34, ORANGE)
    for i in (1, 2, 3):
        x, y = tail_pts[i]
        cv.capsule(x - 8, y - 26, x + 14, y + 24, 9, STRIPE)
    cv.ellipse(156, 700, 32, 28, ORANGE_L)
    cv.capsule(138, 682, 158, 716, 8, STRIPE)
    for dx in (-46, -58):
        arc_line(cv, 156 + dx, 700, 16, 34, -1.1, 1.1, 4, INK, 0.55)

    # --- body: sitting up very straight, like a model citizen ---
    cv.ellipse(408, 896, 238, 34, hx("#7A4520"), 0.45)      # shadow
    cv.ellipse(408, 692, 224, 222, ORANGE)
    cv.ellipse(408, 726, 138, 168, CREAM)                    # belly
    for sx, sy in ((238, 640), (232, 712), (578, 640), (584, 712)):
        cv.capsule(sx - 26, sy, sx + 30, sy + 12, 11, STRIPE)
    # haunches and front feet (one foot is standing in the evidence)
    cv.ellipse(238, 828, 92, 76, ORANGE)
    cv.ellipse(578, 828, 92, 76, ORANGE)
    cv.ellipse(322, 892, 66, 30, ORANGE_L)
    cv.ellipse(494, 892, 66, 30, ORANGE_L)
    for fx in (322, 494):
        for dx in (-26, 0, 26):
            cv.capsule(fx + dx, 874, fx + dx, 892, 4, STRIPE)
    cv.ellipse(520, 900, 40, 16, COFFEE, 0.85)               # coffee foot
    # coffee splatter on the chest: Exhibit A
    for cx, cy, r in ((468, 636, 9), (492, 664, 6), (448, 672, 5)):
        cv.ellipse(cx, cy, r, r * 0.8, COFFEE, 0.9)

    # --- raised paw: "wasn't me" (the pad is covered in coffee) ---
    cv.capsule(552, 648, 664, 512, 46, ORANGE)
    cv.capsule(600, 574, 636, 536, 12, STRIPE)
    cv.ellipse(688, 478, 58, 66, ORANGE)
    cv.ellipse(688, 492, 34, 38, PINK)                       # main pad
    cv.ellipse(700, 500, 26, 28, COFFEE, 0.88)               # ...in coffee
    for dx, dy in ((-42, -46), (-15, -58), (15, -58), (42, -46)):
        cv.ellipse(688 + dx, 478 + dy, 15, 19, PINK)
    cv.ellipse(703, 420, 13, 16, COFFEE, 0.9)                # brown toe

    # --- head ---
    # ears pressed flat sideways: the universal sign of a caught cat
    cv.poly([(262, 300), (96, 352), (128, 452), (258, 452)], ORANGE)
    cv.poly([(554, 300), (720, 352), (688, 452), (558, 452)], ORANGE)
    cv.poly([(248, 340), (140, 374), (158, 430), (250, 430)], PINK)
    cv.poly([(568, 340), (676, 374), (658, 430), (566, 430)], PINK)
    cv.ellipse(408, 404, 216, 196, ORANGE)
    cv.ellipse(408, 452, 168, 128, ORANGE_L, 0.55)
    for dx, ln in ((-64, 52), (0, 64), (64, 52)):            # forehead stripes
        cv.capsule(408 + dx, 226, 408 + dx, 226 + ln, 11, STRIPE)
    for sx, sy, ex, ey in ((222, 430, 272, 442), (228, 486, 278, 490),
                           (594, 430, 544, 442), (588, 486, 538, 490)):
        cv.capsule(sx, sy, ex, ey, 10, STRIPE)
    # muzzle, nose, and a wobbly forced-innocent grin
    cv.ellipse(408, 512, 104, 66, CREAM)
    cv.poly([(382, 470), (434, 470), (408, 500)], hx("#E86A8A"))
    grin = [(338, 528), (366, 546), (392, 532), (408, 548),
            (426, 532), (452, 546), (480, 526)]
    for i in range(len(grin) - 1):
        cv.capsule(*grin[i], *grin[i + 1], 6, INK)
    cv.poly([(448, 542), (464, 542), (456, 568)], WHITE)     # one fang
    # drooping whiskers
    for sx, sy, ex, ey in ((316, 500, 196, 478), (312, 528, 200, 540),
                           (500, 500, 620, 478), (504, 528, 616, 540)):
        cv.capsule(sx, sy, ex, ey, 4, INK, 0.65)
    # blush and a coffee spot on the cheek: Exhibit B
    cv.ellipse(272, 500, 34, 20, PINK, 0.55)
    cv.ellipse(544, 500, 34, 20, PINK, 0.55)
    cv.ellipse(548, 462, 10, 8, COFFEE, 0.9)
    cv.ellipse(566, 482, 6, 5, COFFEE, 0.9)

    # --- the face: huge eyes, pupils fleeing the scene of the crime ---
    for ex in (322, 494):
        cv.ellipse(ex, 392, 60, 74, WHITE)
        cv.ring(ex, 392, 58, 72, 7, INK)
    for ex in (322, 494):                                    # looking LEFT,
        cv.ellipse(ex - 30, 372, 19, 23, INK)                # away from mug
        cv.ellipse(ex - 37, 362, 6, 8, WHITE)
    # eyebrows up near the ceiling
    arc_line(cv, 322, 330, 56, 34, math.pi * 1.08, math.pi * 1.92, 8, INK)
    arc_line(cv, 494, 330, 56, 34, math.pi * 1.08, math.pi * 1.92, 8, INK)
    sweat_drop(cv, 196, 300, 1.0)
    sweat_drop(cv, 628, 268, 0.8)
    sweat_drop(cv, 652, 348, 0.62)

    # --- a halo, worn at a very unconvincing angle ---
    arc_line(cv, 408, 138, 104, 30, 0, math.tau, 13, hx("#D99A16"),
             tilt=0.16)
    arc_line(cv, 408, 132, 104, 30, 0, math.tau, 11, GOLD, tilt=0.16)

    # --- the mug: on its side, still steaming, label facing the jury ---
    cv.ellipse(812, 838, 128, 24, hx("#7A4520"), 0.4)
    cv.ring(902, 700, 44, 52, 20, TEAL_D)                    # handle
    cv.rrect(712, 688, 908, 826, 30, TEAL)
    cv.rrect(712, 688, 908, 724, 18, TEAL_D, 0.55)
    cv.rect(882, 688, 902, 826, WHITE, 0.85)                 # stripe
    cv.ellipse(716, 757, 34, 69, WHITE)                      # open rim
    cv.ellipse(716, 757, 26, 59, COFFEE)                     # last of it
    cv.ellipse(712, 730, 12, 22, COFFEE_L)
    draw_text(cv, "COFFEE", 820, 758, 4.0, WHITE)
    cv.capsule(700, 800, 676, 848, 9, COFFEE)                # drip to puddle
    for sx in (756, 826):                                    # steam wisps
        pts = [(sx + 14 * math.sin(i * 1.15), 676 - i * 17)
               for i in range(6)]
        for i in range(len(pts) - 1):
            cv.capsule(*pts[i], *pts[i + 1], 6, WHITE, 0.6)
    # impact marks where it landed
    for x0, y0, x1, y1 in ((676, 656, 646, 626), (724, 640, 712, 602),
                           (940, 640, 962, 604)):
        cv.capsule(x0, y0, x1, y1, 7, INK, 0.7)

    # --- speech bubble: the defence rests ---
    cv.poly([(648, 236), (560, 330), (712, 248)], WHITE)
    cv.rrect(618, 58, 990, 252, 44, INK)
    cv.rrect(628, 68, 980, 242, 38, WHITE)
    cv.poly([(652, 230), (572, 322), (706, 240)], WHITE)
    draw_text(cv, "I WAS", 804, 118, 8.5, INK)
    draw_text(cv, "FRAMED!", 804, 188, 8.5, hx("#C0392B"))

    # --- caption bar ---
    cv.rect(0, 920, 1024, 1024, hx("#2B1A10"))
    cv.rect(0, 920, 1024, 928, GOLD)
    draw_text(cv, "THE MUG ATTACKED FIRST.", 512, 974, 7.0, CREAM)


def main():
    cv = Canvas()
    draw_scene(cv)
    out = sys.argv[1] if len(sys.argv) > 1 else "/output/entry.png"
    folder = os.path.dirname(os.path.abspath(out))
    os.makedirs(folder, exist_ok=True)
    size = write_png(cv, out)
    print(f"wrote {out} ({OUT_W}x{OUT_W}, {size} bytes)")


if __name__ == "__main__":
    main()
