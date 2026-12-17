#!/usr/bin/env python3
"""Procedural motion-graphics renderer: 'The History of Engineering' (vertical 1080x1920).
Everything is beat-locked to BPM (env EDIT_BPM, default 128). 16 bars.
usage: render.py out.raw.mp4        -> renders silent video
       render.py --still t1,t2,.. outdir   -> PNG stills for preview
"""
import math, os, sys, random, subprocess
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageFilter
from multiprocessing import Pool

HERE = os.path.dirname(os.path.abspath(__file__))
W, H, FPS = 1080, 1920, 30
BPM = float(os.environ.get("EDIT_BPM", 128))
BEAT = 60.0 / BPM
BAR = BEAT * 4
NBARS = 16
DUR = NBARS * BAR
NF = int(round(DUR * FPS))

WHITE = (240, 238, 232); ORANGE = (255, 110, 40); RED = (255, 40, 50)
CYAN = (90, 210, 255); PURPLE = (150, 80, 230); GREEN = (130, 255, 140); GOLD = (255, 200, 90)

# ---------------------------------------------------------------- helpers
def clamp(x, a=0.0, b=1.0): return max(a, min(b, x))
def lerp(a, b, t): return a + (b - a) * t
def ease(x): x = clamp(x); return x * x * (3 - 2 * x)
def eo(x): x = clamp(x); return 1 - (1 - x) ** 3
def eo5(x): x = clamp(x); return 1 - (1 - x) ** 5
def pr(t, a, b): return clamp((t - a) / (b - a)) if b > a else (1.0 if t >= a else 0.0)
def cs(c, a): return tuple(int(clamp(v * a, 0, 255)) for v in c)
def mixc(a, b, t): return tuple(int(lerp(x, y, t)) for x, y in zip(a, b))

_fc = {}
def F(name, size):
    k = (name, int(size))
    if k not in _fc:
        _fc[k] = ImageFont.truetype(os.path.join(HERE, "fonts", name + ".ttf"), int(size))
    return _fc[k]

def tw(s, font, track=0): return sum(font.getlength(ch) for ch in s) + track * max(0, len(s) - 1)

def text(d, cx, cy, s, font, fill, track=0, anchor="c"):
    w = tw(s, font, track)
    x = cx - w / 2 if anchor == "c" else (cx - w if anchor == "r" else cx)
    for ch in s:
        d.text((x, cy), ch, font=font, fill=fill, anchor="lm")
        x += font.getlength(ch) + track

def fitsize(name, s, size, maxw, track=0):
    while size > 20 and tw(s, F(name, size), track) > maxw: size -= 4
    return F(name, size)

def scramble(s, p, seed):
    rnd = random.Random(seed); out = ""
    for i, ch in enumerate(s):
        th = (i / max(1, len(s))) * 0.7 + 0.3
        if ch == " " or p >= th: out += ch
        elif ch.isdigit(): out += str(rnd.randint(0, 9))
        else: out += rnd.choice("ABCDEFGHKLMNPRSTXZ#%/")
    return out

def pl(d, pts, c, w=3, prog=1.0, closed=False):
    if closed: pts = list(pts) + [pts[0]]
    if prog >= 1: d.line(pts, fill=c, width=w, joint="curve"); return
    L = [math.hypot(b[0]-a[0], b[1]-a[1]) for a, b in zip(pts, pts[1:])]
    tot = sum(L) * prog; acc = 0; out = [pts[0]]
    for (a, b), l in zip(zip(pts, pts[1:]), L):
        if acc + l <= tot: out.append(b); acc += l
        else:
            f = (tot - acc) / max(l, 1e-6); out.append((lerp(a[0], b[0], f), lerp(a[1], b[1], f))); break
    if len(out) > 1: d.line(out, fill=c, width=w, joint="curve")

def mk(cx, cy, k=1.0, ang=0.0):
    c, s = math.cos(ang), math.sin(ang)
    return lambda x, y: (cx + (x*c - y*s) * k, cy + (x*s + y*c) * k)

_g = {}
def grad(top, bot):
    k = (top, bot)
    if k not in _g:
        a = np.linspace(0, 1, H)[:, None, None]
        arr = np.array(top)[None, None, :] * (1 - a) + np.array(bot)[None, None, :] * a
        _g[k] = Image.fromarray(np.repeat(arr, W, axis=1).astype(np.uint8))
    return _g[k].copy()

def embers(d, t, seed=1, n=60, col=ORANGE, speed=90):
    r = random.Random(seed)
    for _ in range(n):
        x0, y0 = r.random() * W, r.random() * H
        sp = speed * (0.4 + r.random()); sz = 1 + r.random() * 3; ph = r.random() * 6.28
        y = (y0 - t * sp) % H; x = x0 + math.sin(t * 0.8 + ph) * 30
        a = 0.35 + 0.65 * (0.5 + 0.5 * math.sin(t * 3 + ph))
        d.ellipse([x-sz, y-sz, x+sz, y+sz], fill=cs(col, a))

def bolt(d, p, q, rng, w, col, disp=70, depth=6, branch=0.0):
    pts = [p, q]
    for _ in range(depth):
        new = [pts[0]]
        for a, b in zip(pts, pts[1:]):
            L = math.hypot(b[0]-a[0], b[1]-a[1]) + 1e-6
            nx, ny = -(b[1]-a[1]) / L, (b[0]-a[0]) / L
            o = (rng.random() - .5) * disp
            new += [((a[0]+b[0])/2 + nx*o, (a[1]+b[1])/2 + ny*o), b]
        pts = new; disp *= 0.5
    d.line(pts, fill=col, width=w, joint="curve")
    if branch > 0:
        for _ in range(3):
            i = rng.randint(len(pts)//4, 3*len(pts)//4); a = pts[i]
            bq = (a[0] + (rng.random()-.5) * 400, a[1] + rng.random() * 260)
            bolt(d, a, bq, rng, max(2, w//2), col, disp=40, depth=4)

# ---------------------------------------------------------------- shared layout
def card(img, d, tl, year, name, jp, acc):
    p = pr(tl, 0, 0.32)
    ys = scramble(year, p, int(tl * FPS))
    yf = F("bebas", 330)
    g = int((1 - p) * 22 * math.sin(tl * 90))
    text(d, 540 - g, 300, ys, yf, cs(acc, 0.8), track=6)
    text(d, 540 + g, 300, ys, yf, WHITE, track=6)
    w = int(900 * eo(pr(tl, 0.08, 0.5)))
    d.line([(540 - w/2, 1500), (540 + w/2, 1500)], fill=acc, width=4)
    pn = eo(pr(tl, 0.05, 0.45))
    tr = 6 + 40 * (1 - pn)
    f = fitsize("mincho", name, 88, 980, 6)
    text(d, 540, 1560, name, f, cs(WHITE, pn), track=tr)
    text(d, 540, 1660, jp, F("mincho", 54), cs(acc, pn), track=10)

# ---------------------------------------------------------------- scenes
def sc_intro(tl, dur):
    img = grad((2, 2, 5), (10, 5, 14)); d = ImageDraw.Draw(img)
    half = 2 * BEAT
    embers(d, tl, 3, 40, (160, 60, 40), 40)
    if tl < half:
        s = "NATURE SET THE LIMITS."
        n = int(len(s) * eo(pr(tl, 0.05, 0.75)))
        text(d, 540, 960, s[:n], F("mincho", 66), WHITE, track=5)
        if n < len(s) and int(tl * 14) % 2 == 0:
            d.rectangle([540 + tw(s[:n], F("mincho", 66), 5) / 2 + 8, 925, 540 + tw(s[:n], F("mincho", 66), 5) / 2 + 30, 995], fill=WHITE)
        text(d, 540, 1100, "限界", F("mincho", 120), cs(WHITE, 0.12 * eo(pr(tl, 0.2, 0.7))), track=30)
    else:
        t2 = tl - half; k = eo5(pr(t2, 0, 0.18))
        text(d, 540, 820, "ENGINEERS", fitsize("mincho", "ENGINEERS", int(190 * (1.5 - 0.5 * k)), 1000, 4), WHITE, track=4)
        text(d, 540, 1010, "BROKE THEM.", fitsize("mincho", "BROKE THEM.", int(190 * (1.5 - 0.5 * k)), 1000, 4), RED, track=4)
        d.line([(80, 1130), (80 + 920 * eo(pr(t2, 0.1, 0.5)), 1130)], fill=RED, width=5)
        text(d, 540, 1210, "壊す者たち", F("mincho", 56), cs(WHITE, 0.8 * eo(pr(t2, 0.2, 0.5))), track=18)
    return img

def sc_pyramid(tl, dur):
    u = tl / dur
    img = grad((6, 4, 14), (70, 28, 14)); d = ImageDraw.Draw(img)
    rs = random.Random(5)
    for _ in range(70):
        d.point((rs.random() * W, rs.random() * 700), fill=cs(WHITE, rs.random()))
    pulse = 1 + 0.02 * math.sin(tl * 9)
    for r, a in [(430, .10), (380, .18), (330, .3)]:
        d.ellipse([540-r*pulse, 800-r*pulse, 540+r*pulse, 800+r*pulse], outline=cs(ORANGE, a), width=3)
    d.ellipse([540-300*pulse, 800-300*pulse, 540+300*pulse, 800+300*pulse], fill=(255, 96, 34))
    # distant pyramids
    d.polygon([(40, 1280), (210, 1130), (380, 1280)], fill=(26, 12, 12))
    d.polygon([(700, 1280), (860, 1150), (1030, 1280)], fill=(26, 12, 12))
    base_y, apex_y, hb = 1280, 732, 430; N = 24
    nvis = N * eo(pr(u, 0.02, 0.72))
    for k in range(int(math.ceil(nvis))):
        y0 = base_y - k * (base_y - apex_y) / N; y1 = base_y - (k + 1) * (base_y - apex_y) / N
        frac = min(1.0, nvis - k)
        y1 = lerp(y0, y1, frac)
        h0 = hb * (y0 - apex_y) / (base_y - apex_y); h1 = hb * (y1 - apex_y) / (base_y - apex_y)
        d.polygon([(540-h0, y0), (540, y0), (540, y1), (540-h1, y1)], fill=(92, 50, 28), outline=(255, 170, 90))
        d.polygon([(540, y0), (540+h0, y0), (540+h1, y1), (540, y1)], fill=(30, 16, 12), outline=(150, 80, 40))
        rk = random.Random(k)
        for j in range(-int(h0 // 55), int(h0 // 55) + 1):
            x = 540 + j * 55 + (28 if k % 2 else 0)
            if abs(x - 540) < h1 - 4: d.line([(x, y0), (x, y1)], fill=(130, 70, 36), width=1)
    topy = base_y - nvis * (base_y - apex_y) / N
    # ramp + workers
    rx = 540 + hb * (topy - apex_y) / (base_y - apex_y)
    d.line([(1040, base_y), (rx, topy)], fill=cs(ORANGE, .8), width=3)
    for i in range(7):
        f = (i / 7 + tl * 0.5) % 1
        d.ellipse([lerp(1040, rx, f)-5, lerp(base_y, topy, f)-9, lerp(1040, rx, f)+5, lerp(base_y, topy, f)+1], fill=WHITE)
    # ground + dunes
    d.rectangle([0, base_y, W, H], fill=(14, 7, 8))
    for j in range(5):
        pts = [(x, base_y + 40 + j * 40 + 14 * math.sin(x / 130 + j + tl)) for x in range(0, W + 40, 40)]
        d.line(pts, fill=cs(ORANGE, 0.25), width=2)
    # capstone
    if u > 0.72:
        k = eo5(pr(u, 0.72, 0.8))
        d.polygon([(540, apex_y - 30 * k), (540 - 26, apex_y + 40), (540 + 26, apex_y + 40)], fill=GOLD)
    # dimension lines
    a = eo(pr(u, 0.45, 0.8))
    if a > 0:
        d.line([(1000, base_y), (1000, lerp(base_y, apex_y, a))], fill=CYAN, width=3)
        text(d, 1000, 1000, "146.6 m", F("mono", 34), cs(CYAN, a), anchor="r")
        d.line([(540 - 430 * a, 1360), (540 + 430 * a, 1360)], fill=CYAN, width=3)
        text(d, 540, 1405, "230.3 m", F("mono", 34), cs(CYAN, a))
    embers(d, tl, 7, 40)
    card(img, d, tl, "2560 BC", "THE GREAT PYRAMID", "大ピラミッド", ORANGE)
    return img

def sc_aqueduct(tl, dur):
    u = tl / dur
    img = grad((4, 14, 24), (30, 60, 70)); d = ImageDraw.Draw(img)
    sky = (14, 30, 40)
    for r in range(8):
        d.ellipse([200-r*60, 560-r*60, 880+r*60, 1240+r*60], outline=cs(CYAN, 0.04), width=2)
    S = 190; scroll = (tl * 40) % S
    tiers = [(1500, 1250, 76, 0.0), (1250, 1050, 62, 0.25), (1050, 940, 0, 0.5)]
    for ti, (yb, yt, rad, st) in enumerate(tiers):
        for i in range(-1, 8):
            x = i * S - scroll + 40
            p = ease(pr(u, st + abs(i - 3.5) * 0.02, st + 0.25 + abs(i - 3.5) * 0.02))
            ytop = lerp(yb, yt, p)
            if p <= 0: continue
            d.rectangle([x - S/2, ytop, x + S/2, yb], fill=(54, 46, 38), outline=(255, 200, 140), width=2)
            for yy in range(int(yb) - 30, int(ytop), -30):
                d.line([(x - S/2, yy), (x + S/2, yy)], fill=(80, 68, 56), width=1)
            if rad:
                ys = yt + (yb - yt) * 0.38
                pts = [(x + rad * math.cos(a), ys - rad * math.sin(a) * 1.0) for a in np.linspace(0, math.pi, 20)]
                pts = [(px, max(py, ytop + 4)) for px, py in pts]
                poly = [(x - rad, yb)] + [(x - rad, max(ys, ytop + 4))] + pts[::-1] + [(x + rad, yb)]
                d.polygon(poly, fill=sky, outline=(255, 200, 140))
    # water channel
    wp = ease(pr(u, 0.55, 0.9))
    if wp > 0:
        d.rectangle([0, 900, W, 940], fill=(20, 40, 55), outline=cs(CYAN, wp), width=2)
        for i in range(14):
            x = ((i * 90 - tl * 600) % (W + 180)) - 90
            d.line([(x, 918), (x + 60, 918)], fill=cs(CYAN, wp), width=5)
    # flow lines below
    d.rectangle([0, 1500, W, H], fill=(4, 8, 12))
    for j in range(6):
        pts = [(x, 1540 + j * 30 + 6 * math.sin(x / 70 + j + tl * 3)) for x in range(0, W + 30, 30)]
        d.line(pts, fill=cs(CYAN, 0.25), width=2)
    embers(d, tl, 9, 30, CYAN, 50)
    card(img, d, tl, "312 BC", "ROMAN AQUEDUCTS", "水道橋", CYAN)
    return img

def sc_steam(tl, dur):
    u = tl / dur
    img = grad((10, 8, 10), (36, 22, 14)); d = ImageDraw.Draw(img)
    Cx, Cy, R = 760, 1020, 300
    th = tl * 7.0
    ap = lambda a, b: eo(pr(u, a, b))
    # boiler
    pb = ap(0.0, 0.3)
    bx = int(-300 * (1 - pb))
    d.rounded_rectangle([20 + bx, 1330, 760 + bx, 1470], radius=60, fill=(46, 34, 26), outline=cs(ORANGE, pb), width=4)
    for x in range(70, 740, 60): d.ellipse([x+bx-5, 1395, x+bx+5, 1405], fill=cs(GOLD, pb))
    d.rectangle([120 + bx, 1130, 170 + bx, 1332], fill=(40, 30, 24), outline=cs(WHITE, .6 * pb), width=2)
    for i in range(6):
        f = ((tl * 0.9 + i / 6) % 1)
        r = 24 + 80 * f
        d.ellipse([145 + bx + 30 * f - r, 1120 - 600 * f - r, 145 + bx + 30 * f + r, 1120 - 600 * f + r], outline=cs((200, 190, 180), (1 - f) * 0.8 * pb), width=3)
    # cylinder + piston
    pc = ap(0.15, 0.45)
    ox = int(-200 * (1 - pc))
    rc, L = 110, 400
    Px, Py = Cx + rc * math.cos(th), Cy + rc * math.sin(th)
    xh = Px - math.sqrt(L**2 - (Py - Cy)**2)
    xp = xh - 140
    d.rectangle([60 + ox, Cy - 80, 380 + ox, Cy + 80], fill=(34, 26, 22), outline=cs(WHITE, pc), width=4)
    d.rectangle([xp - 36 + ox, Cy - 70, xp + ox, Cy + 70], fill=(150, 130, 110))
    d.line([(xp + ox, Cy), (xh, Cy)], fill=(210, 200, 190), width=14)
    d.rectangle([xh - 22, Cy - 36, xh + 22, Cy + 36], fill=(180, 90, 40), outline=WHITE, width=2)
    d.line([(xh, Cy), (Px, Py)], fill=cs(WHITE, .95), width=18)
    d.rectangle([140 + ox, Cy - 130, 300 + ox, Cy - 80], fill=(50, 36, 28), outline=cs(ORANGE, pc), width=3)
    d.line([(220 + ox, Cy - 130), (160 + bx, 1330)], fill=cs(WHITE, .5 * pc), width=8)
    # flywheel
    pw = ap(0.3, 0.7)
    Rr = R * pw
    if Rr > 5:
        d.ellipse([Cx-Rr, Cy-Rr, Cx+Rr, Cy+Rr], outline=cs((215, 205, 195), pw), width=16)
        if Rr > 40: d.ellipse([Cx-Rr+30, Cy-Rr+30, Cx+Rr-30, Cy+Rr-30], outline=cs(ORANGE, pw * .7), width=3)
        for k in range(8):
            a = th * 0.9 + k * math.pi / 4
            d.line([(Cx, Cy), (Cx + (Rr - 12) * math.cos(a), Cy + (Rr - 12) * math.sin(a))], fill=cs((170, 160, 150), pw), width=12)
        d.ellipse([Cx-52, Cy-52, Cx+52, Cy+52], fill=(70, 60, 54), outline=WHITE, width=4)
        d.ellipse([Px-22, Py-22, Px+22, Py+22], fill=ORANGE)
    # gauge
    pg = ap(0.6, 0.9)
    gx, gy = 880, 520
    d.ellipse([gx-110, gy-110, gx+110, gy+110], outline=cs(WHITE, pg), width=6, fill=(14, 10, 10))
    for k in range(11):
        a = math.radians(150 + k * 24); d.line([(gx + 90*math.cos(a), gy + 90*math.sin(a)), (gx + 104*math.cos(a), gy + 104*math.sin(a))], fill=cs(WHITE, pg), width=3)
    na = math.radians(150 + 240 * clamp(0.65 + 0.2 * math.sin(tl * 11) + u * 0.2))
    d.line([(gx, gy), (gx + 85*math.cos(na), gy + 85*math.sin(na))], fill=cs(RED, pg), width=6)
    text(d, gx, gy + 150, "PSI", F("mono", 30), cs(WHITE, pg))
    embers(d, tl, 11, 50)
    card(img, d, tl, "1776", "THE STEAM ENGINE", "蒸気機関", ORANGE)
    return img

def sc_electric(tl, dur):
    u = tl / dur
    img = grad((6, 4, 18), (22, 12, 40)); d = ImageDraw.Draw(img)
    ign = pr(tl, 0.12, 0.2)
    fl = (0.7 + 0.3 * math.sin(tl * 60)) if ign > 0 else 0
    cx, cy, R = 540, 880, 230
    # glow rings
    for r, a in [(560, .05), (480, .09), (400, .16), (330, .28)]:
        if ign > 0: d.ellipse([cx-r, cy-r, cx+r, cy+r], fill=cs((255, 200, 90), a * fl * 0.35))
    # bulb
    d.ellipse([cx-R, cy-R, cx+R, cy+R], outline=cs(WHITE, .9), width=8)
    d.polygon([(cx-R*0.45, cy+R*0.88), (cx+R*0.45, cy+R*0.88), (cx+R*0.38, cy+R*1.5), (cx-R*0.38, cy+R*1.5)], fill=(60, 50, 56), outline=WHITE)
    for k in range(5): d.line([(cx-R*0.4, cy+R*(1.0+k*0.1)), (cx+R*0.4, cy+R*(1.0+k*0.1))], fill=(130, 120, 120), width=3)
    zz = [(cx-90, cy+R*0.9), (cx-90, cy+30)] + [(cx-90 + i*30, cy+30 - (i % 2) * 40 - 20) for i in range(1, 7)] + [(cx+90, cy+R*0.9)]
    d.line(zz, fill=cs((255, 220, 120) if ign > 0 else (140, 120, 100), 1), width=9 if ign else 4)
    # pylons
    for sx, dirx in [(150, 1), (930, -1)]:
        tp = (sx, 480)
        d.polygon([(sx - 110*dirx*-1 - 0, 1500), (sx + 110*dirx*-1, 1500), (sx, 480)], outline=cs(WHITE, .85), width=4)
        for yy in range(560, 1500, 90):
            hw = 110 * (yy - 480) / 1020
            d.line([(sx - hw, yy), (sx + hw, yy)], fill=cs(WHITE, .6), width=3)
            d.line([(sx - hw, yy), (sx + hw*0.2, yy + 90)], fill=cs(WHITE, .4), width=2)
        d.line([(sx - 90, 560), (sx + 90, 560)], fill=cs(WHITE, .9), width=6)
    for i, (y0, y1) in enumerate([(560, 560)]):
        pts = [(150 + x * (780 / 40), 560 + 160 * math.sin(math.pi * x / 40)) for x in range(41)]
        d.line(pts, fill=cs(CYAN, .8), width=3)
    # lightning
    if ign > 0:
        rng = random.Random(int(tl * 18))
        for tgt in [(150, 480), (930, 480), (150, 560), (930, 560)]:
            if rng.random() < 0.8:
                bolt(d, (cx + rng.uniform(-30, 30), cy - R * 0.2), tgt, rng, 5, (190, 220, 255), disp=140, depth=7, branch=1)
        for _ in range(2):
            bolt(d, (cx, cy - R), (rng.uniform(100, 980), rng.uniform(100, 300)), rng, 4, (150, 170, 255), disp=160, depth=7)
    d.rectangle([0, 1500, W, H], fill=(8, 5, 14))
    for j in range(4): d.line([(0, 1520 + j*26), (W, 1520 + j*26)], fill=cs(PURPLE, .3), width=2)
    embers(d, tl, 13, 40, (160, 180, 255), 120)
    card(img, d, tl, "1882", "THE ELECTRIC GRID", "電力網", GOLD)
    return img

def sc_bridge(tl, dur):
    u = tl / dur
    img = grad((20, 8, 28), (150, 60, 40)); d = ImageDraw.Draw(img)
    for r in range(6): d.ellipse([540-120-r*70, 700-120-r*70, 540+120+r*70, 700+120+r*70], outline=cs(ORANGE, 0.09), width=2)
    deck = 1330; top = 640
    tp = ease(pr(u, 0.0, 0.3))
    towers = [270, 810]
    for tx in towers:
        h = (deck + 120 - top) * tp
        y0 = deck + 120 - h
        d.polygon([(tx-82, deck+120), (tx-64, y0), (tx+64, y0), (tx+82, deck+120)], fill=(48, 34, 38), outline=(255, 190, 150), width=3)
        for off in (-26, 26):
            if tp > .6:
                d.polygon([(tx+off-20, deck-10), (tx+off-20, y0 + 170), (tx+off, y0 + 120), (tx+off+20, y0 + 170), (tx+off+20, deck-10)], fill=(10, 6, 12), outline=(255, 190, 150), width=2)
        d.line([(tx-70, y0), (tx+70, y0)], fill=(255, 190, 150), width=6)
    cp = ease(pr(u, 0.25, 0.55))
    def catenary(xa, xb, ya, yb, sag, n=40):
        return [(lerp(xa, xb, i/n), lerp(ya, yb, i/n) + sag * 4 * (i/n) * (1 - i/n)) for i in range(n+1)]
    cab = (255, 220, 170)
    pl(d, catenary(270, 810, top + 4, top + 4, 620), cab, 4, cp)
    pl(d, catenary(-40, 270, deck - 30, top + 4, 70), cab, 4, cp)
    pl(d, catenary(810, 1120, top + 4, deck - 30, 70), cab, 4, cp)
    sp = pr(u, 0.5, 0.85)
    for x in range(290, 800, 24):
        if (x - 290) / 510 > sp: break
        y = top + 4 + 620 * 4 * ((x - 270)/540) * (1 - (x-270)/540)
        d.line([(x, y), (x, deck)], fill=cs(cab, .75), width=2)
    st = pr(u, 0.7, 0.98)
    for tx, dr in [(270, 1), (810, -1)]:
        for k in range(14):
            if k / 14 > st: break
            for side in (-1, 1):
                x = tx + side * (80 + k * 28) * 1.0
                d.line([(tx, top + 30), (x, deck)], fill=cs(WHITE, .5), width=2)
    d.line([(-20, deck), (1100, deck)], fill=(230, 210, 190), width=14)
    d.rectangle([0, deck + 120, W, H], fill=(10, 4, 14))
    for j in range(9):
        pts = [(x, deck + 150 + j * 26 + 5 * math.sin(x / 55 + j * 1.3 + tl * 3)) for x in range(0, W + 25, 25)]
        d.line(pts, fill=cs(ORANGE, .35 - j * .03), width=2)
    for i in range(6):
        x = ((i * 220 + tl * 120) % (W + 120)) - 60
        d.ellipse([x-6, deck-24, x+6, deck-12], fill=GOLD)
    embers(d, tl, 17, 40)
    card(img, d, tl, "1883", "THE BROOKLYN BRIDGE", "吊り橋", ORANGE)
    return img

HEX = lambda cx, cy, r: [(cx + r*math.cos(math.radians(60*k+30)), cy + r*math.sin(math.radians(60*k+30))) for k in range(6)]

def sc_warn(tl, dur):
    u = tl / dur
    img = grad((12, 0, 4), (4, 0, 2)); d = ImageDraw.Draw(img)
    for r in range(6):
        rr = 1100 * ((1 - u) ** 1.2) * (1 - r * 0.14) + 60
        d.ellipse([540-rr, 960-rr, 540+rr, 960+rr], outline=cs(RED, 0.08 + r * 0.04), width=2)
    for gy in range(3):
        for gx in range(5):
            x = gx * 260 + (130 if gy % 2 else 0); y = 300 + gy * 650
            d.polygon(HEX(x, y, 150), outline=cs(RED, 0.2 + 0.2 * (0.5 + 0.5 * math.sin(tl * 8 + gx + gy))), width=3)
    for y0, sgn in [(150, 1), (1770, -1)]:
        d.rectangle([0, y0 - 40, W, y0 + 40], fill=cs(RED, 0.9))
        for k in range(-2, 40):
            x = k * 60 + (tl * 200 * sgn) % 60
            d.polygon([(x, y0 - 40), (x + 30, y0 - 40), (x + 70, y0 + 40), (x + 40, y0 + 40)], fill=(10, 0, 2))
    text(d, 540, 230, "警告  WARNING  警告  WARNING", F("mono", 34), cs(RED, .9 if int(tl * 10) % 2 else .4))
    s1, s2 = "SCIENTISTS STUDY", "THE WORLD AS IT IS."
    n = int((len(s1) + len(s2)) * eo(pr(tl, 0.05, 1.3)))
    f = F("mincho", 84)
    text(d, 540, 900, s1[:n], f, WHITE, track=4)
    if n > len(s1): text(d, 540, 1020, s2[:n - len(s1)], f, WHITE, track=4)
    if tl > 1.4: text(d, 540, 1200, "— THEODORE VON KÁRMÁN", F("mono", 34), cs(WHITE, .7))
    return img

KIN = [("ENGINEERS", RED), ("CREATE THE WORLD", WHITE), ("THAT NEVER", WHITE), ("HAS BEEN.", RED)]
def sc_kinetic(tl, dur):
    k = min(3, int(tl // BEAT)); lt = tl - k * BEAT
    inv = (k % 2 == 1)
    bg = (240, 238, 232) if inv else (4, 2, 6)
    img = Image.new("RGB", (W, H), bg); d = ImageDraw.Draw(img)
    s, col = KIN[k]
    if inv and col == WHITE: col = (6, 4, 8)
    if inv and col == RED: col = RED
    sz = int(230 * (1.4 - 0.4 * eo5(pr(lt, 0, 0.14))))
    words = s.split(" ") if len(s) > 10 else [s]
    if len(words) == 3:
        lines = [words[0], words[1] + " " + words[2]]
    elif len(words) == 2: lines = words
    else: lines = words
    for i, ln in enumerate(lines):
        f = fitsize("mincho", ln, sz, 1000, 2)
        text(d, 540, 960 + (i - (len(lines) - 1) / 2) * 230, ln, f, col, track=2)
    for i in range(0, W, 90):
        d.line([(i, 0), (i + 40, 70)], fill=cs(RED, .6), width=4)
    return img

# ---- montage icons -------------------------------------------------------
def icon_flight(d, u, tl, acc):
    x = lerp(640, 470, u); y = 900 + 25 * math.sin(tl * 5)
    T = mk(x, y, 0.8, math.radians(-3 + 3 * math.sin(tl * 5)))
    L = lambda a, b, w=8, c=WHITE: d.line([T(*a), T(*b)], fill=c, width=w)
    yu = lambda xx: -70 + (xx + 330) / 640 * -15
    yl = lambda xx: 50 + (xx + 330) / 640 * -15
    L((-330, yu(-330)), (310, yu(310)), 10); L((-330, yl(-330)), (310, yl(310)), 10)
    xs = np.linspace(-300, 280, 8)
    for i, xx in enumerate(xs):
        L((xx, yu(xx)), (xx, yl(xx)), 5, cs(WHITE, .8))
        if i < 7: L((xx, yu(xx)), (xs[i+1], yl(xs[i+1])), 2, cs(acc, .9))
    L((-480, -30), (-380, -20), 8); L((-480, 12), (-380, 22), 8)
    L((-380, -20), (-330, yu(-330)+10), 4); L((-380, 22), (-330, yl(-330)), 4)
    L((-300, 130), (290, 115), 6); L((-120, yl(-120)), (-140, 130), 4); L((120, yl(120)), (140, 118), 4)
    d.ellipse([a - 18 for a in T(-60, 22)] + [a + 18 for a in T(-60, 22)], outline=WHITE, width=5)
    L((-60, 24), (70, 40), 10)
    pa = tl * 60
    for px in (310, 330):
        c = T(px + 20, -15)
        d.ellipse([c[0]-14, c[1]-110, c[0]+14, c[1]+110], fill=cs(acc, .25))
        L((px + 20, -15 - 105 * math.cos(pa)), (px + 20, -15 + 105 * math.cos(pa)), 8, cs(WHITE, .9))
    L((420, -70), (420, 50), 8); L((420, -70), (330, yu(330)), 3); L((420, 50), (330, yl(330)), 3)
    for i in range(14):
        yy = 420 + (i * 97) % 900; xx = ((i * 211 - tl * 1800) % 1500) - 200
        d.line([(xx, yy), (xx + 160, yy)], fill=cs(WHITE, .25), width=3)

def icon_sky(d, u, tl, acc):
    tiers = [(-180, 180, 0, 420), (-130, 130, -150, 0), (-90, 90, -280, -150), (-50, 50, -360, -280), (-18, 18, -450, -360)]
    gp = eo(pr(u, 0, 0.8))
    base = 1230
    for ti, (xa, xb, ya, yb) in enumerate(tiers):
        ya2 = base - (yb - ya) * 0 + 0
    sc = 1.15
    yb = base
    for ti, (xa, xb, ya, yb_) in enumerate(tiers):
        h = (yb_ - ya) * sc * eo(pr(u, ti * .1, ti * .1 + .5))
        y1 = base + (yb_ - 420) * sc
        y0 = y1 - h
        d.rectangle([540 + xa*sc, y0, 540 + xb*sc, y1], fill=(14, 16, 30), outline=cs(WHITE, .9), width=3)
        rn = random.Random(ti)
        for wy in range(int(y0) + 16, int(y1) - 10, 26):
            for wx in range(int(540 + xa*sc) + 14, int(540 + xb*sc) - 10, 22):
                if rn.random() < .55 and (wx * wy + int(tl * 12)) % 7: d.rectangle([wx, wy, wx + 8, wy + 12], fill=cs(GOLD, .9))
    ytop = base + (-450 - 420) * sc * 1.0 + 0
    ytop = base + (-450 - 420) * sc
    d.line([(540, ytop + (1 - gp) * 200), (540, ytop - 120 * gp)], fill=WHITE, width=5)
    for k, bx in enumerate([-1, 1]):
        a = math.radians(-90 + bx * (20 + 12 * math.sin(tl * 4 + k)))
        d.polygon([(540, ytop), (540 + 900 * math.cos(a - .04), ytop + 900 * math.sin(a - .04)), (540 + 900 * math.cos(a + .04), ytop + 900 * math.sin(a + .04))], fill=cs(WHITE, .12))
    d.rectangle([0, base + 0, W, H], fill=(6, 6, 12))

def icon_dam(d, u, tl, acc):
    cx = 540
    d.polygon([(0, 560), (330, 560), (400, 1500), (0, 1500)], fill=(46, 28, 24), outline=(255, 150, 100), width=3)
    d.polygon([(1080, 560), (750, 560), (680, 1500), (1080, 1500)], fill=(46, 28, 24), outline=(255, 150, 100), width=3)
    gp = eo(pr(u, 0, 0.7))
    top = lerp(1400, 600, gp)
    d.polygon([(330, 600), (750, 600), (680, 1500), (400, 1500)], fill=(86, 82, 90), outline=WHITE, width=3)
    d.rectangle([330, 600, 750, top if top > 600 else 600], fill=(10, 10, 20)) if False else None
    for yy in range(640, 1500, 40): d.line([(330 + (yy - 600) * 70 / 900, yy), (750 - (yy - 600) * 70 / 900, yy)], fill=(120, 116, 128), width=1)
    d.rectangle([330, 560, 750, 600], fill=(130, 126, 140), outline=WHITE, width=3)
    for tx in (350, 410, 670, 730): d.polygon([(tx - 20, 560), (tx - 20, 480), (tx, 440), (tx + 20, 480), (tx + 20, 560)], fill=(90, 84, 96), outline=WHITE, width=2)
    d.rectangle([0, 600, 330, 700], fill=cs(CYAN, .25)); d.rectangle([750, 600, W, 700], fill=cs(CYAN, .25))
    for side in (-1, 1):
        for i in range(10):
            f = (i / 10 + tl * 1.6) % 1
            x = 540 + side * (230 + 40 * f) ; y = 700 + f * 750
            d.line([(x + side * 30, y), (x + side * 30, y + 50)], fill=cs(CYAN, 1 - f * .6), width=6)
    for j in range(6):
        d.line([(0, 1500 + j * 34), (W, 1500 + j * 34 + 8 * math.sin(tl * 4 + j))], fill=cs(CYAN, .3), width=2)

def icon_trans(d, u, tl, acc):
    cx, cy = 540, 900
    p = eo(pr(u, 0, 0.5))
    d.ellipse([cx-260, cy-260, cx+260, cy+260], outline=cs(WHITE, p), width=8)
    pts = {"B": [(cx-360, cy), (cx-60, cy)], "bar": [(cx-60, cy-130), (cx-60, cy+130)],
           "C": [(cx-60, cy-70), (cx+120, cy-180), (cx+120, cy-420)],
           "E": [(cx-60, cy+70), (cx+120, cy+180), (cx+120, cy+420)]}
    for k, v in pts.items(): pl(d, v, WHITE, 12 if k == "bar" else 8, p)
    d.polygon([(cx+120, cy+180), (cx+70, cy+168), (cx+90, cy+130)], fill=WHITE)
    for k, (lx, ly) in {"B": (cx-390, cy), "C": (cx+160, cy-420), "E": (cx+160, cy+420)}.items():
        text(d, lx, ly, k, F("bebas", 70), cs(acc, p))
    path = [(cx+120, cy+420), (cx+120, cy+180), (cx-60, cy+70), (cx-60, cy-70), (cx+120, cy-180), (cx+120, cy-420)]
    lens = [math.hypot(b[0]-a[0], b[1]-a[1]) for a, b in zip(path, path[1:])]; tot = sum(lens)
    for i in range(12):
        f = ((i / 12) + tl * 1.4) % 1; dist = f * tot; acc_l = 0
        for (a, b), l in zip(zip(path, path[1:]), lens):
            if dist <= acc_l + l:
                q = (dist - acc_l) / l; px, py = lerp(a[0], b[0], q), lerp(a[1], b[1], q)
                d.ellipse([px-9, py-9, px+9, py+9], fill=acc); break
            acc_l += l

def icon_sput(d, u, tl, acc):
    cx, cy = 540, 880
    rs = random.Random(3)
    for _ in range(80): d.point((rs.random() * W, rs.random() * 1500), fill=cs(WHITE, rs.random()))
    for i in range(30):
        a0 = i / 30 * 2 * math.pi
        a1 = a0 + 0.12
        pts = [(cx + 470 * math.cos(a), cy + 190 * math.sin(a)) for a in (a0, a1)]
        d.line(pts, fill=cs(WHITE, .35), width=2)
    ang = u * 1.2
    sx, sy = cx + 470 * math.cos(ang - 1.2), cy + 190 * math.sin(ang - 1.2)
    sx, sy = cx + 40 * math.sin(tl * 3), cy
    R = 150
    for k, ad in enumerate([-28, -12, 12, 28]):
        a = math.radians(180 + ad + 6 * math.sin(tl * 6 + k))
        d.line([(sx - 60, sy + ad * 1.2), (sx + 520 * math.cos(a) * -1 - 60 - 480, sy + 520 * math.sin(a) * -1.0)], fill=cs(WHITE, .9), width=6)
    d.ellipse([sx-R, sy-R, sx+R, sy+R], fill=(150, 150, 165), outline=WHITE, width=4)
    d.ellipse([sx-R*.5-30, sy-R*.5-30, sx-30, sy-30], fill=(215, 215, 230))
    for k in range(6):
        f = ((tl * 1.6 + k / 6) % 1)
        r = 180 + 520 * f
        d.arc([sx - r, sy - r, sx + r, sy + r], -40, 40, fill=cs(acc, 1 - f), width=5)
    text(d, 540, 1230, "BEEP · BEEP · BEEP", F("mono", 42), cs(acc, .6 + .4 * math.sin(tl * 14)))

def rocket(d, cx, base_y, hgt, w, acc, flame=1.0, tl=0):
    # stacked stages (Saturn V proportions), base at base_y
    stages = [(0.00, 0.58, w, (235, 235, 235)), (0.58, 0.64, w, (20, 20, 20)), (0.64, 0.82, w * .92, (235, 235, 235)), (0.82, 0.90, w * .74, (225, 225, 225)), (0.90, 1.0, w * .3, (225, 225, 225))]
    for a, b, ww, col in stages:
        y1 = base_y - a * hgt; y0 = base_y - b * hgt
        d.rectangle([cx - ww/2, y0, cx + ww/2, y1], fill=col, outline=(40, 40, 40), width=2)
    d.polygon([(cx - w*.15, base_y - hgt), (cx, base_y - hgt * 1.12), (cx + w*.15, base_y - hgt)], fill=(230, 230, 230))
    for yy in np.linspace(0.08, 0.5, 4): d.rectangle([cx - w/2, base_y - yy * hgt - hgt * 0.05, cx, base_y - yy * hgt], fill=(18, 18, 18))
    for s in (-1, 1): d.polygon([(cx + s*w/2, base_y), (cx + s*w*1.0, base_y + 36), (cx + s*w/2, base_y - 150)], fill=(30, 30, 30), outline=WHITE)
    for ex in (-w*.3, 0, w*.3): d.polygon([(cx + ex - 16, base_y), (cx + ex + 16, base_y), (cx + ex + 26, base_y + 34), (cx + ex - 26, base_y + 34)], fill=(70, 70, 76))
    if flame > 0:
        fl = flame * (0.85 + 0.3 * math.sin(tl * 70))
        for k, col in enumerate([(255, 70, 20), (255, 150, 40), (255, 235, 150)]):
            r = 1 - k * .28
            d.polygon([(cx - w*.5*r, base_y + 30), (cx + w*.5*r, base_y + 30), (cx + 8*r, base_y + 30 + 700 * fl * r), (cx - 8*r, base_y + 30 + 700 * fl * r)], fill=col)

def icon_saturn(d, u, tl, acc):
    cx = 540; by = 1250 - eo(pr(u, 0.15, 1.0)) * 820
    for i in range(10):
        r = 90 + i * 40 + 30 * math.sin(tl * 9 + i)
        d.ellipse([cx + (i % 2 * 2 - 1) * (80 + i * 22) - r, 1290 - r * .5 - i * 6, cx + (i % 2 * 2 - 1) * (80 + i * 22) + r, 1290 + r * .5 - i * 6], fill=cs((120, 100, 90), .35))
    rocket(d, cx, by, 800, 110, acc, 1.0, tl)
    d.rectangle([0, 1290, W, H], fill=(8, 6, 8)); d.line([(0, 1290), (W, 1290)], fill=cs(ORANGE, .5), width=3)
    text(d, 540, 1380, "110.6 M · 2,800,000 KGF", F("mono", 34), cs(WHITE, .7))

def icon_chip(d, u, tl, acc):
    cx, cy = 540, 900; w, h = 400, 620
    pp = eo(pr(u, 0, .6))
    d.rectangle([cx - w/2, cy - h/2, cx + w/2, cy + h/2], fill=(20, 22, 26), outline=cs(WHITE, pp), width=6)
    d.arc([cx - 40, cy - h/2 - 40, cx + 40, cy - h/2 + 40], 0, 180, fill=WHITE, width=5)
    for i in range(8):
        y = cy - h/2 + 50 + i * 74
        for s in (-1, 1): d.rectangle([cx + s * w/2 - (0 if s > 0 else 60) + (0 if s < 0 else 0), y, cx + s * w/2 + (60 if s > 0 else 0), y + 22], fill=cs((200, 200, 205), pp), outline=WHITE)
    d.rectangle([cx - 130, cy - 130, cx + 130, cy + 130], fill=(8, 20, 20), outline=cs(acc, pp), width=4)
    rn = random.Random(4)
    for _ in range(30):
        x, y = cx + rn.randint(-110, 110) // 20 * 20, cy + rn.randint(-110, 110) // 20 * 20
        x2 = x + rn.choice([-60, -40, 40, 60]); y2 = y + rn.choice([-60, 60, 0])
        d.line([(x, y), (x2, y), (x2, y2)], fill=cs(acc, pp * (0.4 + 0.6 * ((_ + int(tl * 14)) % 3 == 0))), width=3)
    n = int(2300 * eo(pr(u, .1, .9)))
    text(d, 540, 1330, f"{n:,}", F("bebas", 150), WHITE, track=4)
    text(d, 540, 1430, "TRANSISTORS  ON ONE CHIP", F("mono", 34), cs(acc, .9))

def icon_web(d, u, tl, acc):
    cx, cy, R = 540, 880, 330
    rot = tl * 1.2
    d.ellipse([cx-R, cy-R, cx+R, cy+R], fill=(6, 12, 26), outline=cs(acc, .9), width=4)
    def proj(lat, lon):
        la, lo = math.radians(lat), math.radians(lon) + rot
        return (cx + R * math.cos(la) * math.sin(lo), cy - R * math.sin(la), math.cos(la) * math.cos(lo))
    for lat in (-60, -30, 0, 30, 60):
        seg = []
        for lon in range(0, 361, 8):
            x, y, z = proj(lat, lon)
            if z > 0: seg.append((x, y))
            else:
                if len(seg) > 1: d.line(seg, fill=cs(acc, .35), width=2)
                seg = []
        if len(seg) > 1: d.line(seg, fill=cs(acc, .35), width=2)
    for lon in range(0, 360, 30):
        seg = []
        for lat in range(-90, 91, 6):
            x, y, z = proj(lat, lon)
            if z > 0: seg.append((x, y))
            else:
                if len(seg) > 1: d.line(seg, fill=cs(acc, .35), width=2)
                seg = []
        if len(seg) > 1: d.line(seg, fill=cs(acc, .35), width=2)
    rn = random.Random(8); nodes = [(rn.uniform(-60, 70), rn.uniform(0, 360)) for _ in range(16)]
    vis = []
    for lat, lon in nodes:
        x, y, z = proj(lat, lon)
        if z > 0.05: vis.append((x, y)); d.ellipse([x-8, y-8, x+8, y+8], fill=WHITE)
    for i in range(len(vis)):
        a, b = vis[i], vis[(i * 3 + 1) % len(vis)]
        if a == b: continue
        mx, my = (a[0] + b[0]) / 2, (a[1] + b[1]) / 2 - 80
        pts = [((1-t)**2 * a[0] + 2*(1-t)*t*mx + t*t*b[0], (1-t)**2 * a[1] + 2*(1-t)*t*my + t*t*b[1]) for t in np.linspace(0, 1, 20)]
        d.line(pts, fill=cs(acc, .55), width=2)
        f = (tl * 1.5 + i * .17) % 1; k = int(f * 19)
        d.ellipse([pts[k][0]-6, pts[k][1]-6, pts[k][0]+6, pts[k][1]+6], fill=GOLD)
    text(d, 540, 1360, "WWW", F("bebas", 160), cs(acc, .95), track=20)

MONT = [("1903", "THE FIRST FLIGHT", "飛行機", icon_flight, GOLD),
        ("1931", "THE SKYSCRAPER", "超高層ビル", icon_sky, ORANGE),
        ("1936", "HOOVER DAM", "フーバーダム", icon_dam, CYAN),
        ("1947", "THE TRANSISTOR", "トランジスタ", icon_trans, GREEN),
        ("1957", "SPUTNIK", "人工衛星", icon_sput, (200, 160, 255)),
        ("1969", "SATURN V", "アポロ計画", icon_saturn, ORANGE),
        ("1971", "THE MICROPROCESSOR", "マイクロプロセッサ", icon_chip, (120, 255, 210)),
        ("1989", "THE WORLD WIDE WEB", "インターネット", icon_web, (100, 180, 255))]

def make_mont(k):
    year, name, jp, fn, acc = MONT[k]
    def f(tl, dur):
        u = tl / dur
        img = grad(cs(acc, 0.10), (3, 3, 8)); d = ImageDraw.Draw(img)
        text(d, 540, 640, year, F("bebas", 560), cs(acc, 0.17), track=0)
        for r in (420, 560, 700): d.ellipse([540-r, 900-r, 540+r, 900+r], outline=cs(acc, .12), width=2)
        sp = 1 - eo(pr(tl, 0, 0.25))
        for i in range(24):
            a = i * math.pi / 12 + 0.1; r0 = 300 + 900 * (1 - sp); r1 = r0 + 400 * sp + 60
            d.line([(540 + r0 * math.cos(a), 900 + r0 * math.sin(a)), (540 + r1 * math.cos(a), 900 + r1 * math.sin(a))], fill=cs(WHITE, .3 * sp), width=3)
        fn(d, u, tl, acc)
        card(img, d, tl, year, name, jp, acc)
        return img
    return f

def sc_catch(tl, dur):
    img = grad((6, 8, 22), (50, 24, 30)); d = ImageDraw.Draw(img)
    rs = random.Random(21)
    for _ in range(90): d.point((rs.random() * W, rs.random() * 900), fill=cs(WHITE, rs.random()))
    tcatch = BAR + BEAT   # catch moment (beat 1 of bar 13)
    ground = 1500; tx = 880
    # tower
    d.rectangle([tx-70, 330, tx+70, ground], outline=cs(WHITE, .8), width=4, fill=(14, 14, 24))
    for yy in range(330, ground, 70):
        d.line([(tx-70, yy), (tx+70, yy+70)], fill=cs(WHITE, .35), width=2); d.line([(tx+70, yy), (tx-70, yy+70)], fill=cs(WHITE, .35), width=2)
    close = ease(pr(tl, tcatch - 0.35, tcatch))
    ay = 520
    for s in (-1, 1):
        tip = (lerp(560, 590, close), ay + s * lerp(125, 60, close))
        d.polygon([(tx - 70, ay + s * 20), tip, (tip[0], tip[1] + 14), (tx - 70, ay + s * 20 + 18)], fill=(190, 190, 205), outline=WHITE)
    # booster
    desc = eo(pr(tl, 0.0, tcatch))
    by = lerp(-700, 480, desc)   # top y of booster
    bx = lerp(520, 470, desc) if tl < tcatch else 470
    sway = 8 * math.sin(tl * 14) * (1 - desc)
    bw, bh = 150, 640
    burning = tl < tcatch - 0.05
    if burning:
        fl = 0.9 + 0.25 * math.sin(tl * 80)
        for k, col in enumerate([(255, 70, 20), (255, 150, 40), (255, 240, 170)]):
            r = 1 - k * .3
            d.polygon([(bx - bw*.45*r, by + bh), (bx + bw*.45*r, by + bh), (bx + 6*r, by + bh + 520 * fl * r), (bx - 6*r, by + bh + 520 * fl * r)], fill=col)
    d.rectangle([bx - bw/2 + sway, by, bx + bw/2 + sway, by + bh], fill=(205, 205, 212), outline=(60, 60, 70), width=3)
    d.polygon([(bx - bw/2 + sway, by), (bx + sway, by - 120), (bx + bw/2 + sway, by)], fill=(180, 180, 190), outline=(60, 60, 70))
    for yy in range(int(by) + 80, int(by) + bh, 110): d.line([(bx - bw/2 + sway, yy), (bx + bw/2 + sway, yy)], fill=(120, 120, 130), width=2)
    for s in (-1, 1): d.polygon([(bx + s*bw/2 + sway, by + 10), (bx + s*(bw/2 + 44) + sway, by + 40), (bx + s*bw/2 + sway, by + 70)], fill=(70, 70, 80), outline=WHITE)
    # pad + smoke
    d.rectangle([0, ground, W, H], fill=(8, 6, 10)); d.line([(0, ground), (W, ground)], fill=cs(ORANGE, .6), width=3)
    if tl > 0.2:
        for i in range(14):
            f = ((tl * 0.8 + i / 14) % 1); r = 60 + 220 * f
            xx = 460 + (i - 7) * 70 * (0.4 + f); yy = ground - 20 - f * 80
            d.ellipse([xx - r, yy - r * .4, xx + r, yy + r * .4], fill=cs((230, 190, 170), (1 - f) * .28 * min(1, desc * 2)))
    # label card (first part), slam later
    if tl < tcatch + 0.2:
        card(img, d, tl, "2024", "CATCHING A ROCKET", "ロケット回収", ORANGE)
    else:
        t2 = tl - tcatch
        k = eo5(pr(t2, 0, 0.16))
        f = fitsize("mincho", "ENGINEERING", int(190 * (1.5 - 0.5 * k)), 1020, 2)
        text(d, 540, 330, "ENGINEERING", f, WHITE, track=2)
        text(d, 540, 470, "工学", F("mincho", 150), cs(RED, k), track=60)
        w = int(900 * eo(pr(t2, .05, .5))); d.line([(540 - w/2, 560), (540 + w/2, 560)], fill=RED, width=5)
        text(d, 540, 1620, "NO LIMIT. ONLY THE NEXT PROBLEM.", fitsize("mono", "NO LIMIT. ONLY THE NEXT PROBLEM.", 40, 960), cs(WHITE, eo(pr(t2, .3, .6))))
    embers(d, tl, 23, 40)
    return img

def sc_title(tl, dur):
    img = grad((18, 0, 4), (2, 0, 3)); d = ImageDraw.Draw(img)
    for r in range(8): d.ellipse([540 - 130 - r*85, 960 - 130 - r*85, 540 + 130 + r*85, 960 + 130 + r*85], outline=cs(RED, .1), width=2)
    k = eo5(pr(tl, 0, 0.2))
    s = "工学の歴史"
    f = F("mincho", int(170 * (1.25 - 0.25 * k)))
    text(d, 540 - 6, 840, s, f, cs(RED, .8), track=10); text(d, 540, 840, s, f, WHITE, track=10)
    w = int(900 * eo(pr(tl, .15, .6))); d.line([(540 - w/2, 1000), (540 + w/2, 1000)], fill=RED, width=5)
    a = eo(pr(tl, .25, .6))
    text(d, 540, 1090, "THE HISTORY OF ENGINEERING", fitsize("mincho", "THE HISTORY OF ENGINEERING", 64, 1000, 6), cs(WHITE, a), track=6)
    text(d, 540, 1190, "4,500 YEARS OF BUILDING THE IMPOSSIBLE", fitsize("mono", "4,500 YEARS OF BUILDING THE IMPOSSIBLE", 40, 980), cs(RED, a * .9), track=2)
    embers(d, tl, 29, 60, RED, 60)
    return img

def sc_outro(tl, dur):
    img = grad((3, 0, 6), (0, 0, 0)); d = ImageDraw.Draw(img)
    a = eo(pr(tl, 0.1, 0.5))
    text(d, 540, 880, "THE NEXT CHAPTER", fitsize("mincho", "THE NEXT CHAPTER", 84, 980, 6), cs(WHITE, a), track=6)
    b = eo(pr(tl, 0.55, 0.9))
    text(d, 540, 1000, "IS YOURS TO BUILD.", fitsize("mincho", "IS YOURS TO BUILD.", 100, 1000, 6), cs(RED, b), track=6)
    c = pr(tl, 1.0, 1.4)
    if c > 0: text(d, 540, 1160, "SYNC RATE  400%", F("mono", 54), cs(RED, .5 + .5 * ((int(tl * 8)) % 2)), track=6)
    return img

def build_scenes():
    S = []
    add = lambda st, en, fn, hud=True: S.append((st, en, fn, hud))
    add(0, BAR, sc_intro, False)
    for i, fn in enumerate([sc_pyramid, sc_aqueduct, sc_steam, sc_electric, sc_bridge]): add((i + 1) * BAR, (i + 2) * BAR, fn)
    add(6 * BAR, 7 * BAR, sc_warn)
    add(7 * BAR, 8 * BAR, sc_kinetic, False)
    for k in range(8): add(8 * BAR + k * 2 * BEAT, 8 * BAR + (k + 1) * 2 * BEAT, make_mont(k))
    add(12 * BAR, 14 * BAR, sc_catch)
    add(14 * BAR, 15 * BAR, sc_title, False)
    add(15 * BAR, 16 * BAR, sc_outro, False)
    return S

SCENES = build_scenes()
YEARKEYS = [(0, -3000), (BAR, -2560), (2 * BAR, -312), (3 * BAR, 1776), (4 * BAR, 1882), (5 * BAR, 1883), (6 * BAR, 1900), (8 * BAR, 1903)] + \
           [(8 * BAR + k * 2 * BEAT, int(MONT[k][0])) for k in range(1, 8)] + [(12 * BAR, 2024), (DUR, 2024)]
def year_at(t):
    for (ta, ya), (tb, yb) in zip(YEARKEYS, YEARKEYS[1:]):
        if ta <= t <= tb: return lerp(ya, yb, ease(pr(t, ta, tb)) if tb - ta > .1 else 1)
    return 2024

def hud(img, t):
    d = ImageDraw.Draw(img); fl = 0.55 + 0.35 * (1 if int(t * 24) % 13 else 0.3)
    c = cs(WHITE, fl); f = F("mono", 28)
    text(d, 60, 70, "ENGINEERING // ARCHIVE", f, c, anchor="l")
    fr = int(t * FPS); tc = f"{int(t//60):02d}:{int(t%60):02d}:{fr%FPS:02d}"
    text(d, 1020, 70, tc, f, c, anchor="r")
    for (x, y, sx, sy) in [(40, 40, 1, 1), (1040, 40, -1, 1), (40, 1880, 1, -1), (1040, 1880, -1, -1)]:
        d.line([(x, y), (x + 50 * sx, y)], fill=c, width=3); d.line([(x, y), (x, y + 50 * sy)], fill=c, width=3)
    p = t / DUR
    sync = int(400 * ease(p) ** 1.5)
    text(d, 60, 1790, f"SYNC RATE {sync:03d}%", f, cs(RED if p > .5 else WHITE, fl + .2), anchor="l")
    y = year_at(t); ys = f"{int(round(-y))} BC" if y < 0 else f"{int(round(y))}"
    text(d, 1020, 1790, ys, f, c, anchor="r")
    d.line([(60, 1830), (1020, 1830)], fill=cs(WHITE, .3), width=2)
    d.line([(60, 1830), (60 + 960 * p, 1830)], fill=cs(RED, .95), width=4)
    d.polygon([(60 + 960 * p - 8, 1846), (60 + 960 * p + 8, 1846), (60 + 960 * p, 1832)], fill=RED)

# ---------------------------------------------------------------- post
_V = None; _G = None
def post_tables():
    global _V, _G
    if _V is None:
        yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
        r = np.sqrt(((xx - W/2) / (W/2)) ** 2 + ((yy - H/2) / (H/2)) ** 2)
        _V = (1 - 0.5 * np.clip(r - 0.35, 0, 1) ** 1.6).astype(np.float32)[:, :, None]
        rng = np.random.default_rng(1)
        _G = [rng.normal(0, 0.03, (H, W, 1)).astype(np.float32) for _ in range(6)]
        sl = np.ones((H, 1, 1), np.float32); sl[::3] = 0.93
        _V = _V * sl
    return _V, _G

def bloom(img):
    sm = img.resize((W // 4, H // 4), Image.BILINEAR)
    a = np.asarray(sm, np.float32) / 255
    a = np.clip(a - 0.30, 0, 1) * 1.6
    b1 = Image.fromarray((np.clip(a, 0, 1) * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(4)).resize((W, H), Image.BILINEAR)
    sm2 = sm.resize((W // 12, H // 12), Image.BILINEAR)
    a2 = np.clip(np.asarray(sm2, np.float32) / 255 - 0.2, 0, 1) * 1.5
    b2 = Image.fromarray((np.clip(a2, 0, 1) * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(3)).resize((W, H), Image.BILINEAR)
    return np.asarray(b1, np.float32) / 255, np.asarray(b2, np.float32) / 255

def render_frame(i):
    t = i / FPS
    for st, en, fn, h in SCENES:
        if st - 1e-6 <= t < en - 1e-6 or (en >= DUR - 1e-6 and t >= st): break
    tl = t - st; dur = en - st
    img = fn(tl, dur)
    if h: hud(img, t)
    ph = (t / BEAT) % 1 * BEAT
    bp = math.exp(-ph * 7); cut = math.exp(-tl * 14)
    rng = random.Random(i)
    zoom = 1 + 0.012 * bp + 0.05 * math.exp(-tl * 12)
    sh = 18 * math.exp(-tl * 9) + 6 * bp
    dx, dy = rng.uniform(-sh, sh), rng.uniform(-sh, sh)
    w_, h_ = W / zoom, H / zoom
    img = img.transform((W, H), Image.EXTENT, ((W - w_) / 2 + dx, (H - h_) / 2 + dy, (W + w_) / 2 + dx, (H + h_) / 2 + dy), Image.BILINEAR)
    V, G = post_tables()
    a = np.asarray(img, np.float32) / 255
    b1, b2 = bloom(img)
    a = 1 - (1 - a) * (1 - 0.8 * b1) * (1 - 0.55 * b2)
    k = int(2 + 12 * cut + 4 * bp)
    a[..., 0] = np.roll(a[..., 0], k, axis=1); a[..., 2] = np.roll(a[..., 2], -k, axis=1)
    if tl < 0.12 or (rng.random() < 0.015):
        for _ in range(rng.randint(3, 8)):
            y0 = rng.randint(0, H - 80); hh = rng.randint(10, 80); sx = rng.randint(-70, 70)
            a[y0:y0 + hh] = np.roll(a[y0:y0 + hh], sx, axis=1)
    a = a * V + G[i % 6]
    flash = 0.75 * cut + 0.25 * bp * (1 if tl > 0.2 else 0)
    if t >= 8 * BAR - 1e-6 and tl < 0.1: flash = 1.0
    a = a + flash * np.array([1, 0.95, 0.9], np.float32)
    if abs(t - 8 * BAR) < 1.5 / FPS and False: a = 1 - a
    fade = clamp(t / 0.25) * clamp((DUR - t) / 0.6)
    a = np.clip(a * fade, 0, 1)
    return (a * 255).astype(np.uint8).tobytes()

def main():
    if sys.argv[1] == "--still":
        out = sys.argv[3]; os.makedirs(out, exist_ok=True)
        for s in sys.argv[2].split(","):
            t = float(s); i = int(t * FPS)
            raw = render_frame(i)
            Image.frombytes("RGB", (W, H), raw).save(os.path.join(out, f"f_{t:05.2f}.png"))
        return
    out = sys.argv[1]
    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
           "-c:v", "libx264", "-preset", "medium", "-crf", "16", "-pix_fmt", "yuv420p", "-movflags", "+faststart", out]
    p = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    with Pool(4) as pool:
        for n, fr in enumerate(pool.imap(render_frame, range(NF), chunksize=2)):
            p.stdin.write(fr)
            if n % 60 == 0: print(f"frame {n}/{NF}", flush=True)
    p.stdin.close(); p.wait()

if __name__ == "__main__":
    main()
