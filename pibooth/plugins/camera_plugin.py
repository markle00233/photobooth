# -*- coding: utf-8 -*-

import time
import pygame
import pibooth
from pibooth import camera, fonts
from pibooth.utils import LOGGER, PoolingTimer


class CameraPlugin(object):

    """Plugin to manage the camera captures.
    """

    name = 'pibooth-core:camera'

    def __init__(self, plugin_manager):
        self._pm = plugin_manager
        self.count = 0

    @staticmethod
    def _uses_between_capture_delay(cfg, app):
        delay = cfg.getint('WINDOW', 'between_capture_delay')
        return delay > 0 and app.capture_nbr in (3, 4)

    def _draw_ok_button(self, app, win):
        """Draw OK and Back on top of current preview."""
        from pibooth.view.ui_controls import draw_back_button

        rect = win.surface.get_rect()
        app._back_button_rect = draw_back_button(win.surface, win.text_color)

        btn_w = max(140, int(rect.width * 0.2))
        btn_h = max(56, int(rect.height * 0.08))
        btn = pygame.Rect(0, 0, btn_w, btn_h)
        btn.centerx = rect.centerx
        btn.bottom = rect.bottom - max(24, int(rect.height * 0.04))

        overlay = pygame.Surface((btn.width, btn.height), pygame.SRCALPHA)
        overlay.fill((0, 0, 0, 120))
        win.surface.blit(overlay, btn.topleft)
        pygame.draw.rect(win.surface, win.text_color, btn, 2, border_radius=12)

        font = pygame.font.Font(fonts.CURRENT, max(24, int(rect.height * 0.05)))
        label = font.render("OK", True, win.text_color)
        win.surface.blit(label, label.get_rect(center=btn.center))
        app._preview_ok_rect = btn.copy()
        pygame.display.update(rect)

    def _update_between_capture_overlay(self, app):
        """Show remaining seconds on the live preview during inter-shot wait."""
        timer = getattr(app, '_between_capture_timer', None)
        if timer is None:
            return
        remaining = max(1, int(timer.remaining() + 1))
        if getattr(app, '_between_capture_overlay_n', None) == remaining:
            return
        app._between_capture_overlay_n = remaining
        cam = app.camera
        if hasattr(cam, '_show_overlay'):
            cam._show_overlay(str(remaining), 80)

    def _refresh_preview_frame(self, app):
        """Keep preview live while waiting for OK (non-blocking)."""
        cam = app.camera
        # OpenCV / gPhoto camera implementations expose _get_preview_image()
        if getattr(cam, '_window', None) is not None and hasattr(cam, '_get_preview_image'):
            updated_rect = cam._window.show_image(cam._get_preview_image())
            pygame.event.pump()
            if updated_rect:
                pygame.display.update(updated_rect)
            return
        # RPi preview is handled by camera driver once started
        pygame.event.pump()

    @pibooth.hookimpl(hookwrapper=True)
    def pibooth_setup_camera(self, cfg):
        outcome = yield  # all corresponding hookimpls are invoked here
        cam = outcome.get_result()

        if not cam:
            LOGGER.debug("Fallback to pibooth default camera management system")
            idx = cfg.gettyped('CAMERA', 'opencv_index')
            opencv_index = idx if isinstance(idx, int) and idx >= 0 else None
            cam = camera.find_camera(opencv_index=opencv_index)

        cam.initialize(cfg.gettuple('CAMERA', 'iso', (int, str), 2),
                       cfg.gettyped('CAMERA', 'resolution'),
                       cfg.gettuple('CAMERA', 'rotation', int, 2),
                       cfg.getboolean('CAMERA', 'flip'),
                       cfg.getboolean('CAMERA', 'delete_internal_memory'))
        outcome.force_result(cam)

    @pibooth.hookimpl
    def pibooth_cleanup(self, app):
        app.camera.quit()

    @pibooth.hookimpl
    def state_failsafe_enter(self, app):
        """Reset variables set in this plugin.
        """
        app.capture_date = None
        app.capture_nbr = None
        app.camera.drop_captures()  # Flush previous captures

    @pibooth.hookimpl
    def state_wait_enter(self, app):
        app.capture_date = None
        app._await_ok_before_countdown = False
        app._await_ok_ignore_once = False
        app._await_between_captures = False
        app._between_capture_timer = None
        app._between_capture_overlay_n = None
        app._skip_countdown_once = False
        app._preview_ok_rect = None
        app._nav_back = None
        app._back_button_rect = None
        if len(app.capture_choices) > 1:
            app.capture_nbr = None
        else:
            app.capture_nbr = app.capture_choices[0]

    @pibooth.hookimpl
    def state_choose_do(self, cfg, app, win, events):
        from pibooth.view.ui_controls import draw_back_button

        app._back_button_rect = draw_back_button(win.surface, win.text_color)
        if app.find_back_event(events):
            app._nav_back = 'wait'
            app.capture_nbr = None
            return
        event = app.find_choice_event(events)
        if event is not None:
            idx = getattr(event, 'choice_index', 0)
            idx = max(0, min(idx, len(app.capture_choices) - 1))
            app.capture_nbr = app.capture_choices[idx]
            app._await_ok_before_countdown = cfg.getboolean('WINDOW', 'preview_confirm_on_ok')
            app._await_ok_ignore_once = app._await_ok_before_countdown

    @pibooth.hookimpl
    def state_preview_enter(self, cfg, app, win):
        LOGGER.info("Show preview before next capture")
        if not app.capture_date:
            app.capture_date = time.strftime("%Y-%m-%d-%H-%M-%S")
        app.camera.preview(win)
        # First shot of a (re)started sequence: optionally wait for explicit OK.
        if cfg.getboolean('WINDOW', 'preview_confirm_on_ok') and self.count == 0 \
                and not getattr(app, '_await_ok_before_countdown', False):
            app._await_ok_before_countdown = True
            app._await_ok_ignore_once = True

        if self._uses_between_capture_delay(cfg, app) and self.count > 0:
            app._await_between_captures = True
            app._between_capture_overlay_n = None
            app._between_capture_timer = PoolingTimer(cfg.getint('WINDOW', 'between_capture_delay'))
        else:
            app._await_between_captures = False
            app._between_capture_timer = None

        if getattr(app, '_await_between_captures', False):
            LOGGER.info("Waiting %ss before next capture (OK to skip)",
                        cfg.getint('WINDOW', 'between_capture_delay'))
            self._draw_ok_button(app, win)
        elif getattr(app, '_await_ok_before_countdown', False):
            LOGGER.info("Waiting for OK before countdown")
            self._draw_ok_button(app, win)
        else:
            app._preview_ok_rect = None

    @pibooth.hookimpl
    def state_preview_do(self, cfg, app, win, events):
        if getattr(app, '_await_between_captures', False):
            self._refresh_preview_frame(app)
            self._update_between_capture_overlay(app)
            self._draw_ok_button(app, win)
            if app.find_back_event(events):
                from pibooth.view.ui_controls import clear_between_capture_wait
                clear_between_capture_wait(app)
                app._nav_back = 'choose'
                app.capture_nbr = None
            return
        if getattr(app, '_await_ok_before_countdown', False):
            self._refresh_preview_frame(app)
            self._draw_ok_button(app, win)
            if app.find_back_event(events):
                app._nav_back = 'choose'
                app.capture_nbr = None
            return
        if getattr(app, '_skip_countdown_once', False):
            app._skip_countdown_once = False
            if hasattr(app.camera, '_hide_overlay'):
                app.camera._hide_overlay()
            pygame.event.pump()
            return
        pygame.event.pump()  # Before blocking actions
        if cfg.getboolean('WINDOW', 'preview_countdown'):
            app.camera.preview_countdown(cfg.getint('WINDOW', 'preview_delay'))
        else:
            app.camera.preview_wait(cfg.getint('WINDOW', 'preview_delay'))

    @pibooth.hookimpl
    def state_preview_exit(self, cfg, app):
        if cfg.getboolean('WINDOW', 'preview_stop_on_capture'):
            app.camera.stop_preview()

    @pibooth.hookimpl
    def state_capture_do(self, cfg, app, win):
        effects = cfg.gettyped('PICTURE', 'captures_effects')
        if not isinstance(effects, (list, tuple)):
            # Same effect for all captures
            effect = effects
        elif len(effects) >= app.capture_nbr:
            # Take the effect corresponding to the current capture
            effect = effects[self.count]
        else:
            # Not possible
            raise ValueError("Not enough effects defined for {} captures {}".format(
                app.capture_nbr, effects))

        LOGGER.info("Take a capture")
        if cfg.getboolean('WINDOW', 'flash'):
            with win.flash(2):  # Manage the window here, have no choice
                app.camera.capture(effect)
        else:
            app.camera.capture(effect)

        self.count += 1

    @pibooth.hookimpl
    def state_capture_exit(self, cfg, app):
        if not cfg.getboolean('WINDOW', 'preview_stop_on_capture'):
            app.camera.stop_preview()

    @pibooth.hookimpl
    def state_processing_enter(self, app):
        self.count = 0

    @pibooth.hookimpl
    def state_strip_design_exit(self, cfg, app):
        # When user clicks "retake", next preview must wait for explicit OK
        # before starting countdown/capture again.
        if getattr(app, '_strip_retake_requested', False) and cfg.getboolean('WINDOW', 'preview_confirm_on_ok'):
            app._await_ok_before_countdown = True
            app._await_ok_ignore_once = True
