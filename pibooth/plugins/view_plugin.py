# -*- coding: utf-8 -*-

import pygame
import pibooth
from pibooth.utils import LOGGER, get_crash_message, PoolingTimer, get_event_pos


class ViewPlugin(object):

    """Plugin to manage the pibooth window dans transitions.
    """

    name = 'pibooth-core:view'

    def __init__(self, plugin_manager):
        self._pm = plugin_manager
        self.count = 0
        self.forgotten = False
        # Seconds to display the failed message
        self.failed_view_timer = PoolingTimer(2)
        # Seconds between each animated frame
        self.animated_frame_timer = PoolingTimer(0)
        # Seconds before going back to the start
        self.choose_timer = PoolingTimer(30)
        # Seconds to display the selected layout
        self.layout_timer = PoolingTimer(4)
        # Seconds to display the selected layout
        self.print_view_timer = PoolingTimer(0)
        # Seconds to display the selected layout
        self.finish_timer = PoolingTimer(1)

    @pibooth.hookimpl
    def state_failsafe_enter(self, win):
        win.show_oops()
        self.failed_view_timer.start()
        LOGGER.error(get_crash_message())

    @pibooth.hookimpl
    def state_failsafe_validate(self):
        if self.failed_view_timer.is_timeout():
            return 'wait'

    @pibooth.hookimpl
    def state_wait_enter(self, cfg, app, win):
        app._window_visible_guard_until = 0
        self.forgotten = False
        if app.previous_animated:
            previous_picture = next(app.previous_animated)
            # Reset timeout in case of settings changed
            self.animated_frame_timer.timeout = cfg.getfloat('WINDOW', 'animate_delay')
            self.animated_frame_timer.start()
        else:
            previous_picture = app.previous_picture

        win.show_intro(previous_picture, app.printer.is_ready()
                       and app.count.remaining_duplicates > 0)
        if app.printer.is_installed():
            win.set_print_number(len(app.printer.get_all_tasks()), not app.printer.is_ready())

    @pibooth.hookimpl
    def state_wait_do(self, app, win, events):
        if app.previous_animated and self.animated_frame_timer.is_timeout():
            previous_picture = next(app.previous_animated)
            win.show_intro(previous_picture, app.printer.is_ready()
                           and app.count.remaining_duplicates > 0)
            self.animated_frame_timer.start()
        else:
            previous_picture = app.previous_picture

        event = app.find_print_status_event(events)
        if event and app.printer.is_installed():
            tasks = app.printer.get_all_tasks()
            win.set_print_number(len(tasks), not app.printer.is_ready())

        if app.find_print_event(events) or (win.get_image() and not previous_picture):
            win.show_intro(previous_picture, app.printer.is_ready()
                           and app.count.remaining_duplicates > 0)

    @pibooth.hookimpl
    def state_wait_validate(self, cfg, app, events):
        if app.find_capture_event(events):
            if len(app.capture_choices) > 1:
                return 'choose'
            if cfg.getfloat('WINDOW', 'chosen_delay') > 0:
                return 'chosen'
            return 'preview'

    @pibooth.hookimpl
    def state_wait_exit(self, win):
        self.count = 0
        win.show_image(None)  # Clear currently displayed image

    @pibooth.hookimpl
    def state_choose_enter(self, app, win):
        LOGGER.info("Show picture choice (nothing selected)")
        win.set_print_number(0, False)  # Hide printer status
        win.show_choice(app.capture_choices)
        self.choose_timer.start()

    @pibooth.hookimpl
    def state_choose_validate(self, cfg, app):
        if getattr(app, '_nav_back', None) == 'wait':
            app._nav_back = None
            return 'wait'
        if app.capture_nbr:
            if cfg.getfloat('WINDOW', 'chosen_delay') > 0:
                return 'chosen'
            else:
                return 'preview'
        elif self.choose_timer.is_timeout():
            return 'wait'

    @pibooth.hookimpl
    def state_chosen_enter(self, cfg, app, win):
        LOGGER.info("Show picture choice (%s captures selected)", app.capture_nbr)
        win.show_choice(app.capture_choices, selected=app.capture_nbr)

        # Reset timeout in case of settings changed
        self.layout_timer.timeout = cfg.getfloat('WINDOW', 'chosen_delay')
        self.layout_timer.start()

    @pibooth.hookimpl
    def state_chosen_do(self, cfg, app, win, events):
        from pibooth.view.ui_controls import draw_back_button

        app._back_button_rect = draw_back_button(win.surface, win.text_color)
        if app.find_back_event(events):
            app._nav_back = 'choose'
            app.capture_nbr = None

    @pibooth.hookimpl
    def state_chosen_validate(self, cfg, app, win, events):
        if getattr(app, '_nav_back', None) == 'choose':
            app._nav_back = None
            self.layout_timer.start()
            return 'choose'
        if self.layout_timer.is_timeout():
            return 'preview'

    @pibooth.hookimpl
    def state_preview_enter(self, app, win):
        self.count += 1
        win.set_capture_number(self.count, app.capture_nbr)

    @pibooth.hookimpl
    def state_preview_validate(self, app, events):
        if getattr(app, '_nav_back', None) == 'choose':
            app._nav_back = None
            app._await_ok_before_countdown = False
            app._await_between_captures = False
            app._between_capture_timer = None
            app._preview_ok_rect = None
            app.capture_nbr = None
            self.count = 0
            try:
                app.camera.drop_captures()
            except Exception:
                LOGGER.debug('drop_captures on preview back', exc_info=True)
            if len(app.capture_choices) > 1:
                return 'choose'
            return 'wait'
        if getattr(app, '_await_between_captures', False):
            from pibooth.view.ui_controls import clear_between_capture_wait

            timer = getattr(app, '_between_capture_timer', None)
            if timer is not None and timer.is_timeout():
                clear_between_capture_wait(app)
                app._skip_countdown_once = False
                return None
            for event in events:
                if (event.type == pygame.MOUSEBUTTONUP and event.button in (1, 2, 3)) or event.type == pygame.FINGERUP:
                    ok_rect = getattr(app, '_preview_ok_rect', None)
                    if ok_rect is None:
                        continue
                    pos = get_event_pos(app._window.display_size, event)
                    if not ok_rect.collidepoint(pos):
                        continue
                    clear_between_capture_wait(app, skip_countdown=True)
                    return None
                if event.type == pygame.KEYDOWN and event.key == pygame.K_p:
                    clear_between_capture_wait(app, skip_countdown=True)
                    return None
                if event.type == pygame.USEREVENT + 1 and getattr(event, 'capture', False):
                    clear_between_capture_wait(app, skip_countdown=True)
                    return None
            if app.find_capture_event(events):
                return None
            return None
        if getattr(app, '_await_ok_before_countdown', False):
            if getattr(app, '_await_ok_ignore_once', False):
                app._await_ok_ignore_once = False
                return None
            for event in events:
                if (event.type == pygame.MOUSEBUTTONUP and event.button in (1, 2, 3)) or event.type == pygame.FINGERUP:
                    ok_rect = getattr(app, '_preview_ok_rect', None)
                    if ok_rect is None:
                        continue
                    pos = get_event_pos(app._window.display_size, event)
                    if not ok_rect.collidepoint(pos):
                        continue
                    app._await_ok_before_countdown = False
                    app._preview_ok_rect = None
                    return None
                if event.type == pygame.KEYDOWN and event.key == pygame.K_p:
                    app._await_ok_before_countdown = False
                    app._preview_ok_rect = None
                    return None
                if event.type == pygame.USEREVENT + 1 and getattr(event, 'capture', False):
                    app._await_ok_before_countdown = False
                    app._preview_ok_rect = None
                    return None
            if app.find_capture_event(events):
                # Ignore generic left-side clicks while waiting for explicit OK button.
                return None
            return None
        return 'capture'

    @pibooth.hookimpl
    def state_capture_do(self, app, win):
        win.set_capture_number(self.count, app.capture_nbr)

    @pibooth.hookimpl
    def state_capture_validate(self, app):
        if self.count >= app.capture_nbr:
            return 'processing'
        return 'preview'

    @pibooth.hookimpl
    def state_strip_design_exit(self, app):
        if getattr(app, '_strip_retake_requested', False):
            self.count = 0
            app.capture_date = None
            try:
                app.camera.drop_captures()
            except Exception:
                LOGGER.debug('drop_captures after strip retake', exc_info=True)
            app._strip_retake_requested = False

    @pibooth.hookimpl
    def state_processing_enter(self, win):
        win.show_work_in_progress()

    def _next_after_result(self, cfg, app):
        """Show the print preview screen while the final JPEG exists."""
        if app.previous_picture is not None and cfg.getfloat('PRINTER', 'printer_delay') > 0:
            return 'print'
        return 'finish'

    @pibooth.hookimpl
    def state_processing_validate(self, cfg, app):
        return self._next_after_result(cfg, app)

    @pibooth.hookimpl
    def state_finalize_picture_enter(self, win):
        win.show_work_in_progress()

    @pibooth.hookimpl
    def state_finalize_picture_validate(self, cfg, app):
        return self._next_after_result(cfg, app)

    @pibooth.hookimpl
    def state_print_enter(self, cfg, app, win):
        from pibooth.view.display_keepalive import ensure_config_fullscreen

        ensure_config_fullscreen(cfg, win)
        if cfg.getboolean('PRINTER', 'windows_print_use_shell'):
            LOGGER.info(
                "Print screen: dialog opens automatically (auto_print) or tap RIGHT side / Ctrl+E to print")
        else:
            LOGGER.info("Display the final picture (tap RIGHT side to print)")
        if app.previous_picture is not None:
            win.show_print(app.previous_picture)
            win.flush_display()
        if app.printer.is_installed():
            win.set_print_number(len(app.printer.get_all_tasks()), not app.printer.is_ready())

        # Reset timeout in case of settings changed
        self.print_view_timer.timeout = cfg.getfloat('PRINTER', 'printer_delay')
        self.print_view_timer.start()

    @pibooth.hookimpl
    def state_print_do(self, cfg, app, win, events):
        if app.previous_picture is not None:
            win.update()

    @pibooth.hookimpl
    def state_print_validate(self, app, win, events):
        printed = app.find_print_event(events)
        self.forgotten = app.find_capture_event(events)
        if self.print_view_timer.is_timeout() or printed or self.forgotten:
            if printed:
                win.set_print_number(len(app.printer.get_all_tasks()), not app.printer.is_ready())
            return 'finish'

    @pibooth.hookimpl
    def state_finish_enter(self, cfg, app, win):
        timeout = cfg.getfloat('WINDOW', 'finish_picture_delay')
        if app.previous_picture is not None and not self.forgotten:
            if timeout <= 0:
                timeout = max(8.0, cfg.getfloat('PRINTER', 'printer_delay'))
            win.show_finished(app.previous_picture)
            win.flush_display()
        else:
            win.show_finished()
            if timeout <= 0:
                timeout = 1.0

        # Reset timeout in case of settings changed
        self.finish_timer.timeout = timeout
        self.finish_timer.start()

    @pibooth.hookimpl
    def state_finish_do(self, cfg, app, win, events):
        if app.previous_picture is not None:
            win.update()

    @pibooth.hookimpl
    def state_finish_validate(self):
        if self.finish_timer.is_timeout():
            return 'wait'
