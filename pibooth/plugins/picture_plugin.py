# -*- coding: utf-8 -*-

import os
import os.path as osp
import itertools
from datetime import datetime
import pibooth
from pibooth.utils import LOGGER, PoolingTimer
from PIL import Image, ImageOps

from pibooth.pictures import (
    get_picture_factory_for_cfg,
    output_dpi_from_cfg,
    print_pixel_size_from_cfg,
    print_pixel_size_from_frame,
)
from pibooth.pictures.frame_composite import apply_frame_if_configured, composite_captures_on_frame_slots
from pibooth.pictures.pool import PicturesFactoryPool
from pibooth.view.display_keepalive import present_final_picture


def _rgb_for_disk_print(pil_img):
    """RGB copy with no EXIF/ICC/etc. so Windows/Canon drivers do not auto-rotate jobs."""
    out = pil_img.convert('RGB').copy()
    out.info.clear()
    return out


def _margin_pixels_from_cfg(cfg, factory):
    """Resolve PICTURE.margin_thick: integer = pixels; float in (0, 1) = fraction of
    the shorter output side (useful for near full-bleed on small formats like 147.5×100 mm).
    """
    spec = cfg.gettyped('PICTURE', 'margin_thick')
    w, h = factory.width, factory.height
    short = float(min(w, h)) or 1.0
    if isinstance(spec, float):
        if 0 < spec < 1:
            return max(0, int(round(short * spec)))
        return max(0, int(round(spec)))
    if isinstance(spec, int):
        m = max(0, spec)
        # Upstream default was 100px — on metric / high-DPI cards that leaves thick white borders; treat as near-bleed.
        if m == 100:
            return max(0, int(round(short * 0.008)))
        return m
    # Legacy / invalid config value
    return max(0, int(round(short * 0.008)))


class PicturePlugin(object):

    """Plugin to build the final picture.
    """

    name = 'pibooth-core:picture'

    def __init__(self, plugin_manager):
        self._pm = plugin_manager
        self.factory_pool = PicturesFactoryPool()
        self.picture_destroy_timer = PoolingTimer(0)
        self.second_previous_picture = None
        self.texts_vars = {}

    def _reset_vars(self, app):
        """Destroy final picture (can not be used anymore).
        """
        self.factory_pool.clear()
        app.previous_picture = None
        app.previous_animated = None
        app.previous_picture_file = None
        app._strip_custom_frame_path = None
        app._strip_custom_frame_slots = None

    @pibooth.hookimpl(hookwrapper=True)
    def pibooth_setup_picture_factory(self, cfg, opt_index, factory):

        outcome = yield  # all corresponding hookimpls are invoked here
        factory = outcome.get_result() or factory

        factory.set_margin(_margin_pixels_from_cfg(cfg, factory))

        if cfg.has_option('PICTURE', 'wheel_color'):
            strip_bg = cfg.gettuple('PICTURE', 'wheel_color', ('color', 'path'), 2)
        else:
            strip_bg = cfg.gettuple('PICTURE', 'backgrounds', ('color', 'path'), 2)

        fill_mode = 'solid'
        if cfg.has_option('PICTURE', 'wheel_fill_mode'):
            fill_mode = cfg.get('PICTURE', 'wheel_fill_mode').strip().lower()
        if fill_mode == 'gradient' and cfg.has_option('PICTURE', 'wheel_gradient_color'):
            grad = cfg.gettuple('PICTURE', 'wheel_gradient_color', ('color', 'path'), 2)
            c_top = strip_bg[opt_index]
            c_bot = grad[opt_index]
            if isinstance(c_top, (tuple, list)) and isinstance(c_bot, (tuple, list)):
                factory.set_background_gradient(c_top, c_bot)
            else:
                factory.set_background(c_top if isinstance(c_top, (tuple, list)) else (128, 128, 128))
        else:
            factory.set_background(strip_bg[opt_index])

        overlays = cfg.gettuple('PICTURE', 'overlays', 'path', 2)
        if overlays[opt_index]:
            factory.set_overlay(overlays[opt_index])

        if getattr(cfg, '_strip_preview_no_footer', False):
            texts = ['', '']
        else:
            texts = [
                cfg.get('PICTURE', 'footer_text1').strip('"').format(**self.texts_vars).strip(),
                cfg.get('PICTURE', 'footer_text2').strip('"').format(**self.texts_vars).strip(),
            ]
        colors = cfg.gettuple('PICTURE', 'text_colors', 'color', len(texts))
        text_fonts = cfg.gettuple('PICTURE', 'text_fonts', str, len(texts))
        alignments = cfg.gettuple('PICTURE', 'text_alignments', str, len(texts))
        if any(elem for elem in texts):
            for params in zip(texts, text_fonts, colors, alignments):
                factory.add_text(*params)

        if cfg.getboolean('PICTURE', 'captures_cropping'):
            factory.set_cropping()

        if cfg.getboolean('GENERAL', 'debug'):
            factory.set_outlines()

        outcome.force_result(factory)

    @pibooth.hookimpl
    def pibooth_cleanup(self):
        self.factory_pool.quit()

    @pibooth.hookimpl
    def state_failsafe_enter(self, app):
        self._reset_vars(app)

    @pibooth.hookimpl
    def state_wait_enter(self, cfg, app):
        animated = self.factory_pool.get()
        if cfg.getfloat('WINDOW', 'wait_picture_delay') == 0:
            # Do it here to avoid a transient display of the picture
            self._reset_vars(app)
        elif animated:
            app.previous_animated = itertools.cycle(animated)

        # Reset timeout in case of settings changed
        self.picture_destroy_timer.timeout = max(0, cfg.getfloat('WINDOW', 'wait_picture_delay'))
        self.picture_destroy_timer.start()

    @pibooth.hookimpl
    def state_wait_do(self, cfg, app):
        if cfg.getfloat('WINDOW', 'wait_picture_delay') > 0 and self.picture_destroy_timer.is_timeout()\
                and app.previous_picture_file:
            self._reset_vars(app)

    @pibooth.hookimpl
    def state_processing_enter(self, app):
        self.second_previous_picture = app.previous_picture
        self._reset_vars(app)
        app._pending_strip_design = False
        app._finalize_build_done = False

    def _build_and_save_final(self, cfg, app, captures, idx, win=None):
        LOGGER.info("Creating the final picture")
        from pibooth.view.strip_stickers import composite_strip_stickers

        custom_path = getattr(app, '_strip_custom_frame_path', None)
        slots = getattr(app, '_strip_custom_frame_slots', None)
        app._strip_custom_frame_path = None
        app._strip_custom_frame_slots = None

        if custom_path and osp.isfile(custom_path):
            pic = composite_captures_on_frame_slots(custom_path, captures, cfg, slots=slots)
            tw, th = print_pixel_size_from_frame(cfg, custom_path)
            pic = ImageOps.fit(pic.convert('RGB'), (tw, th), method=Image.Resampling.LANCZOS)
        else:
            default_factory = get_picture_factory_for_cfg(cfg, captures)
            factory = self._pm.hook.pibooth_setup_picture_factory(cfg=cfg,
                                                                  opt_index=idx,
                                                                  factory=default_factory)
            pic = factory.build()
            pic = apply_frame_if_configured(cfg, idx, pic)

        payload = getattr(app, '_strip_sticker_payload', None)
        if payload:
            pic = composite_strip_stickers(pic, payload)
            app._strip_sticker_payload = None

        pic = _rgb_for_disk_print(pic)
        wpx, hpx = pic.size
        LOGGER.info(
            "Final JPEG pixel size %sx%s (width×height); driver should not rely on EXIF rotation",
            wpx, hpx,
        )
        app.previous_picture = pic

        cust_sub = cfg.get('GENERAL', 'customer_image_subfolder').strip()
        for savedir in cfg.gettuple('GENERAL', 'directory', 'path'):
            app.previous_picture_file = osp.join(savedir, app.picture_filename)
            dirname = osp.dirname(osp.abspath(app.previous_picture_file))
            if not osp.isdir(dirname):
                os.makedirs(dirname)
            LOGGER.info("Save image '%s'", app.previous_picture_file)
            out_dpi = output_dpi_from_cfg(cfg)
            pic.save(app.previous_picture_file, dpi=(out_dpi, out_dpi))
            if cust_sub:
                cust_dir = osp.join(savedir, cust_sub)
                os.makedirs(cust_dir, exist_ok=True)
                cust_path = osp.join(cust_dir, app.picture_filename)
                pic.save(cust_path, dpi=(out_dpi, out_dpi))
                LOGGER.info("Customer copy '%s'", cust_path)

        if cfg.getboolean('WINDOW', 'animate') and app.capture_nbr > 1:
            LOGGER.info("Asyncronously generate pictures for animation")
            for capture in captures:
                default_factory = get_picture_factory_for_cfg(
                    cfg, (capture,), force_pil=True, dpi=200)
                factory = self._pm.hook.pibooth_setup_picture_factory(cfg=cfg,
                                                                      opt_index=idx,
                                                                      factory=default_factory)
                factory.set_margin(factory._margin // 3)  # 1/3 since DPI is divided by 3
                self.factory_pool.add(factory)

        if win is not None:
            present_final_picture(win, app.previous_picture, for_print=True)

    @pibooth.hookimpl
    def state_processing_do(self, cfg, app, win, events):
        idx = app.capture_choices.index(app.capture_nbr)
        self.texts_vars['date'] = datetime.strptime(app.capture_date, "%Y-%m-%d-%H-%M-%S")
        self.texts_vars['count'] = app.count

        LOGGER.info("Saving raw captures")
        captures = app.camera.get_captures()

        for savedir in cfg.gettuple('GENERAL', 'directory', 'path'):
            rawdir = osp.join(savedir, "raw", app.capture_date)
            os.makedirs(rawdir, exist_ok=True)

            for capture in captures:
                count = captures.index(capture)
                capture.save(osp.join(rawdir, "pibooth{:03}.jpg".format(count)))

        self._pm.hook.pibooth_before_final_picture(cfg=cfg, app=app, captures=captures, win=win)

        if cfg.getboolean('GENERAL', 'interactive_strip_design'):
            app._strip_design_captures = captures
            app._strip_design_idx = idx
            app._pending_strip_design = True
            return

        app._pending_strip_design = False
        self._build_and_save_final(cfg, app, captures, idx, win=win)

    @pibooth.hookimpl
    def state_processing_validate(self, cfg, app, win, events):
        if getattr(app, '_pending_strip_design', False):
            return 'strip_design'
        return None

    @pibooth.hookimpl
    def state_processing_exit(self, app):
        if getattr(app, '_pending_strip_design', False):
            return
        app.count.taken += 1

    @pibooth.hookimpl
    def state_strip_design_enter(self, cfg, app, win):
        from pibooth.view.strip_design import StripDesignSession
        app._strip_ui = StripDesignSession(win, cfg, app, self._pm)

    @pibooth.hookimpl
    def state_strip_design_do(self, cfg, app, win, events):
        ui = getattr(app, '_strip_ui', None)
        if ui:
            ui.handle(events)
            ui.draw()

    @pibooth.hookimpl
    def state_strip_design_validate(self, cfg, app, win, events):
        ui = getattr(app, '_strip_ui', None)
        if ui and getattr(ui, 'retake', False):
            # Retake loop: go back to live preview and wait for explicit OK
            # before countdown/capture starts again.
            if cfg.getboolean('WINDOW', 'preview_confirm_on_ok'):
                app._await_ok_before_countdown = True
                app._await_ok_ignore_once = True
            return 'preview'
        if ui and ui.done:
            return 'finalize_picture'
        return None

    @pibooth.hookimpl
    def state_strip_design_exit(self, cfg, app, win):
        if getattr(app, '_strip_retake_requested', False):
            app._strip_design_captures = None
        app._strip_ui = None
        from pibooth.view.display_keepalive import ensure_config_fullscreen
        ensure_config_fullscreen(cfg, win)

    @pibooth.hookimpl
    def state_finalize_picture_enter(self, app):
        app._pending_strip_design = False
        app._finalize_build_done = False

    @pibooth.hookimpl
    def state_finalize_picture_do(self, cfg, app, win, events):
        if getattr(app, '_finalize_build_done', False):
            return
        captures = getattr(app, '_strip_design_captures', None)
        idx = getattr(app, '_strip_design_idx', 0)
        if captures is None:
            app._finalize_build_done = True
            return
        self._build_and_save_final(cfg, app, captures, idx, win=win)
        app._finalize_build_done = True
        app._strip_design_captures = None

    @pibooth.hookimpl
    def state_finalize_picture_exit(self, app):
        app.count.taken += 1

    @pibooth.hookimpl
    def state_print_do(self, cfg, app, win, events):
        if app.find_capture_event(events):

            LOGGER.info("Moving the picture in the forget folder")
            for savedir in cfg.gettuple('GENERAL', 'directory', 'path'):
                forgetdir = osp.join(savedir, "forget")
                if not osp.isdir(forgetdir):
                    os.makedirs(forgetdir)
                os.rename(osp.join(savedir, app.picture_filename), osp.join(forgetdir, app.picture_filename))

            self._reset_vars(app)
            app.count.forgotten += 1
            app.previous_picture = self.second_previous_picture

            # Deactivate the print function for the backuped picture
            # as we don't known how many times it has already been printed
            app.count.remaining_duplicates = 0
