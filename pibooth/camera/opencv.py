# -*- coding: utf-8 -*-

import os
import sys
import time
import pygame

# Prefer MSMF for USB webcams on Windows before native code reads registry/env.
if sys.platform == 'win32':
    os.environ.setdefault('OPENCV_VIDEOIO_PRIORITY_MSMF', '1')
    os.environ.setdefault('OPENCV_VIDEOIO_PRIORITY_OBSENSOR', '0')
    os.environ.setdefault('OPENCV_VIDEOIO_MSMF_ENABLE_HW_TRANSFORMS', '0')

try:
    import cv2
    import numpy as np
    try:
        cv2.utils.logging.setLogLevel(cv2.utils.logging.LOG_LEVEL_SILENT)
    except Exception:
        pass
except ImportError:
    cv2 = None  # OpenCV is optional

# USB webcams (e.g. Logitech Brio, OBSBOT Meet 2) sometimes register above index 9 on Windows.
_WIN32_CAMERA_INDEX_MAX = 16

# UVC modes to try, highest first (OBSBOT Meet 2: 3840x2160 @ 30 fps MJPEG).
_OPENCV_PREFERRED_SIZES = (
    (3840, 2160),
    (2560, 1440),
    (1920, 1080),
    (1280, 720),
    (960, 540),
    (640, 480),
    (320, 240),
)
_OPENCV_NATIVE_MAX_SIZE = (3840, 2160)
_OPENCV_PREFERRED_FPS = 30.0

from PIL import Image
from pibooth.pictures import sizing
from pibooth.utils import PoolingTimer, LOGGER
from pibooth.language import get_translated_text
from pibooth.camera.base import BaseCamera


def _configure_capture_device(cam):
    """Lower latency where supported (helps USB webcams e.g. Logitech on MSMF)."""
    if cv2 is None or not cam or not cam.isOpened():
        return
    try:
        cam.set(cv2.CAP_PROP_BUFFERSIZE, 1)
    except Exception:
        pass


def _opencv_apply_mjpeg(cam):
    if cv2 is None or not cam or not cam.isOpened():
        return
    try:
        cam.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*'MJPG'))
    except Exception:
        pass


def _opencv_set_fps(cam, fps=_OPENCV_PREFERRED_FPS):
    if cv2 is None or not cam or not cam.isOpened():
        return
    try:
        cam.set(cv2.CAP_PROP_FPS, float(fps))
    except Exception:
        pass


def _opencv_actual_size(cam):
    return (
        int(float(cam.get(cv2.CAP_PROP_FRAME_WIDTH) or 0)),
        int(float(cam.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)),
    )


def _opencv_read_valid_frame_size(cam, reads=4):
    for _ in range(reads):
        ok, frame = cam.read()
        if ok and frame is not None:
            try:
                h, w = frame.shape[:2]
                if w > 2 and h > 2:
                    return w, h
            except (AttributeError, IndexError, ValueError):
                pass
    return 0, 0


def _opencv_try_resolution(cam, width, height, fps=_OPENCV_PREFERRED_FPS):
    """Request a mode; return (width, height) actually delivered."""
    _opencv_apply_mjpeg(cam)
    try:
        cam.set(cv2.CAP_PROP_FRAME_WIDTH, float(width))
        cam.set(cv2.CAP_PROP_FRAME_HEIGHT, float(height))
    except Exception:
        pass
    _opencv_set_fps(cam, fps)
    delay = 0.15 if width * height >= 1920 * 1080 else 0.08
    if sys.platform == 'win32':
        delay = max(delay, 0.12)
    time.sleep(delay)
    fw, fh = _opencv_read_valid_frame_size(cam, 5 if width * height >= 1920 * 1080 else 3)
    if fw and fh:
        return fw, fh
    return _opencv_actual_size(cam)


def _opencv_maximize_stream_resolution(cam, extra_goals=()):
    """Pick the highest resolution that yields valid frames."""
    if cv2 is None or not cam or not cam.isOpened():
        return (0, 0)
    goals = []
    for item in (_OPENCV_NATIVE_MAX_SIZE,) + tuple(extra_goals) + _OPENCV_PREFERRED_SIZES:
        if item not in goals:
            goals.append(item)
    best = _opencv_actual_size(cam)
    best_area = best[0] * best[1]
    for w, h in goals:
        actual = _opencv_try_resolution(cam, w, h)
        area = actual[0] * actual[1]
        if area > best_area:
            best = actual
            best_area = area
    _opencv_apply_mjpeg(cam)
    _opencv_try_resolution(cam, best[0], best[1])
    return best


def _opencv_resize_rgb(image, size):
    height, width = image.shape[:2]
    if size[0] * size[1] > width * height:
        interp = cv2.INTER_LANCZOS4
    else:
        interp = cv2.INTER_AREA
    return cv2.resize(image, size, interpolation=interp)


def _windows_msmf_disable_hw_accel(cam):
    """Intel + MSMF can block UVC opens; disabling HW accel fixes some Logitech Brio setups."""
    if cv2 is None or sys.platform != 'win32' or not cam or not cam.isOpened():
        return
    prop = getattr(cv2, 'CAP_PROP_HW_ACCELERATION', None)
    none = getattr(cv2, 'VIDEO_ACCELERATION_NONE', None)
    if prop is None or none is None:
        return
    try:
        cam.set(prop, none)
    except Exception:
        pass


def _windows_apply_mjpg_and_common_size(cam):
    """USB webcams on MSMF: MJPEG + highest stable mode (4K first for OBSBOT Meet 2, Brio, …)."""
    if cv2 is None or sys.platform != 'win32' or not cam or not cam.isOpened():
        return
    _configure_capture_device(cam)
    size = _opencv_maximize_stream_resolution(cam)
    if size[0] and size[1]:
        LOGGER.debug("OpenCV open: negotiated %sx%s MJPEG", size[0], size[1])


def _capture_usable(cam, max_warmup_reads=28):
    """True if the device returns a valid frame.

    On Windows / MSMF, the first ``read()`` calls are often empty until the
    pipeline starts — USB webcams (Logitech, etc.) need a short warmup.
    """
    if not cam or not cam.isOpened():
        return False
    _configure_capture_device(cam)
    if sys.platform == 'win32':
        max_warmup_reads = max(max_warmup_reads, 40)
    delay = 0.04 if sys.platform == 'win32' else 0.015
    for attempt in range(max_warmup_reads):
        ok, frame = cam.read()
        if ok and frame is not None:
            try:
                h, w = frame.shape[:2]
                if w > 2 and h > 2:
                    if attempt > 0:
                        LOGGER.debug("OpenCV camera: valid frame after %s warmup read(s)", attempt + 1)
                    return True
            except (AttributeError, IndexError, ValueError):
                pass
        if attempt < max_warmup_reads - 1:
            time.sleep(delay)
    return False


def _open_video_capture(index):
    """Open ``cv2.VideoCapture(index)``.

    On Windows: MSMF first (with MJPEG + common size), then default backend, then
    DirectShow last (DSHOW often spams warnings and fails on many indices).
    """
    if cv2 is None:
        return None

    backends = []
    if sys.platform == 'win32':
        if hasattr(cv2, 'CAP_MSMF'):
            backends.append(cv2.CAP_MSMF)
        backends.append(None)
        if hasattr(cv2, 'CAP_DSHOW'):
            backends.append(cv2.CAP_DSHOW)
    else:
        backends.append(None)

    for api in backends:
        if api is None:
            cam = cv2.VideoCapture(index)
            api_name = 'DEFAULT'
        else:
            if (sys.platform == 'win32' and hasattr(cv2, 'CAP_MSMF') and api == cv2.CAP_MSMF
                    and getattr(cv2, 'CAP_PROP_HW_ACCELERATION', None) is not None
                    and getattr(cv2, 'VIDEO_ACCELERATION_NONE', None) is not None):
                try:
                    cam = cv2.VideoCapture(
                        index, api,
                        [cv2.CAP_PROP_HW_ACCELERATION, cv2.VIDEO_ACCELERATION_NONE],
                    )
                except TypeError:
                    cam = cv2.VideoCapture(index, api)
            else:
                cam = cv2.VideoCapture(index, api)
            if hasattr(cv2, 'CAP_MSMF') and api == cv2.CAP_MSMF:
                api_name = 'MSMF'
            elif hasattr(cv2, 'CAP_DSHOW') and api == cv2.CAP_DSHOW:
                api_name = 'DSHOW'
            else:
                api_name = repr(api)
        if sys.platform == 'win32' and cam.isOpened():
            _windows_msmf_disable_hw_accel(cam)
        if sys.platform == 'win32' and cam.isOpened():
            _windows_apply_mjpg_and_common_size(cam)
        if _capture_usable(cam):
            if sys.platform == 'win32':
                LOGGER.info("OpenCV webcam OK: index=%s, backend=%s", index, api_name)
            return cam
        cam.release()
    if sys.platform == 'win32':
        LOGGER.debug("OpenCV: index %s - no valid frame after MSMF, DEFAULT, DSHOW", index)
    return None


def _windows_weak_backend_list():
    """Order for open-only fallbacks when strict frame probe fails."""
    lst = []
    if hasattr(cv2, 'CAP_MSMF'):
        lst.append((cv2.CAP_MSMF, 'MSMF'))
    lst.append((None, 'DEFAULT'))
    if hasattr(cv2, 'CAP_DSHOW'):
        lst.append((cv2.CAP_DSHOW, 'DSHOW'))
    return lst


def _open_video_capture_weak_backend(index, api, label):
    """Windows: device reports opened even though strict read probe failed (driver-specific)."""
    if cv2 is None or sys.platform != 'win32':
        return None
    if api is None:
        cam = cv2.VideoCapture(index)
    elif hasattr(cv2, 'CAP_MSMF') and api == cv2.CAP_MSMF and getattr(
            cv2, 'CAP_PROP_HW_ACCELERATION', None) is not None and getattr(
            cv2, 'VIDEO_ACCELERATION_NONE', None) is not None:
        try:
            cam = cv2.VideoCapture(
                index, api,
                [cv2.CAP_PROP_HW_ACCELERATION, cv2.VIDEO_ACCELERATION_NONE],
            )
        except TypeError:
            cam = cv2.VideoCapture(index, api)
    else:
        cam = cv2.VideoCapture(index, api)
    if not cam.isOpened():
        cam.release()
        return None
    _windows_msmf_disable_hw_accel(cam)
    # MJPEG helps MSMF/DEFAULT; skip for DSHOW to avoid extra driver quirks.
    if api is None or (hasattr(cv2, 'CAP_MSMF') and api == cv2.CAP_MSMF):
        _windows_apply_mjpg_and_common_size(cam)
    _configure_capture_device(cam)
    LOGGER.info(
        "OpenCV: %s index %s opened (weak fallback; first preview confirms the stream).",
        label, index,
    )
    return cam


def _windows_scan_weak_open_only(max_index=_WIN32_CAMERA_INDEX_MAX):
    """Try MSMF, DEFAULT, DSHOW in order, each index 0..max_index-1."""
    for api, label in _windows_weak_backend_list():
        for i in range(max_index):
            cam = _open_video_capture_weak_backend(i, api, label)
            if cam:
                return cam
    return None


def get_cv_camera_proxy(port=None):
    """Return camera proxy if an OpenCV compatible camera is found
    else return None.

    :param port: look on given port number
    :type port: int
    """
    if not cv2:
        return None  # OpenCV is not installed

    idx_max = _WIN32_CAMERA_INDEX_MAX if sys.platform == 'win32' else 10
    if sys.platform == 'win32':
        if port is not None:
            LOGGER.info("OpenCV: opening webcam at index %s (from config opencv_index) ...", port)
        else:
            LOGGER.info("OpenCV: scanning for USB webcam on indices 0-%s ...", idx_max - 1)

    if port is not None:
        if not isinstance(port, int):
            raise TypeError("Invalid OpenCV camera port '{}'".format(type(port)))
        cam = _open_video_capture(port)
        if cam:
            return cam
        if sys.platform == 'win32':
            for api, label in _windows_weak_backend_list():
                cam = _open_video_capture_weak_backend(port, api, label)
                if cam:
                    return cam
        return None
    for i in range(idx_max):
        camera = _open_video_capture(i)
        if camera:
            return camera

    if sys.platform == 'win32':
        LOGGER.info(
            "OpenCV: strict probe failed; trying open-only fallbacks (MSMF, DEFAULT, DSHOW) on indices 0-%s ...",
            idx_max - 1,
        )
        camera = _windows_scan_weak_open_only(idx_max)
        if camera:
            return camera
        if port is None:
            LOGGER.warning(
                "OpenCV: no webcam (indices 0-%s: no valid frame and no backend opened with isOpened).",
                idx_max - 1,
            )

    return None


class CvCamera(BaseCamera):

    """OpenCV camera management.
    """

    IMAGE_EFFECTS = [u'none',
                     u'blur',
                     u'contour',
                     u'detail',
                     u'edge_enhance',
                     u'edge_enhance_more',
                     u'emboss',
                     u'find_edges',
                     u'smooth',
                     u'smooth_more',
                     u'sharpen']

    def __init__(self, camera_proxy):
        super(CvCamera, self).__init__(camera_proxy)
        self._overlay_alpha = 255
        self._preview_resolution = None

    def _specific_initialization(self):
        """Camera initialization — negotiate highest preview stream (up to 4K)."""
        _configure_capture_device(self._cam)
        extra = (self.resolution,) if self.resolution else ()
        self._preview_resolution = _opencv_maximize_stream_resolution(self._cam, extra_goals=extra)
        LOGGER.info(
            "OpenCV live preview stream: %sx%s px @ ~%.0f fps (driver may ignore requested size)",
            self._preview_resolution[0], self._preview_resolution[1],
            float(self._cam.get(cv2.CAP_PROP_FPS) or _OPENCV_PREFERRED_FPS),
        )
        try:
            self._cam.set(cv2.CAP_PROP_ISO_SPEED, self.preview_iso)
        except Exception:
            pass

    def _show_overlay(self, text, alpha):
        """Add an image as an overlay.
        """
        if self._window:  # No window means no preview displayed
            rect = self.get_rect()
            self._overlay_alpha = alpha
            pil_image = self.build_overlay((rect.width, rect.height), str(text), 255)
            # Remove alpha from overlay
            self._overlay = cv2.cvtColor(np.array(pil_image), cv2.COLOR_RGBA2RGB)

    def _rotate_image(self, image, rotation):
        """Rotate an OpenCV image, same direction than RpiCamera.
        """
        if rotation == 90:
            image = cv2.transpose(image)
            return cv2.flip(image, 1)
        elif rotation == 180:
            return cv2.flip(image, -1)
        elif rotation == 270:
            image = cv2.transpose(image)
            return cv2.flip(image, 0)
        return image

    def _get_preview_image(self):
        """Capture a new preview image.
        """
        rect = self.get_rect()

        ret, image = self._cam.read()
        if not ret:
            raise IOError("Can not get camera preview image")
        image = self._rotate_image(image, self.preview_rotation)

        image = cv2.cvtColor(image, cv2.COLOR_BGR2RGB)
        # Crop to keep aspect ratio of the resolution
        height, width = image.shape[:2]
        cropped = sizing.new_size_by_croping_ratio((width, height), self.resolution)
        image = image[cropped[1]:cropped[3], cropped[0]:cropped[2]]
        # Resize to fit the available space in the window
        height, width = image.shape[:2]
        size = sizing.new_size_keep_aspect_ratio((width, height), (rect.width, rect.height), 'outer')
        image = _opencv_resize_rgb(image, size)

        if self.preview_flip:
            image = cv2.flip(image, 1)

        if self._overlay is not None:
            if self._overlay.shape != image.shape:
                # Previous operations may create a size with one pixel gap
                self._overlay = cv2.resize(self._overlay, (image.shape[1], image.shape[0]))
            image = cv2.addWeighted(image, 1, self._overlay, self._overlay_alpha / 255., 0)
        return Image.fromarray(image)

    def _post_process_capture(self, capture_data):
        """Rework capture data.

        :param capture_data: couple (frame, effect)
        :type capture_data: tuple
        """
        frame, effect = capture_data

        image = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        # Crop to keep aspect ratio of the resolution
        height, width = image.shape[:2]
        cropped = sizing.new_size_by_croping_ratio((width, height), self.resolution)
        image = image[cropped[1]:cropped[3], cropped[0]:cropped[2]]
        # Resize to fit the resolution
        height, width = image.shape[:2]
        size = sizing.new_size_keep_aspect_ratio((width, height), self.resolution, 'outer')
        image = _opencv_resize_rgb(image, size)

        if self.capture_flip:
            image = cv2.flip(image, 1)

        if effect != 'none':
            LOGGER.warning("Effect with OpenCV camera is not implemented")

        # Ensure contiguous uint8 array and explicit RGB for PIL (avoids black image on some setups)
        image = np.ascontiguousarray(image, dtype=np.uint8)
        return Image.fromarray(image, mode='RGB')

    def preview(self, window, flip=True):
        """Setup the preview.
        """
        self._window = window
        self.preview_flip = flip
        self._window.show_image(self._get_preview_image())

    def preview_countdown(self, timeout, alpha=80):
        """Show a countdown of `timeout` seconds on the preview.
        Returns when the countdown is finished.
        """
        timeout = int(timeout)
        if timeout < 1:
            raise ValueError("Start time shall be greater than 0")

        timer = PoolingTimer(timeout)
        while not timer.is_timeout():
            remaining = int(timer.remaining() + 1)
            if self._overlay is None or remaining != timeout:
                # Rebluid overlay only if remaining number has changed
                self._show_overlay(str(remaining), alpha)
                timeout = remaining

            updated_rect = self._window.show_image(self._get_preview_image())
            pygame.event.pump()
            if updated_rect:
                pygame.display.update(updated_rect)

        self._hide_overlay()
        self._window.show_image(self._get_preview_image())

    def preview_wait(self, timeout, alpha=80):
        """Wait the given time.
        """
        timeout = int(timeout)
        if timeout < 1:
            raise ValueError("Start time shall be greater than 0")

        timer = PoolingTimer(timeout)
        while not timer.is_timeout():
            updated_rect = self._window.show_image(self._get_preview_image())
            pygame.event.pump()
            if updated_rect:
                pygame.display.update(updated_rect)

        self._hide_overlay()
        self._window.show_image(self._get_preview_image())

    def stop_preview(self):
        """Stop the preview.
        """
        self._hide_overlay()
        self._window = None

    def capture(self, effect=None):
        """Capture a new picture.
        """
        effect = str(effect).lower()
        if effect not in self.IMAGE_EFFECTS:
            raise ValueError("Invalid capture effect '{}' (choose among {})".format(effect, self.IMAGE_EFFECTS))

        stream_size = _opencv_maximize_stream_resolution(
            self._cam, extra_goals=(self.resolution, _OPENCV_NATIVE_MAX_SIZE))
        if self.capture_iso != self.preview_iso:
            try:
                self._cam.set(cv2.CAP_PROP_ISO_SPEED, self.capture_iso)
            except Exception:
                pass

        # Brief flush before capture (keep short so shot feels instant after countdown)
        time.sleep(0.12 if stream_size[0] * stream_size[1] >= 1920 * 1080 else 0.05)
        for _ in range(4 if stream_size[0] * stream_size[1] >= 1920 * 1080 else 2):
            self._cam.read()

        LOGGER.debug(
            "Taking capture at stream %s, output target %s", stream_size, self.resolution)
        ret, image = self._cam.read()
        if not ret:
            raise IOError("Can not capture frame")
        image = self._rotate_image(image, self.capture_rotation)

        LOGGER.debug("Putting preview resolution back to %s", self._preview_resolution)
        self._cam.set(cv2.CAP_PROP_FRAME_WIDTH, self._preview_resolution[0])
        self._cam.set(cv2.CAP_PROP_FRAME_HEIGHT, self._preview_resolution[1])

        if self.capture_iso != self.preview_iso:
            self._cam.set(cv2.CAP_PROP_ISO_SPEED, self.preview_iso)

        self._captures.append((image, effect))
        self._hide_overlay()  # If stop_preview() has not been called

    def quit(self):
        """Close the camera driver, it's definitive.
        """
        if self._cam:
            self._cam.release()
