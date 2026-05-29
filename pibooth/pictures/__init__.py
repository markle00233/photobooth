# -*- coding: utf-8 -*-

import os.path as osp
from PIL import Image, ImageOps
from PIL.Image import Resampling
import pygame
from pibooth import language
from pibooth import fonts
from pibooth.pictures import factory
from pibooth.pictures import sizing


AUTO = 'auto'
PORTRAIT = 'portrait'
LANDSCAPE = 'landscape'

# Default card 100×147.5 mm (10×14.75 cm; landscape = 147.5×100 mm). Portrait order below is (short, long).
_MM_PER_INCH = 25.4
_DEFAULT_MM_SHORT = 100.0
_DEFAULT_MM_LONG = 147.5
DEFAULT_PAPER_FORMAT_PORTRAIT_INCHES = (
    _DEFAULT_MM_SHORT / _MM_PER_INCH,
    _DEFAULT_MM_LONG / _MM_PER_INCH,
)


def get_filename(name):
    """Return absolute path to a picture located in the current package.

    :param name: name of an image located in language folders
    :type name: str

    :return: absolute image path
    :rtype: str
    """
    return osp.join(osp.dirname(osp.abspath(__file__)), 'assets', name)


def colorize_pil_image(pil_image, color, bg_color=None):
    """Convert a picto in white to the corresponding color.

    :param pil_image: PIL image to be colorized
    :type pil_image: :py:class:`PIL.Image`
    :param color: RGB color to convert the picto
    :type color: tuple
    :param bg_color: RGB color to use for the picto's background
    :type bg_color: tuple
    """
    if not bg_color:
        bg_color = (abs(color[0] - 255), abs(color[1] - 255), abs(color[2] - 255))
    _, _, _, alpha = pil_image.split()
    gray_pil_image = pil_image.convert('L')
    new_pil_image = ImageOps.colorize(gray_pil_image, black=bg_color, white=color)
    new_pil_image.putalpha(alpha)
    return new_pil_image


def get_pygame_main_color(surface):
    """Return the main color of the given pygame surface.
    """
    monopixel_surface = pygame.transform.scale(surface, (1, 1))
    return tuple(monopixel_surface.get_at((0, 0)))


def get_pygame_image(name, size=None, antialiasing=True, hflip=False, vflip=False,
                     crop=False, angle=0, color=(255, 255, 255), bg_color=None):
    """Return a Pygame image. If a size is given, the image is
    resized keeping the original image's aspect ratio.

    :param name: name of an image located in language folders
    :type name: str
    :param size: resize image to this size
    :type size: tuple
    :param antialiasing: use antialiasing algorithm when resize
    :type antialiasing: bool
    :param hflip: apply an horizontal flip
    :type hflip: bool
    :param vflip: apply a vertical flip
    :type vflip: bool
    :param crop: crop image to fit aspect ration of the size
    :type crop: bool
    :param angle: angle of rotation of the image
    :type angle: int
    :param color: recolorize the image with this RGB color
    :type color: tuple
    :param bg_color: recolorize the image background with this RGB color
    :type bg_color: tuple

    :return: pygame.Surface with image
    :rtype: object
    """
    path = get_filename(name)
    if not size and not color:
        image = pygame.image.load(path).convert()
    else:
        if osp.isfile(path):
            pil_image = Image.open(path)
        else:
            pil_image = Image.new('RGBA', size, (0, 0, 0, 0))

        if color:
            pil_image = colorize_pil_image(pil_image, color, bg_color)

        if crop:
            pil_image = pil_image.crop(sizing.new_size_by_croping_ratio(pil_image.size, size))
        pil_image = pil_image.resize(sizing.new_size_keep_aspect_ratio(pil_image.size, size),
                                     Resampling.LANCZOS if antialiasing else Resampling.NEAREST)

        image = pygame.image.frombuffer(pil_image.tobytes(), pil_image.size, pil_image.mode)

    if hflip or vflip:
        image = pygame.transform.flip(image, hflip, vflip)
    if angle != 0:
        image = pygame.transform.rotate(image, angle)
    return image


def get_pygame_layout_image(text_color, bg_color, layout_number, size):
    """Generate the layout image with the corresponding text.

    :param text_color: RGB color for texts
    :type text_color: tuple
    :param layout_number: number of captures on the layout
    :type layout_number: int
    :param size: maximum size of the layout surface
    :type size: tuple

    :return: surface
    :rtype: :py:class:`pygame.Surface`
    """
    layout_image = get_pygame_image("layout{0}.png".format(layout_number),
                                    size, color=text_color, bg_color=bg_color)
    text = language.get_translated_text(str(layout_number))
    if text:
        rect = layout_image.get_rect()
        rect = pygame.Rect(rect.x + rect.width * 0.3 / 2,
                           rect.y + rect.height * 0.76,
                           rect.width * 0.7, rect.height * 0.20)
        text_font = fonts.get_pygame_font(text, fonts.CURRENT, rect.width, rect.height)
        surface = text_font.render(text, True, bg_color)
        layout_image.blit(surface, surface.get_rect(center=rect.center))
    return layout_image


def get_best_orientation(captures):
    """Return the most adapted orientation (PORTRAIT or LANDSCAPE),
    depending on the resolution of the given captures.

    It use the size of the first capture to determine the orientation.

    :param captures: list of captures to concatenate
    :type captures: list

    :return: orientation PORTRAIT or LANDSCAPE
    :rtype: str
    """
    is_portrait = captures[0].size[0] < captures[0].size[1]
    if len(captures) in (1, 4, 5, 6):
        if is_portrait:
            orientation = PORTRAIT
        else:
            orientation = LANDSCAPE
    elif len(captures) in (2, 3):
        if is_portrait:
            orientation = LANDSCAPE
        else:
            orientation = PORTRAIT
    else:
        raise ValueError("List of max 6 pictures expected, got {}".format(len(captures)))
    return orientation


def get_picture_factory(captures, orientation=AUTO, paper_format=None, force_pil=False, dpi=600):
    """Return the picture factory use to concatenate the captures.

    :param captures: list of captures to concatenate
    :type captures: list
    :param orientation: paper orientation
    :type orientation: str
    :param paper_format: paper size in inches (portrait short, long); default 100×147.5 mm
    :type paper_format: tuple
    :param force_pil: force use PIL implementation
    :type force_pil: bool
    :param dpi: dot-per-inche resolution
    :type dpi: int
    """
    if paper_format is None:
        paper_format = DEFAULT_PAPER_FORMAT_PORTRAIT_INCHES
    assert orientation in (AUTO, PORTRAIT, LANDSCAPE), "Unknown orientation '{}'".format(orientation)
    if orientation == AUTO:
        orientation = get_best_orientation(captures)

    # Ensure paper format is given in portrait (don't manage orientation with it)
    if paper_format[0] > paper_format[1]:
        paper_format = (paper_format[1], paper_format[0])

    dpi = int(dpi)
    size = (
        int(round(float(paper_format[0]) * dpi)),
        int(round(float(paper_format[1]) * dpi)),
    )
    if orientation == LANDSCAPE:
        size = (size[1], size[0])

    if not factory.cv2 or force_pil:
        return factory.PilPictureFactory(size[0], size[1], *captures)

    return factory.OpenCvPictureFactory(size[0], size[1], *captures)


def output_dpi_from_cfg(cfg):
    """``[PICTURE] output_dpi`` as int (default 600, minimum 72)."""
    d = cfg.gettyped('PICTURE', 'output_dpi')
    try:
        d = int(d)
    except (TypeError, ValueError):
        d = 600
    if d < 72:
        d = 600
    return d


def print_pixel_size_from_cfg(cfg, captures=None):
    """Final JPEG size in pixels from ``paper_format_inches`` × ``output_dpi`` and orientation.

    For ``orientation = auto``, matches :func:`get_picture_factory` by resolving with
    :func:`get_best_orientation` when *captures* is provided (same W×H as the built strip).
    """
    ori = cfg.get('PICTURE', 'orientation').strip().lower()
    if ori == 'auto':
        if captures is not None and len(captures) > 0:
            bo = get_best_orientation(captures)
            ori = 'landscape' if bo == LANDSCAPE else 'portrait'
        else:
            ori = 'portrait'
    fmt = cfg.gettyped('PICTURE', 'paper_format_inches')
    if not isinstance(fmt, (list, tuple)) or len(fmt) != 2:
        fmt = DEFAULT_PAPER_FORMAT_PORTRAIT_INCHES
    paper_format = (float(fmt[0]), float(fmt[1]))
    if paper_format[0] > paper_format[1]:
        paper_format = (paper_format[1], paper_format[0])
    dpi = output_dpi_from_cfg(cfg)
    size = (
        int(round(float(paper_format[0]) * dpi)),
        int(round(float(paper_format[1]) * dpi)),
    )
    if ori == 'landscape':
        size = (size[1], size[0])
    return size


def print_pixel_size_from_frame(cfg, frame_path):
    """JPEG (width, height) for print from frame aspect and ``paper_format_inches``.

    Custom frame files are usually portrait (postcard). Using
    :func:`get_best_orientation` on capture count (e.g. 3 photos → landscape strip)
    would save a landscape JPEG and Windows/Canon drivers rotate it on portrait paper.
    """
    frame = Image.open(frame_path)
    fw, fh = frame.size
    fmt = cfg.gettyped('PICTURE', 'paper_format_inches')
    if not isinstance(fmt, (list, tuple)) or len(fmt) != 2:
        fmt = DEFAULT_PAPER_FORMAT_PORTRAIT_INCHES
    paper_format = (float(fmt[0]), float(fmt[1]))
    if paper_format[0] > paper_format[1]:
        paper_format = (paper_format[1], paper_format[0])
    dpi = output_dpi_from_cfg(cfg)
    short_px = int(round(float(paper_format[0]) * dpi))
    long_px = int(round(float(paper_format[1]) * dpi))
    if fh > fw:
        return (short_px, long_px)
    return (long_px, short_px)


def get_picture_factory_for_cfg(cfg, captures, orientation=None, force_pil=False, dpi=None):
    """Like :func:`get_picture_factory` but reads ``[PICTURE] paper_format_inches`` and ``output_dpi``."""
    ori = orientation if orientation is not None else cfg.get('PICTURE', 'orientation')
    fmt = cfg.gettyped('PICTURE', 'paper_format_inches')
    if not isinstance(fmt, (list, tuple)) or len(fmt) != 2:
        fmt = DEFAULT_PAPER_FORMAT_PORTRAIT_INCHES
    paper_format = (float(fmt[0]), float(fmt[1]))
    d = dpi if dpi is not None else output_dpi_from_cfg(cfg)
    return get_picture_factory(captures, ori, paper_format=paper_format, force_pil=force_pil, dpi=d)
