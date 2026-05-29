# -*- coding: utf-8 -*-

import sys

import pibooth
from pibooth.utils import LOGGER
from pibooth.view.display_keepalive import (
    flush_window,
    present_final_picture,
    print_dialog_safe,
    restore_hwnd_only,
)


class PrinterPlugin(object):

    """Plugin to manage the printer.
    """

    name = 'pibooth-core:printer'

    def __init__(self, plugin_manager):
        self._pm = plugin_manager

    def _after_print_count(self, app):
        app.count.printed += 1
        app.count.remaining_duplicates -= 1

    def print_picture(self, cfg, app, win=None):
        LOGGER.info("Send final picture to printer")
        copies = cfg.getint('PRINTER', 'pictures_per_page')
        path = app.previous_picture_file
        use_dialog = cfg.getboolean('PRINTER', 'windows_print_use_shell')

        def _done():
            self._after_print_count(app)
            if win is not None and app.previous_picture is not None:
                present_final_picture(win, app.previous_picture, for_print=True)
                flush_window(win)

        def _print_ui_opened():
            restore_hwnd_only()

        if sys.platform == 'win32' and app.printer._backend == 'windows':
            with print_dialog_safe(win, app=app, cfg=cfg):
                app.printer.print_file_async(
                    path, copies=copies, on_done=_done,
                    on_print_ui=_print_ui_opened if use_dialog else None)
            if use_dialog:
                LOGGER.info(
                    "Print confirm window opened — pibooth stays fullscreen behind it")
        else:
            with print_dialog_safe(win, app=app, cfg=cfg):
                app.printer.print_file(path, copies=copies)
            self._after_print_count(app)
            if win is not None and app.previous_picture is not None:
                present_final_picture(win, app.previous_picture, for_print=True)
                flush_window(win)

    @pibooth.hookimpl
    def pibooth_startup(self, cfg, app):
        if sys.platform == 'win32':
            if cfg.getboolean('PRINTER', 'windows_print_use_shell'):
                LOGGER.info(
                    "[PRINTER] Print confirm dialog ON — queue: %s (booth window stays visible)",
                    cfg.get('PRINTER', 'printer_name'))
            else:
                LOGGER.info("[PRINTER] Direct print (no dialog) — queue: %s",
                            cfg.get('PRINTER', 'printer_name'))

    @pibooth.hookimpl
    def pibooth_cleanup(self, app):
        app.printer.quit()

    @pibooth.hookimpl
    def state_failsafe_enter(self, cfg, app):
        """Reset variables set in this plugin.
        """
        app.count.remaining_duplicates = cfg.getint('PRINTER', 'max_duplicates')

    @pibooth.hookimpl
    def state_wait_do(self, cfg, app, win, events):
        if app.find_print_event(events) and app.previous_picture_file and app.printer.is_installed():

            if app.count.remaining_duplicates <= 0:
                LOGGER.warning("Too many duplicates sent to the printer (%s max)",
                               cfg.getint('PRINTER', 'max_duplicates'))
                return

            elif not app.printer.is_ready():
                LOGGER.warning("Maximum number of printed pages reached (%s/%s max)", app.count.printed,
                               cfg.getint('PRINTER', 'max_pages'))
                return

            self.print_picture(cfg, app, win=win)

    @pibooth.hookimpl
    def state_processing_enter(self, cfg, app):
        app.count.remaining_duplicates = cfg.getint('PRINTER', 'max_duplicates')

    @pibooth.hookimpl
    def state_processing_do(self, cfg, app, win, events):
        if getattr(app, '_pending_strip_design', False):
            return
        if app.previous_picture_file and app.printer.is_ready():
            number = cfg.gettyped('PRINTER', 'auto_print')
            if number == 'max':
                number = cfg.getint('PRINTER', 'max_duplicates')
            for i in range(number):
                if app.count.remaining_duplicates > 0:
                    self.print_picture(cfg, app, win=win)

    @pibooth.hookimpl
    def state_finalize_picture_do(self, cfg, app, win, events):
        if app.previous_picture_file and app.printer.is_ready():
            number = cfg.gettyped('PRINTER', 'auto_print')
            if number == 'max':
                number = cfg.getint('PRINTER', 'max_duplicates')
            for i in range(number):
                if app.count.remaining_duplicates > 0:
                    self.print_picture(cfg, app, win=win)

    @pibooth.hookimpl
    def state_print_do(self, cfg, app, win, events):
        if app.find_print_event(events) and app.previous_picture_file:
            self.print_picture(cfg, app, win=win)
