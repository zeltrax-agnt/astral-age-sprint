#!/usr/bin/env python3
"""Astral Age Sprint — 45s vertical pilot for an 80s New Age space magic fantasy series.

Renders 8 shots (~5.625s each) at 540x960 with PIL/numpy, upscales to 1080x1920
and encodes H.264 + AAC with ffmpeg. All visuals and audio are original,
generated procedurally here. No borrowed art, music or footage.

Usage: python3 generate_video.py   (writes video.mp4 + audio.wav in cwd)
"""
import math
import os
import subprocess
import sys

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

W, H = 540, 960          # render resolution (ffmpeg upscales to 1080x1920)
FPS = 24
SHOT_LEN = 5.625         # seconds per shot
N_SHOTS = 8
DURATION = SHOT_LEN * N_SHOTS   # 45 s
TOTAL_FRAMES = int(DURATION * FPS)

# 80s New Age palette
VIOLET_DEEP = (16, 8, 42)
INDIGO = (38, 20, 88)
MAGENTA = (214, 64, 170)
CYAN = (64, 220, 235)
GOLD = (255, 205, 105)
GOLD_DIM = (196, 142, 52)
SILVER = (205, 212, 228)
PALE = (238, 226, 255)
BLACK = (5, 3, 12)

rng_global = np.random.default_rng(1987)


def vgrad(top, mid, bot, w=W, h=H):
    """Vertical gradient as a float RGB array."""
    t = np.linspace(0, 1, h)[:, None, None]
    top = np.array(top, float)
    mid = np.array(mid, float)
    bot = np.array(bot, float)
    upper = top[None, None, :] * (1 - t * 2).clip(0, 1) + mid[None, None, :] * (t * 2).clip(0, 1)
    lower = mid[None, None, :] * (1 - (t - 0.5) * 2).clip(0, 1) + bot[None, None, :] * ((t - 0.5) * 2).clip(0, 1)
    arr = np.where(t < 0.5, upper, lower)
    return np.repeat(arr, w, axis=1)


def nebula_layer(seed, w=W, h=H, blobs=26, hue='magenta'):
    """Soft low-frequency nebula clouds, returned as an RGB float array."""
    rng = np.random.default_rng(seed)
    small = rng.random((h // 16, w // 16))
    img = Image.fromarray((small * 255).astype(np.uint8)).resize(
        (w, h), Image.BICUBIC).filter(ImageFilter.GaussianBlur(28))
    a = np.asarray(img, float) / 255.0
    # ridged second octave for structure
    small2 = rng.random((h // 8, w // 8))
    img2 = Image.fromarray((small2 * 255).astype(np.uint8)).resize(
        (w, h), Image.BICUBIC).filter(ImageFilter.GaussianBlur(10))
    b = np.asarray(img2, float) / 255.0
    m = np.clip(a * 0.75 + b * 0.45 - 0.25, 0, 1) ** 1.6
    if hue == 'magenta':
        col = np.array([214, 64, 170], float)
    elif hue == 'cyan':
        col = np.array([64, 200, 235], float)
    elif hue == 'violet':
        col = np.array([140, 90, 255], float)
    else:
        col = np.array([255, 140, 90], float)
    return m[..., None] * col[None, None, :]


def screen(base, layer, strength=1.0):
    b = base / 255.0
    l = np.clip(layer, 0, 255) / 255.0 * strength
    return np.clip(255 * (1 - (1 - b) * (1 - l)), 0, 255)


def add_glow(img, layer, blur=18):
    """Screen-blend a blurred copy of `layer` (PIL RGBA or RGB) onto img."""
    g = layer.filter(ImageFilter.GaussianBlur(blur))
    base = np.asarray(img.convert('RGB'), float)
    ov = np.asarray(g.convert('RGB'), float)
    return Image.fromarray(screen(base, ov).astype(np.uint8))


def stars_layer(seed, n=260, w=W, h=H):
    rng = np.random.default_rng(seed)
    xs = rng.integers(0, w, n)
    ys = rng.integers(0, int(h * 0.85), n)
    r = rng.random(n)
    return xs, ys, r


def draw_stars(draw, xs, ys, r, t, twinkle=True):
    for x, y, rr in zip(xs, ys, r):
        if rr < 0.55:
            s = 1
        elif rr < 0.85:
            s = 2
        else:
            s = 3
        a = 255
        if twinkle:
            a = int(140 + 115 * math.sin(t * 2.4 + rr * 40.0))
        c = (255, 255, 255, a) if rr < 0.9 else (255, 220, 150, a)
        draw.ellipse([x - s, y - s, x + s, y + s], fill=c)
        if s == 3:
            draw.line([x - 6, y, x + 6, y], fill=(255, 255, 255, 110))
            draw.line([x, y - 6, x, y + 6], fill=(255, 255, 255, 110))


def draw_moon(draw, cx, cy, r, glow_img):
    """Big pale nebula moon with halo; glow_img is an RGBA overlay to draw halo on."""
    gd = ImageDraw.Draw(glow_img)
    for rr, alpha in ((r * 1.9, 26), (r * 1.5, 48), (r * 1.22, 90)):
        gd.ellipse([cx - rr, cy - rr, cx + rr, cy + rr],
                   fill=(200, 170, 255, alpha))
    draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(238, 226, 255, 255))
    # soft maria blotches
    rng = np.random.default_rng(7)
    for _ in range(14):
        bx = cx + rng.uniform(-0.7, 0.7) * r
        by = cy + rng.uniform(-0.7, 0.7) * r
        br = rng.uniform(0.08, 0.22) * r
        draw.ellipse([bx - br, by - br, bx + br, by + br],
                     fill=(206, 188, 235, 120))
    # magenta terminator edge
    draw.arc([cx - r, cy - r, cx + r, cy + r], start=200, end=340,
             fill=(255, 120, 200, 200), width=5)


def draw_traveller(draw, x, y, s, rim=GOLD, staff=True, reach=False):
    """Hooded traveller silhouette, height ~s px, feet at (x, y)."""
    # cloak: bell shape
    w = s * 0.34
    pts = [(x - w, y), (x - w * 0.72, y - s * 0.62), (x - w * 0.30, y - s * 0.86),
           (x + w * 0.30, y - s * 0.86), (x + w * 0.72, y - s * 0.62), (x + w, y)]
    draw.polygon(pts, fill=(10, 6, 24, 255))
    # hood
    hr = s * 0.115
    hx, hy = x, y - s * 0.92
    draw.ellipse([hx - hr, hy - hr, hx + hr, hy + hr], fill=(10, 6, 24, 255))
    # face shadow with two faint star-eyes
    draw.ellipse([hx - hr * 0.62, hy - hr * 0.45, hx + hr * 0.62, hy + hr * 0.55],
                 fill=(2, 1, 8, 255))
    draw.ellipse([hx - hr * 0.30, hy - hr * 0.08, hx - hr * 0.12, hy + hr * 0.10],
                 fill=(180, 220, 255, 220))
    draw.ellipse([hx + hr * 0.12, hy - hr * 0.08, hx + hr * 0.30, hy + hr * 0.10],
                 fill=(180, 220, 255, 220))
    # rim light on the moon side
    draw.arc([hx - hr, hy - hr, hx + hr, hy + hr], start=250, end=20,
             fill=rim + (230,), width=max(2, int(s * 0.012)))
    draw.line([x - w * 0.72, y - s * 0.62, x - w, y], fill=rim + (200,),
              width=max(2, int(s * 0.012)))
    if reach:
        # raised arm toward upper right
        draw.line([x + w * 0.25, y - s * 0.72, x + w * 0.95, y - s * 1.08],
                  fill=(10, 6, 24, 255), width=max(4, int(s * 0.05)))
        draw.ellipse([x + w * 0.85, y - s * 1.14, x + w * 1.05, y - s * 1.02],
                     fill=(255, 220, 140, 255))
    elif staff:
        sx = x + w * 0.95
        draw.line([sx, y - s * 1.12, sx, y], fill=(24, 16, 48, 255),
                  width=max(3, int(s * 0.02)))
        draw.ellipse([sx - s * 0.045, y - s * 1.17, sx + s * 0.045, y - s * 1.08],
                     fill=(150, 230, 255, 255))


def draw_sigil(layer, cx, cy, r, t, alpha=255):
    """Gold sigil: concentric rings, 8-point star, ticks. layer is RGBA image."""
    d = ImageDraw.Draw(layer)
    gold = (255, 205, 105, alpha)
    gold_faint = (255, 205, 105, int(alpha * 0.55))
    d.ellipse([cx - r, cy - r, cx + r, cy + r], outline=gold, width=4)
    d.ellipse([cx - r * 0.78, cy - r * 0.78, cx + r * 0.78, cy + r * 0.78],
              outline=gold_faint, width=2)
    d.ellipse([cx - r * 0.42, cy - r * 0.42, cx + r * 0.42, cy + r * 0.42],
              outline=gold, width=3)
    for k in range(8):
        a = math.pi * k / 4 + t * 0.12
        x1 = cx + math.cos(a) * r * 0.42
        y1 = cy + math.sin(a) * r * 0.42
        x2 = cx + math.cos(a) * r * 1.02
        y2 = cy + math.sin(a) * r * 1.02
        d.line([x1, y1, x2, y2], fill=gold, width=3)
        d.ellipse([x2 - 5, y2 - 5, x2 + 5, y2 + 5], fill=gold)
    # inner triangle, slowly rotating
    for k in range(3):
        a = math.pi * k * 2 / 3 - math.pi / 2 + t * 0.25
        x1 = cx + math.cos(a) * r * 0.30
        y1 = cy + math.sin(a) * r * 0.30
        a2 = math.pi * (k + 1) * 2 / 3 - math.pi / 2 + t * 0.25
        x2 = cx + math.cos(a2) * r * 0.30
        y2 = cy + math.sin(a2) * r * 0.30
        d.line([x1, y1, x2, y2], fill=gold, width=3)
    # orbiting spark
    oa = t * 0.9
    ox = cx + math.cos(oa) * r * 1.18
    oy = cy + math.sin(oa) * r * 1.18
    d.ellipse([ox - 6, oy - 6, ox + 6, oy + 6], fill=(255, 240, 200, alpha))


def draw_monolith(draw, x, y_base, wdt, hgt, tint=(205, 212, 228)):
    """Chrome slab rising from y_base, slightly tapered."""
    top_w = wdt * 0.72
    pts = [(x - wdt / 2, y_base), (x - top_w / 2, y_base - hgt),
           (x + top_w / 2, y_base - hgt), (x + wdt / 2, y_base)]
    # chrome gradient via horizontal bands
    for i in range(24):
        f = i / 24
        yy0 = y_base - hgt + f * hgt
        yy1 = y_base - hgt + (f + 1) * hgt
        shade = 0.55 + 0.45 * math.sin(f * math.pi)
        col = tuple(int(c * shade) for c in tint)
        xl = x - (wdt / 2 - (wdt - top_w) / 2 * f)
        xr = x + (wdt / 2 - (wdt - top_w) / 2 * f)
        draw.rectangle([xl, yy0, xr, yy1], fill=col + (255,))
    draw.line([x - top_w / 2, y_base - hgt, x + top_w / 2, y_base - hgt],
              fill=(255, 255, 255, 255), width=3)
    draw.line([x - wdt / 2, y_base, x - top_w / 2, y_base - hgt],
              fill=(255, 190, 230, 220), width=3)


def ground(draw, y, col=(12, 7, 30)):
    draw.rectangle([0, y, W, H], fill=col + (255,))


# ---------------------------------------------------------------- shots
# Each shot function takes (t, gt): t = 0..1 within the shot, gt = global seconds.
# Returns a PIL RGB image (W x H).

def shot1(t, gt):
    base = vgrad((10, 5, 30), (52, 22, 96), (18, 8, 40))
    base = screen(base, nebula_layer(11, hue='magenta'), 1.0)
    base = screen(base, nebula_layer(23, hue='cyan'), 0.65)
    img = Image.fromarray(base.astype(np.uint8)).convert('RGBA')
    glow = Image.new('RGBA', (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    xs, ys, r = stars_layer(101, 240)
    draw_stars(d, xs, ys, r, gt)
    draw_moon(d, W * 0.62, H * 0.30, 185, glow)
    draw_monolith(d, W * 0.16, H * 0.98, 90, 560)
    ground(d, H * 0.86, (10, 6, 26))
    # ridge line
    d.polygon([(0, H * 0.86), (W * 0.3, H * 0.82), (W * 0.62, H * 0.87),
               (W, H * 0.83), (W, H), (0, H)], fill=(8, 5, 22, 255))
    # traveller, slow approach (grows slightly) — big enough to read as a character
    s = 250 + 30 * t
    draw_traveller(d, W * 0.52, H * 0.965, s, rim=CYAN)
    img = Image.alpha_composite(img, glow)
    return img.convert('RGB')


def shot2(t, gt):
    base = vgrad((8, 4, 28), (44, 18, 92), (90, 30, 110))
    base = screen(base, nebula_layer(31, hue='violet'), 0.9)
    base = screen(base, nebula_layer(47, hue='magenta'), 0.7)
    img = Image.fromarray(base.astype(np.uint8)).convert('RGBA')
    glow = Image.new('RGBA', (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    xs, ys, r = stars_layer(202, 320)
    draw_stars(d, xs, ys, r, gt)
    # sigil constellation: big sigil high in the sky, stars tracing it
    draw_sigil(glow, W * 0.5, H * 0.34, 150, gt, alpha=235)
    # small moon low
    draw_moon(d, W * 0.82, H * 0.78, 62, glow)
    # distant ridge
    d.polygon([(0, H * 0.92), (W * 0.4, H * 0.88), (W, H * 0.93), (W, H), (0, H)],
              fill=(10, 6, 26, 255))
    img = Image.alpha_composite(img, glow)
    img = add_glow(img, glow, blur=22)
    return img.convert('RGB')


def shot3(t, gt):
    base = vgrad((24, 8, 48), (96, 26, 96), (40, 12, 60))
    base = screen(base, nebula_layer(53, hue='magenta'), 0.9)
    base = screen(base, nebula_layer(67, hue='cyan'), 0.4)
    img = Image.fromarray(base.astype(np.uint8)).convert('RGBA')
    glow = Image.new('RGBA', (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    xs, ys, r = stars_layer(303, 200)
    draw_stars(d, xs, ys, r, gt)
    # chrome temple: stepped pyramid + obelisk, facets tinted magenta/cyan
    cx = W * 0.5
    for i, (ww, hh) in enumerate([(420, 90), (330, 90), (240, 90), (150, 90)]):
        y0 = H * 0.98 - i * 90
        shade = 0.5 + 0.1 * i
        tint = [(205, 212, 228), (228, 180, 215), (175, 205, 235), (235, 205, 160)][i]
        col = tuple(int(c * shade) for c in tint)
        d.polygon([(cx - ww / 2, y0), (cx - ww / 2 + 26, y0 - hh),
                   (cx + ww / 2 - 26, y0 - hh), (cx + ww / 2, y0)],
                  fill=col + (255,))
        d.line([cx - ww / 2 + 26, y0 - hh, cx + ww / 2 - 26, y0 - hh],
               fill=(255, 215, 130, 255), width=3)
        d.line([cx - ww / 2, y0, cx - ww / 2 + 26, y0 - hh],
               fill=(255, 150, 210, 200), width=2)
    draw_monolith(d, W * 0.82, H * 0.98, 64, 430)
    draw_monolith(d, W * 0.14, H * 0.98, 52, 330)
    # floating gold sigil above the temple
    draw_sigil(glow, W * 0.5, H * 0.30, 84, gt, alpha=230)
    img = Image.alpha_composite(img, glow)
    img = add_glow(img, glow, blur=20)
    return img.convert('RGB')


def shot4(t, gt):
    base = vgrad((10, 5, 32), (46, 20, 94), (16, 8, 38))
    base = screen(base, nebula_layer(71, hue='violet'), 0.8)
    base = screen(base, nebula_layer(83, hue='cyan'), 0.6)
    img = Image.fromarray(base.astype(np.uint8)).convert('RGBA')
    glow = Image.new('RGBA', (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    xs, ys, r = stars_layer(404, 280)
    draw_stars(d, xs, ys, r, gt)
    vx, vy = W * 0.5, H * 0.42
    # star-bridge: converging light rails to the vanishing point
    for fx in (-0.06, 1.06):
        d.line([W * fx, H, vx, vy], fill=(120, 220, 255, 200), width=4)
    for i in range(9):
        f = i / 8
        y = H - (H - vy) * (1 - f) ** 1.6
        xl = W * -0.06 + (vx - W * -0.06) * (1 - (1 - f) ** 1.6)
        xr = W * 1.06 + (vx - W * 1.06) * (1 - (1 - f) ** 1.6)
        d.line([xl, y, xr, y], fill=(150, 230, 255, int(60 + 140 * f)), width=3)
    # bridge glow dots
    gd = ImageDraw.Draw(glow)
    for i in range(26):
        f = i / 25
        y = H - (H - vy) * (1 - f) ** 1.7
        x = W * 0.5 + math.sin(i * 2.3) * 4
        gd.ellipse([x - 4, y - 4, x + 4, y + 4], fill=(190, 240, 255, 200))
    # traveller mid-bridge, walking (bob + slight forward drift) — large enough to read
    bob = 3 * math.sin(gt * 6)
    tx = W * 0.5
    ty = H * 0.87 - 140 * t
    s = 150 + 70 * t
    draw_traveller(d, tx, ty + bob, s, rim=CYAN)
    # bright horizon sigil the bridge leads to
    draw_sigil(glow, vx, vy - 30, 46 + 8 * math.sin(gt), gt, alpha=220)
    img = Image.alpha_composite(img, glow)
    img = add_glow(img, glow, blur=16)
    return img.convert('RGB')


def shot5(t, gt):
    base = vgrad((14, 6, 36), (58, 22, 100), (20, 8, 42))
    base = screen(base, nebula_layer(97, hue='magenta'), 0.85)
    base = screen(base, nebula_layer(111, hue='violet'), 0.6)
    img = Image.fromarray(base.astype(np.uint8)).convert('RGBA')
    glow = Image.new('RGBA', (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    xs, ys, r = stars_layer(505, 220)
    draw_stars(d, xs, ys, r, gt)
    # portal: huge ring opening, inner swirl brightens with t
    cx, cy, r = W * 0.5, H * 0.40, 205
    gd = ImageDraw.Draw(glow)
    inner = int(90 + 120 * t)
    for rr, al in ((r * 1.35, 40), (r * 1.15, 80)):
        gd.ellipse([cx - rr, cy - rr, cx + rr, cy + rr], fill=(255, 120, 200, al))
    d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(20, 6, 44, 255))
    # swirl arcs inside — varied radii so it reads as a vortex, not a target
    for k in range(7):
        a0 = gt * 0.7 + k * math.pi * 2 / 7
        rr = r * (0.22 + 0.13 * k)
        d.arc([cx - rr, cy - rr, cx + rr, cy + rr], start=math.degrees(a0),
              end=math.degrees(a0) + 160 + 40 * k, fill=(255, 205, 105, 200), width=5)
    d.ellipse([cx - r, cy - r, cx + r, cy + r], outline=(255, 205, 105, 255), width=6)
    d.ellipse([cx - r * 0.86, cy - r * 0.86, cx + r * 0.86, cy + r * 0.86],
              outline=(255, 150, 210, 200), width=3)
    # light spilling from the portal onto the ground — layered, fading with distance
    for f, al in ((1.0, 26), (0.72, 34), (0.45, 44)):
        d.polygon([(cx - r * 0.7 * f, cy + r * 0.6), (cx + r * 0.7 * f, cy + r * 0.6),
                   (cx + r * 1.1 * f, H), (cx - r * 1.1 * f, H)],
                  fill=(255, 140, 200, al))
    ground(d, H * 0.88, (12, 7, 30))
    draw_traveller(d, W * 0.5, H * 0.97, 190, rim=GOLD)
    img = Image.alpha_composite(img, glow)
    img = add_glow(img, glow, blur=24)
    return img.convert('RGB')


def shot6(t, gt):
    base = vgrad((8, 6, 34), (40, 22, 92), (70, 26, 96))
    base = screen(base, nebula_layer(127, hue='cyan'), 0.7)
    base = screen(base, nebula_layer(139, hue='violet'), 0.8)
    img = Image.fromarray(base.astype(np.uint8)).convert('RGBA')
    glow = Image.new('RGBA', (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    xs, ys, r = stars_layer(606, 260)
    draw_stars(d, xs, ys, r, gt)
    # aurora bands
    ad = ImageDraw.Draw(glow)
    for band, (col, amp, y0, ph) in enumerate([
            ((80, 255, 190), 46, H * 0.22, 0.0),
            ((120, 200, 255), 60, H * 0.32, 1.4),
            ((255, 110, 200), 40, H * 0.15, 2.6)]):
        pts = []
        for x in range(0, W + 20, 20):
            y = y0 + amp * math.sin(x / 130 + ph + gt * 0.35) + 12 * math.sin(x / 47 + gt)
            pts.append((x, y))
        for wdt, al in ((26, 60), (14, 110), (6, 170)):
            ad.line(pts, fill=col + (al,), width=wdt, joint='curve')
    # crystal landscape — facets tinted cyan / magenta / violet so they read as crystal
    rng = np.random.default_rng(9)
    ybase = H * 0.98
    x = -40
    ci = 0
    while x < W + 40:
        cw = rng.uniform(70, 150)
        ch = rng.uniform(150, 330)
        apex = (x + cw / 2, ybase - ch)
        shade = rng.uniform(0.45, 0.95)
        base_col = [(170, 190, 235), (205, 150, 225), (140, 205, 235)][ci % 3]
        col = tuple(int(c * shade) for c in base_col)
        d.polygon([(x, ybase), apex, (x + cw, ybase)], fill=col + (255,))
        # facet line
        d.line([apex, (x + cw * 0.72, ybase)], fill=(255, 255, 255, 160), width=2)
        x += cw * rng.uniform(0.55, 0.8)
        ci += 1
    # small traveller silhouette on a crystal
    draw_traveller(d, W * 0.68, H * 0.80, 110, rim=CYAN, staff=False)
    img = Image.alpha_composite(img, glow)
    img = add_glow(img, glow, blur=18)
    return img.convert('RGB')


def shot7(t, gt):
    base = vgrad((16, 8, 40), (62, 24, 102), (24, 10, 46))
    base = screen(base, nebula_layer(151, hue='magenta'), 0.8)
    base = screen(base, nebula_layer(163, hue='gold'), 0.5)
    img = Image.fromarray(base.astype(np.uint8)).convert('RGBA')
    glow = Image.new('RGBA', (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    xs, ys, r = stars_layer(707, 220)
    draw_stars(d, xs, ys, r, gt)
    # the sigil, large, upper right — the goal
    draw_sigil(glow, W * 0.68, H * 0.30, 150 + 10 * math.sin(gt * 1.2), gt, alpha=245)
    # light beam from sigil down to the traveller's hand — slim, so it reads as a beam
    gd = ImageDraw.Draw(glow)
    gd.polygon([(W * 0.68 - 16, H * 0.30 + 120), (W * 0.68 + 16, H * 0.30 + 120),
                (W * 0.50, H * 0.72), (W * 0.46, H * 0.72)],
               fill=(255, 210, 120, 70))
    ground(d, H * 0.90, (12, 7, 30))
    d.polygon([(0, H * 0.90), (W * 0.35, H * 0.86), (W, H * 0.91), (W, H), (0, H)],
              fill=(9, 5, 24, 255))
    # traveller close, reaching up
    draw_traveller(d, W * 0.42, H * 0.985, 330, rim=GOLD, reach=True)
    img = Image.alpha_composite(img, glow)
    img = add_glow(img, glow, blur=22)
    return img.convert('RGB')


def shot8(t, gt):
    base = vgrad((10, 5, 30), (52, 22, 96), (18, 8, 40))
    base = screen(base, nebula_layer(11, hue='magenta'), 1.0)
    base = screen(base, nebula_layer(23, hue='cyan'), 0.65)
    img = Image.fromarray(base.astype(np.uint8)).convert('RGBA')
    glow = Image.new('RGBA', (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    xs, ys, r = stars_layer(101, 240)
    draw_stars(d, xs, ys, r, gt)
    draw_moon(d, W * 0.62, H * 0.30, 185, glow)
    draw_monolith(d, W * 0.16, H * 0.98, 90, 560)
    # the sigil now lit above the moon — bigger and brighter, the traveller remembered
    draw_sigil(glow, W * 0.62, H * 0.095, 84, gt, alpha=250)
    ground(d, H * 0.86, (10, 6, 26))
    d.polygon([(0, H * 0.86), (W * 0.3, H * 0.82), (W * 0.62, H * 0.87),
               (W, H * 0.83), (W, H), (0, H)], fill=(8, 5, 22, 255))
    draw_traveller(d, W * 0.52, H * 0.965, 250, rim=GOLD)
    img = Image.alpha_composite(img, glow)
    img = add_glow(img, glow, blur=20)
    return img.convert('RGB')


SHOTS = [shot1, shot2, shot3, shot4, shot5, shot6, shot7, shot8]

# vignette + grain, precomputed
_yy, _xx = np.mgrid[0:H, 0:W]
_dx = (_xx - W / 2) / (W / 2)
_dy = (_yy - H / 2) / (H / 2)
_dist = np.sqrt(_dx ** 2 + _dy ** 2)
VIGNETTE = np.clip(1 - 0.34 * np.clip(_dist - 0.55, 0, 1) ** 1.5, 0, 1)


def post_process(img, frame_idx):
    arr = np.asarray(img, float)
    arr *= VIGNETTE[..., None]
    rng = np.random.default_rng(1000 + frame_idx)
    arr += rng.normal(0, 5.0, arr.shape)
    return np.clip(arr, 0, 255).astype(np.uint8)


def render_frame(frame_idx):
    gt = frame_idx / FPS
    shot_i = min(int(gt // SHOT_LEN), N_SHOTS - 1)
    t = (gt - shot_i * SHOT_LEN) / SHOT_LEN
    img = SHOTS[shot_i](t, gt)
    # slow push-in: crop a shrinking window from a 1.06x canvas
    big = img.resize((int(W * 1.08), int(H * 1.08)), Image.LANCZOS)
    bw, bh = big.size
    z = 1.0 - 0.045 * t
    cw, ch = int(W * z), int(H * z)
    ox = int((bw - cw) * (0.5 + 0.12 * math.sin(shot_i * 2.1)))
    oy = int((bh - ch) * (0.5 - 0.10 * math.cos(shot_i * 1.7)))
    img = big.crop((ox, oy, ox + cw, oy + ch)).resize((W, H), Image.LANCZOS)
    return post_process(img, frame_idx)


def make_audio(path='audio.wav'):
    sr = 44100
    n = int(DURATION * sr)
    tt = np.arange(n) / sr
    audio = np.zeros((n, 2))
    # chord progression: Am9 - Fmaj7 - Cmaj7 - G6, one chord per 11.25 s
    chords = [
        [110.00, 164.81, 196.00, 246.94, 329.63],   # Am9
        [87.31, 174.61, 220.00, 261.63, 329.63],   # Fmaj7
        [130.81, 164.81, 196.00, 246.94, 329.63],  # Cmaj7
        [98.00, 146.83, 196.00, 246.94, 293.66],   # G6
    ]
    chord_len = DURATION / 4
    for ci, freqs in enumerate(chords):
        s0 = int(ci * chord_len * sr)
        s1 = int(min((ci + 1) * chord_len, DURATION) * sr)
        seg = tt[s0:s1]
        env = np.minimum(1, (seg - ci * chord_len) / 2.5) * \
            np.minimum(1, ((ci + 1) * chord_len - seg) / 2.5 + 0.15)
        env = np.clip(env, 0, 1)
        swell = 0.75 + 0.25 * np.sin(2 * math.pi * seg / 9.0 + ci)
        sig = np.zeros_like(seg)
        for f in freqs:
            for det in (-1.004, 1.0, 1.004):
                sig += np.sin(2 * math.pi * f * det * seg + ci) * 0.16
            sig += np.sin(2 * math.pi * f * 2 * seg) * 0.03
        audio[s0:s1, 0] += sig * env * swell * 0.5
        audio[s0:s1, 1] += sig * env * swell * 0.5
    # chime arpeggio: A pentatonic, soft sine bells
    pent = [440.00, 523.25, 587.33, 659.25, 783.99, 880.00, 1046.50]
    rng = np.random.default_rng(42)
    chime_times = np.arange(1.5, DURATION - 2, 1.35)
    for i, ct in enumerate(chime_times):
        f = pent[rng.integers(0, len(pent))]
        s0 = int(ct * sr)
        s1 = min(n, s0 + int(2.2 * sr))
        seg = tt[s0:s1] - ct
        bell = (np.sin(2 * math.pi * f * seg) +
                0.4 * np.sin(2 * math.pi * f * 2.76 * seg)) * np.exp(-seg * 2.2)
        pan = 0.5 + 0.4 * math.sin(i * 1.7)
        audio[s0:s1, 0] += bell * 0.16 * (1 - pan)
        audio[s0:s1, 1] += bell * 0.16 * pan
    # gentle shimmer: very soft high sine cluster
    audio[:, 0] += 0.012 * np.sin(2 * math.pi * 1567.98 * tt)
    audio[:, 1] += 0.012 * np.sin(2 * math.pi * 1760.00 * tt)
    # fade in/out
    fade = np.minimum(1, tt / 1.5) * np.minimum(1, (DURATION - tt) / 2.0)
    audio *= fade[:, None]
    peak = np.abs(audio).max()
    audio = (audio / peak * 0.85 * 32767).astype(np.int16)
    import wave
    with wave.open(path, 'wb') as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(audio.tobytes())
    return path


def main():
    import time
    t0 = time.time()
    make_audio('audio.wav')
    print(f'audio done in {time.time() - t0:.1f}s', flush=True)
    cmd = ['ffmpeg', '-v', 'error', '-y',
           '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s', f'{W}x{H}',
           '-r', str(FPS), '-i', 'pipe:0',
           '-i', 'audio.wav',
           '-vf', 'scale=1080:1920:flags=lanczos',
           '-c:v', 'libx264', '-preset', 'medium', '-crf', '26',
           '-pix_fmt', 'yuv420p', '-r', str(FPS),
           '-c:a', 'aac', '-b:a', '160k', '-shortest', 'video.mp4']
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    for fi in range(TOTAL_FRAMES):
        frame = render_frame(fi)
        try:
            proc.stdin.write(frame.tobytes())
        except BrokenPipeError:
            break
        if fi % 120 == 0:
            print(f'frame {fi}/{TOTAL_FRAMES} ({time.time() - t0:.0f}s)', flush=True)
    proc.stdin.close()
    proc.wait()
    print(f'done in {time.time() - t0:.1f}s, rc={proc.returncode}', flush=True)
    return proc.returncode


if __name__ == '__main__':
    sys.exit(main())
