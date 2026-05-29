# -*- coding: utf-8 -*-

"""Pibooth printer handling.
"""

import json
import os
import os.path as osp
import subprocess
import sys
import tempfile
import threading

try:
    import cups
    from cups_notify import Subscriber, event
except ImportError:
    cups = None  # CUPS is optional

import pygame
from PIL import Image
from pibooth.utils import LOGGER
from pibooth.pictures import get_picture_factory


PRINTER_TASKS_UPDATED = pygame.USEREVENT + 2

PAPER_FORMATS = {
    '2x6': (2, 6),      # 2x6 pouces - 5x15 cm - 51x152 mm
    '3,5x5': (3.5, 5),  # 3,5x5 pouces - 9x13 cm - 89x127 mm
    '4x6': (4, 6),      # US 4x6 in - 101.6x152.4 mm
    '100x147.5mm': (100 / 25.4, 147.5 / 25.4),  # metric card (100×147.5 mm)
    '5x7': (5, 7),      # 5x7 pouces - 13x18 cm - 127x178 mm
    '6x8': (6, 8),      # 6x8 pouces - 15x20 cm - 152x203 mm
    '6x9': (6, 9),      # 6x9 pouces - 15x23 cm - 152x229 mm
}


def resolve_cups_queue(conn, name):
    """Map ``[PRINTER] printer_name`` to a CUPS queue name.

    Accepts ``default``/empty (default queue or first listed), exact name,
    case-insensitive name, or a single unambiguous substring match.
    """
    printers = conn.getPrinters()
    if not name or name.lower() == 'default':
        resolved = conn.getDefault()
        if not resolved and printers:
            resolved = list(printers.keys())[0]
        return resolved, printers
    if name in printers:
        return name, printers
    by_lower = {k.lower(): k for k in printers}
    if name.lower() in by_lower:
        return by_lower[name.lower()], printers
    needle = name.lower()
    candidates = [k for k in printers if needle in k.lower()]
    if len(candidates) == 1:
        return candidates[0], printers
    if len(candidates) > 1:
        default = conn.getDefault()
        if default and default in candidates:
            return default, printers
        primaries = [c for c in candidates if ' (copy' not in c.lower()]
        if primaries:
            return sorted(primaries)[0], printers
        return sorted(candidates)[0], printers
    return None, printers


def _get_windows_printer_rows():
    """Return [{'Name': str, 'Default': bool}, ...] from Get-Printer."""
    ps = (
        "Get-Printer | Select-Object Name,@{N='Default';E={$_.Default}} | "
        "ConvertTo-Json -Compress"
    )
    creationflags = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
    try:
        out = subprocess.check_output(
            ['powershell', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-Command', ps],
            stderr=subprocess.DEVNULL,
            timeout=20,
            creationflags=creationflags,
        )
    except (subprocess.CalledProcessError, OSError, subprocess.TimeoutExpired) as ex:
        LOGGER.warning("Could not list Windows printers (PowerShell): %s", ex)
        return []
    text = out.decode('utf-8-sig', errors='replace').strip()
    if not text:
        return []
    try:
        data = json.loads(text)
    except json.JSONDecodeError as ex:
        LOGGER.warning("Could not parse printer list JSON: %s", ex)
        return []
    if isinstance(data, dict):
        return [data]
    return data


def resolve_windows_queue(configured_name):
    """Resolve ``[PRINTER] printer_name`` to a Windows queue name (same rules as CUPS)."""
    rows = _get_windows_printer_rows()
    names = [r['Name'] for r in rows if r.get('Name')]
    if not names:
        return None, names
    configured = configured_name
    if not configured or str(configured).lower() == 'default':
        for r in rows:
            if r.get('Default'):
                return r['Name'], names
        return names[0], names
    if configured in names:
        return configured, names
    needle = str(configured).lower()
    by_lower = {k.lower(): k for k in names}
    if needle in by_lower:
        return by_lower[needle], names
    candidates = [k for k in names if needle in k.lower()]
    if len(candidates) == 1:
        return candidates[0], names
    if len(candidates) > 1:
        for r in rows:
            if r.get('Default') and r.get('Name') in candidates:
                return r['Name'], names
        primaries = [c for c in candidates if ' (copy' not in c.lower()]
        if primaries:
            return sorted(primaries)[0], names
        return sorted(candidates)[0], names
    return None, names


def _windows_shell_printto(filepath, printer_name):
    """Last-resort: shell ``printto`` (often fails for .jpg with SE_ERR_NOASSOC=31)."""
    import ctypes
    abspath = osp.abspath(filepath)
    rc = int(ctypes.windll.shell32.ShellExecuteW(
        None,
        "printto",
        abspath,
        printer_name,
        None,
        0,
    ))
    if rc <= 32:
        raise OSError("ShellExecute printto failed (code=%s) for printer %r" % (rc, printer_name))


def _windows_print_via_shell(filepath, printer_name=None):
    """Open the visible Windows print confirm UI (Print Pictures / handler wizard).

    ``printto`` often succeeds silently without a dialog — use ``print`` first.
    """
    import ctypes

    abspath = osp.abspath(filepath)
    if not osp.isfile(abspath):
        raise IOError("Print source not found: %s" % abspath)
    shell32 = ctypes.windll.shell32
    show = 1  # SW_SHOWNORMAL

    rc = int(shell32.ShellExecuteW(None, "print", abspath, None, None, show))
    if rc > 32:
        LOGGER.info("Opened Windows print confirm UI (ShellExecute print)")
        return

    try:
        os.startfile(abspath, 'print')
        LOGGER.info("Opened Windows print confirm UI (startfile print)")
        return
    except OSError as ex:
        LOGGER.warning("startfile print failed: %s", ex)

    if printer_name:
        rc = int(shell32.ShellExecuteW(
            None, "printto", abspath, str(printer_name), None, show))
        if rc > 32:
            LOGGER.info("Opened print UI via printto %r", printer_name)
            return

    raise OSError("ShellExecute print failed (code=%s) for %r" % (rc, abspath))


def _windows_send_to_printer(filepath, printer_name):
    """Send a JPG/PNG to *printer_name* using methods that register for images.

    ``printto`` on .jpg often returns 31 (SE_ERR_NOASSOC). Order: ``mspaint /pt``,
    ``rundll32 shimgvw ImageView_PrintTo``, then ``printto``.
    """
    abspath = osp.abspath(filepath)
    if not osp.isfile(abspath):
        raise IOError("Print source not found: %s" % abspath)

    mspaint = osp.join(os.environ.get('SystemRoot', r'C:\Windows'), 'System32', 'mspaint.exe')
    no_window = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
    errors = []

    if osp.isfile(mspaint):
        try:
            # Do not use CREATE_NO_WINDOW: Paint may need a message pump for some drivers.
            r = subprocess.run(
                [mspaint, '/pt', abspath, printer_name],
                timeout=180,
                capture_output=True,
                text=True,
            )
            if r.returncode == 0:
                LOGGER.debug("Printed via mspaint /pt")
                return
            errors.append("mspaint /pt exit=%s stderr=%r" % (
                r.returncode, (r.stderr or r.stdout or '')[:400]))
        except subprocess.TimeoutExpired:
            errors.append("mspaint /pt timed out (180s)")
        except OSError as ex:
            errors.append("mspaint: %s" % ex)
    else:
        errors.append("mspaint.exe not found at %s" % mspaint)

    shimgvw = osp.join(os.environ.get('SystemRoot', r'C:\Windows'), 'System32', 'shimgvw.dll')
    rdll = "%s,ImageView_PrintTo" % shimgvw
    try:
        r = subprocess.run(
            ['rundll32.exe', rdll, '/pt', abspath, printer_name, '', ''],
            timeout=180,
            capture_output=True,
            text=True,
            creationflags=no_window,
        )
        if r.returncode == 0:
            LOGGER.debug("Invoked rundll32 ImageView_PrintTo /pt")
            return
        errors.append("rundll32 exit=%s stderr=%r" % (
            r.returncode, (r.stderr or r.stdout or '')[:400]))
    except subprocess.TimeoutExpired:
        errors.append("rundll32 timed out (180s)")
    except OSError as ex:
        errors.append("rundll32: %s" % ex)

    try:
        _windows_shell_printto(abspath, printer_name)
        return
    except OSError as ex:
        errors.append(str(ex))

    raise OSError("Windows print failed for %r — %s" % (printer_name, "; ".join(errors)))


class Printer(object):

    def __init__(self, name='default', max_pages=-1, options=None, counters=None,
                 windows_use_shell_print=True):
        self._backend = None  # 'cups' | 'windows'
        self._conn = None
        self._notifier = None
        self.name = None
        self.max_pages = max_pages
        self.options = options
        self.count = counters
        self._windows_use_shell_print = bool(windows_use_shell_print)

        if options and not isinstance(options, dict):
            LOGGER.warning("Invalid printer options '%s', dict is expected", self.options)
            self.options = {}
        elif not self.options:
            self.options = options if isinstance(options, dict) else {}

        configured = name

        if cups:
            self._backend = 'cups'
            self._conn = cups.Connection()
            self._notifier = Subscriber(self._conn)
            self.name, printers = resolve_cups_queue(self._conn, name)
            if not self.name:
                if not configured or str(configured).lower() == 'default':
                    LOGGER.warning("No printer configured in CUPS (see http://localhost:631)")
                else:
                    if printers:
                        LOGGER.warning(
                            "No printer named '%s' in CUPS. Available queues: %s "
                            "(set [PRINTER] printer_name to one of these)",
                            configured, ', '.join(sorted(printers)))
                    else:
                        LOGGER.warning("No printer named '%s' in CUPS (no queues found)", configured)
            else:
                if (configured and str(configured).lower() != 'default' and configured not in printers
                        and str(configured).lower() != self.name.lower()):
                    LOGGER.info("Using printer queue '%s' (matched from printer_name='%s')",
                                self.name, configured)
                LOGGER.info("Connected to printer '%s' (CUPS)", self.name)

        elif sys.platform == 'win32':
            self._backend = 'windows'
            self.name, win_names = resolve_windows_queue(name)
            if not self.name and configured and str(configured).lower() != 'default':
                LOGGER.warning(
                    "Printer '%s' not found among Windows queues: %s. "
                    "Trying configured name as-is for printto.",
                    configured, ', '.join(sorted(win_names)) if win_names else '(none listed)')
                self.name = str(configured)
            elif not self.name:
                LOGGER.warning(
                    "No Windows printer resolved (set [PRINTER] printer_name to your queue, "
                    "e.g. a substring of 'Canon SELPHY ...').")
            else:
                if (configured and str(configured).lower() != 'default'
                        and self.name not in (configured,)
                        and str(configured).lower() != self.name.lower()):
                    LOGGER.info("Using Windows printer '%s' (matched from printer_name='%s')",
                                self.name, configured)
                LOGGER.info("Connected to printer '%s' (Windows: mspaint/rundll32/printto)", self.name)

        else:
            LOGGER.warning("No printer found (pycups not installed; Windows backend unavailable)")

    def _on_event(self, evt):
        """
        Call for each new printer event.
        """
        LOGGER.info(evt.title)
        pygame.event.post(pygame.event.Event(PRINTER_TASKS_UPDATED, evt=evt))

    def is_installed(self):
        """Return True if printing is available (CUPS or Windows)."""
        return self._backend is not None and self.name is not None

    def is_ready(self):
        """Return False if paper/ink counter is reached or printing is disabled.
        """
        if not self.is_installed():
            return False
        if self.max_pages < 0 or self.count is None:  # No limit
            return True
        return self.count.printed < self.max_pages

    def _render_multicopy_file(self, filename, copies):
        """Build a temporary image with *copies* tiles; caller must delete the path."""
        ext = osp.splitext(filename)[1] or '.jpg'
        fd, tmp = tempfile.mkstemp(prefix='pibooth_print_', suffix=ext)
        os.close(fd)
        picture = Image.open(filename)
        factory = get_picture_factory((picture,) * copies)
        factory.set_margin(2)
        factory.save(tmp)
        return tmp

    def print_file_async(self, filename, copies=1, on_done=None, on_error=None, on_print_ui=None):
        """Windows: run ``print_file`` in a thread so pygame keeps repainting the booth window."""

        def _worker():
            try:
                self.print_file(filename, copies=copies)
                if self._backend == 'windows' and self._windows_use_shell_print and on_print_ui:
                    on_print_ui()
            except Exception as ex:
                LOGGER.error("Print failed: %s", ex, exc_info=True)
                if on_error:
                    on_error(ex)
            else:
                if on_done:
                    on_done()

        if self._backend == 'windows':
            threading.Thread(target=_worker, name='pibooth-print', daemon=True).start()
        else:
            _worker()

    def print_file(self, filename, copies=1):
        """Send a file to the printer (CUPS on Linux, ``printto`` on Windows)."""
        if not self.name:
            raise EnvironmentError("No printer found (check config file or CUPS / Windows printer)")
        if not osp.isfile(filename):
            raise IOError("No such file or directory: {}".format(filename))

        path_to_print = filename
        tmp_multi = None
        if copies > 1:
            tmp_multi = self._render_multicopy_file(filename, copies)
            path_to_print = tmp_multi

        try:
            if self._backend == 'cups':
                if self._notifier and not self._notifier.is_subscribed(self._on_event):
                    self._notifier.subscribe(self._on_event, [event.CUPS_EVT_JOB_COMPLETED,
                                                            event.CUPS_EVT_JOB_CREATED,
                                                            event.CUPS_EVT_JOB_STOPPED,
                                                            event.CUPS_EVT_PRINTER_STATE_CHANGED,
                                                            event.CUPS_EVT_PRINTER_STOPPED])
                self._conn.printFile(
                    self.name, path_to_print, osp.basename(filename), self.options)
                LOGGER.debug("File '%s' sent to the printer with options %s", filename, self.options)

            elif self._backend == 'windows':
                LOGGER.info("Sending '%s' (Windows)", path_to_print)
                if self._windows_use_shell_print:
                    LOGGER.info(
                        "Opening print confirm dialog for '%s' (booth stays on screen)",
                        self.name)
                    try:
                        _windows_print_via_shell(path_to_print, printer_name=self.name)
                        LOGGER.debug("Print confirm UI launched")
                    except OSError as ex:
                        LOGGER.warning("Shell print failed (%s); using mspaint /pt on %r", ex, self.name)
                        _windows_send_to_printer(path_to_print, self.name)
                else:
                    LOGGER.info("Direct print to '%s' (no Windows dialog)", self.name)
                    _windows_send_to_printer(path_to_print, self.name)
                LOGGER.debug("File '%s' print job submitted", filename)
            else:
                raise EnvironmentError("No printer backend active")
        finally:
            if tmp_multi and osp.isfile(tmp_multi):
                try:
                    os.remove(tmp_multi)
                except OSError:
                    pass

    def cancel_all_tasks(self):
        """Cancel all tasks in the queue.
        """
        if not self.name:
            raise EnvironmentError("No printer found (check config file or CUPS config)")
        if self._backend == 'windows':
            raise EnvironmentError("cancel_all_tasks is not supported on Windows printer backend")
        self._conn.cancelAllJobs(self.name)

    def get_all_tasks(self):
        """Return a dict (indexed by job ID) of dicts representing all tasks
        in the queue.
        """
        if not self.name:
            return {}  # No printer found
        if self._backend == 'windows':
            return {}
        return self._conn.getJobs(my_jobs=True, requested_attributes=["job-id", "job-name",
                                                                      "job-uri", "job-state"])

    def quit(self):
        """Do cleanup actions.
        """
        if self._notifier:
            self._notifier.unsubscribe_all()
