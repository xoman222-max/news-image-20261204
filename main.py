#!/usr/bin/env python3
"""News Image - 4 December 2026. Pure Python 3 standard library.

Draws a one-page newspaper front page (1024x1024) summing up Friday
4 December 2026's world news and writes it to $MAKEFUN_OUTPUT_DIR/entry.png
(or /output/entry.png). No network, no third-party packages.

Text is set in a real serif face: glyph bitmaps live in atlas.bin next to
this file (built by build/gen_atlas.py from the system Noto Serif fonts).
The program is deterministic: two runs write identical bytes.
"""
import json
import math
import os
import struct
import sys
import zlib

W = H = 1024
PAPER = (246, 239, 221)
INK = (26, 21, 18)
RED = (168, 30, 34)
MUTED = (107, 98, 87)
RULE = (60, 52, 44)
CREAM = (252, 248, 236)
BLUE_D = (28, 52, 88)
GOLD = (198, 148, 44)

HERE = os.path.dirname(os.path.abspath(__file__))


# ---------------------------------------------------------------- canvas
class Canvas:
    def __init__(self, w=W, h=H, bg=PAPER):
        self.w, self.h = w, h
        self.cx0, self.cy0, self.cx1, self.cy1 = 0, 0, w, h
        self.px = bytearray(w * h * 3)
        r, g, b = bg
        for i in range(0, len(self.px), 3):
            self.px[i] = r
            self.px[i + 1] = g
            self.px[i + 2] = b

    def set_clip(self, x0, y0, x1, y1):
        self.cx0, self.cy0 = max(0, x0), max(0, y0)
        self.cx1, self.cy1 = min(self.w, x1), min(self.h, y1)

    def reset_clip(self):
        self.cx0, self.cy0, self.cx1, self.cy1 = 0, 0, self.w, self.h

    def set(self, x, y, rgb):
        if self.cx0 <= x < self.cx1 and self.cy0 <= y < self.cy1:
            i = (y * self.w + x) * 3
            self.px[i], self.px[i + 1], self.px[i + 2] = rgb

    def blend(self, x, y, rgb, a):
        """Blend rgb over pixel (x, y) with alpha a (0..255)."""
        if a <= 0 or not (self.cx0 <= x < self.cx1 and self.cy0 <= y < self.cy1):
            return
        i = (y * self.w + x) * 3
        if a >= 255:
            self.px[i], self.px[i + 1], self.px[i + 2] = rgb
            return
        inv = 255 - a
        self.px[i] = (rgb[0] * a + self.px[i] * inv) // 255
        self.px[i + 1] = (rgb[1] * a + self.px[i + 1] * inv) // 255
        self.px[i + 2] = (rgb[2] * a + self.px[i + 2] * inv) // 255

    def rect(self, x, y, w, h, rgb):
        x0, y0 = max(self.cx0, x), max(self.cy0, y)
        x1, y1 = min(self.cx1, x + w), min(self.cy1, y + h)
        if x1 <= x0 or y1 <= y0:
            return
        r, g, b = rgb
        for yy in range(y0, y1):
            base = (yy * self.w + x0) * 3
            for xx in range(x0, x1):
                i = base + (xx - x0) * 3
                self.px[i] = r
                self.px[i + 1] = g
                self.px[i + 2] = b

    def hline(self, x, y, w, rgb, t=1):
        self.rect(x, y, w, t, rgb)

    def vline(self, x, y, h, rgb, t=1):
        self.rect(x, y, t, h, rgb)

    def line(self, x0, y0, x1, y1, rgb, t=1):
        dx, dy = abs(x1 - x0), abs(y1 - y0)
        sx = 1 if x0 < x1 else -1
        sy = 1 if y0 < y1 else -1
        err = dx - dy
        x, y = x0, y0
        while True:
            self.rect(x - t // 2, y - t // 2, t, t, rgb)
            if x == x1 and y == y1:
                break
            e2 = 2 * err
            if e2 > -dy:
                err -= dy
                x += sx
            if e2 < dx:
                err += dx
                y += sy

    def circle(self, cx, cy, r, rgb, fill=True):
        if r <= 0:
            return
        if fill:
            for yy in range(cy - r, cy + r + 1):
                dx = int((r * r - (yy - cy) ** 2) ** 0.5) if abs(yy - cy) <= r else 0
                self.rect(cx - dx, yy, 2 * dx + 1, 1, rgb)
        else:
            n = max(24, int(6.28 * r))
            for k in range(n):
                a = 6.28318 * k / n
                self.set(int(cx + r * math.cos(a)), int(cy + r * math.sin(a)), rgb)

    def ellipse(self, cx, cy, rx, ry, rgb):
        if rx <= 0 or ry <= 0:
            return
        for yy in range(cy - ry, cy + ry + 1):
            t = 1.0 - ((yy - cy) / ry) ** 2
            if t < 0:
                continue
            dx = int(rx * (t ** 0.5))
            self.rect(cx - dx, yy, 2 * dx + 1, 1, rgb)

    def poly(self, pts, rgb):
        """Scanline-fill a polygon given as [(x, y), ...]."""
        if len(pts) < 3:
            return
        ys = [p[1] for p in pts]
        for y in range(max(0, min(ys)), min(self.h, max(ys) + 1)):
            xs = []
            n = len(pts)
            for i in range(n):
                x0, y0 = pts[i]
                x1, y1 = pts[(i + 1) % n]
                if (y0 <= y < y1) or (y1 <= y < y0):
                    xs.append(x0 + (y - y0) * (x1 - x0) / (y1 - y0))
            xs.sort()
            for k in range(0, len(xs) - 1, 2):
                self.rect(int(xs[k]), y, max(1, int(xs[k + 1]) - int(xs[k])), 1, rgb)

    def tri(self, x0, y0, x1, y1, x2, y2, rgb):
        self.poly([(x0, y0), (x1, y1), (x2, y2)], rgb)


# ---------------------------------------------------------------- atlas
class Atlas:
    def __init__(self, path):
        with open(path, "rb") as f:
            data = f.read()
        assert data[:6] == b"ATLS1\n", "bad atlas magic"
        mlen = struct.unpack("<I", data[6:10])[0]
        self.manifest = json.loads(data[10:10 + mlen].decode("utf-8"))
        self.raw = zlib.decompress(data[10 + mlen:])
        self.aw = self.manifest["atlas_w"]
        self.pairs = self.manifest["pairs"]

    def glyph(self, style, size, ch):
        pair = self.pairs.get("%s:%d" % (style, size))
        if pair is None:
            return None
        return pair["glyphs"].get(ch)

    def text_w(self, style, size, text):
        pair = self.pairs.get("%s:%d" % (style, size))
        if pair is None:
            return 0
        w = 0
        for ch in text:
            g = pair["glyphs"].get(ch)
            if g:
                w += g[6]
        return w

    def draw(self, cv, style, size, x, y_baseline, text, rgb=INK, ls=0):
        """Draw text; returns width. ls = extra letter spacing in px."""
        pair = self.pairs.get("%s:%d" % (style, size))
        if pair is None:
            return 0
        pen = x
        raw, aw = self.raw, self.aw
        for ch in text:
            g = pair["glyphs"].get(ch)
            if g is None:
                continue
            ax, ay, w, h, ox, oy, adv = g
            if w and h:
                gx, gy = pen + ox, y_baseline + oy
                for row in range(h):
                    yy = gy + row
                    if yy < 0 or yy >= cv.h:
                        continue
                    src = (ay + row) * aw + ax
                    dst = (yy * cv.w + gx) * 3
                    for col in range(w):
                        a = raw[src + col]
                        if a:
                            xx = gx + col
                            if 0 <= xx < cv.w:
                                i = dst + col * 3
                                if a >= 255:
                                    cv.px[i] = rgb[0]
                                    cv.px[i + 1] = rgb[1]
                                    cv.px[i + 2] = rgb[2]
                                else:
                                    inv = 255 - a
                                    cv.px[i] = (rgb[0] * a + cv.px[i] * inv) // 255
                                    cv.px[i + 1] = (rgb[1] * a + cv.px[i + 1] * inv) // 255
                                    cv.px[i + 2] = (rgb[2] * a + cv.px[i + 2] * inv) // 255
            pen += adv + ls
        return pen - x - (ls if text else 0)


ATLAS = None


def text(style, size, x, y, s, rgb=INK, ls=0):
    return ATLAS.draw(CV, style, size, x, y, s, rgb, ls)


def text_w(style, size, s):
    return ATLAS.text_w(style, size, s)


def center(style, size, cx, y, s, rgb=INK, ls=0):
    w = text_w(style, size, s) + ls * max(0, len(s) - 1)
    return text(style, size, cx - w // 2, y, s, rgb, ls)


def wrap(style, size, s, maxw):
    """Greedy word wrap; returns list of lines."""
    words = s.split(" ")
    lines, cur = [], ""
    for wd in words:
        trial = (cur + " " + wd).strip()
        if text_w(style, size, trial) <= maxw or not cur:
            cur = trial
        else:
            lines.append(cur)
            cur = wd
    if cur:
        lines.append(cur)
    return lines


def para(style, size, x, y, s, maxw, lh, rgb=INK):
    """Draw wrapped paragraph; y is first baseline. Returns next y."""
    for ln in wrap(style, size, s, maxw):
        text(style, size, x, y, ln, rgb)
        y += lh
    return y


# ---------------------------------------------------------------- PNG out
def write_png(cv, path):
    raw = bytearray()
    stride = cv.w * 3
    prev = bytearray(stride)
    for y in range(cv.h):
        row = bytes(cv.px[y * stride:(y + 1) * stride])
        best = None
        for ftype in (0, 1, 2, 3, 4):
            if ftype == 0:
                f = row
            elif ftype == 1:
                f = bytes((row[i] - (row[i - 3] if i >= 3 else 0)) & 255
                          for i in range(stride))
            elif ftype == 2:
                f = bytes((row[i] - prev[i]) & 255 for i in range(stride))
            elif ftype == 3:
                f = bytes((row[i] - ((row[i - 3] if i >= 3 else 0) + prev[i]) // 2) & 255
                        for i in range(stride))
            else:
                out = bytearray(stride)
                for i in range(stride):
                    a = row[i - 3] if i >= 3 else 0
                    b = prev[i]
                    c = prev[i - 3] if i >= 3 else 0
                    p = a + b - c
                    pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                    pr = a if (pa <= pb and pa <= pc) else (b if pb <= pc else c)
                    out[i] = (row[i] - pr) & 255
                f = bytes(out)
            score = sum(v if v < 128 else 256 - v for v in f)
            if best is None or score < best[0]:
                best = (score, ftype, f)
        raw.append(best[1])
        raw.extend(best[2])
        prev = bytearray(row)
    comp = zlib.compress(bytes(raw), 6)

    def chunk(typ, data):
        c = struct.pack(">I", len(data)) + typ + data
        return c + struct.pack(">I", zlib.crc32(typ + data) & 0xFFFFFFFF)

    png = b"\x89PNG\r\n\x1a\n"
    png += chunk(b"IHDR", struct.pack(">IIBBBBB", cv.w, cv.h, 8, 2, 0, 0, 0))
    png += chunk(b"IDAT", comp)
    png += chunk(b"IEND", b"")
    with open(path, "wb") as f:
        f.write(png)
    return len(png)


CV = None

# ---------------------------------------------------------------- scenes
def chip(cv, x, y, s, fg=(252, 248, 236), bg=INK, size=15):
    """Small dark label chip with white bold text; returns width."""
    w = text_w("B", size, s) + 10
    cv.rect(x, y, w, size + 3, bg)
    text("B", size, x + 5, y + size - 1, s, fg)
    return w



def scene_senate(cv, x, y, w, h, label=None, compact=False):
    cv.rect(x, y, w, h, (214, 196, 164))
    cv.rect(x, y, w, 26, (122, 96, 70))            # wood panelling
    cv.rect(x, y + 26, w, 4, GOLD)
    bx, by = x + 20, y + h - 58                      # witness table
    cv.rect(bx, by, w - 40, 34, (94, 68, 44))
    cv.rect(bx, by, w - 40, 5, (140, 108, 72))
    for i in range(5):                               # senators behind bench
        sx = x + 30 + i * (w - 60) // 4
        cv.circle(sx, y + 44, 8, (52, 44, 38))
        cv.rect(sx - 10, y + 52, 20, 14, (38, 48, 78) if i % 2 else (96, 32, 32))
    wx = x + w // 2                                   # witness
    cv.circle(wx, y + h - 66, 9, (222, 190, 160))
    cv.rect(wx - 12, y + h - 58, 24, 16, (30, 30, 34))
    cv.rect(wx - 26, y + h - 34, 52, 8, (252, 248, 236))  # name plate
    text("B", 13, wx - 20, y + h - 28, "HUANG", INK)
    chip(cv, x + 8, y + h - 26, "UNDER OATH") if not compact else chip(cv, x + 4, y + h - 16, label or "", size=13)


def scene_bitcoin(cv, x, y, w, h, label=None, compact=False):
    cv.rect(x, y, w, h, (16, 22, 34))
    for i in range(6):                                # grid
        cv.hline(x, y + 12 + i * (h - 24) // 5, w, (38, 48, 66), 1)
    pts = [(x + 8, y + 22), (x + w // 4, y + 30), (x + w // 2, y + 26),
           (x + 3 * w // 5, y + h - 34), (x + 4 * w // 5, y + h - 18),
           (x + w - 10, y + h - 30)]
    for a, b in zip(pts, pts[1:]):
        cv.line(a[0], a[1], b[0], b[1], (198, 52, 48), 3)
    cv.line(pts[-1][0], pts[-1][1], x + w - 10, y + 30, (86, 178, 96), 3)
    cv.circle(x + w - 10, y + 30, 4, (86, 178, 96))
    cv.circle(x + 3 * w // 5, y + h - 34, 4, (198, 52, 48))
    cv.circle(x + 26, y + 26, 15, (240, 178, 54))
    text("B", 15, x + 20, y + 31, "B", (16, 22, 34))
    chip(cv, x + 8, y + h - 26, "-15%  $50,730") if not compact else chip(cv, x + 4, y + h - 16, label or "", size=13)


def scene_quake(cv, x, y, w, h, label=None, compact=False):
    cv.rect(x, y, w, h, (246, 226, 190))
    cv.circle(x + 24, y + 22, 14, (240, 178, 54))  # sun
    sea = (64, 128, 168)
    cv.rect(x, y + h - 26, w, 26, sea)
    for i in range(3):
        cv.hline(x + 6, y + h - 20 + i * 7, w - 12, (140, 190, 220), 2)
    for i, bh in enumerate((46, 62, 38, 54)):          # shaking towers
        bx = x + 14 + i * 34
        cv.rect(bx, y + h - 26 - bh, 22, bh, (96, 84, 76) if i % 2 else (70, 62, 56))
        for wy in range(3):
            cv.rect(bx + 4, y + h - 26 - bh + 8 + wy * 14, 14, 6, (250, 220, 130))
        cv.line(bx + 11, y + h - 26 - bh, bx + 11 + (6 if i % 2 else -6),
                y + h - 26 - bh - 8, (168, 30, 34), 2)
    zx, zy = x + w - 96, y + 12                        # seismograph
    cv.rect(zx, zy, 88, 26, (252, 248, 236))
    px = zx + 4
    py = zy + 13
    for dx, dy in ((8, 0), (8, -8), (8, 8), (8, -10), (8, 10), (8, -6), (8, 6), (8, 0), (8, 0), (8, 0)):
        cv.line(px, py, px + dx, py + dy, RED, 2)
        px, py = px + dx, py + dy
    chip(cv, x + 8, y + h - 26, "4.0  MANHATTAN BEACH") if not compact else chip(cv, x + 4, y + h - 16, label or "", size=13)


def scene_stocks(cv, x, y, w, h, label=None, compact=False):
    cv.rect(x, y, w, h, (18, 34, 30))
    rows = (("S&P", "+0.06%", (86, 178, 96)), ("NASDAQ", "+0.34%", (86, 178, 96)),
            ("DOW", "-0.20%", (198, 52, 48)))
    if compact:
        for i, (nm, val, col) in enumerate(rows):
            ry = y + 3 + i * 14
            text("R", 12, x + 8, ry + 11, nm, (252, 248, 236))
            text("R", 12, x + w - 76 - text_w("R", 12, val), ry + 11, val, col)
        return
    for i, (nm, val, col) in enumerate(rows):
        ry = y + 10 + i * 13
        text("B", 13, x + 8, ry + 10, nm, (252, 248, 236))
        text("B", 13, x + w - 52, ry + 10, val, col)
        cv.line(x + w - 62, ry + 5, x + w - 56, ry + (0 if col[0] > 100 else 9), col, 2)
    cv.rect(x + 8, y + h - 16, w - 16, 8, (52, 60, 52))
    cv.rect(x + 8, y + h - 16, (w - 16) * 3 // 4, 8, (86, 178, 96))
    chip(cv, x + 8, y + h - 26, "CYBER +14%")


def scene_nobel(cv, x, y, w, h, label=None, compact=False):
    cv.rect(x, y, w, h, (232, 214, 176))
    cv.rect(x, y + h - 30, w, 30, (120, 96, 66))
    px = x + w // 2                                    # podium
    cv.poly([(px - 34, y + h - 30), (px + 34, y + h - 30), (px + 22, y + 52),
             (px - 22, y + 52)], (94, 68, 44))
    cv.circle(px, y + 34, 12, (240, 178, 54))         # medal
    cv.circle(px, y + 34, 8, (198, 148, 44))
    text("B", 13, px - 4, y + 38, "N", (120, 80, 10))
    cv.line(px - 8, y + 44, px - 20, y + 52, (168, 30, 34), 3)
    cv.line(px + 8, y + 44, px + 20, y + 52, (168, 30, 34), 3)
    if not compact:
        text("B", 13, px - 30, y + h - 18, "OSLO  10 DEC", (252, 248, 236))
    chip(cv, x + 8, y + 8, "POLITICALLY CONTROLLED") if not compact else chip(cv, x + 4, y + h - 16, label or "", size=13)


def scene_hormuz(cv, x, y, w, h, label=None, compact=False):
    cv.rect(x, y, w, h, (168, 198, 222))
    cv.rect(x, y + h - 30, w, 30, (48, 96, 140))
    for i in range(3):
        cv.hline(x + 4, y + h - 24 + i * 8, w - 8, (140, 190, 220), 2)
    tx, ty = x + 12, y + h - 52                        # tanker
    cv.rect(tx, ty, w - 60, 16, (120, 40, 36))
    cv.rect(tx + w - 76, ty - 12, 16, 12, (232, 226, 216))
    cv.rect(tx + 8, ty - 8, 10, 8, (232, 226, 216))
    for mx in ((x + 70, x + 90) if compact else (x + w - 44, x + w - 26)):
        cv.circle(mx, y + h - 14, 5, (30, 30, 30))
        for k in range(6):
            a = 6.28318 * k / 6
            cv.line(mx, y + h - 14, int(mx + 8 * math.cos(a)),
                    int(y + h - 14 + 8 * math.sin(a)), (30, 30, 30), 1)
    chip(cv, x + 8, y + 8, "163 VESSELS") if not compact else chip(cv, x + 4, y + h - 16, label or "", size=13)


def scene_vatican(cv, x, y, w, h, label=None, compact=False):
    cv.rect(x, y, w, h, (238, 226, 200))
    cv.rect(x, y + h - 22, w, 22, (150, 132, 104))
    cx = x + w // 2                                    # dome
    cv.ellipse(cx, y + 34, 34, 26, (188, 168, 132))
    cv.rect(cx - 34, y + 34, 68, 22, (188, 168, 132))
    cv.rect(cx - 3, y + 6, 6, 12, (120, 100, 70))
    for i in range(3):                                 # columns
        cv.rect(cx - 40 + i * 28, y + 56, 10, h - 78, (214, 196, 164))
    cv.rect(x + 8, y + 8, 52, 30, (252, 248, 236))     # report
    cv.hline(x + 13, y + 16, 42, RED, 2)
    for i in range(3):
        cv.hline(x + 13, y + 22 + i * 5, 42 - i * 8, (120, 110, 96), 1)
    chip(cv, x + 8, y + h - 26, "192 PAGES") if not compact else chip(cv, x + 4, y + h - 16, label or "", size=13)


def scene_knesset(cv, x, y, w, h, label=None, compact=False):
    cv.rect(x, y, w, h, (210, 224, 238))
    cv.rect(x, y + h - 26, w, 26, (120, 140, 110))
    bx = x + w // 2 - 52                               # knesset block
    cv.rect(bx, y + 26, 104, h - 52, (232, 226, 214))
    cv.tri(bx - 6, y + 26, bx + 110, y + 26, bx + 52, y + 8, (188, 168, 132))
    for i in range(5):
        cv.rect(bx + 10 + i * 18, y + 40, 8, h - 66, (150, 132, 104))
    fx = x + 16                                         # flag
    cv.line(fx, y + 10, fx, y + 44, (60, 60, 60), 2)
    cv.rect(fx + 2, y + 10, 26, 16, (252, 248, 236))
    cv.line(fx + 2, y + 12, fx + 28, y + 12, (30, 70, 160), 2)
    cv.line(fx + 2, y + 24, fx + 28, y + 24, (30, 70, 160), 2)
    chip(cv, x + 8, y + h - 26, "READY") if not compact else chip(cv, x + 4, y + h - 16, label or "", size=13)


def scene_court(cv, x, y, w, h, label=None, compact=False):
    cv.rect(x, y, w, h, (226, 212, 186))
    cv.rect(x, y + h - 30, w, 30, (96, 72, 52))
    wx = x + w // 2                                    # witness stand
    cv.rect(wx - 40, y + h - 58, 80, 28, (140, 104, 68))
    cv.circle(wx, y + h - 66, 9, (222, 190, 160))
    cv.rect(wx - 12, y + h - 58, 24, 12, (30, 70, 120))
    gx = x + w - 34                                     # gavel
    cv.line(gx, y + 14, gx + 18, y + 30, (94, 68, 44), 3)
    cv.rect(gx - 4, y + 8, 18, 8, (60, 44, 30))
    cv.rect(x + 10, y + h - 12, 40, 4, (60, 44, 30))
    chip(cv, x + 8, y + 8, "FRIDAY") if not compact else chip(cv, x + 4, y + h - 16, label or "", size=13)


def scene_rugby(cv, x, y, w, h, label=None, compact=False):
    cv.rect(x, y, w, h, (52, 110, 58))
    for i in range(4):
        cv.hline(x, y + 12 + i * 12, w, (72, 140, 74), 1)
    cv.rect(x + w // 2 - 3, y + 6, 6, h - 12, (252, 248, 236))  # posts
    cv.rect(x + w // 2 - 26, y + 6, 6, h - 12, (252, 248, 236))
    cv.rect(x + w // 2 + 20, y + 6, 6, h - 12, (252, 248, 236))
    px = x + w // 2 - 40                                # player
    cv.circle(px, y + h - 34, 8, (222, 190, 160))
    cv.rect(px - 9, y + h - 26, 18, 16, (240, 120, 30))
    cv.rect(px - 9, y + h - 26, 18, 5, (30, 30, 30))
    cv.ellipse(px + 16, y + h - 22, 8, 5, (120, 60, 20))
    chip(cv, x + 8, y + 8, "2 YEARS") if not compact else chip(cv, x + 4, y + h - 16, label or "", size=13)


def scene_quantum(cv, x, y, w, h, label=None, compact=False):
    cv.rect(x, y, w, h, (22, 28, 52))
    cx, cy = x + w // 2, y + h // 2 - 4
    cv.circle(cx, cy, 24, (52, 84, 140))
    cv.circle(cx, cy, 24, (120, 170, 220), fill=False)
    text("B", 15, cx - 13, cy + 5, "PQC", (252, 248, 236))
    for k in range(8):
        a = 6.28318 * k / 8
        ox, oy = int(cx + 34 * math.cos(a)), int(cy + 34 * math.sin(a))
        cv.circle(ox, oy, 3, (240, 178, 54))
        cv.line(cx, cy, ox, oy, (80, 110, 170), 1)
    chip(cv, x + 8, y + 8, "BIP-360") if not compact else chip(cv, x + 4, y + h - 16, label or "", size=13)


def scene_fab(cv, x, y, w, h, label=None, compact=False):
    cv.rect(x, y, w, h, (226, 232, 238))
    cv.rect(x, y + h - 20, w, 20, (140, 150, 160))
    cx, cy = x + w // 2, y + h // 2 - 2                # wafer
    cv.circle(cx, cy, 24, (120, 140, 170))
    cv.circle(cx, cy, 18, (150, 170, 200))
    cv.circle(cx, cy, 12, (120, 140, 170))
    cv.circle(cx, cy, 6, (90, 110, 140))
    cv.rect(x + 10, y + 8, 30, 10, (30, 30, 34))       # chip
    for i in range(3):
        cv.vline(x + 14 + i * 8, y + 18, 6, GOLD, 2)
    chip(cv, x + 8, y + h - 26, "AI CHIPS") if not compact else chip(cv, x + 4, y + h - 16, label or "", size=13)


def scene_energy(cv, x, y, w, h, label=None, compact=False):
    cv.rect(x, y, w, h, (244, 230, 196))
    cv.circle(x + w - 24, y + 18, 12, (240, 178, 54))
    dx = x + 16                                         # derrick
    cv.poly([(dx, y + h - 18), (dx + 26, y + h - 18), (dx + 18, y + 14),
             (dx + 8, y + 14)], (60, 56, 52))
    tx = x + w - 52                                     # turbine
    cv.line(tx, y + 20, tx, y + h - 18, (90, 90, 88), 3)
    for k in range(3):
        a = 6.28318 * k / 3 - 1.5708
        cv.line(tx, y + 20, int(tx + 16 * math.cos(a)),
                int(y + 20 + 16 * math.sin(a)), (90, 90, 88), 2)
    cv.rect(x + 8, y + h - 26, 60, 8, (252, 248, 236))
    chip(cv, x + 8, y + 8, "SIGNED") if not compact else chip(cv, x + 4, y + 4, label or "", size=13)


SCENES = {
    "senate": scene_senate, "bitcoin": scene_bitcoin, "quake": scene_quake,
    "stocks": scene_stocks, "nobel": scene_nobel, "hormuz": scene_hormuz,
    "vatican": scene_vatican, "knesset": scene_knesset, "court": scene_court,
    "rugby": scene_rugby, "quantum": scene_quantum, "fab": scene_fab,
    "energy": scene_energy,
}


# ---------------------------------------------------------------- map
CONTINENTS = [
    [(-168, 66), (-140, 70), (-125, 72), (-110, 73), (-95, 80), (-85, 70),
     (-75, 62), (-60, 55), (-55, 47), (-70, 42), (-75, 35), (-80, 26),
     (-85, 20), (-90, 15), (-95, 16), (-105, 20), (-110, 23), (-120, 34),
     (-125, 40), (-125, 48), (-135, 58), (-155, 58), (-165, 60)],
    [(-80, 10), (-75, 5), (-60, 0), (-50, -5), (-40, -10), (-35, -15),
     (-40, -25), (-50, -30), (-60, -35), (-65, -40), (-70, -50), (-75, -55),
     (-70, -45), (-70, -30), (-75, -20), (-80, -15), (-80, -5)],
    [(-10, 36), (-5, 44), (-2, 48), (0, 51), (5, 53), (8, 57), (10, 59),
     (15, 60), (20, 65), (25, 70), (30, 70), (35, 68), (40, 60), (35, 55),
     (30, 50), (25, 45), (20, 40), (15, 38), (10, 37), (0, 36), (-5, 36)],
    [(-17, 15), (-10, 30), (0, 35), (10, 37), (20, 32), (30, 31), (35, 28),
     (40, 20), (45, 11), (50, 10), (45, 0), (40, -10), (35, -20), (30, -30),
     (20, -35), (15, -30), (12, -18), (10, -5), (5, 5), (0, 5), (-8, 5), (-15, 10)],
    [(40, 68), (50, 70), (60, 70), (70, 72), (80, 73), (90, 75), (100, 77),
     (110, 76), (120, 73), (130, 72), (140, 72), (150, 70), (160, 66),
     (170, 66), (175, 65), (170, 60), (160, 55), (150, 50), (140, 45),
     (135, 40), (130, 35), (125, 30), (120, 25), (110, 20), (105, 10),
     (100, 8), (95, 15), (90, 22), (85, 20), (80, 15), (75, 10), (70, 20),
     (65, 25), (60, 25), (55, 25), (50, 30), (45, 35), (40, 40), (40, 50), (45, 60)],
    [(113, -22), (114, -30), (115, -35), (120, -34), (125, -32), (130, -32),
     (135, -35), (140, -38), (145, -38), (150, -37), (153, -32), (150, -25),
     (145, -20), (140, -15), (135, -12), (130, -12), (125, -15), (120, -20), (115, -20)],
    [(-5, 50), (-3, 53), (-5, 56), (-3, 58), (-1, 57), (0, 53), (1, 51)],
    [(130, 31), (133, 34), (136, 35), (139, 37), (141, 39), (143, 42),
     (145, 44), (142, 44), (140, 40), (137, 37), (134, 34), (131, 32)],
    [(167, -45), (170, -42), (173, -40), (176, -38), (178, -37), (175, -40),
     (172, -43), (168, -46)],
]
MAP_LAND = (206, 188, 152)
MAP_SEA = (196, 214, 224)


def draw_map(cv, x, y, w, h, pins):
    cv.rect(x, y, w, h, MAP_SEA)
    for cont in CONTINENTS:
        pts = [(x + (lon + 180) / 360.0 * w, y + (72 - lat) / 117.0 * h)
               for lon, lat in cont]
        cv.poly([(int(px), int(py)) for px, py in pts], MAP_LAND)
    for st in pins:
        px = x + (st["lon"] + 180) / 360.0 * w + st.get("dx", 0)
        py = y + (72 - st["lat"]) / 117.0 * h + st.get("dy", 0)
        cv.circle(int(px), int(py), 7, RED)
        cv.circle(int(px), int(py), 7, CREAM, fill=False)
        s = str(st["n"])
        tw = text_w("B", 13, s)
        text("B", 13, int(px) - tw // 2, int(py) + 4, s, CREAM)

# ---------------------------------------------------------------- layout
MARGIN = 24
CW = 976  # content width: x 24..1000


def status_stamp(cv, right_x, y, s):
    w = text_w("B", 13, s) + 10
    cv.rect(right_x - w, y, w, 16, RED)
    text("B", 13, right_x - w + 5, y + 13, s, CREAM)
    return w


def render(data):
    global CV, ATLAS
    ATLAS = Atlas(os.path.join(HERE, "atlas.bin"))
    CV = Canvas()
    cv = CV
    warns = []

    def fit_check(name, lines, limit):
        if len(lines) > limit:
            warns.append("FIT %s: %d lines (max %d): %r" % (name, len(lines), limit, lines))

    # ---- masthead
    cv.hline(MARGIN, 8, CW, RULE, 2)
    center("R", 15, 512, 26, "THE WORLD IN ONE PAGE", MUTED, ls=4)
    center("B", 64, 512, 88, data["date"], INK)
    cv.hline(MARGIN, 96, CW, RULE, 3)
    cv.hline(MARGIN, 101, CW, RULE, 1)
    sub = data["subhead"]
    if text_w("I", 18, sub) <= CW:
        center("I", 18, 512, 122, sub, RED)
    else:
        warns.append("FIT subhead too wide: %d" % text_w("I", 18, sub))
        center("I", 18, 512, 122, sub, RED)

    # ---- numbers bar
    cv.hline(MARGIN, 130, CW, RULE, 1)
    text("B", 14, MARGIN, 152, "THE DAY IN", RED)
    text("B", 14, MARGIN, 168, "NUMBERS", RED)
    bx = 128
    for num in data["numbers"]:
        v = num["v"]
        text("B", 38, bx, 158, v, RED if v.startswith("-") else INK)
        y = 172
        for ln in wrap("R", 12, num["label"], 140):
            text("R", 12, bx, y, ln, MUTED)
            y += 13
        bx += 145
    cv.hline(MARGIN, 186, CW, RULE, 1)

    # ---- region bar
    from collections import Counter
    counts = Counter(s["region"] for s in
                     data["heroes"] + data["featured"] + data["also"])
    order = ["NORTH AMERICA", "EUROPE", "MIDDLE EAST", "SOUTH ASIA",
             "EAST ASIA", "SOUTHEAST ASIA", "AFRICA", "LATIN AMERICA",
             "OCEANIA", "MARKETS", "TECH", "SPORT"]
    short = {"NORTH AMERICA": "N. AMERICA", "SOUTH ASIA": "S. ASIA",
             "EAST ASIA": "E. ASIA", "SOUTHEAST ASIA": "SE ASIA",
             "LATIN AMERICA": "LATAM", "MIDDLE EAST": "MIDEAST"}
    total = sum(counts.values())
    parts = ["%d STORIES" % total]
    for r in order:
        if counts.get(r):
            parts.append("%s %d" % (short.get(r, r), counts[r]))
    bar = " · ".join(parts)
    cv.rect(MARGIN, 190, CW, 18, INK)
    if text_w("B", 13, bar) > CW - 8:
        warns.append("FIT region bar too wide: %d" % text_w("B", 13, bar))
    center("B", 13, 512, 203, bar, CREAM)

    # ---- heroes
    for i, h in enumerate(data["heroes"]):
        x = MARGIN + i * 324
        cv.set_clip(x, 214, x + 304, 306)
        SCENES[h["scene"]](cv, x, 214, 304, 92)
        cv.reset_clip()
        rline = "%s · %s" % (h["region"], h["topic"].upper())
        if text_w("B", 13, rline) + text_w("B", 13, h["status"]) + 14 > 304:
            rline = h["region"]
        text("B", 13, x, 320, rline, RED)
        status_stamp(cv, x + 304, 306, h["status"])
        hl = wrap("B", 24, h["headline"], 304)
        fit_check("hero %d headline" % h["n"], hl, 2)
        y = 348
        for ln in hl:
            text("B", 24, x, y, ln)
            y += 27
        y = 396
        sl = wrap("R", 15, h["summary"], 304)
        fit_check("hero %d summary" % h["n"], sl, 3)
        for ln in sl:
            text("R", 15, x, y, ln)
            y += 18
        text("R", 12, x, 448, "Source: " + h["source"], MUTED)
    cv.hline(MARGIN, 454, CW, RULE, 1)

    # ---- featured (5 cols x 2 rows)
    for idx, f in enumerate(data["featured"]):
        row, col = divmod(idx, 5)
        x = MARGIN + col * 197
        y0 = 460 + row * 126
        cv.set_clip(x, y0, x + 187, y0 + 44)
        SCENES[f["scene"]](cv, x, y0, 187, 44, f.get("label"), compact=True)
        cv.reset_clip()
        status_stamp(cv, x + 187, y0 + 28, f["status"])
        hl = wrap("B", 17, f["headline"], 187)
        fit_check("featured %d headline" % f["n"], hl, 2)
        y = y0 + 66
        for ln in hl:
            text("B", 17, x, y, ln)
            y += 20
        sl = wrap("R", 12, f["summary"], 187)
        fit_check("featured %d summary" % f["n"], sl, 2)
        y = y0 + 108
        for ln in sl:
            text("R", 12, x, y, ln)
            y += 14

    # ---- also list
    text("B", 14, MARGIN, 724, "ALSO ON FRIDAY 4 DECEMBER", INK)
    cv.hline(MARGIN + 250, 712, CW - 250, RULE, 1)
    for i, a in enumerate(data["also"]):
        col, row = (0, i) if i < 13 else (1, i - 13)
        x = MARGIN + col * 490
        y = 740 + row * 14
        lw = text("B", 13, x, y, a["lead"])
        tw = text("R", 12, x + lw + 5, y, a["text"])
        if lw + 5 + tw > (478 if col == 0 else 486):
            warns.append("FIT also %s too wide: %d" % (a["lead"], lw + 5 + tw))

    # ---- bottom row: map / timeline / date check
    pins = data["heroes"] + data["featured"]
    cv.set_clip(MARGIN, 914, MARGIN + 370, 998)
    draw_map(cv, MARGIN, 914, 370, 84, pins)
    cv.reset_clip()
    text("B", 13, MARGIN + 6, 926, "WORLD MAP · PINS 1-13", INK)
    tx = 410
    text("B", 14, tx, 928, "THE DAY IN UTC", INK)
    cv.hline(tx, 932, 290, RULE, 1)
    y = 942
    for t in data["timeline"][:5]:
        text("B", 13, tx, y, t["utc"], RED)
        text("R", 12, tx + 42, y, t["label"][:44], INK)
        y += 12
    dx = 716
    text("B", 13, dx, 928, "DATE CHECK — LEFT OUT ON PURPOSE", RED)
    cv.hline(dx, 932, 284, RULE, 1)
    y = 942
    for d in data["datecheck"]:
        text("B", 13, dx, y, d["item"], INK)
        dw = text_w("R", 12, d["date"])
        text("R", 12, dx + 284 - dw, y, d["date"], MUTED)
        y += 12

    # ---- footer
    center("R", 12, 512, 1010,
           "Every story above happened or was first reported on Friday 4 December 2026 "
           "in some time zone. Original drawings; no photographs.", MUTED)
    center("R", 12, 512, 1021,
           "Claims are labelled CLAIM and the claimant is named. Sources: Reuters, AP, AFP, "
           "Al Jazeera, WSJ, CBS, CoinDesk, Nikkei Asia, USGS, UN.", MUTED)
    return cv, warns


def main():
    outdir = os.environ.get("MAKEFUN_OUTPUT_DIR", "/output")
    out = sys.argv[1] if len(sys.argv) > 1 else os.path.join(outdir, "entry.png")
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    with open(os.path.join(HERE, "stories.json"), encoding="utf-8") as f:
        data = json.load(f)
    cv, warns = render(data)
    n = write_png(cv, out)
    print("wrote %s (%d bytes, %dx%d)" % (out, n, W, H))
    for w in warns:
        print("FIT WARNING:", w)
    if warns:
        print("%d fit warnings" % len(warns))
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
