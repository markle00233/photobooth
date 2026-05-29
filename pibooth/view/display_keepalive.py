# -*- coding: utf-8 -*-
"""Keep the booth window visible when the Windows print dialog opens (no mode switch)."""

import sys
import time
import contextlib

import pygame

KEEP_PICTURE_STATES = frozenset(('processing', 'finalize_picture', 'print', 'finish'))
PRINT_UI_GUARD_SECONDS = 45.0
HWND_RESTORE_INTERVAL = 1.5


def _pygame_hwnd():
    try:
        info = pygame.display.get_wm_info()
        return info.get('window') or info.get('hwnd')
    except (pygame.error, AttributeError, TypeError):
        return None


def ensure_window_visible(win=None, repaint=True):
    """Keep booth window on screen (Win32 restore + optional pygame repaint)."""
    restore_hwnd_only()
    if repaint and win is not None:
        flush_window(win)


def restore_hwnd_only():
    if sys.platform != 'win32':
        return
    hwnd = _pygame_hwnd()
    if not hwnd:
        return
    import ctypes
    user32 = ctypes.windll.user32
    SW_SHOWNOACTIVATE = 4
    SW_SHOW = 5
    HWND_NOTOPMOST = -2
    flags = 0x0001 | 0x0002 | 0x0010 | 0x0040
    if user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, SW_SHOWNOACTIVATE)
    if not user32.IsWindowVisible(hwnd):
        user32.ShowWindow(hwnd, SW_SHOW)
    user32.SetWindowPos(hwnd, HWND_NOTOPMOST, 0, 0, 0, 0, flags)


def ensure_config_fullscreen(cfg, win):
    """Restore kiosk fullscreen if config says so (e.g. after strip-design OK)."""
    if win is None or cfg is None:
        return
    size = cfg.gettyped('WINDOW', 'size')
    if isinstance(size, str) and size.lower() == 'fullscreen' and not win.is_fullscreen:
        win.toggle_fullscreen()


def maybe_restore_during_print(app):
    if app is None or not window_visible_guard_active(app):
        return False
    now = time.time()
    last = getattr(app, '_last_hwnd_restore', 0.0)
    if now - last < HWND_RESTORE_INTERVAL:
        return False
    app._last_hwnd_restore = now
    restore_hwnd_only()
    return True


def arm_window_visible_guard(app, seconds=PRINT_UI_GUARD_SECONDS):
    if app is not None:
        app._window_visible_guard_until = time.time() + float(seconds)
        app._last_hwnd_restore = 0.0


def window_visible_guard_active(app):
    return app is not None and time.time() < getattr(app, '_window_visible_guard_until', 0.0)


def flush_window(win):
    if win is None:
        return
    pygame.event.pump()
    win.update()
    pygame.display.update()


def present_final_picture(win, pil_image, for_print=True):
    if win is None or pil_image is None:
        return
    if for_print:
        win.show_print(pil_image)
    else:
        win.show_finished(pil_image)
    flush_window(win)


@contextlib.contextmanager
def print_dialog_safe(win, app=None, cfg=None):
    """Show print preview, open Windows print UI — do not change fullscreen/borderless."""
    try:
        if cfg is not None:
            ensure_config_fullscreen(cfg, win)
        if win is not None and app is not None and app.previous_picture is not None:
            present_final_picture(win, app.previous_picture, for_print=True)
        restore_hwnd_only()
        yield
    finally:
        if app is not None:
            arm_window_visible_guard(app)
        restore_hwnd_only()
