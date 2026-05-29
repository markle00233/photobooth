# -*- coding: utf-8 -*-
"""Sticker assets and compositing for strip design (PIL)."""

import math
from PIL import Image, ImageDraw


def build_sticker_rgba(kind, size=56):
    """Return square RGBA sticker; kind 0..5."""
    s = max(16, int(size))
    img = Image.new('RGBA', (s, s), (0, 0, 0, 0))
    dr = ImageDraw.Draw(img)
    m = s // 10
    c = (s // 2, s // 2)
    r = s // 2 - m

    if kind == 0:
        pts = [(c[0], m + 2), (s - m - 2, s - m - 2), (m + 2, s - m - 2)]
        dr.polygon(pts, fill=(255, 80, 120, 230), outline=(40, 20, 30, 255))
    elif kind == 1:
        pts = []
        for i in range(10):
            ang = -math.pi / 2 + i * math.pi / 5
            rad = r * (0.45 if i % 2 else 0.95)
            pts.append((c[0] + int(rad * math.cos(ang)), c[1] + int(rad * math.sin(ang))))
        dr.polygon(pts, fill=(255, 215, 60, 235), outline=(120, 90, 20, 255))
    elif kind == 2:
        dr.ellipse((m, m, s - m, s - m), fill=(120, 200, 255, 220), outline=(30, 80, 120, 255))
        dr.arc((m + 4, m + 4, s - m - 4, s - m - 4), 200, 340, fill=(30, 80, 120, 255), width=max(2, s // 16))
    elif kind == 3:
        body = (c[0] - r * 3 // 4, c[1] - r // 3, c[0] + r * 3 // 4, c[1] + r)
        dr.rounded_rectangle(body, radius=s // 8, fill=(180, 180, 190, 240), outline=(60, 60, 70, 255))
        lens = (c[0] - r // 2, c[1] - r * 4 // 5, c[0] + r // 2, c[1] - r // 6)
        dr.ellipse(lens, fill=(90, 140, 200, 230), outline=(40, 60, 90, 255))
    elif kind == 4:
        dr.polygon([(c[0], m), (s - m, c[1]), (c[0], s - m), (m, c[1])], fill=(200, 120, 255, 220), outline=(60, 30, 90, 255))
    else:
        dr.rectangle((m + 2, c[1] - r // 2, s - m - 2, c[1] + r // 2), fill=(255, 200, 160, 230), outline=(120, 70, 50, 255))
        dr.polygon([(c[0], m + 4), (c[0] - r // 3, c[1] - r // 4), (c[0] + r // 3, c[1] - r // 4)], fill=(255, 140, 160, 240))

    return img


def composite_strip_stickers(base_rgb, payload):
    """Paste stickers onto RGB PIL image. payload: list of dict kind,nx,ny,scale,angle."""
    if not payload:
        return base_rgb
    out = base_rgb.convert('RGBA')
    W, H = out.size
    for item in payload:
        kind = int(item.get('kind', 0)) % 6
        nx = float(item.get('nx', 0.5))
        ny = float(item.get('ny', 0.5))
        sc = max(0.15, min(3.0, float(item.get('scale', 1.0))))
        ang = float(item.get('angle', 0.0))
        st = build_sticker_rgba(kind, 72)
        nw = max(8, int(72 * sc))
        nh = max(8, int(72 * sc))
        st = st.resize((nw, nh), Image.Resampling.LANCZOS)
        st = st.rotate(-ang, expand=True, resample=Image.Resampling.BICUBIC)
        tw, th = st.size
        cx = int(max(0, min(1, nx)) * W)
        cy = int(max(0, min(1, ny)) * H)
        x = cx - tw // 2
        y = cy - th // 2
        tmp = Image.new('RGBA', out.size, (0, 0, 0, 0))
        tmp.paste(st, (x, y), st)
        out = Image.alpha_composite(out, tmp)
    return out.convert('RGB')
