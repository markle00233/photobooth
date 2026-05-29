# -*- coding: utf-8 -*-
"""Sau khi chụp: chọn frame JPEG/PNG trong thư mục cấu hình, xem trước ghép ảnh vào lưới slot, OK build."""

import os.path as osp

import pygame

from pibooth import fonts
from pibooth.pictures import get_picture_factory_for_cfg
from pibooth.pictures.frame_composite import (
    composite_captures_on_frame_slots,
    list_frame_image_paths,
    load_frame_slots_json,
    resolve_custom_frame_dir,
)
from pibooth.utils import LOGGER


def _pil_to_pygame_rgb(pil_img):
    pil_img = pil_img.convert('RGB')
    w, h = pil_img.size
    raw = pil_img.tobytes('raw', 'RGB')
    return pygame.image.frombytes(raw, (w, h), 'RGB')


class StripDesignSession(object):
    """UI: preview trái, panel phải — gallery Custom frame, OK build."""

    def __init__(self, win, cfg, app, plugin_manager):
        self.win = win
        self.cfg = cfg
        self.app = app
        self.pm = plugin_manager
        self.surface = win.surface
        self.w, self.h = self.surface.get_size()
        self.done = False
        self.retake = False

        self._ui_scale = max(1.1, min(1.48, (self.w + self.h) / 960.0))

        self._preview = None
        self._preview_tick = 0

        self._font, self._font_small = self._build_strip_fonts(self._ui_scale)

        self._frame_dir = resolve_custom_frame_dir(cfg)
        self._capture_count = self._session_capture_count()
        self._frame_paths = list_frame_image_paths(
            self._frame_dir, capture_count=self._capture_count)
        self._selected_idx = 0 if self._frame_paths else None
        self._gallery_scroll = 0
        self._thumb_cache = {}

        self._layout_panels()

    def _session_capture_count(self):
        captures = getattr(self.app, '_strip_design_captures', None) or ()
        if captures:
            return len(captures)
        nbr = getattr(self.app, 'capture_nbr', None)
        return int(nbr) if nbr else None

    @staticmethod
    def _font_path_try(names):
        for n in names:
            try:
                return fonts.get_filename(n)
            except ValueError:
                continue
        return fonts.CURRENT

    @classmethod
    def _build_strip_fonts(cls, scale):
        fp_title = cls._font_path_try(('Amatic-Bold', 'AmaticSC-Bold'))
        fp_body = cls._font_path_try(('Amatic-Bold', 'Monoid-Regular', 'Monoid-Retina'))
        sz_title = max(28, int(34 * scale))
        sz_body = max(18, int(22 * scale))
        return (
            pygame.font.Font(fp_title, sz_title),
            pygame.font.Font(fp_body, sz_body),
        )

    def _layout_panels(self):
        s = self._ui_scale
        m = int(14 * s)
        gap = int(12 * s)
        ok_h = int(54 * s)
        top_bar = int(40 * s)
        btn_gap = int(10 * s)

        bw = self.w - 2 * m - btn_gap
        rw = max(120, int(bw * 0.42))
        self._retake_rect = pygame.Rect(m, self.h - ok_h - m, rw, ok_h)
        self._ok_rect = pygame.Rect(m + rw + btn_gap, self.h - ok_h - m, bw - rw, ok_h)

        body_top = m + top_bar
        body_bottom = self._retake_rect.top - gap
        body_h = max(int(130 * s), body_bottom - body_top)

        sidebar_w = max(int(210 * s), min(int(400 * s), int(self.w * 0.38)))
        if self.w < 560:
            sidebar_w = max(int(188 * s), int(self.w * 0.44))

        side_left = self.w - m - sidebar_w
        left_w = max(int(110 * s), side_left - gap - m)

        cap_h = int(26 * s)
        self._preview_rect = pygame.Rect(m, body_top + cap_h, left_w, max(int(90 * s), body_h - cap_h))
        self._sidebar_rect = pygame.Rect(side_left, body_top, sidebar_w, body_h)
        self._body_top = body_top

        pad = int(12 * s)
        self._sidebar_pad = pad
        ix = self._sidebar_rect.x + pad
        iy = self._sidebar_rect.y + pad
        iw = self._sidebar_rect.w - 2 * pad

        sec_h = int(22 * s)
        self._custom_frame_label_rect = pygame.Rect(ix, iy, iw, sec_h)
        y = iy + sec_h + int(8 * s)

        self._gallery_rect = pygame.Rect(
            ix, y, max(80, iw - 10), self._sidebar_rect.bottom - pad - y)

        g = int(8 * s)
        cols = 2
        self._gallery_cols = cols
        self._gallery_gap = g
        gw = self._gallery_rect.w
        cell_w = max(36, (gw - g * (cols - 1)) // cols)
        self._thumb_cell = (cell_w, int(cell_w * 1.35))
        self._max_gallery_scroll = 0

    def _sync_gallery_scroll_bounds(self):
        n = len(self._frame_paths)
        if n == 0:
            self._max_gallery_scroll = 0
            self._gallery_scroll = 0
            return
        cols = self._gallery_cols
        cell_w, cell_h = self._thumb_cell
        g = self._gallery_gap
        rows = (n + cols - 1) // cols
        content_h = rows * (cell_h + g) - g
        self._max_gallery_scroll = max(0, content_h - self._gallery_rect.h)
        self._gallery_scroll = max(0, min(self._gallery_scroll, self._max_gallery_scroll))

    def _thumb_screen_rect(self, index):
        cols = self._gallery_cols
        cell_w, cell_h = self._thumb_cell
        g = self._gallery_gap
        row = index // cols
        col = index % cols
        x = self._gallery_rect.x + col * (cell_w + g)
        y = self._gallery_rect.y + row * (cell_h + g) - self._gallery_scroll
        return pygame.Rect(x, y, cell_w, cell_h)

    def _hit_thumb_index(self, pos):
        if not self._frame_paths:
            return None
        self._sync_gallery_scroll_bounds()
        for i in range(len(self._frame_paths)):
            r = self._thumb_screen_rect(i)
            if self._gallery_rect.colliderect(r) and r.collidepoint(pos):
                return i
        return None

    def _get_thumb_surface(self, index):
        if index in self._thumb_cache:
            return self._thumb_cache[index]
        path = self._frame_paths[index]
        try:
            from PIL import Image

            im = Image.open(path).convert('RGB')
            tw, th = self._thumb_cell
            im.thumbnail((tw, th), Image.Resampling.LANCZOS)
            surf = _pil_to_pygame_rgb(im)
        except Exception as ex:
            LOGGER.warning('Frame thumb load failed %s: %s', path, ex)
            surf = pygame.Surface(self._thumb_cell)
            surf.fill((60, 55, 55))
        self._thumb_cache[index] = surf
        return surf

    def _rebuild_preview(self):
        captures = getattr(self.app, '_strip_design_captures', None)
        if not captures:
            return
        setattr(self.cfg, '_strip_preview_no_footer', True)
        try:
            path = None
            if self._frame_paths and self._selected_idx is not None:
                path = self._frame_paths[self._selected_idx]
            if path and osp.isfile(path):
                slots = load_frame_slots_json(path, capture_count=len(captures))
                pil = composite_captures_on_frame_slots(path, captures, self.cfg, slots=slots)
            else:
                default_factory = get_picture_factory_for_cfg(self.cfg, captures)
                factory = self.pm.hook.pibooth_setup_picture_factory(
                    cfg=self.cfg, opt_index=getattr(self.app, '_strip_design_idx', 0), factory=default_factory)
                pil = factory.build()
                if pil.mode != 'RGB':
                    pil = pil.convert('RGB')
            surf = _pil_to_pygame_rgb(pil)
            scale = min(
                self._preview_rect.width / surf.get_width(),
                self._preview_rect.height / surf.get_height(),
            )
            nw = max(1, int(surf.get_width() * scale))
            nh = max(1, int(surf.get_height() * scale))
            self._preview = pygame.transform.smoothscale(surf, (nw, nh))
        except Exception as ex:
            LOGGER.warning('Strip preview rebuild failed: %s', ex)
            self._preview = None
        finally:
            if hasattr(self.cfg, '_strip_preview_no_footer'):
                try:
                    delattr(self.cfg, '_strip_preview_no_footer')
                except AttributeError:
                    pass

    def _commit_ok(self):
        self.cfg.set('PICTURE', 'footer_text1', '')
        self.cfg.set('PICTURE', 'footer_text2', '')
        self.app._strip_sticker_payload = []
        if self._frame_paths and self._selected_idx is not None:
            self.app._strip_custom_frame_path = self._frame_paths[self._selected_idx]
            self.app._strip_custom_frame_slots = load_frame_slots_json(
                self.app._strip_custom_frame_path,
                capture_count=len(getattr(self.app, '_strip_design_captures', ()) or ()),
            )
        else:
            self.app._strip_custom_frame_path = None
            self.app._strip_custom_frame_slots = None
        self.done = True

    def handle(self, events):
        for event in events:
            if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                pos = event.pos
                if self._retake_rect.collidepoint(pos):
                    self.app._strip_retake_requested = True
                    self.retake = True
                    return
                if self._ok_rect.collidepoint(pos):
                    self._commit_ok()
                    return
                if self._sidebar_rect.collidepoint(pos):
                    hit = self._hit_thumb_index(pos)
                    if hit is not None:
                        self._selected_idx = hit
                        self._preview = None
            elif event.type == pygame.MOUSEWHEEL:
                if self._gallery_rect.collidepoint(pygame.mouse.get_pos()):
                    self._gallery_scroll = max(0, self._gallery_scroll - event.y * int(28 * self._ui_scale))
                    self._sync_gallery_scroll_bounds()
            elif event.type == pygame.KEYDOWN:
                if event.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
                    self._commit_ok()
                    return

        self._preview_tick += 1
        if self._preview is None and self._preview_tick % 8 == 0:
            self._rebuild_preview()

    def draw(self):
        self.surface.fill((26, 26, 30))

        head = self._font.render('Thiết kế thẻ', True, (236, 236, 240))
        self.surface.blit(head, (12, 6))

        cap = self._font_small.render('Xem trước thẻ', True, (190, 190, 198))
        cx = self._preview_rect.centerx - cap.get_width() // 2
        self.surface.blit(cap, (cx, self._body_top + 2))

        lp = self._preview_rect.inflate(8, 8)
        pygame.draw.rect(self.surface, (34, 34, 40), lp, border_radius=10)
        pygame.draw.rect(self.surface, (58, 58, 66), lp, 1, border_radius=10)

        if self._preview:
            px = self._preview_rect.centerx - self._preview.get_width() // 2
            py = self._preview_rect.centery - self._preview.get_height() // 2
            pygame.draw.rect(self.surface, (50, 50, 56), self._preview_rect, 1, border_radius=6)
            self.surface.blit(self._preview, (px, py))
        else:
            pygame.draw.rect(self.surface, (46, 46, 52), self._preview_rect, 1, border_radius=6)
            hint = self._font_small.render('Loading preview...', True, (158, 158, 168))
            self.surface.blit(hint, (self._preview_rect.x + 10, self._preview_rect.y + 10))

        sb = self._sidebar_rect.inflate(4, 4)
        pygame.draw.rect(self.surface, (22, 22, 28), sb, border_radius=12)
        pygame.draw.rect(self.surface, (56, 56, 64), sb, 1, border_radius=12)

        n = self._capture_count
        if n:
            lab_txt = 'Custom frame ({0} ảnh)'.format(n)
        else:
            lab_txt = 'Custom frame'
        lab = self._font_small.render(lab_txt, True, (232, 232, 238))
        self.surface.blit(lab, (self._custom_frame_label_rect.x, self._custom_frame_label_rect.y + 2))

        gr = self._gallery_rect.inflate(2, 2)
        pygame.draw.rect(self.surface, (30, 30, 36), gr, border_radius=8)
        pygame.draw.rect(self.surface, (48, 48, 56), gr, 1, border_radius=8)

        self._sync_gallery_scroll_bounds()
        clip_prev = self.surface.get_clip()
        self.surface.set_clip(self._gallery_rect)
        if not self._frame_paths:
            if self._capture_count:
                hint = (
                    'Chưa có frame cho {0} ảnh. Thêm thư mục '
                    '"frame photo {0}_Folder" trong: {1}'
                ).format(self._capture_count, self._frame_dir or '(?)')
            else:
                hint = 'Chưa có frame. Đặt JPEG/PNG vào: ' + (self._frame_dir or '(?)')
            msg = self._font_small.render(hint, True, (150, 150, 160))
            self.surface.blit(msg, (self._gallery_rect.x + 6, self._gallery_rect.y + 8))
        else:
            for i in range(len(self._frame_paths)):
                r = self._thumb_screen_rect(i)
                if r.bottom < self._gallery_rect.top or r.top > self._gallery_rect.bottom:
                    continue
                thumb = self._get_thumb_surface(i)
                tx = r.centerx - thumb.get_width() // 2
                ty = r.centery - thumb.get_height() // 2
                pygame.draw.rect(self.surface, (40, 40, 48), r, border_radius=6)
                self.surface.blit(thumb, (tx, ty))
                br = (95, 155, 225) if i == self._selected_idx else (62, 62, 70)
                pygame.draw.rect(self.surface, br, r, 2, border_radius=6)
                base = osp.basename(self._frame_paths[i])
                if len(base) > 18:
                    base = base[:16] + '…'
                lbl = self._font_small.render(base, True, (200, 200, 208))
                lx = r.x + max(2, (r.w - lbl.get_width()) // 2)
                ly = min(r.bottom - lbl.get_height() - 2, self._gallery_rect.bottom - lbl.get_height() - 2)
                if ly >= self._gallery_rect.top:
                    bg = pygame.Surface((lbl.get_width() + 4, lbl.get_height()), pygame.SRCALPHA)
                    bg.fill((0, 0, 0, 140))
                    self.surface.blit(bg, (lx - 2, ly))
                    self.surface.blit(lbl, (lx, ly))
        self.surface.set_clip(clip_prev)

        if self._max_gallery_scroll > 0:
            track = pygame.Rect(self._gallery_rect.right - 8, self._gallery_rect.y, 5, self._gallery_rect.h)
            pygame.draw.rect(self.surface, (44, 44, 52), track, border_radius=3)
            content_h = float(self._gallery_rect.h + self._max_gallery_scroll)
            thumb_h = max(24, int(track.h * self._gallery_rect.h / content_h))
            ty = track.y + int((track.h - thumb_h) * (self._gallery_scroll / float(self._max_gallery_scroll)))
            pygame.draw.rect(self.surface, (120, 120, 135), pygame.Rect(track.x, ty, track.w, thumb_h), border_radius=3)

        br = max(6, int(8 * self._ui_scale))
        pygame.draw.rect(self.surface, (175, 95, 55), self._retake_rect, border_radius=br)
        pygame.draw.rect(self.surface, (240, 190, 150), self._retake_rect, 2, border_radius=br)
        rt = self._font.render('Chụp lại', True, (255, 255, 255))
        self.surface.blit(rt, (self._retake_rect.centerx - rt.get_width() // 2,
                               self._retake_rect.centery - rt.get_height() // 2))

        pygame.draw.rect(self.surface, (68, 138, 88), self._ok_rect, border_radius=br)
        pygame.draw.rect(self.surface, (198, 228, 208), self._ok_rect, 2, border_radius=br)
        ok = self._font.render('OK — Build & save', True, (255, 255, 255))
        self.surface.blit(ok, (self._ok_rect.centerx - ok.get_width() // 2,
                                self._ok_rect.centery - ok.get_height() // 2))
