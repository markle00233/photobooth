# -*- coding: utf-8 -*-

"""Pibooth config menu.
"""

from io import BytesIO

import pygame
import pygame_menu as pgm
from pygame_menu.baseimage import BaseImage
import pygame_vkeyboard as vkb
import pibooth
from pibooth import fonts
from pibooth.utils import LOGGER, get_event_pos
from pibooth.config.parser import DEFAULT


pgm.controls.KEY_BACK = pygame.K_ESCAPE

THEME_WHITE = pgm.themes.Theme(
    background_color=(255, 255, 255),
    scrollbar_thick=14,
    scrollbar_slider_pad=2,
    scrollbar_slider_color=(35, 149, 135),
    selection_color=(29, 120, 107),
    title_background_color=(35, 149, 135),
    title_font=fonts.get_filename("Monoid-Regular"),
    title_font_size=33,
    title_font_color=(255, 255, 255),
    widget_margin=(0, 20),
    widget_font=fonts.get_filename("Monoid-Retina"),
    widget_font_size=30,
    widget_font_color=(0, 0, 0),
)

SUBTHEME1_WHITE = THEME_WHITE.copy()
SUBTHEME1_WHITE.background_color = (255, 255, 255)
SUBTHEME1_WHITE.scrollbar_slider_color = (252, 151, 0)
SUBTHEME1_WHITE.selection_color = (241, 125, 1)
SUBTHEME1_WHITE.title_background_color = (252, 151, 0)
SUBTHEME1_WHITE.widget_alignment = pgm.locals.ALIGN_LEFT
SUBTHEME1_WHITE.widget_margin = (40, 10)
SUBTHEME1_WHITE.widget_font_size = 18

SUBTHEME2_WHITE = SUBTHEME1_WHITE.copy()
SUBTHEME2_WHITE.scrollbar_slider_color = (152, 43, 175)
SUBTHEME2_WHITE.selection_color = (120, 36, 161)
SUBTHEME2_WHITE.title_background_color = (152, 43, 175)
SUBTHEME2_WHITE.widget_alignment = pgm.locals.ALIGN_CENTER
SUBTHEME2_WHITE.widget_margin = (0, 20)

THEME_DARK = THEME_WHITE.copy()
THEME_DARK.background_color = (40, 41, 35)
THEME_DARK.cursor_color = (255, 255, 255)
THEME_DARK.widget_font_color = (255, 255, 255)

SUBTHEME1_DARK = SUBTHEME1_WHITE.copy()
SUBTHEME1_DARK.background_color = (40, 41, 35)
SUBTHEME1_DARK.cursor_color = (255, 255, 255)
SUBTHEME1_DARK.widget_font_color = (255, 255, 255)

SUBTHEME2_DARK = SUBTHEME2_WHITE.copy()
SUBTHEME2_DARK.background_color = (40, 41, 35)
SUBTHEME2_DARK.cursor_color = (255, 255, 255)
SUBTHEME2_DARK.widget_font_color = (255, 255, 255)


def _find(choices, value):
    """Find index for the given value in choices.
    """
    i = 0
    for val in choices:
        if val[0] == value:
            return i
        i += 1
    return 0


def _counters(counters):
    """Return the formatted text for counters.
    """
    long_name = max(counters.names(), key=len)
    pattern = '{:.<' + str(max(len(long_name) + 2, 25)) + '} {: >4}'
    return [pattern.format(name.replace("_", " ").capitalize(), counters[name]) for name in counters]


class PiConfigMenu(object):

    def __init__(self, plugins_manager, configuration, application, window, onclose=None):
        self.app = application
        self.win = window
        self.cfg = configuration
        self.pm = plugins_manager
        self._changed = False
        self._close_callback = onclose
        self._wheel_strip_preview = None

        size = self.win.get_rect().size
        self.size = (min(600, size[0]), min(400, size[1]))
        self._main_menu = pgm.Menu(title="Settings v{}".format(pibooth.__version__),
                                   width=self.size[0],
                                   height=self.size[1],
                                   theme=THEME_DARK,
                                   touchscreen=True,
                                   onclose=self._on_close)
        self._main_menu.disable()
        self._main_menu.add.vertical_margin(20)

        self._keyboard = vkb.VKeyboard(self.win.surface,
                                       self._on_keyboard_event,
                                       vkb.VKeyboardLayout(vkb.VKeyboardLayout.QWERTY),
                                       renderer=vkb.VKeyboardRenderer.DARK,
                                       show_text=True,
                                       joystick_navigation=True)
        self._keyboard.disable()

        for name in DEFAULT:
            submenu = self._build_submenu(name)
            if len(submenu._widgets) > 2:
                self._main_menu.add.button(submenu.get_title(), submenu)
        self._main_menu.add.button('Exit', self._on_exit)
        self._main_menu.add.vertical_margin(20)

    def _build_submenu(self, section):
        """Build sub-menu"""
        length = 0
        for name, option in DEFAULT[section].items():
            if option[2] and length < len(option[2]):
                length = len(option[2])
        pattern = '{:.<' + str(max(length + 2, 25)) + '} '

        menu = pgm.Menu(title=section.capitalize(),
                        width=self.size[0],
                        height=self.size[1],
                        theme=SUBTHEME1_DARK,
                        touchscreen=True)
        menu.add.vertical_margin(20)

        for name, option in DEFAULT[section].items():
            if option[2]:
                title = pattern.format(option[2])
                if section == 'PICTURE' and name == 'wheel_color':
                    rgb = self._rgb_tuple_for_wheel_color(self.cfg)
                    menu.add.color_input(title,
                                         "rgb",
                                         default=rgb,
                                         input_separator=',',
                                         onchange=self._on_wheel_color_changed,
                                         previsualization_width=2,
                                         section=section,
                                         option=name)
                    menu.add.label('Strip preview (approx.)', font_size=14)
                    self._wheel_strip_preview = menu.add.image(
                        self._wheel_preview_baseimage(rgb), scale_smooth=True)
                    continue
                if isinstance(option[3], str):
                    menu.add.text_input(title,
                                        onchange=self._on_text_changed,
                                        default=self.cfg.get(section, name).strip('"'),
                                        # Parameters passed to callback:
                                        section=section,
                                        option=name)
                elif isinstance(option[3], (list, tuple)) and len(option[3]) == 3\
                        and all(isinstance(i, int) for i in option[3]):
                    menu.add.color_input(title,
                                         "rgb",
                                         default=self.cfg.gettyped(section, name),
                                         input_separator=',',
                                         onchange=self._on_color_changed,
                                         previsualization_width=1,
                                         # Parameters passed to callback:
                                         section=section,
                                         option=name)
                else:
                    values = [(v,) for v in option[3]]
                    menu.add.selector(title,
                                      values,
                                      onchange=self._on_selector_changed,
                                      default=_find(values, self.cfg.get(section, name)),
                                      # Parameters passed to callback:
                                      section=section,
                                      option=name)

        if section.lower() == 'general':
            menu.add.vertical_margin(40)
            menu.add.button("View counters",
                            self._build_submenu_counters("Counters"),
                            margin=(self.size[0] // 2 - 100, 0))
            menu.add.vertical_margin(20)
            if self.pm.list_external_plugins():
                menu.add.button("Manage plugins",
                                self._build_submenu_plugins("Plugins"),
                                margin=(self.size[0] // 2 - 105, 0))

        menu.add.vertical_margin(20)
        return menu

    @staticmethod
    def _rgb_tuple_for_wheel_color(cfg):
        """Return one (R,G,B) for ColorInput from [PICTURE] wheel_color or legacy backgrounds."""
        try:
            if cfg.has_option('PICTURE', 'wheel_color'):
                v = cfg.gettyped('PICTURE', 'wheel_color')
            else:
                v = cfg.gettyped('PICTURE', 'backgrounds')
        except Exception:
            return 128, 128, 128
        if isinstance(v, (list, tuple)) and len(v) >= 1:
            first = v[0]
            if isinstance(first, (list, tuple)) and len(first) == 3:
                return tuple(int(x) for x in first[:3])
            if len(v) == 3 and all(isinstance(x, (int, float)) for x in v):
                return tuple(int(x) for x in v[:3])
        return 128, 128, 128

    def _strip_preview_surface(self, rgb):
        """Mini layout: 2x2 placeholders on strip background (like final card)."""
        w = max(120, min(360, self.size[0] - 60))
        h = int(w * 1.35)
        surf = pygame.Surface((w, h))
        surf.fill(rgb)
        grid_h = int(h * 0.55)
        pad = 10
        cell_w = (w - 3 * pad) // 2
        cell_h = (grid_h - 3 * pad) // 2
        for row in range(2):
            for col in range(2):
                x = pad + col * (cell_w + pad)
                y = pad + row * (cell_h + pad)
                pygame.draw.rect(surf, (70, 70, 70), (x, y, cell_w, cell_h), 1)
                shade = (
                    min(255, rgb[0] + 35),
                    min(255, rgb[1] + 35),
                    min(255, rgb[2] + 35),
                )
                pygame.draw.rect(surf, shade, (x + 2, y + 2, cell_w - 4, cell_h - 4))
        footer_y = grid_h + 8
        pygame.draw.line(surf, (80, 80, 80), (pad, footer_y), (w - pad, footer_y), 1)
        try:
            font = pygame.font.SysFont('arial', max(14, w // 18))
            t1 = font.render('footer_text1', True, (20, 20, 20))
            t2 = font.render('footer_text2', True, (40, 40, 40))
            surf.blit(t1, (w // 2 - t1.get_width() // 2, footer_y + 6))
            surf.blit(t2, (w // 2 - t2.get_width() // 2, footer_y + 8 + t1.get_height()))
        except Exception:
            pass
        return surf

    def _wheel_preview_baseimage(self, rgb):
        bio = BytesIO()
        pygame.image.save(self._strip_preview_surface(rgb), bio, 'PNG')
        bio.seek(0)
        return BaseImage(bio)

    def _on_wheel_color_changed(self, value, **kwargs):
        """Persist wheel_color and refresh strip preview image."""
        if not self._main_menu.is_enabled():
            return
        self.cfg.set(kwargs['section'], kwargs['option'], str(value))
        self._changed = True
        if self._wheel_strip_preview is not None:
            self._wheel_strip_preview.set_image(self._wheel_preview_baseimage(tuple(value)))

    def _build_submenu_counters(self, title):
        menu = pgm.Menu(title=title.capitalize(),
                        width=self.size[0],
                        height=self.size[1],
                        theme=SUBTHEME2_DARK,
                        touchscreen=True)
        labels = []
        for text in _counters(self.app.count):
            labels.append(menu.add.label(text))
        menu.add.vertical_margin(40)
        menu.add.button("Reset all", self._on_counters_reset, labels)
        return menu

    def _build_submenu_plugins(self, title):
        menu = pgm.Menu(title=title.capitalize(),
                        width=self.size[0],
                        height=self.size[1],
                        theme=SUBTHEME2_DARK,
                        touchscreen=True)

        plugins = self.pm.list_external_plugins()
        long_name = max([self.pm.get_friendly_name(p) for p in plugins], key=len)
        pattern = '{:.<' + str(max(len(long_name) + 2, 25)) + '}'

        for plugin in plugins:
            enabled = self.pm.is_registered(plugin)
            menu.add.toggle_switch(pattern.format(self.pm.get_friendly_name(plugin)),
                                   enabled,
                                   state_color=((178, 178, 178), SUBTHEME2_DARK.title_background_color),
                                   onchange=self._on_plugin_toggled,
                                   # Parameters passed to callback:
                                   section='GENERAL',
                                   option='plugins_disabled',
                                   plugin=plugin)
        return menu

    def _on_keyboard_event(self, text):
        """Called after each option changed.
        """
        if self._main_menu.is_enabled():  # Menu may have been closed
            selected = self._main_menu.get_current().get_selected_widget()
            if isinstance(selected, pgm.widgets.TextInput):
                if isinstance(selected, pgm.widgets.ColorInput):
                    try:
                        selected.set_value(tuple([int(c) for c in text.split(',')]))
                    except Exception as ex:
                        LOGGER.error("Invalid color value '%s' (%s)", text, ex)
                else:
                    selected.set_value(text)
                selected.change()

    def _on_selector_changed(self, value, **kwargs):
        """Called after each option changed.
        """
        if self._main_menu.is_enabled():  # Menu may have been closed
            self.cfg.set(kwargs['section'], kwargs['option'], str(value[0][0]))
            self._changed = True

    def _on_text_changed(self, value, **kwargs):
        """Called after each text input changed.
        """
        if self._main_menu.is_enabled():  # Menu may have been closed
            self.cfg.set(kwargs['section'], kwargs['option'], '"{}"'.format(str(value)))
            self._changed = True

    def _on_color_changed(self, value, **kwargs):
        """Called after each text input changed.
        """
        if self._main_menu.is_enabled():  # Menu may have been closed
            self.cfg.set(kwargs['section'], kwargs['option'], str(value))
            self._changed = True

    def _on_counters_reset(self, labels):
        """Called when the counters are reset.
        """
        self.app.count.reset()
        for label, text in zip(labels, _counters(self.app.count)):
            label.set_title(text)

    def _on_plugin_toggled(self, activated, **kwargs):
        """Called when a plugin active state is toggled.
        """
        plugin = kwargs['plugin']
        disabled = self.cfg.gettuple(kwargs['section'], kwargs['option'], str)
        if activated and not self.pm.is_registered(plugin):
            self.pm.register(plugin)
            plugin_name = self.pm.get_name(plugin)
            disabled = tuple([name for name in disabled if plugin_name != name])
            self._changed = True

            # Because no hook is called for plugins disabled at pibooth startup, need to
            # ensure that mandatory hooks have been called when enabling a plugin
            if 'pibooth_configure' not in self.pm.get_calls_history(plugin):
                hook = self.pm.subset_hook_caller_for_plugin('pibooth_configure', plugin)
                hook(cfg=self.cfg)
            if 'pibooth_startup' not in self.pm.get_calls_history(plugin):
                hook = self.pm.subset_hook_caller_for_plugin('pibooth_startup', plugin)
                hook(cfg=self.cfg, app=self.app)

        elif not activated and self.pm.is_registered(plugin):
            plugin_name = self.pm.get_name(plugin)
            self.pm.unregister(plugin)
            if plugin_name not in disabled:
                disabled += (plugin_name,)
                self._changed = True

        if not disabled:
            disabled = ''
        self.cfg.set(kwargs['section'], kwargs['option'], str(disabled))

    def _on_close(self):
        """Called when the menu is closed.
        """
        self._main_menu.disable()
        if self._changed:
            self.cfg.save()
            self._changed = False
        if self._close_callback:
            self._close_callback()

    def _on_exit(self):
        """Called when the application is exited by menu.
        """
        self._on_close()
        exit(0)

    def show(self):
        """Show the menu.
        """
        self._main_menu.enable()

    def is_shown(self):
        """Return True if the menu is shown.
        """
        return self._main_menu.is_enabled()

    def create_click_event(self):
        """Create a pygame event to click on the currently selected
        widget on the menu. If the widget is a button, ENTER event
        is created, else LEFT event is created.
        """
        if isinstance(self._main_menu.get_current().get_selected_widget(), pgm.widgets.Button):
            event = pygame.event.Event(pygame.KEYDOWN, key=pgm.controls.KEY_APPLY,
                                       unicode='\r', mod=0, scancode=36,
                                       window=None, test=True)
        else:
            event = pygame.event.Event(pygame.KEYDOWN, key=pgm.controls.KEY_RIGHT,
                                       unicode=u'\uf703', mod=0, scancode=124,
                                       window=None, test=True)
        return event

    def create_next_event(self):
        """Create a pygame event to select the next widget.
        """
        return pygame.event.Event(pygame.KEYDOWN, key=pgm.controls.KEY_MOVE_UP,
                                  unicode=u'\uf701', mod=0, scancode=125,
                                  window=None, test=True)

    def create_back_event(self):
        """Create a pygame event to back to the previous menu.
        """
        return pygame.event.Event(pygame.KEYDOWN, key=pgm.controls.KEY_BACK,
                                  unicode=u'\x1b', mod=0, scancode=53,
                                  window=None, test=True)

    def process(self, events):
        """Process the events related to the menu.
        """
        if not self._keyboard.is_enabled():
            self._main_menu.update(events)
            if self._main_menu.is_enabled():  # Menu may have been closed
                self._main_menu.draw(self.win.surface)
                selected = self._main_menu.get_current().get_selected_widget()
                if isinstance(selected, pgm.widgets.TextInput) and self.cfg.getboolean('GENERAL', 'vkeyboard'):
                    for event in events:
                        if (event.type == pygame.MOUSEBUTTONDOWN or event.type == pygame.FINGERDOWN)\
                                and selected.get_scrollarea().collide(selected, event):
                            self._keyboard.enable()
                            if isinstance(selected, pgm.widgets.ColorInput):
                                self._keyboard.set_text(",".join([str(c) for c in selected.get_value()]))
                            else:
                                self._keyboard.set_text(selected.get_value())
                            return
        else:
            for event in events:
                if (event.type == pygame.MOUSEBUTTONDOWN and event.button in (1, 2, 3)
                        or event.type == pygame.FINGERDOWN)\
                        and not self._keyboard.get_rect().collidepoint(get_event_pos(self.win.display_size, event)):
                    self._keyboard.disable()
                    self._keyboard.draw()
                    return
                elif event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE:
                    self._keyboard.disable()
                    self._keyboard.draw()
                    return

            self._keyboard.update(events)
            self._keyboard.draw(self.win.surface)
