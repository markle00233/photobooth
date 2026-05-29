# -*- coding: utf-8 -*-

import sys

from pibooth.utils import LOGGER
from pibooth.camera.rpi import RpiCamera, get_rpi_camera_proxy
from pibooth.camera.gphoto import GpCamera, get_gp_camera_proxy
from pibooth.camera.opencv import CvCamera, get_cv_camera_proxy
from pibooth.camera.hybrid import HybridRpiCamera, HybridCvCamera


def close_proxy(rpi_cam_proxy, gp_cam_proxy, cv_cam_proxy):
    """Close proxy drivers.
    """
    if rpi_cam_proxy:
        RpiCamera(rpi_cam_proxy).quit()
    if gp_cam_proxy:
        GpCamera(gp_cam_proxy).quit()
    if cv_cam_proxy:
        CvCamera(cv_cam_proxy).quit()


def find_camera(opencv_index=None):
    """Pick a camera driver.

    On **Windows**, only **OpenCV / USB webcam** is used (simplest path for dev).
    On **Linux / Raspberry Pi**, Picamera, gPhoto2, OpenCV, and hybrids are considered.

    :param opencv_index: if ``>= 0``, only try this OpenCV device index; if
        ``None``, auto-scan indices (see ``get_cv_camera_proxy``).
    """
    if sys.platform == 'win32':
        LOGGER.info("Camera: Windows - OpenCV USB webcam only (Pi / gPhoto2 / hybrid not used).")
        if opencv_index is not None and opencv_index >= 0:
            cv_cam_proxy = get_cv_camera_proxy(opencv_index)
        else:
            cv_cam_proxy = get_cv_camera_proxy()
        if cv_cam_proxy:
            return CvCamera(cv_cam_proxy)
        raise EnvironmentError(
            "Windows: no USB webcam opened via OpenCV (Device Manager can still list the camera). "
            "Try: Privacy - Camera for desktop apps; close Logi Tune / Camera / Teams; "
            "update Intel graphics + Logitech drivers (yellow icon in Device Manager); "
            "pip install -U opencv-python-headless; in pibooth.cfg set opencv_index 0..15."
        )

    # --- Linux / Raspberry Pi only (Picamera, gPhoto2, OpenCV, hybrids) ---
    rpi_cam_proxy = get_rpi_camera_proxy()
    gp_cam_proxy = get_gp_camera_proxy()
    if opencv_index is not None and opencv_index >= 0:
        cv_cam_proxy = get_cv_camera_proxy(opencv_index)
    else:
        cv_cam_proxy = get_cv_camera_proxy()

    if cv_cam_proxy and gp_cam_proxy:
        LOGGER.info("Configuring hybrid camera (OpenCV + gPhoto2) ...")
        close_proxy(rpi_cam_proxy, None, None)
        return HybridCvCamera(cv_cam_proxy, gp_cam_proxy)
    if rpi_cam_proxy and gp_cam_proxy:
        LOGGER.info("Configuring hybrid camera (Picamera + gPhoto2) ...")
        close_proxy(None, None, cv_cam_proxy)
        return HybridRpiCamera(rpi_cam_proxy, gp_cam_proxy)
    if cv_cam_proxy:
        LOGGER.info("Configuring OpenCV camera ...")
        close_proxy(rpi_cam_proxy, gp_cam_proxy, None)
        return CvCamera(cv_cam_proxy)
    if gp_cam_proxy:
        LOGGER.info("Configuring gPhoto2 camera ...")
        close_proxy(rpi_cam_proxy, None, cv_cam_proxy)
        return GpCamera(gp_cam_proxy)
    if rpi_cam_proxy:
        LOGGER.info("Configuring Picamera camera ...")
        close_proxy(None, gp_cam_proxy, cv_cam_proxy)
        return RpiCamera(rpi_cam_proxy)

    raise EnvironmentError("Neither Raspberry Pi nor GPhoto2 nor OpenCV camera detected")
