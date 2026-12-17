#!/usr/bin/env python3
"""Original synthesized placeholder score, beat-locked to the edit (default 128 BPM). usage: music.py out.wav"""
import os, sys, wave
import numpy as np

SR = 44100
BPM = float(os.environ.get("EDIT_BPM", 128)); BEAT = 60 / BPM; BAR = BEAT * 4; DUR = 16 * BAR
N = int((DUR + 1.5) * SR)
rng = np.random.default_rng(7)
drums = np.zeros(N, np.float32); bass = np.zeros(N, np.float32); mus = np.zeros(N, np.float32); fx = np.zeros(N, np.float32)

def put(buf, t0, sig, g=1.0):
    i = int(t0 * SR)
    if i >= N: return
    sig = sig[: N - i]; buf[i:i + len(sig)] += (sig * g).astype(np.float32)

def tt(d): return np.arange(int(d * SR), dtype=np.float32) / SR
def hp(x, k=3):
    for _ in range(k): x = np.diff(x, prepend=0)
    return x
def midi(m): return 440 * 2 ** ((m - 69) / 12)

def kick(): t = tt(.45); ph = 2*np.pi*np.cumsum(45 + 130*np.exp(-t*30))/SR; return (np.sin(ph)*np.exp(-t*6.5) + .35*np.exp(-t*400)*rng.standard_normal(len(t)))
def snare(): t = tt(.3); return hp(rng.standard_normal(len(t)), 1)*np.exp(-t*16)*.6 + np.sin(2*np.pi*190*t)*np.exp(-t*24)*.5
def hat(o=False): t = tt(.25 if o else .06); return hp(rng.standard_normal(len(t)), 2)*np.exp(-t*(14 if o else 70))*.35
def boom(d=2.2):
    t = tt(d); ph = 2*np.pi*np.cumsum(32 + 60*np.exp(-t*5))/SR
    return np.sin(ph)*np.exp(-t*2.2) + .6*hp(rng.standard_normal(len(t)), 1)*np.exp(-t*7)*.5

def saw(freq, d, fc0, fc1, dets=(0,), vib=0.0, g=1.0):
    t = tt(d); fc = np.linspace(fc0, fc1, len(t), dtype=np.float32)
    out = np.zeros(len(t), np.float32)
    for c in dets:
        f = freq * 2 ** (c / 1200) * (1 + vib * np.sin(2*np.pi*5.5*t))
        ph = 2*np.pi*np.cumsum(f)/SR
        K = int(min(36, 9000 / freq))
        for k in range(1, K + 1):
            out += np.sin(k*ph) / k / (1 + (k*f/fc)**2)
    return out * g / len(dets)
def env(n, a=.01, r=.1):
    e = np.ones(n, np.float32); na, nr = int(a*SR), int(r*SR)
    e[:na] = np.linspace(0, 1, na); e[-nr:] *= np.linspace(1, 0, nr); return e

PROG = [([45, 57, 60, 64, 69], 33, 57), ([41, 53, 57, 60, 65], 29, 53), ([48, 55, 60, 64, 67], 36, 55), ([43, 55, 59, 62, 67], 31, 55)]
def bar_t(b): return b * BAR
sid = np.ones(N, np.float32)   # sidechain curve

def kick_at(t0, g=1.0): put(drums, t0, kick(), g)

# ---- bar 0 intro: drone + two taiko-like hits
put(mus, 0, saw(midi(33), BAR, 150, 900, (0, -8, 8), g=.5) * env(int(BAR*SR), .5, .3))
put(fx, 0, boom(), .8); put(fx, 2*BEAT, boom(), 1.4)
# ---- pads, bass, arp per bar
for b in range(1, 16):
    ch, root, _ = PROG[(b - 1) % 4]
    if b == 14: ch = [45, 52, 57, 60, 64]; root = 33
    t0 = bar_t(b)
    big = b >= 8
    for m in ch:
        put(mus, t0, saw(midi(m), BAR, 500 if not big else 900, 2800 if not big else 4500, (0, -11, 9), g=.11) * env(int(BAR*SR), .05, .25))
    if 1 <= b <= 5 or 8 <= b <= 13:
        for q in range(8):
            put(bass, t0 + q*BEAT/2, (np.sin(2*np.pi*midi(root)*tt(BEAT/2))*1.0 + .35*saw(midi(root), BEAT/2, 260, 260)) * env(int(BEAT/2*SR), .004, .05), .7)
    if (3 <= b <= 5) or (8 <= b <= 13):
        notes = [ch[1], ch[2], ch[3], ch[4], ch[3], ch[2], ch[3], ch[4]]
        for q in range(8 if b < 8 else 16):
            step = BEAT/2 if b < 8 else BEAT/4
            m = notes[q % 8] + 12
            put(mus, t0 + q*step, saw(midi(m), .22, 4200, 600, (0, 7), g=.22) * env(int(.22*SR), .002, .1), 1.0 if b >= 8 else .7)
# ---- drums
for b in range(1, 14):
    if b == 7: continue
    for q in range(4):
        if b == 6 and q > 0: continue
        kick_at(bar_t(b) + q*BEAT, 1.0)
for b in list(range(3, 6)) + list(range(8, 14)):
    for q in (1, 3): put(drums, bar_t(b) + q*BEAT, snare(), .9)
for b in range(2, 14):
    if b in (6, 7): continue
    step = BEAT/2 if b < 8 else BEAT/4
    for q in range(int(BAR/step)):
        put(drums, bar_t(b) + q*step, hat(q % 4 == 2 and b >= 8), .5 if q % 2 == 0 else .3)
# ---- build (bars 6-7): riser, snare roll, stabs
rt = tt(2*BAR); rn = hp(rng.standard_normal(len(rt)), 1) * (rt/(2*BAR))**2.2
put(fx, bar_t(6), rn * .35)
rph = 2*np.pi*np.cumsum(180 * (16 ** (rt/(2*BAR))))/SR; put(fx, bar_t(6), np.sin(rph) * (rt/(2*BAR))**2 * .25)
for q in range(16):
    put(drums, bar_t(7) + q*BEAT/4, snare(), .25 + .75 * q/15)
for q in range(4):
    for m in PROG[0][0][1:]: put(mus, bar_t(7) + q*BEAT, saw(midi(m), .3, 3500, 800, (0, 8), g=.12) * env(int(.3*SR), .003, .15), 1.0)
# ---- lead (bars 8-13)
MEL = [[(0, 2, 76), (2, 1, 74), (3, 1, 72)], [(0, 1.5, 72), (1.5, .5, 74), (2, 2, 77)], [(0, 1, 76), (1, 1, 79), (2, 2, 84)], [(0, 2, 83), (2, 1, 79), (3, 1, 74)]]
for b in range(8, 14):
    for (q, ln, m) in MEL[(b - 8) % 4]:
        d = ln * BEAT
        put(mus, bar_t(b) + q*BEAT, saw(midi(m), d + .15, 3200, 2200, (0, -6, 6), vib=.004, g=.32) * env(int((d + .15)*SR), .02, .12))
# ---- impacts
for t0, g in [(2*BEAT, 0), (bar_t(8), 1.6), (bar_t(12), 1.3), (bar_t(13) + BEAT, 1.8), (bar_t(14), 1.4), (bar_t(15), .9)]:
    if g: put(fx, t0, boom(), g)
put(fx, bar_t(8) - 0.0, hp(rng.standard_normal(int(2*SR)), 1) * np.exp(-tt(2)*2.2) * .3)
# gap before the drop
gap0, gap1 = int((bar_t(8) - .07) * SR), int(bar_t(8) * SR)
for bus in (drums, bass, mus): bus[gap0:gap1] *= 0
fx[gap0:gap1] *= 0.15
# sidechain pump
for b in list(range(1, 6)) + list(range(8, 14)):
    for q in range(4):
        i = int((bar_t(b) + q*BEAT) * SR); n = int(BEAT*SR)
        sid[i:i + n] = np.minimum(sid[i:i + n], 0.35 + 0.65 * (1 - np.exp(-np.arange(n)/SR*9)))
mus *= sid; 

# ---- reverb
def reverb(x, d=2.2, seed=1):
    r = np.random.default_rng(seed); t = tt(d)
    ir = r.standard_normal(len(t)) * np.exp(-t * 2.6); ir[:int(.01*SR)] *= 0
    n = 1 << int(np.ceil(np.log2(len(x) + len(ir))))
    return np.fft.irfft(np.fft.rfft(x, n) * np.fft.rfft(ir, n), n)[:len(x)].astype(np.float32) * 0.02
wetL = reverb(mus + fx*.6, 2.3, 1); wetR = reverb(mus + fx*.6, 2.3, 2)
dl = int(.012 * SR)
L = drums + bass + mus + fx + wetL * 1.1
R = drums + bass + np.roll(mus, dl) + fx + wetR * 1.1
out = np.stack([L, R], 1)[: int(DUR * SR)]
out = np.tanh(out * 0.9)
out /= max(1e-6, np.abs(out).max()) / 0.89
n = len(out); out[: int(.03*SR)] *= np.linspace(0, 1, int(.03*SR))[:, None]
out[-int(.7*SR):] *= np.linspace(1, 0, int(.7*SR))[:, None]
pcm = (out * 32767).astype(np.int16)
with wave.open(sys.argv[1], "wb") as w:
    w.setnchannels(2); w.setsampwidth(2); w.setframerate(SR); w.writeframes(pcm.tobytes())
print("wrote", sys.argv[1], round(n / SR, 2), "s")
