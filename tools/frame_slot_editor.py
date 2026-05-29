#!/usr/bin/env python3
# -*- coding: utf-8 -*-
r"""Chỉnh vùng chụp (slot) trên frame — lưu vào ``<tên_frame>.json`` bên cạnh ảnh.

Chạy từ thư mục chứa package ``pibooth`` (repo photobooth)::

    python tools/frame_slot_editor.py
    python tools/frame_slot_editor.py "c:\path\to\pibooth\frame"

Trong ``pibooth.cfg`` đặt ``[PICTURE] captures = (6, 1)`` (hoặc ``(4, 1)`` …) với mỗi số từ **1–6**,
rồi chạy pibooth như bình thường::

    cd đường_dẫn_repo_photobooth
    pip install -e .
    pibooth

JSON ghi ra dùng tọa độ chuẩn hóa 0..1 theo kích thước ảnh frame::

    {
      "slots_by_count": {
        "1": [[x, y, w, h]],
        "2": [[...], [...]],
        "3": [[...], [...], [...]],
        "4": [...],
        "6": [...]
      }
    }

``load_frame_slots_json`` đọc key ``\"1\"`` … ``\"6\"`` theo số ảnh của lượt chụp.

Điều khiển: chọn frame → chọn số ảnh (1/2/3/4/6) → **kéo cạnh/góc** khung đỏ để đổi kích thước,
kéo **giữa** khung để di chuyển → ``Lưu JSON`` hoặc ``Apply to all``: áp ô từ **frame đang chọn**
trong list lên mọi file cùng ``frame photo N`` (vd. chọn 1-07, sửa ô, Apply → 1-01…1-13 dùng layout 1-07).
``Lưới mặc định`` = reset layout cho số ảnh đang chọn.

Yêu cầu: Pillow, tkinter (kèm Python trên Windows).
"""
from __future__ import print_function

import argparse
import json
import os
import os.path as osp
import sys

_SCRIPT_DIR = osp.dirname(osp.abspath(__file__))
_REPO_ROOT = osp.normpath(osp.join(_SCRIPT_DIR, '..'))
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

import tkinter as tk
from tkinter import ttk, messagebox

from PIL import Image, ImageTk

from pibooth.pictures.frame_composite import (  # noqa: E402
    frame_photo_group_number,
    list_frame_image_paths,
)


COUNTS = (1, 2, 3, 4, 6)
MIN_WH = 0.04


def _margin_px(fw, fh):
    fw, fh = int(fw), int(fh)
    return max(8, int(min(fw, fh) * 0.008))


def compute_default_slots(n, fw, fh):
    fw, fh = int(fw), int(fh)
    m = _margin_px(fw, fh)
    from pibooth.pictures.factory import PilPictureFactory

    dummies = [Image.new('RGB', (64, 64))] * n
    fac = PilPictureFactory(fw, fh, *dummies)
    fac.set_margin(m)
    fac.set_cropping()
    return [
        (x / float(fw), y / float(fh), rw / float(fw), rh / float(fh))
        for x, y, rw, rh in fac._iter_images_rects()
    ]


def _parse_rows(rows):
    if not isinstance(rows, list):
        return None
    out = []
    for row in rows:
        if isinstance(row, (list, tuple)) and len(row) == 4:
            try:
                out.append(tuple(float(v) for v in row))
            except (TypeError, ValueError):
                continue
    return out or None


def load_or_build_data(frame_path):
    """Return ``{n: [(x,y,w,h), ... len n] ...}`` for n in COUNTS."""
    im = Image.open(frame_path).convert('RGB')
    fw, fh = im.size
    base = osp.splitext(frame_path)[0] + '.json'
    data = {n: list(compute_default_slots(n, fw, fh)) for n in COUNTS}

    if not osp.isfile(base):
        return data, fw, fh

    try:
        with open(base, 'r', encoding='utf-8') as fp:
            blob = json.load(fp)
    except (OSError, ValueError, json.JSONDecodeError):
        return data, fw, fh

    by = blob.get('slots_by_count')
    legacy = _parse_rows(blob.get('slots') or blob.get('rects'))

    for n in COUNTS:
        rows = None
        if isinstance(by, dict):
            raw = by.get(str(n)) or by.get(n)
            rows = _parse_rows(raw)
            if rows and len(rows) >= n:
                data[n] = [tuple(rows[i]) for i in range(n)]
                continue
        if legacy and len(legacy) >= n:
            data[n] = [tuple(legacy[i]) for i in range(n)]

    return data, fw, fh


def clamp_rect(x, y, w, h):
    w = max(MIN_WH, min(w, 1.0))
    h = max(MIN_WH, min(h, 1.0))
    x = max(0.0, min(x, 1.0 - w))
    y = max(0.0, min(y, 1.0 - h))
    return x, y, w, h


def _resize_from_handle(part, x0, y0, w0, h0, nx, ny):
    """Resize rectangle from initial rect and cursor (nx,ny) in normalized space."""
    xr = x0 + w0
    yb = y0 + h0
    nx = max(0.0, min(1.0, nx))
    ny = max(0.0, min(1.0, ny))
    if part == 'se':
        return clamp_rect(x0, y0, nx - x0, ny - y0)
    if part == 'nw':
        x, y = nx, ny
        return clamp_rect(x, y, xr - x, yb - y)
    if part == 'ne':
        return clamp_rect(x0, ny, nx - x0, yb - ny)
    if part == 'sw':
        return clamp_rect(nx, y0, xr - nx, ny - y0)
    if part == 'e':
        return clamp_rect(x0, y0, nx - x0, h0)
    if part == 'w':
        return clamp_rect(nx, y0, xr - nx, h0)
    if part == 'n':
        return clamp_rect(x0, ny, w0, yb - ny)
    if part == 's':
        return clamp_rect(x0, y0, w0, ny - y0)
    return clamp_rect(x0, y0, w0, h0)


def save_json(frame_path, data):
    base = osp.splitext(frame_path)[0] + '.json'
    out = {'slots_by_count': {}}
    for n in COUNTS:
        out['slots_by_count'][str(n)] = [list(map(float, data[n][i])) for i in range(n)]
    with open(base, 'w', encoding='utf-8') as fp:
        json.dump(out, fp, indent=2, ensure_ascii=False)
        fp.write('\n')


def _reference_frame_in_group(paths):
    for p in paths:
        stem = osp.splitext(osp.basename(p))[0].lower()
        if stem.endswith('-01'):
            return p
    return paths[0]


def apply_slots_to_photo_group(frame_dir, group_num, primary_count=None):
    """Apply JSON slots from ``frame photo N-01`` to every JPEG in ``frame photo N`` group.

    Same as *Apply to all* in the GUI. *primary_count* (3 or 4) seeds that layout from
    white-region detection on the reference frame when no manual edit exists yet.
    """
    frame_dir = osp.abspath(frame_dir)
    group_num = int(group_num)
    paths = [
        p for p in list_frame_image_paths(frame_dir)
        if frame_photo_group_number(p) == group_num
    ]
    if not paths:
        raise ValueError('No frame images for frame photo %s in %s' % (group_num, frame_dir))

    ref = _reference_frame_in_group(paths)
    data, _fw, _fh = load_or_build_data(ref)

    if primary_count is not None:
        primary_count = int(primary_count)
        im = Image.open(ref).convert('RGB')
        from pibooth.pictures.frame_composite import detect_white_placeholder_slots

        detected = detect_white_placeholder_slots(im, n_slots=primary_count)
        if detected and len(detected) >= primary_count:
            data[primary_count] = [tuple(detected[i]) for i in range(primary_count)]

    for p in paths:
        save_json(p, data)
    return ref, len(paths)


class FrameSlotEditorApp(tk.Tk):
    def __init__(self, frame_dir):
        super().__init__()
        self.title('Frame slot editor — pibooth')
        self.frame_dir = osp.abspath(frame_dir)
        self.paths = list_frame_image_paths(self.frame_dir)
        self.path = self.paths[0] if self.paths else None
        self.fw = self.fh = 1
        self.data = {}
        self.count = 4
        self.slots = []
        self._drag = None
        self._photo = None
        self._handle_px = 10

        self._ox = self._oy = self._dw = self._dh = 0

        outer = ttk.Frame(self, padding=8)
        outer.pack(fill=tk.BOTH, expand=True)

        row0 = ttk.Frame(outer)
        row0.pack(fill=tk.X)
        ttk.Label(row0, text='Thư mục frame:').pack(side=tk.LEFT)
        ttk.Label(row0, text=self.frame_dir, width=60).pack(side=tk.LEFT, padx=6)

        mid = ttk.Frame(outer)
        mid.pack(fill=tk.BOTH, expand=True, pady=6)

        left = ttk.Frame(mid, width=220)
        left.pack(side=tk.LEFT, fill=tk.Y)
        ttk.Label(left, text='Danh sách frame').pack(anchor=tk.W)
        scroll = ttk.Scrollbar(left)
        scroll.pack(side=tk.RIGHT, fill=tk.Y)
        self.listbox = tk.Listbox(left, height=24, yscrollcommand=scroll.set, exportselection=False)
        self.listbox.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scroll.config(command=self.listbox.yview)
        for p in self.paths:
            self.listbox.insert(tk.END, osp.basename(p))
        self.listbox.bind('<<ListboxSelect>>', self._on_list_select)

        right = ttk.Frame(mid)
        right.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=8)

        bar = ttk.Frame(right)
        bar.pack(fill=tk.X)
        ttk.Label(bar, text='Số ảnh khách:').pack(side=tk.LEFT)
        self.combo = ttk.Combobox(bar, values=[str(c) for c in COUNTS], state='readonly', width=6)
        self.combo.set(str(self.count))
        self.combo.pack(side=tk.LEFT, padx=6)
        self.combo.bind('<<ComboboxSelected>>', self._on_count_change)

        ttk.Button(bar, text='Lưới mặc định (số ảnh hiện tại)', command=self._reset_current).pack(
            side=tk.LEFT, padx=8)
        ttk.Button(bar, text='Lưu JSON (frame đang chọn)', command=self._save).pack(side=tk.LEFT)
        ttk.Button(bar, text='Apply to all', command=self._apply_to_all).pack(side=tk.LEFT, padx=8)

        ttk.Label(
            right,
            text='Kéo ô vuông trắng ở góc/cạnh để đổi kích thước; kéo giữa khung đỏ để di chuyển. '
            'Tọa độ 0–1 được lưu trong file .json cạnh file frame.',
            wraplength=520,
        ).pack(fill=tk.X, pady=4)

        self.canvas = tk.Canvas(right, width=780, height=560, bg='#2a2a2a', highlightthickness=0)
        self.canvas.pack(fill=tk.BOTH, expand=True)
        self.canvas.bind('<Configure>', self._on_canvas_config)
        self.canvas.bind('<ButtonPress-1>', self._on_press)
        self.canvas.bind('<B1-Motion>', self._on_motion)
        self.canvas.bind('<ButtonRelease-1>', self._on_release)

        if self.path:
            self.listbox.selection_set(0)
            self._load_frame(self.path)

    def _sync_count_state(self):
        try:
            self.count = int(self.combo.get())
        except ValueError:
            self.count = 4
        self.slots = [tuple(self.data[self.count][i]) for i in range(self.count)]

    def _on_count_change(self, _evt=None):
        new_c = int(self.combo.get())
        if self.path and self.slots:
            for i in range(self.count):
                self.data[self.count][i] = tuple(self.slots[i])
        self.count = new_c
        self.slots = [tuple(self.data[self.count][i]) for i in range(self.count)]
        self._draw()

    def _on_list_select(self, _evt=None):
        sel = self.listbox.curselection()
        if not sel or not self.paths:
            return
        idx = int(sel[0])
        self._load_frame(self.paths[idx])

    def _load_frame(self, path):
        self.path = path
        self.data, self.fw, self.fh = load_or_build_data(path)
        self._sync_count_state()
        self._pil_orig = Image.open(path).convert('RGB')
        self._draw()

    def _layout_image(self, cw, ch):
        if not self.path:
            return
        ow, oh = self._pil_orig.size
        scale = min(max(1, cw - 4) / ow, max(1, ch - 4) / oh)
        dw, dh = int(ow * scale), int(oh * scale)
        self._ox = (cw - dw) // 2
        self._oy = (ch - dh) // 2
        self._dw, self._dh = dw, dh
        self._disp = self._pil_orig.resize((dw, dh), Image.Resampling.LANCZOS)
        self._photo = ImageTk.PhotoImage(self._disp)

    def _on_canvas_config(self, evt):
        self._draw()

    def _norm_to_canvas(self, rect):
        x, y, w, h = rect
        return (
            self._ox + x * self._dw,
            self._oy + y * self._dh,
            w * self._dw,
            h * self._dh,
        )

    def _canvas_to_norm(self, cx, cy):
        if self._dw <= 0 or self._dh <= 0:
            return 0.0, 0.0
        return (cx - self._ox) / self._dw, (cy - self._oy) / self._dh

    def _draw(self):
        self.canvas.delete('all')
        cw = max(100, self.canvas.winfo_width())
        ch = max(100, self.canvas.winfo_height())
        if not self.path:
            self.canvas.create_text(cw // 2, ch // 2, text='Không có ảnh frame', fill='white')
            return
        self._layout_image(cw, ch)
        self.canvas.create_image(self._ox + self._dw // 2, self._oy + self._dh // 2, image=self._photo)
        hs = self._handle_px
        for i, rect in enumerate(self.slots):
            cx, cy, rw_px, rh_px = self._norm_to_canvas(rect)
            self.canvas.create_rectangle(
                cx, cy, cx + rw_px, cy + rh_px, outline='#ff3040', width=2)
            self.canvas.create_text(cx + 8, cy + 10, text=str(i + 1), fill='#ffaac0', anchor=tk.NW)
            hsz = min(hs, max(4, rw_px / 4), max(4, rh_px / 4))
            for hx, hy in (
                (cx, cy),
                (cx + rw_px / 2, cy),
                (cx + rw_px, cy),
                (cx + rw_px, cy + rh_px / 2),
                (cx + rw_px, cy + rh_px),
                (cx + rw_px / 2, cy + rh_px),
                (cx, cy + rh_px),
                (cx, cy + rh_px / 2),
            ):
                self.canvas.create_rectangle(
                    hx - hsz, hy - hsz, hx + hsz, hy + hsz,
                    outline='#ffffff', fill='#401010', width=1)

    def _hit_part(self, mx, my):
        """Return (slot_index, 'move'|'nw'|...|'se') or (None, None)."""
        hs = float(self._handle_px)
        for i in range(len(self.slots) - 1, -1, -1):
            cx, cy, cw, ch = self._norm_to_canvas(self.slots[i])
            if cw < 1 or ch < 1:
                continue
            hsz = min(hs, max(4.0, cw / 4.0), max(4.0, ch / 4.0))
            # Corners (ưu tiên trước cạnh)
            if abs(mx - cx) <= hsz and abs(my - cy) <= hsz:
                return i, 'nw'
            if abs(mx - (cx + cw)) <= hsz and abs(my - cy) <= hsz:
                return i, 'ne'
            if abs(mx - cx) <= hsz and abs(my - (cy + ch)) <= hsz:
                return i, 'sw'
            if abs(mx - (cx + cw)) <= hsz and abs(my - (cy + ch)) <= hsz:
                return i, 'se'
            # Edges
            if abs(my - cy) <= hsz and cx + hsz < mx < cx + cw - hsz:
                return i, 'n'
            if abs(my - (cy + ch)) <= hsz and cx + hsz < mx < cx + cw - hsz:
                return i, 's'
            if abs(mx - cx) <= hsz and cy + hsz < my < cy + ch - hsz:
                return i, 'w'
            if abs(mx - (cx + cw)) <= hsz and cy + hsz < my < cy + ch - hsz:
                return i, 'e'
            # Di chuyển: vùng giữa (trừ vùng tay nắm)
            if cx + hsz <= mx <= cx + cw - hsz and cy + hsz <= my <= cy + ch - hsz:
                return i, 'move'
        return None, None

    def _on_press(self, evt):
        idx, part = self._hit_part(evt.x, evt.y)
        if idx is None:
            self._drag = None
            return
        x, y, w, h = self.slots[idx]
        nx, ny = self._canvas_to_norm(evt.x, evt.y)
        if part == 'move':
            self._drag = {'kind': 'move', 'i': idx, 'ox': nx - x, 'oy': ny - y}
        else:
            self._drag = {
                'kind': 'resize',
                'i': idx,
                'part': part,
                'x0': x,
                'y0': y,
                'w0': w,
                'h0': h,
            }

    def _on_motion(self, evt):
        if not self._drag:
            return
        i = self._drag['i']
        nx, ny = self._canvas_to_norm(evt.x, evt.y)
        if self._drag['kind'] == 'move':
            x, y, w, h = self.slots[i]
            xn = nx - self._drag['ox']
            yn = ny - self._drag['oy']
            self.slots[i] = clamp_rect(xn, yn, w, h)
        else:
            r = _resize_from_handle(
                self._drag['part'],
                self._drag['x0'],
                self._drag['y0'],
                self._drag['w0'],
                self._drag['h0'],
                nx,
                ny,
            )
            self.slots[i] = r
        if self.path:
            self.data[self.count][i] = self.slots[i]
        self._draw()

    def _on_release(self, _evt):
        self._drag = None

    def _reset_current(self):
        if not self.path:
            return
        self.data[self.count] = compute_default_slots(self.count, self.fw, self.fh)
        self._sync_count_state()
        self._draw()

    def _paths_same_photo_group(self):
        """All frame images in the same ``frame photo N`` folder group as the current file."""
        if not self.path:
            return []
        group = frame_photo_group_number(self.path)
        if group is None:
            return [self.path] if self.path else []
        return [p for p in self.paths if frame_photo_group_number(p) == group]

    def _sync_slots_into_data(self):
        for i in range(self.count):
            self.data[self.count][i] = tuple(self.slots[i])

    def _apply_to_all(self):
        """Copy slot layout from the *currently selected* frame to every JPEG in the same frame photo N group."""
        if not self.path:
            messagebox.showwarning('Apply to all', 'Chưa chọn frame.')
            return
        self._sync_slots_into_data()
        n = self.count
        ref_slots = [tuple(self.slots[i]) for i in range(n)]
        source_name = osp.basename(self.path)
        group_paths = self._paths_same_photo_group()
        if len(group_paths) <= 1:
            messagebox.showinfo(
                'Apply to all',
                'Chỉ có một frame trong nhóm frame photo %s.' % (
                    frame_photo_group_number(self.path),))
            return
        gnum = frame_photo_group_number(self.path)
        targets = [p for p in group_paths if osp.normpath(p) != osp.normpath(self.path)]
        if not messagebox.askyesno(
                'Apply to all',
                'Ảnh nguồn (đang chọn trong danh sách):\n  %s\n\n'
                'Áp vị trí %d ô (số ảnh khách = %d) lên %d file .jpg còn lại '
                'trong frame photo %s?' % (
                    source_name, n, n, len(targets), gnum)):
            return
        ok, fail = 0, 0
        errors = []
        for p in group_paths:
            try:
                data, _fw, _fh = load_or_build_data(p)
                data[n] = [tuple(ref_slots[i]) for i in range(n)]
                save_json(p, data)
                ok += 1
            except OSError as ex:
                fail += 1
                errors.append('%s: %s' % (osp.basename(p), ex))
        msg = (
            'Đã áp slot từ "%s" lên %d file trong frame photo %s '
            '(số ảnh = %d).'
        ) % (source_name, ok, gnum, n)
        if fail:
            msg += '\nLỗi %d:\n' % fail + '\n'.join(errors[:5])
        messagebox.showinfo('Apply to all', msg)

    def _save(self):
        if not self.path:
            messagebox.showwarning('Lưu', 'Chưa chọn frame.')
            return
        self._sync_slots_into_data()
        try:
            save_json(self.path, self.data)
            messagebox.showinfo('Lưu', 'Đã ghi:\n%s' % (osp.splitext(self.path)[0] + '.json',))
        except OSError as ex:
            messagebox.showerror('Lỗi', str(ex))


def main():
    ap = argparse.ArgumentParser(description='Chỉnh slot frame pibooth (1/2/3/4/6 ảnh).')
    ap.add_argument(
        'frame_dir',
        nargs='?',
        default=osp.join(_REPO_ROOT, 'pibooth', 'frame'),
        help='Thư mục chứa JPEG/PNG frame (mặc định: pibooth/frame trong repo)',
    )
    ap.add_argument(
        '--apply-groups',
        metavar='N,N',
        help='Batch Apply-to-all: copy slots from frame photo N-01 to all frames in '
        'those groups (e.g. 3,4). Use with --primary-count 3 for group 3, 4 for group 4.',
    )
    ap.add_argument(
        '--primary-count',
        type=int,
        action='append',
        dest='primary_counts',
        help='With --apply-groups: detect white slots for this capture count on -01 (repeat per group).',
    )
    args = ap.parse_args()
    d = osp.abspath(args.frame_dir)
    if not osp.isdir(d):
        print('Không tìm thấy thư mục: %s' % d, file=sys.stderr)
        sys.exit(1)
    if args.apply_groups:
        groups = [int(x.strip()) for x in args.apply_groups.split(',') if x.strip()]
        counts = args.primary_counts or []
        for i, g in enumerate(groups):
            pc = counts[i] if i < len(counts) else g
            ref, n = apply_slots_to_photo_group(d, g, primary_count=pc)
            print('frame photo %s: applied from %s -> %d JSON file(s)' % (
                g, osp.basename(ref), n))
        return
    if not list_frame_image_paths(d):
        print('Thư mục không có ảnh .jpg/.png: %s' % d, file=sys.stderr)
        sys.exit(1)
    app = FrameSlotEditorApp(d)
    app.minsize(600, 400)
    app.mainloop()


if __name__ == '__main__':
    main()
