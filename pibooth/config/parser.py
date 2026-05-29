# -*- coding: utf-8 -*-

"""Pibooth configuration.
"""

import io
import ast
import os
import os.path as osp
import itertools
import inspect
from configparser import RawConfigParser
from collections import OrderedDict as odict
from pibooth.utils import LOGGER, open_text_editor
from pibooth import language
from pibooth.pictures import DEFAULT_PAPER_FORMAT_PORTRAIT_INCHES


def values_list_repr(values):
    """Concatenate a list of values to a readable string.
    """
    return "'{}' or '{}'".format("', '".join([str(i) for i in values[:-1]]), values[-1])


DEFAULT = odict((
    ("GENERAL",
        odict((
            ("language",
                ("en",
                 "User interface language: {}".format(values_list_repr(language.get_supported_languages())),
                 "UI language", language.get_supported_languages())),
            ("directory",
                ("~/Pictures/pibooth",
                 "Path to save pictures (list of quoted paths accepted)",
                 None, None)),
            ("autostart",
                (False,
                 "Start pibooth at Raspberry Pi startup",
                 "Auto-start", ['True', 'False'])),
            ("autostart_delay",
                (0,
                 "How long to wait in seconds before start pibooth at Raspberry Pi startup",
                 "Auto-start delay", [str(i) for i in range(0, 121, 5)])),
            ("debug",
                (False,
                 "In debug mode, exceptions are not caught, logs are more verbose, pictures are cleared at startup",
                 "Debug mode", ['True', 'False'])),
            ("plugins",
                ('',
                 "Path to custom plugin(s) not installed with pip (list of quoted paths accepted)",
                 None, None)),
            ("plugins_disabled",
                ('',
                 "Plugin names to be disabled after startup (list of quoted names accepted)",
                 None, None)),
            ("vkeyboard",
                (False,
                 "Enable a virtual keyboard in the settings interface",
                 "Virtual keyboard", ['True', 'False'])),
            ("interactive_strip_design",
                (True,
                 "After captures, show on-screen strip designer (custom frame gallery) before building the JPEG",
                 "Interactive strip design", ['True', 'False'])),
            ("customer_image_subfolder",
                ("customer_image",
                 "If non-empty: also save each final JPEG under <save_dir>/<name>/ (e.g. for manual Print from "
                 "Explorer with your driver settings). Empty string disables.",
                 None, None)),
        ))
     ),
    ("WINDOW",
        odict((
            ("size",
                ('fullscreen',
                 "Window (width, height) e.g. (1080, 1920) for portrait kiosk, or 'fullscreen' to fill the display",
                 'Startup size', ['fullscreen', '(800, 480)', '(1080, 1920)'])),
            ("background",
                ((0, 0, 0),
                 "Background RGB color or image path",
                 None, None)),
            ("font",
                ('Amatic-Bold',
                 "Font name or file path used for app texts",
                 None, None)),
            ("text_color",
                ((255, 255, 255),
                 "Text RGB color",
                 "Text RGB color", (255, 255, 255))),
            ("flash",
                (True,
                 "Blinking background when a capture is taken",
                 "Flash on capture", ['True', 'False'])),
            ("animate",
                (False,
                 "Animate the last taken picture by displaying captures one by one",
                 "Animated picture", ['True', 'False'])),
            ("animate_delay",
                (0.2,
                 "How long is displayed the capture in seconds before switching to the next one",
                 None, None)),
            ("finish_picture_delay",
                (0,
                 "On 'finish' state: how long is displayed the final picture in seconds (0 if never shown)",
                 "Finish picture display time", [str(i) for i in range(0, 121, 5)])),
            ("wait_picture_delay",
                (-1,
                 "On 'wait' state: how long is displayed the final picture in seconds before being hidden (-1 if never hidden)",
                 "Wait picture display time", ['-1'] + [str(i) for i in range(0, 121, 5)])),
            ("chosen_delay",
                (4,
                 "How long is displayed the 'chosen' state:  (0 if never shown)",
                 "Chosen layout display time", [str(i) for i in range(0, 10)])),
            ("arrows",
                ('bottom',
                 "Show arrows to indicate physical buttons: 'bottom', 'top', 'hidden' or 'touchscreen'",
                 "Show button arrows", ['bottom', 'top', 'hidden', 'touchscreen'])),
            ("arrows_x_offset",
                (0,
                 "Apply horizontal offset to arrows position",
                 None, None)),
            ("preview_delay",
                (3,
                 "How long is the preview in seconds",
                 "Preview delay", [str(i) for i in range(1, 21)])),
            ("preview_countdown",
                (True,
                 "Show a countdown timer during the preview",
                 "Preview countdown", ['True', 'False'])),
            ("preview_stop_on_capture",
                (False,
                 "Stop the preview before taking the capture",
                 None, None)),
            ("preview_confirm_on_ok",
                (False,
                 "After choosing layout, wait for a second OK/capture press before starting countdown",
                 "Confirm preview with OK", ['True', 'False'])),
            ("between_capture_delay",
                (15,
                 "For 3- and 4-photo sessions: seconds to wait on preview before the next shot countdown (0 = off)",
                 "Delay before next shot", [str(i) for i in range(0, 61)])),
        ))
     ),
    ("PICTURE",
        odict((
            ("orientation",
                ("auto",
                 "Orientation of the final picture: 'auto', 'portrait' or 'landscape'",
                 "Orientation", ['auto', 'portrait', 'landscape'])),
            ("captures",
                ((4, 3, 1),
                 "Possible choice(s) of capture counts: each value is 1–6 (e.g. (4, 3, 1) for three layouts on the choose screen)",
                 "Number of captures",
                 [str(i) for i in range(1, 7)]
                 + [str(tuple(p)) for p in itertools.permutations(range(1, 7), 2)]
                 + [str(tuple(p)) for p in itertools.permutations(range(1, 7), 3)])),
            ("captures_effects",
                ("none",
                 "Effect applied to the captures (list of quoted names accepted)",
                 None, None)),
            ("captures_cropping",
                (True,
                 "Crop each capture border in order to fit the paper size",
                 "Crop captures",  ['True', 'False'])),
            ("margin_thick",
                (0.008,
                 "Border margin: integer = pixels; float 0..1 = fraction of shorter output side (default 0.008 ≈ near full-bleed on metric cards)",
                 "Borders width", [str(i) for i in range(0, 210, 10)])),
            ("footer_text1",
                ("",
                 "Main text displayed (leave empty to use full height for photos)",
                 "Title", "")),
            ("footer_text2",
                ("",
                 "Secondary text displayed (leave empty to use full height for photos)",
                 "Sub-title", "")),
            ("text_colors",
                ((0, 0, 0),
                 "RGB colors used for footer texts (list of tuples accepted)",
                 None, None)),
            ("text_fonts",
                (('Amatic-Bold', 'AmaticSC-Regular'),
                 "Fonts name or file path used for footer texts (list of quoted names accepted)",
                 None, None)),
            ("text_alignments",
                ('center',
                 "Alignments used for footer texts: 'left', 'center' or 'right' (list of quoted names accepted)",
                 None, None)),
            ("overlays",
                ('',
                 "Overlay path (PNG file) with same aspect ratio than final picture (list of quoted paths accepted)",
                 None, None)),
            ("frame_backgrounds",
                (('', ''),
                 "Optional JPEG/PNG frame behind the strip (two paths for the two capture layouts, like overlays). "
                 "Strip is centered; use frame_inner_margin_ratio to leave a visible border. Empty = disabled.",
                 None, None)),
            ("frame_inner_margin_ratio",
                (0.06,
                 "When frame_backgrounds is set: border fraction on each side (0..0.45); strip scales to fit inside.",
                 None, None)),
            ("custom_frame_folder",
                ("frame",
                 "Folder with JPEG/PNG frames for strip design. Use subfolders named "
                 "'frame photo 1_Folder', 'frame photo 3_Folder', 'frame photo 4_Folder', … — "
                 "only frames in the folder matching the capture count are shown. Relative paths: "
                 "folder next to pibooth.cfg if it exists; else pibooth/frame. Optional <same-name>.json "
                 "with slots in 0–1.",
                 None, None)),
            ("custom_frame_default_slot",
                ((0.16, 0.17, 0.68, 0.70),
                 "Fallback slot for single-capture custom frames when no <frame>.json exists: (x,y,w,h) in 0..1.",
                 None, None)),
            ("custom_frame_photos_under_decorations",
                (True,
                 "When true: paste guest photos first, then the frame on top so ribbons/text over white "
                 "placeholders cover the photos (PNG alpha, optional <frame>_overlay.png, or white-key inside "
                 "slot rects on JPEG). False: legacy paste photos on top of the whole frame.",
                 None, None)),
            ("custom_frame_crop_slots",
                (False,
                 "False (default): fit photo inside slot with margin (STREETWEAR reference). True: zoom/crop to fill slot.",
                 None, None)),
            ("custom_frame_slot_inset_ratio",
                (0.035,
                 "Shrink only auto-detected white slots inward (0..0.2). Ignored when <frame>.json exists "
                 "(coordinates from frame slot editor).",
                 None, None)),
            ("wheel_color",
                ((128, 128, 128),
                 "Final strip background RGB, edited with the color wheel in Settings; used when building the JPEG",
                 "Strip background (color wheel)", (128, 128, 128))),
            ("wheel_fill_mode",
                ("solid",
                 "solid = single wheel_color; gradient = vertical blend from wheel_color (top) to wheel_gradient_color (bottom)",
                 "Strip fill mode", ['solid', 'gradient'])),
            ("wheel_gradient_color",
                ((48, 48, 48),
                 "Bottom RGB color for vertical gradient (same tuple shape as wheel_color)",
                 "Strip gradient end", (48, 48, 48))),
            ("paper_format_inches",
                (DEFAULT_PAPER_FORMAT_PORTRAIT_INCHES,
                 "Print size (short, long) in inches, portrait order. Default is 100×147.5 mm (147.5×100 mm landscape). "
                 "US 4×6: (4, 6).",
                 None, None)),
            ("output_dpi",
                (600,
                 "Final JPEG pixel size = paper_format_inches * output_dpi (600 is common for kiosk prints)",
                 None, None)),
        ))
     ),
    ("CAMERA",
        odict((
            ("iso",
                (100,
                 "Adjust ISO for lighting issues, can be different for preview and capture (list of integers accepted)",
                 None, None)),
            ("flip",
                (False,
                 "Flip horizontally the capture",
                 None, None)),
            ("rotation",
                (0,
                 "Rotation of the camera: 0, 90, 180 or 270, can be different for preview and capture (list of integers accepted)",
                 None, None)),
            ("resolution",
                ((2160, 2752),
                 "Resolution for camera captures (preview will have same aspect ratio). "
                 "USB webcams: OpenCV uses up to 3840x2160 when available.",
                 None, None)),
            ("delete_internal_memory",
                (False,
                 "Delete captures from camera internal memory (when applicable)",
                 None, None)),
            ("opencv_index",
                (-1,
                 "OpenCV/USB camera index: -1 = auto (try 0..15 on Windows); 0, 1, ... = force that device",
                 None, None)),
        ))
     ),
    ("PRINTER",
        odict((
            ("printer_name",
                ("default",
                 "Printer queue: CUPS name on Linux, or Windows queue name / substring (e.g. 'SELPHY'). "
                 "If several Windows queues match, the default printer is used, else a name without '(Copy …)'.",
                 None, None)),
            ("printer_options",
                ({},
                 "Print options passed to the printer, shall be a valid Python dictionary",
                 None, None)),
            ("printer_delay",
                (10,
                 "How long is the print view in seconds (0 to skip it)",
                 "Time to show print screen", [str(i) for i in range(0, 21)])),
            ("auto_print",
                (0,
                 "Number of pages automatically sent to the printer (or use 'max' to reach max duplicate)",
                 "Automatically printed pages", [str(i) for i in range(0, 11)] + ['max'])),
            ("max_pages",
                (-1,
                 "Maximum number of printed pages before warning on paper/ink levels (-1 = infinite)",
                 'Maximum of printed pages', [str(i) for i in range(-1, 1000)])),
            ("max_duplicates",
                (3,
                 "Maximum number of duplicate pages sent to the printer (avoid paper waste)",
                 'Maximum of printed duplicates', [str(i) for i in range(0, 10)])),
            ("pictures_per_page",
                (1,
                 "Print 1, 2, 3 or 4 picture copies per page",
                 'Number of copies per page', [str(i) for i in range(1, 5)])),
            ("windows_print_use_shell",
                (False,
                 "Windows only: False = send directly to printer_name (no Print Pictures dialog). "
                 "True = open Windows print wizard (may hide the booth window).",
                 None, None)),
        ))
     ),
    ("CONTROLS",
        odict((
            ("debounce_delay",
                (0.3,
                 "How long to press a single hardware button in seconds",
                 None, None)),
            ("multi_press_delay",
                (0.5,
                 "How long to press multiple hardware buttons in seconds",
                 None, None)),
            ("picture_btn_pin",
                (11,
                 "Physical GPIO IN pin to take a picture",
                 None, None)),
            ("picture_led_pin",
                (7,
                 "Physical GPIO OUT pin to light a LED when picture button is pressed",
                 None, None)),
            ("print_btn_pin",
                (13,
                 "Physical GPIO IN pin to print a picture",
                 None, None)),
            ("print_led_pin",
                (15,
                 "Physical GPIO OUT pin to light a LED when print button is pressed",
                 None, None)),
        ))
     ),
))


class PiConfigParser(RawConfigParser):

    """Class to parse and store the configuration values.
    The following attributes are available for use in plugins:

    :attr filename: absolute path to the laoded config file
    :type filename: str
    """

    def __init__(self, filename, plugin_manager, load=True):
        super(PiConfigParser, self).__init__()
        self._pm = plugin_manager
        self.filename = osp.abspath(osp.expanduser(filename))

        if osp.isfile(self.filename) and load:
            self.load()

    def _get_abs_path(self, path):
        """Return absolute path. In case of relative path given, the absolute
        one is created using config file path as reference path.
        """
        if not path:  # Empty string, don't process it as it is not a path
            return path
        path = osp.expanduser(path)
        if not osp.isabs(path):
            path = osp.join(osp.relpath(osp.dirname(self.filename), '.'), path)
        return osp.abspath(path)

    def save(self, default=False):
        """Save the current or default values into the configuration file.
        """
        LOGGER.info("Generate the configuration file in '%s'", self.filename)

        dirname = osp.dirname(self.filename)
        if not osp.isdir(dirname):
            os.makedirs(dirname)

        with io.open(self.filename, 'w', encoding="utf-8") as fp:
            for section, options in DEFAULT.items():
                fp.write("[{}]\n".format(section))
                for name, value in options.items():
                    if default:
                        val = value[0]
                    else:
                        val = self.get(section, name)
                    fp.write("# {}\n{} = {}\n\n".format(value[1], name, val))

        self.handle_autostart()

    def load(self):
        """Load configuration from file.
        """
        self.read(self.filename, encoding="utf-8")
        self.handle_autostart()

    def edit(self):
        """Open a text editor to edit the configuration.
        """
        if open_text_editor(self.filename):
            # Reload config to check if autostart has changed
            self.load()

    def handle_autostart(self):
        """Handle desktop file to start pibooth at the Raspberry Pi startup.
        """
        filename = osp.expanduser('~/.config/autostart/pibooth.desktop')
        dirname = osp.dirname(filename)
        enable = self.getboolean('GENERAL', 'autostart')
        delay = self.getint('GENERAL', 'autostart_delay')
        if enable:
            regenerate = True
            if osp.isfile(filename):
                with open(filename, 'r') as fp:
                    txt = fp.read()
                    if delay > 0 and f"sleep {delay}" in txt or delay <= 0 and "sleep" not in txt:
                        regenerate = False

            if regenerate:
                if not osp.isdir(dirname):
                    os.makedirs(dirname)

                LOGGER.info("Generate the auto-startup file in '%s'", dirname)
                with open(filename, 'w') as fp:
                    fp.write("[Desktop Entry]\n")
                    fp.write("Name=pibooth\n")
                    if delay > 0:
                        fp.write(f"Exec=bash -c \"sleep {delay} && pibooth\"\n")
                    else:
                        fp.write("Exec=pibooth\n")
                    fp.write("Type=application\n")

        elif not enable and osp.isfile(filename):
            LOGGER.info("Remove the auto-startup file in '%s'", dirname)
            os.remove(filename)

    def join_path(self, *names):
        """Return the directory path of the configuration file
        and join it the given names.

        :param names: names to join to the directory path
        :type names: str
        """
        return osp.join(osp.dirname(self.filename), *names)

    def add_option(self, section, option, default, description, menu_name=None, menu_choices=None):
        """Add a new option to the configuration and defines its default value.

        :param section: section in which the option is declared
        :type section: str
        :param option: option name
        :type option: str
        :param default: default value of the option
        :type default: any
        :param description: description to put in the configuration
        :type description: str
        :param menu_name: option label on graphical menu (hidden if None)
        :type menu_name: str
        :param menu_choices: option possible choices on graphical menu
        :type menu_choices: any
        """
        assert section, "Section name can not be empty string"
        assert option, "Option name can not be empty string"
        assert description, "Description can not be empty string"

        # Find the caller plugin
        stack = inspect.stack()
        if len(stack) < 2:
            plugin_name = "Unknown"
        else:
            plugin = inspect.getmodule(inspect.stack()[1][0])
            plugin_name = self._pm.get_friendly_name(plugin, False)

        # Check that the option is not already created
        if section in DEFAULT and option in DEFAULT[section]:
            raise ValueError("The plugin '{}' try to define the option [{}][{}] "
                             "which is already defined.".format(plugin_name, section, option))

        # Add the option to the default dictionary
        description = "{}\n# Required by '{}' plugin".format(description, plugin_name)
        DEFAULT.setdefault(section, odict())[option] = (default, description, menu_name, menu_choices)

    def get(self, section, option, **kwargs):
        """Get a value from config. Return the default value if the section
        or option is not defined.

        :param section: config section name
        :type section: str
        :param option: option name
        :type option: str

        :return: value
        :rtype: str
        """
        if self.has_section(section) and self.has_option(section, option):
            return super(PiConfigParser, self).get(section, option, **kwargs)
        return str(DEFAULT[section][option][0])

    def set(self, section, option, value=None):
        """Set a value to config. Create the section if it is not defined.

        :param section: config section name
        :type section: str
        :param option: option name
        :type option: str
        :param value: value to set
        :type value: str
        """
        if not self.has_section(section):
            self.add_section(section)
        super(PiConfigParser, self).set(section, option, value)

    def gettyped(self, section, option):
        """Get a value from config and try to convert it in a native Python
        type (using the :py:mod:`ast` module).

        :param section: config section name
        :type section: str
        :param option: option name
        :type option: str
        """
        value = self.get(section, option)
        try:
            return ast.literal_eval(value)
        except (ValueError, SyntaxError):
            return value

    def getpath(self, section, option):
        """Get a path from config, evaluate the absolute path from configuration
        file path.

        :param section: config section name
        :type section: str
        :param option: option name
        :type option: str
        """
        return self._get_abs_path(self.get(section, option))

    @staticmethod
    def _get_authorized_types(types):
        """Get a tuple of authorized types and if the color and path are accepted
        """
        if not isinstance(types, (tuple, list)):
            types = [types]
        else:
            types = list(types)

        color = False
        if 'color' in types:
            types.remove('color')
            types.append(tuple)
            types.append(list)
            color = True  # Option accept color tuples

        path = False
        if 'path' in types:
            types.remove('path')
            types.append(str)
            path = True  # Option accept file path

        types = tuple(types)

        return types, color, path

    def gettuple(self, section, option, types, extend=0):
        """Get a list of values from config. The values type shall be in the
        list of authorized types. This method permits to get severals values
        from the same configuration option.

        If the option contains one value (with acceptable type), a tuple
        with one element is created and returned.

        :param section: config section name
        :type section: str
        :param option: option name
        :type option: str
        :param types: list of authorized types
        :type types: list
        :param extend: extend the tuple with the last value until length is reached
        :type extend: int
        """
        values = self.gettyped(section, option)
        types, color, path = self._get_authorized_types(types)

        if not isinstance(values, (tuple, list)):
            if not isinstance(values, types):
                raise ValueError("Invalid config value [{}][{}]={}".format(section, option, values))
            if values == '' and extend == 0:
                # Empty config key and empty tuple accepted
                values = ()
            else:
                values = (values,)
        else:
            # Check if one value is given or if it is a list of value
            if color and len(values) == 3 and all(isinstance(elem, int) for elem in values):
                values = (values,)
            elif not all(isinstance(elem, types) for elem in values):
                raise ValueError("Invalid config value [{}][{}]={}".format(section, option, values))

        if path:
            new_values = []
            for v in values:
                if isinstance(v, str):
                    new_values.append(self._get_abs_path(v))
                else:
                    new_values.append(v)
            values = tuple(new_values)

        while len(values) < extend:
            values += (values[-1],)
        return values
