# -*- coding: utf-8 -*-

"""Optional full-page frame image behind the final strip (centered, scaled)."""

import json
import os
import os.path as osp
import re

from PIL import Image, ImageOps

from pibooth.pictures import sizing
from pibooth.utils import LOGGER


def resolve_custom_frame_dir(cfg):
    """Directory containing JPEG/PNG frame assets.

    Relative paths first resolve next to the config file (``join_path``). If that
    folder does not exist, the same relative path under the installed ``pibooth``
    package directory is used (e.g. ``.../pibooth/frame`` in a source checkout)
    so bundled frames work without copying them into ``~/.config/pibooth``.
    """
    raw = cfg.get('PICTURE', 'custom_frame_folder').strip() or 'frame'
    if osp.isabs(raw):
        return cfg._get_abs_path(raw)
    d_cfg = cfg.join_path(raw)
    if osp.isdir(d_cfg):
        return d_cfg
    import pibooth

    d_pkg = osp.join(osp.dirname(osp.abspath(pibooth.__file__)), raw)
    if osp.isdir(d_pkg):
        return osp.abspath(d_pkg)
    return d_cfg


_FRAME_PHOTO_DIR_RE = re.compile(r'frame\s*photo\s*(\d+)', re.IGNORECASE)


def frame_photo_group_number(path):
    """Return capture/layout group from path (e.g. ``frame photo 3_Folder`` → 3), or ``None``."""
    parts = osp.normpath(path).split(osp.sep)
    for part in parts:
        m = _FRAME_PHOTO_DIR_RE.search(part)
        if m:
            return int(m.group(1))
    return None


def frame_path_matches_capture_count(path, capture_count):
    """True if *path* lies under a folder like ``frame photo 4_Folder`` for that count."""
    if capture_count is None:
        return True
    want = str(int(capture_count))
    return frame_photo_group_number(path) == int(capture_count)


def list_frame_image_paths(directory, capture_count=None):
    """Sorted list of .jpg / .jpeg / .png / .webp paths under *directory* (recursive).

    When *capture_count* is set (e.g. 1, 3, 4), only frames inside a matching
    subfolder ``frame photo <N>_Folder`` (or similar) are returned.

    Skips companion overlay assets (``*_overlay.png``) used for layered compositing.
    """
    if not directory or not osp.isdir(directory):
        return []
    exts = ('.jpg', '.jpeg', '.png', '.webp')
    overlay_suffixes = ('_overlay', '-overlay')
    out = []
    for root, _dirs, files in os.walk(directory):
        for name in sorted(files):
            low = name.lower()
            if not low.endswith(exts):
                continue
            stem = osp.splitext(name)[0].lower()
            if any(stem.endswith(suf) for suf in overlay_suffixes):
                continue
            full = osp.join(root, name)
            if capture_count is not None and not frame_path_matches_capture_count(
                    full, capture_count):
                continue
            out.append(full)
    return sorted(out)


def resolve_frame_overlay_path(frame_path):
    """Optional PNG/WebP overlay pasted on top after photos (``<stem>_overlay.png``)."""
    base, _ext = osp.splitext(frame_path)
    for suffix in ('_overlay', '-overlay'):
        for ext in ('.png', '.webp'):
            p = base + suffix + ext
            if osp.isfile(p):
                return p
    return None


def _photos_under_decorations_enabled(cfg):
    if cfg is None:
        return True
    if not cfg.has_option('PICTURE', 'custom_frame_photos_under_decorations'):
        return True
    return cfg.getboolean('PICTURE', 'custom_frame_photos_under_decorations')


def _is_near_white(rgb, threshold=235):
    r, g, b = rgb[:3]
    return r >= threshold and g >= threshold and b >= threshold


# Reference layout (STREETWEAR-style): detect placeholder in center, inset before paste.
_CENTER_DETECT_ROI = (0.08, 0.14, 0.92, 0.90)
_STANDARD_SLOT_INSET_RATIO = 0.035


def _custom_frame_crop_slots(cfg):
    """False = inner fit inside slot; True = cover-crop fill (no letterboxing in slot)."""
    if cfg is None:
        return False
    if not cfg.has_option('PICTURE', 'custom_frame_crop_slots'):
        return False
    return cfg.getboolean('PICTURE', 'custom_frame_crop_slots')


def _resolve_frame_slot_crop(cfg, slot_source, crop_override=None):
    """Crop mode for pasting captures into frame slots.

    Calibrated slots from JSON or the strip editor default to cover-crop (fill the
    slot) unless ``[PICTURE] custom_frame_crop_slots`` is set explicitly in the
    config file. Auto-detected / default grid slots use ``custom_frame_crop_slots``
    (False by default = inner fit).
    """
    if crop_override is not None:
        return crop_override
    if slot_source in ('json', 'explicit'):
        if cfg is not None and cfg.has_option('PICTURE', 'custom_frame_crop_slots'):
            return cfg.getboolean('PICTURE', 'custom_frame_crop_slots')
        return True
    return _custom_frame_crop_slots(cfg)


def _slot_inset_ratio(cfg):
    if cfg is None:
        return _STANDARD_SLOT_INSET_RATIO
    if not cfg.has_option('PICTURE', 'custom_frame_slot_inset_ratio'):
        return _STANDARD_SLOT_INSET_RATIO
    try:
        v = float(cfg.gettyped('PICTURE', 'custom_frame_slot_inset_ratio'))
    except (TypeError, ValueError):
        return _STANDARD_SLOT_INSET_RATIO
    return max(0.0, min(0.2, v))


def _inset_normalized_slots(slots, inset_ratio):
    """Shrink slots inward (photos sit inside the white placeholder like the reference frame)."""
    if inset_ratio <= 0:
        return list(slots)
    out = []
    for x, y, w, h in slots:
        dx = w * inset_ratio
        dy = h * inset_ratio
        if w <= 2 * dx or h <= 2 * dy:
            out.append((x, y, w, h))
            continue
        out.append((x + dx, y + dy, w - 2 * dx, h - 2 * dy))
    return out


def _frame_luminance(arr):
    import numpy as np

    r = arr[:, :, 0].astype(np.float32)
    g = arr[:, :, 1].astype(np.float32)
    b = arr[:, :, 2].astype(np.float32)
    return 0.299 * r + 0.587 * g + 0.114 * b


def _corner_background_level(arr):
    import numpy as np

    h, w = arr.shape[:2]
    m = max(2, int(min(w, h) * 0.06))
    lum = _frame_luminance(arr)
    patches = (
        lum[0:m, 0:m],
        lum[0:m, w - m:w],
        lum[h - m:h, 0:m],
        lum[h - m:h, w - m:w],
    )
    return float(np.percentile(np.concatenate([p.ravel() for p in patches]), 70))


def _frame_is_mostly_white(arr, threshold=248):
    import numpy as np

    lum = _frame_luminance(arr)
    return float(np.mean(lum >= threshold)) > 0.62


def detect_white_placeholder_slots(frame_rgb, n_slots=None, min_area_frac=0.008):
    """Find photo placeholders: whitest blobs in the *center* ROI only.

    Ignores white logos/text at the top and full-white backgrounds outside the
    central cut-out. Returns normalized ``(x, y, w, h)`` top-to-bottom, left-to-right.
    """
    fw, fh = frame_rgb.size
    if fw < 8 or fh < 8:
        return None
    min_area = int(fw * fh * min_area_frac)

    try:
        import cv2
        import numpy as np
    except ImportError:
        return _detect_white_slots_scan_center(frame_rgb, n_slots, min_area)

    arr = np.asarray(frame_rgb.convert('RGB'))
    if _frame_is_mostly_white(arr):
        return None

    rx0 = int(fw * _CENTER_DETECT_ROI[0])
    ry0 = int(fh * _CENTER_DETECT_ROI[1])
    rx1 = int(fw * _CENTER_DETECT_ROI[2])
    ry1 = int(fh * _CENTER_DETECT_ROI[3])
    roi = arr[ry0:ry1, rx0:rx1]
    if roi.size == 0:
        return None

    lum_roi = _frame_luminance(roi)
    bg = _corner_background_level(arr)
    p97 = float(np.percentile(lum_roi, 97))
    thresh = max(bg + 12.0, p97 - 2.0, 240.0)
    thresh = min(thresh, 254.0)

    mask = (lum_roi >= thresh).astype(np.uint8) * 255
    _num, _labels, stats, centroids = cv2.connectedComponentsWithStats(mask, connectivity=8)
    cx_mid, cy_mid = fw * 0.5, fh * 0.5
    boxes = []
    for i in range(1, _num):
        x, y, bw, bh, area = stats[i]
        if area < min_area or bw < 8 or bh < 8:
            continue
        ccx = rx0 + centroids[i][0]
        ccy = ry0 + centroids[i][1]
        if abs(ccx - cx_mid) > fw * 0.42 or abs(ccy - cy_mid) > fh * 0.42:
            continue
        boxes.append((
            area,
            (rx0 + x) / float(fw),
            (ry0 + y) / float(fh),
            bw / float(fw),
            bh / float(fh),
        ))
    if not boxes:
        thresh2 = max(bg + 6.0, float(np.percentile(lum_roi, 92)))
        mask = (lum_roi >= thresh2).astype(np.uint8) * 255
        _num, _labels, stats, centroids = cv2.connectedComponentsWithStats(mask, connectivity=8)
        for i in range(1, _num):
            x, y, bw, bh, area = stats[i]
            if area < min_area:
                continue
            ccx = rx0 + centroids[i][0]
            ccy = ry0 + centroids[i][1]
            if abs(ccx - cx_mid) > fw * 0.45 or abs(ccy - cy_mid) > fh * 0.45:
                continue
            boxes.append((
                area,
                (rx0 + x) / float(fw),
                (ry0 + y) / float(fh),
                bw / float(fw),
                bh / float(fh),
            ))
    if not boxes:
        return None
    boxes.sort(key=lambda b: b[0], reverse=True)
    if n_slots is not None:
        boxes = boxes[: int(n_slots)]
    slots = [b[1:] for b in boxes]
    slots.sort(key=lambda s: (round(s[1], 4), round(s[0], 4)))
    return slots if slots else None


def _detect_white_slots_scan_center(frame_rgb, n_slots, min_area):
    """PIL fallback: whitest pixels inside center ROI only."""
    fw, fh = frame_rgb.size
    rx0 = int(fw * _CENTER_DETECT_ROI[0])
    ry0 = int(fh * _CENTER_DETECT_ROI[1])
    rx1 = int(fw * _CENTER_DETECT_ROI[2])
    ry1 = int(fh * _CENTER_DETECT_ROI[3])
    px = frame_rgb.load()
    best = None
    best_score = -1
    for y in range(ry0, ry1):
        for x in range(rx0, rx1):
            r, g, b = px[x, y][:3]
            score = min(r, g, b)
            if score > best_score:
                best_score = score
                best = (r, g, b)
    if best is None:
        return None
    thresh = max(235, best_score - 8)
    min_x, min_y = fw, fh
    max_x, max_y = 0, 0
    found = False
    for y in range(ry0, ry1):
        for x in range(rx0, rx1):
            r, g, b = px[x, y][:3]
            if r >= thresh and g >= thresh and b >= thresh:
                found = True
                min_x = min(min_x, x)
                min_y = min(min_y, y)
                max_x = max(max_x, x)
                max_y = max(max_y, y)
    if not found or (max_x - min_x + 1) * (max_y - min_y + 1) < min_area:
        return None
    slot = (
        min_x / float(fw),
        min_y / float(fh),
        (max_x - min_x + 1) / float(fw),
        (max_y - min_y + 1) / float(fh),
    )
    if n_slots == 1:
        return [slot]
    return None


def _merge_slot_layout(frame_path, frame_rgb, cfg, captures, slots, fw, fh):
    """Return (paste_slots, key_slots, source).

    *source* is ``'json'``, ``'explicit'``, ``'detected'``, or ``'default'``.
    Calibrated slots (JSON / editor) are used as-is — no extra inset shrink.
    """
    n = len(captures)
    inset = _slot_inset_ratio(cfg)
    key_slots = None
    source = 'default'

    if slots:
        key_slots = list(slots)[:n]
        source = 'explicit'
    else:
        loaded = load_frame_slots_json(frame_path, capture_count=n)
        if loaded and len(loaded) >= n:
            key_slots = loaded[:n]
            source = 'json'

    if not key_slots or len(key_slots) < n:
        if key_slots and len(key_slots) < n:
            LOGGER.warning(
                "Frame %s: JSON has %d slot(s) but %d photo(s); trying center white-region detection",
                osp.basename(frame_path), len(key_slots), n)
            key_slots = None
            source = 'default'
        detected = detect_white_placeholder_slots(frame_rgb, n_slots=n)
        if detected and len(detected) >= n:
            key_slots = detected[:n]
            source = 'detected'
            LOGGER.debug(
                "Frame %s: %d center white slot(s) from image",
                osp.basename(frame_path), n)
        elif n == 1:
            one = _default_single_slot_from_cfg(cfg)
            if one is not None:
                key_slots = [one]
                source = 'default'
            else:
                try:
                    import numpy as np
                    arr = np.asarray(frame_rgb.convert('RGB'))
                    if _frame_is_mostly_white(arr):
                        key_slots = [(0.16, 0.17, 0.68, 0.70)]
                        source = 'default'
                        LOGGER.debug(
                            "Frame %s: mostly-white background; using standard center slot",
                            osp.basename(frame_path))
                except ImportError:
                    pass

        if not key_slots or len(key_slots) < n:
            key_slots = default_slots_normalized_for_captures(cfg, captures, fw, fh)
            source = 'default'
    else:
        key_slots = key_slots[:n]

    if source in ('json', 'explicit'):
        paste_slots = [tuple(s) for s in key_slots]
        LOGGER.info(
            "Frame %s: %d slot(s) from %s file (capture_count=%d)",
            osp.basename(frame_path), n, source, n)
    else:
        paste_slots = _inset_normalized_slots(key_slots, inset)
    return paste_slots, key_slots, source


def _background_rgb_for_frame(frame_rgb):
    """Guess canvas background (photobooth frames are usually black)."""
    w, h = frame_rgb.size
    if w < 2 or h < 2:
        return (0, 0, 0)
    samples = [
        frame_rgb.getpixel((0, 0)),
        frame_rgb.getpixel((w - 1, 0)),
        frame_rgb.getpixel((0, h - 1)),
        frame_rgb.getpixel((w - 1, h - 1)),
    ]
    avg = tuple(sum(s[i] for s in samples) // 4 for i in range(3))
    if sum(avg) < 96:
        return (0, 0, 0)
    return avg


def _pixel_rects_from_normalized(slots, fw, fh):
    rects = []
    for xn, yn, wn, hn in slots:
        x0 = int(max(0.0, min(1.0, xn)) * fw)
        y0 = int(max(0.0, min(1.0, yn)) * fh)
        bw = max(1, int(max(0.0, min(1.0, wn)) * fw))
        bh = max(1, int(max(0.0, min(1.0, hn)) * fh))
        rects.append((x0, y0, x0 + bw, y0 + bh))
    return rects


def _build_white_key_overlay_mask(frame_rgb, slot_rects, threshold=235):
    """Mask: 255 = paste frame pixel; 0 inside slots on near-white = keep photo underneath."""
    from PIL import ImageDraw

    fw, fh = frame_rgb.size
    mask = Image.new('L', (fw, fh), 255)
    in_slot = Image.new('L', (fw, fh), 0)
    draw = ImageDraw.Draw(in_slot)
    for x0, y0, x1, y1 in slot_rects:
        draw.rectangle([x0, y0, max(x0, x1 - 1), max(y0, y1 - 1)], fill=255)
    px = frame_rgb.load()
    mpx = mask.load()
    spx = in_slot.load()
    for y in range(fh):
        for x in range(fw):
            if spx[x, y] and _is_near_white(px[x, y], threshold):
                mpx[x, y] = 0
    return mask


def _rgba_overlay_mask(overlay_rgba):
    alpha = overlay_rgba.split()[3]
    return alpha


def _composite_photos_then_frame(frame_rgb, overlay_rgba, captures, paste_slots, crop,
                                 key_slots=None):
    """Photos in slots first, then frame/overlay on top (alpha or white-key in slots)."""
    fw, fh = frame_rgb.size
    bg = _background_rgb_for_frame(frame_rgb)
    out = Image.new('RGB', (fw, fh), bg)
    paste_rects = _pixel_rects_from_normalized(paste_slots, fw, fh)
    key_rects = _pixel_rects_from_normalized(key_slots or paste_slots, fw, fh)
    for i, cap in enumerate(captures):
        x0, y0, x1, y1 = paste_rects[i]
        bw, bh = x1 - x0, y1 - y0
        _paste_capture_in_rect(
            out, cap, (x0, y0, bw, bh), crop, _crop_anchor_for_rect(bw, bh))

    if overlay_rgba.mode != 'RGBA':
        overlay_rgba = overlay_rgba.convert('RGBA')
    if overlay_rgba.size != (fw, fh):
        overlay_rgba = overlay_rgba.resize((fw, fh), Image.Resampling.LANCZOS)

    alpha = _rgba_overlay_mask(overlay_rgba)
    if alpha.getextrema()[0] < 255:
        out.paste(overlay_rgba.convert('RGB'), (0, 0), alpha)
        return out

    mask = _build_white_key_overlay_mask(frame_rgb, key_rects)
    out.paste(frame_rgb, (0, 0), mask)
    return out


def _normalize_slot_rows(rows):
    """Parse list of [x,y,w,h] into tuples; skip invalid rows."""
    if not isinstance(rows, list) or not rows:
        return None
    out = []
    for row in rows:
        if isinstance(row, (list, tuple)) and len(row) == 4:
            try:
                out.append(tuple(float(v) for v in row))
            except (TypeError, ValueError):
                continue
    return out or None


def load_frame_slots_json(frame_path, capture_count=None):
    """Load ``<basename>.json`` next to the frame image.

    Expected shapes:

    * Legacy: ``{"slots": [[x, y, w, h], ...]}`` (same list for any capture count).
    * Per count: ``{"slots_by_count": {"1": [...], "2": [...], "4": [...], "6": [...]}}``
      — keys are decimal strings; each value is a list of ``[x,y,w,h]`` in 0..1
      relative to the frame bitmap (top-left x,y and size w,h).

    If *capture_count* is set and ``slots_by_count`` has a matching key with at
    least that many rectangles, those slots are used (trimmed to *capture_count*).

    :param capture_count: optional number of photos (e.g. len(captures))
    :return: list of (x, y, w, h) floats, or ``None`` if missing/invalid
    """
    base, _ext = osp.splitext(frame_path)
    jp = base + '.json'
    if not osp.isfile(jp):
        return None
    try:
        with open(jp, 'r', encoding='utf-8') as fp:
            data = json.load(fp)
    except (OSError, ValueError, json.JSONDecodeError) as ex:
        LOGGER.warning("Bad frame slots JSON '%s': %s", jp, ex)
        return None

    if capture_count is not None:
        by = data.get('slots_by_count')
        if isinstance(by, dict):
            key = str(int(capture_count))
            cand = by.get(key) or by.get(int(capture_count))
            parsed = _normalize_slot_rows(cand) if isinstance(cand, list) else None
            if parsed and len(parsed) >= int(capture_count):
                return parsed[: int(capture_count)]

    slots = data.get('slots') or data.get('rects')
    return _normalize_slot_rows(slots)


def _default_single_slot_from_cfg(cfg):
    """Optional [PICTURE] default single-capture slot as (x, y, w, h) in 0..1.

    If missing/invalid, returns None.
    """
    if not cfg.has_option('PICTURE', 'custom_frame_default_slot'):
        return None
    raw = cfg.gettyped('PICTURE', 'custom_frame_default_slot')
    if not isinstance(raw, (list, tuple)) or len(raw) != 4:
        return None
    try:
        x, y, w, h = [float(v) for v in raw]
    except (TypeError, ValueError):
        return None
    if w <= 0 or h <= 0:
        return None
    return (
        max(0.0, min(1.0, x)),
        max(0.0, min(1.0, y)),
        max(0.0, min(1.0, w)),
        max(0.0, min(1.0, h)),
    )


def _margin_pixels_for_canvas(cfg, width, height):
    spec = cfg.gettyped('PICTURE', 'margin_thick')
    w, h = int(width), int(height)
    short = float(min(w, h)) or 1.0
    if isinstance(spec, float):
        if 0 < spec < 1:
            return max(0, int(round(short * spec)))
        return max(0, int(round(spec)))
    if isinstance(spec, int):
        m = max(0, spec)
        if m == 100:
            return max(0, int(round(short * 0.008)))
        return m
    return max(0, int(round(short * 0.008)))


def default_slots_geometric_multi_margin(m_px, n, fw, fh):
    """Like :func:`default_slots_geometric_multi` but with an explicit margin in pixels."""
    fw, fh = int(fw), int(fh)
    m = int(m_px)
    mx = m / float(fw or 1)
    my = m / float(fh or 1)
    iw = 1.0 - 2.0 * mx
    ih = 1.0 - 2.0 * my
    portrait = fw < fh
    slots = []
    g = 0.015

    def add(x0, y0, w0, h0):
        slots.append((x0, y0, w0, h0))

    if n == 5 and portrait:
        add(mx, my, iw, ih * 0.26)
        h2 = (ih * 0.74 - g) / 2.0
        w2 = (iw - g) / 2.0
        y1 = my + ih * 0.26 + g
        add(mx, y1, w2, h2)
        add(mx + w2 + g, y1, w2, h2)
        y2 = y1 + h2 + g
        add(mx, y2, w2, h2)
        add(mx + w2 + g, y2, w2, h2)
        return slots[:n]

    if n == 5 and not portrait:
        w3 = (iw - 2 * g) / 3.0
        h2 = (ih - g) / 2.0
        add(mx, my, w3, h2)
        add(mx + w3 + g, my, w3, h2)
        add(mx + 2 * (w3 + g), my, w3, h2)
        y2 = my + h2 + g
        w2 = (iw - g) / 2.0
        x_off = mx + max(0.0, (iw - (2 * w2 + g)) / 2.0)
        add(x_off, y2, w2, h2)
        add(x_off + w2 + g, y2, w2, h2)
        return slots[:n]

    if n == 6 and portrait:
        w2 = (iw - g) / 2.0
        h3 = (ih - 2 * g) / 3.0
        y0, y1, y2 = my, my + h3 + g, my + 2 * (h3 + g)
        add(mx, y0, w2, h3)
        add(mx + w2 + g, y0, w2, h3)
        add(mx, y1, w2, h3)
        add(mx + w2 + g, y1, w2, h3)
        add(mx, y2, w2, h3)
        add(mx + w2 + g, y2, w2, h3)
        return slots

    if n == 6 and not portrait:
        w3 = (iw - 2 * g) / 3.0
        h2 = (ih - g) / 2.0
        x0, x1, x2 = mx, mx + w3 + g, mx + 2 * (w3 + g)
        add(x0, my, w3, h2)
        add(x1, my, w3, h2)
        add(x2, my, w3, h2)
        add(x0, my + h2 + g, w3, h2)
        add(x1, my + h2 + g, w3, h2)
        add(x2, my + h2 + g, w3, h2)
        return slots

    return []


def default_slots_geometric_multi(cfg, n, fw, fh):
    """Default slot layout for *n* captures when *n* is 5 or 6 (used by :class:`PictureFactory`).

    Uses the same pixel margin as :func:`default_slots_normalized_for_captures`.
    Portrait frame (``fw < fh``): 6 → 2×3 grid; 5 → one wide + two rows of two.
    Landscape: 6 → 3×2; 5 → three + two.
    """
    m = _margin_pixels_for_canvas(cfg, fw, fh)
    return default_slots_geometric_multi_margin(m, n, fw, fh)


def default_slots_normalized_for_captures(cfg, captures, fw, fh):
    """Use the same cell layout as :class:`PilPictureFactory` on an fw×fh canvas."""
    from PIL import Image

    from pibooth.pictures.factory import PilPictureFactory

    n = len(captures)
    dummies = [Image.new('RGB', (64, 64))] * n
    fac = PilPictureFactory(int(fw), int(fh), *dummies)
    fac.set_margin(_margin_pixels_for_canvas(cfg, fw, fh))
    if cfg.getboolean('PICTURE', 'captures_cropping'):
        fac.set_cropping()
    slots = []
    for x, y, rw, rh in fac._iter_images_rects():
        slots.append((x / float(fw), y / float(fh), rw / float(fw), rh / float(fh)))
    return slots


def _crop_anchor_for_rect(bw, bh):
    """Portrait slots: keep faces when cover-cropping."""
    if bh > bw * 1.12:
        return 'top-center'
    return 'center'


def _paste_capture_in_rect(dest_rgb, capture, rect_xywh, crop, crop_anchor='center'):
    x, y, bw, bh = rect_xywh
    bw = max(1, int(bw))
    bh = max(1, int(bh))
    cap = capture.convert('RGB')
    if crop:
        nw, nh = sizing.new_size_keep_aspect_ratio(cap.size, (bw, bh), 'outer')
        cap = cap.resize((int(nw), int(nh)), Image.Resampling.LANCZOS)
        cap = cap.crop(sizing.new_size_by_croping(cap.size, (bw, bh), crop_type=crop_anchor))
    else:
        nw, nh = sizing.new_size_keep_aspect_ratio(cap.size, (bw, bh), 'inner')
        cap = cap.resize((int(nw), int(nh)), Image.Resampling.LANCZOS)
    ox = int(x) + (bw - cap.size[0]) // 2
    oy = int(y) + (bh - cap.size[1]) // 2
    dest_rgb.paste(cap, (ox, oy))


def composite_captures_on_frame_slots(frame_path, captures, cfg, slots=None, crop=None):
    """Draw *captures* into slot rectangles on the frame bitmap.

    When ``[PICTURE] custom_frame_photos_under_decorations`` is true (default),
    photos are drawn first and the frame is composited on top so decorations
    (e.g. ribbons over white placeholders) cover the photos. Works with:

    * PNG/WebP that has transparency in photo areas, or
    * a companion ``<stem>_overlay.png``, or
    * JPEG: near-white pixels inside slot rectangles (from JSON or default grid)
      are treated as holes; colored overlays in those rects stay on top.

    Slot coordinates are normalized (0–1) to the frame size. If *slots* is
    ``None``, tries JSON beside the image; otherwise uses the same grid as
    ``PilPictureFactory`` for this capture count.

    :param crop: override ``[PICTURE] captures_cropping`` when not ``None``
    :return: PIL RGB same size as frame image
    """
    if not frame_path or not osp.isfile(frame_path):
        raise ValueError("invalid frame_path {!r}".format(frame_path))
    if not captures:
        raise ValueError("captures list is empty")

    frame_src = Image.open(frame_path)
    frame_rgb = frame_src.convert('RGB')
    fw, fh = frame_rgb.size
    n = len(captures)
    paste_slots, key_slots, slot_source = _merge_slot_layout(
        frame_path, frame_rgb, cfg, captures, slots, fw, fh)
    crop = _resolve_frame_slot_crop(cfg, slot_source, crop)
    LOGGER.debug(
        "Frame %s: crop=%s slot_source=%s",
        osp.basename(frame_path), crop, slot_source)

    if _photos_under_decorations_enabled(cfg):
        overlay_path = resolve_frame_overlay_path(frame_path)
        overlay_rgba = Image.open(overlay_path) if overlay_path else frame_src.convert('RGBA')
        return _composite_photos_then_frame(
            frame_rgb, overlay_rgba, captures, paste_slots, crop, key_slots=key_slots)

    out = frame_rgb.copy()
    for i, cap in enumerate(captures):
        xn, yn, wn, hn = paste_slots[i]
        x0 = int(max(0.0, min(1.0, xn)) * fw)
        y0 = int(max(0.0, min(1.0, yn)) * fh)
        bw = max(1, int(max(0.0, min(1.0, wn)) * fw))
        bh = max(1, int(max(0.0, min(1.0, hn)) * fh))
        _paste_capture_in_rect(out, cap, (x0, y0, bw, bh), crop, _crop_anchor_for_rect(bw, bh))
    return out


def composite_strip_on_frame(strip, frame_path, margin_ratio=0.06):
    """Place *strip* centered on a full-page *frame_path* image.

    The frame is scaled to match the strip dimensions (cover crop). The strip is
    then scaled down to fit inside an inner rectangle so a border of the frame
    remains visible (when margin_ratio > 0).

    :param strip: PIL image (RGB or RGBA)
    :param frame_path: filesystem path to JPEG/PNG frame
    :param margin_ratio: fraction [0, 0.45] of canvas reserved as border on each side
    :return: PIL RGB image same size as *strip*
    """
    if not frame_path or not osp.isfile(frame_path):
        return strip
    strip = strip.convert('RGB')
    w, h = strip.size
    frame = Image.open(frame_path).convert('RGB')
    frame = ImageOps.fit(frame, (w, h), method=Image.Resampling.LANCZOS)
    out = frame.copy()
    m = max(0.0, min(0.45, float(margin_ratio)))
    inner_w = max(1, int(w * (1.0 - 2.0 * m)))
    inner_h = max(1, int(h * (1.0 - 2.0 * m)))
    nw, nh = sizing.new_size_keep_aspect_ratio(strip.size, (inner_w, inner_h), 'inner')
    nw, nh = int(max(1, nw)), int(max(1, nh))
    small = strip.resize((nw, nh), Image.Resampling.LANCZOS)
    ox = (w - nw) // 2
    oy = (h - nh) // 2
    out.paste(small, (ox, oy))
    return out


def apply_frame_if_configured(cfg, opt_index, pic):
    """If ``[PICTURE] frame_backgrounds`` has a path for *opt_index*, composite *pic*."""
    frames = cfg.gettuple('PICTURE', 'frame_backgrounds', 'path', 2)
    if opt_index < 0 or opt_index >= len(frames):
        return pic
    path = frames[opt_index]
    if not path or not osp.isfile(path):
        return pic
    margin = cfg.gettyped('PICTURE', 'frame_inner_margin_ratio')
    try:
        m = float(margin)
    except (TypeError, ValueError):
        m = 0.06
    return composite_strip_on_frame(pic, path, margin_ratio=m)
