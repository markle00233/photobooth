#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Serve frame-picker UI and composite photos with pibooth frame slots."""

from __future__ import print_function

import argparse
import cgi
import json
import mimetypes
import os
import os.path as osp
import sys
import uuid
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import unquote, urlparse

_SCRIPT_DIR = osp.dirname(osp.abspath(__file__))
_REPO_ROOT = osp.normpath(osp.join(_SCRIPT_DIR, '..', '..'))
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from PIL import Image  # noqa: E402

from pibooth.pictures.frame_composite import (  # noqa: E402
    composite_captures_on_frame_slots,
    frame_photo_group_number,
    list_frame_image_paths,
    load_frame_slots_json,
)

STATIC_DIR = osp.join(_SCRIPT_DIR, 'static')
IMAGE_EXTS = {'.jpg', '.jpeg', '.png', '.webp', '.gif', '.bmp'}
DEFAULT_PHOTOS = osp.expanduser(r'~\Pictures\2026_05_29')
DEFAULT_FRAMES = osp.join(_REPO_ROOT, 'pibooth', 'frame')
# Frame filename hint for auto-select (e.g. design nicknamed "Japanese Podcast")
CONFIG = {'frame_hint': 'japanese'}


def _safe_join(root, rel):
    root = osp.abspath(root)
    path = osp.abspath(osp.join(root, rel.replace('/', osp.sep)))
    if not path.startswith(root + osp.sep) and path != root:
        raise ValueError('path outside root')
    return path


def _list_images(directory):
    if not osp.isdir(directory):
        return []
    out = []
    for root, _dirs, files in os.walk(directory):
        for name in sorted(files):
            if osp.splitext(name)[1].lower() in IMAGE_EXTS:
                full = osp.join(root, name)
                rel = osp.relpath(full, directory).replace('\\', '/')
                out.append({
                    'name': name,
                    'rel': rel,
                    'url': '/photos/' + rel,
                    'size': osp.getsize(full),
                })
    return out


def _list_frames(directory):
    paths = list_frame_image_paths(directory)
    out = []
    for p in paths:
        rel = osp.relpath(p, directory).replace('\\', '/')
        group = frame_photo_group_number(p)
        slots = None
        if group:
            loaded = load_frame_slots_json(p, capture_count=group)
            if loaded and len(loaded) >= group:
                slots = [list(s) for s in loaded[:group]]
        out.append({
            'name': osp.basename(p),
            'rel': rel,
            'url': '/frames/' + rel,
            'group': group,
            'slots': slots,
            'hint_match': CONFIG['frame_hint'] in rel.lower(),
        })
    return out


class _MinimalCfg(object):
    """Enough of pibooth config for :func:`composite_captures_on_frame_slots`."""

    _opts = {
        ('PICTURE', 'custom_frame_photos_under_decorations'): True,
        ('PICTURE', 'captures_cropping'): True,
        ('PICTURE', 'custom_frame_crop_slots'): True,
    }

    def has_option(self, section, option):
        return (section, option) in self._opts

    def getboolean(self, section, option):
        return bool(self._opts.get((section, option), False))

    def gettyped(self, section, option):
        return self._opts.get((section, option))


def _minimal_cfg():
    return _MinimalCfg()


class Handler(BaseHTTPRequestHandler):
    photos_dir = DEFAULT_PHOTOS
    frames_dir = DEFAULT_FRAMES
    upload_dir = None

    def log_message(self, fmt, *args):
        print('[frame-picker] ' + (fmt % args))

    def _send_json(self, data, status=200):
        body = json.dumps(data, ensure_ascii=False).encode('utf-8')
        self.send_response(status)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _send_bytes(self, data, content_type):
        self.send_response(200)
        self.send_header('Content-Type', content_type)
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _read_json_body(self):
        length = int(self.headers.get('Content-Length', 0))
        raw = self.rfile.read(length) if length else b'{}'
        return json.loads(raw.decode('utf-8') or '{}')

    def do_GET(self):
        parsed = urlparse(self.path)
        path = unquote(parsed.path)

        if path in ('/', '/index.html'):
            return self._serve_static('index.html', 'text/html; charset=utf-8')
        if path.startswith('/static/'):
            name = path[len('/static/'):]
            return self._serve_static(name, None)
        if path == '/api/photos':
            return self._send_json({
                'dir': self.photos_dir,
                'items': _list_images(self.photos_dir),
            })
        if path == '/api/frames':
            return self._send_json({
                'dir': self.frames_dir,
                'hint': CONFIG['frame_hint'],
                'items': _list_frames(self.frames_dir),
            })
        if path.startswith('/photos/'):
            rel = path[len('/photos/'):]
            fp = _safe_join(self.photos_dir, rel)
            return self._serve_file(fp)
        if path.startswith('/frames/'):
            rel = path[len('/frames/'):]
            fp = _safe_join(self.frames_dir, rel)
            return self._serve_file(fp)
        self.send_error(404)

    def do_POST(self):
        parsed = urlparse(self.path)
        if parsed.path == '/api/composite':
            return self._api_composite()
        if parsed.path == '/api/upload':
            return self._api_upload()
        self.send_error(404)

    def _serve_static(self, name, content_type):
        fp = osp.join(STATIC_DIR, name)
        if not osp.isfile(fp):
            self.send_error(404)
            return
        if content_type is None:
            content_type = mimetypes.guess_type(fp)[0] or 'application/octet-stream'
        with open(fp, 'rb') as f:
            self._send_bytes(f.read(), content_type)

    def _serve_file(self, fp):
        if not osp.isfile(fp):
            self.send_error(404)
            return
        ctype = mimetypes.guess_type(fp)[0] or 'application/octet-stream'
        with open(fp, 'rb') as f:
            self._send_bytes(f.read(), ctype)

    def _api_upload(self):
        try:
            ctype = self.headers.get('Content-Type', '')
            if 'multipart/form-data' not in ctype:
                return self._send_json({'error': 'multipart/form-data required'}, 400)
            form = cgi.FieldStorage(
                fp=self.rfile,
                headers=self.headers,
                environ={
                    'REQUEST_METHOD': 'POST',
                    'CONTENT_TYPE': ctype,
                },
            )
            saved = []
            if 'files' in form:
                items = form['files']
                if not isinstance(items, list):
                    items = [items]
            else:
                items = []
            for item in items:
                if not item.filename:
                    continue
                ext = osp.splitext(item.filename)[1].lower() or '.jpg'
                if ext not in IMAGE_EXTS:
                    ext = '.jpg'
                name = 'upload_{}{}'.format(uuid.uuid4().hex[:10], ext)
                dest = osp.join(self.photos_dir, name)
                with open(dest, 'wb') as out:
                    out.write(item.file.read())
                saved.append({
                    'name': name,
                    'rel': name,
                    'url': '/photos/' + name,
                })
            return self._send_json({'ok': True, 'items': saved})
        except Exception as ex:
            return self._send_json({'error': str(ex)}, 500)

    def _api_composite(self):
        try:
            data = self._read_json_body()
            photo_rels = data.get('photos') or []
            frame_rel = data.get('frame')
            if not photo_rels or not frame_rel:
                return self._send_json({'error': 'photos and frame required'}, 400)

            captures = []
            for rel in photo_rels:
                fp = _safe_join(self.photos_dir, rel)
                captures.append(Image.open(fp))

            frame_path = _safe_join(self.frames_dir, frame_rel)
            group = frame_photo_group_number(frame_path)
            if group is not None and len(captures) != group:
                return self._send_json({
                    'error': 'Frame cần {} ảnh, bạn đã chọn {}'.format(group, len(captures)),
                }, 400)

            cfg = _minimal_cfg()
            out = composite_captures_on_frame_slots(
                frame_path, captures, cfg, slots=None, crop=True)
            import io
            buf = io.BytesIO()
            out.save(buf, format='JPEG', quality=92)
            b64 = __import__('base64').standard_b64encode(buf.getvalue()).decode('ascii')
            return self._send_json({'ok': True, 'image': 'data:image/jpeg;base64,' + b64})
        except Exception as ex:
            return self._send_json({'error': str(ex)}, 500)


def main():
    parser = argparse.ArgumentParser(description='Frame picker local server')
    parser.add_argument('--host', default='127.0.0.1')
    parser.add_argument('--port', type=int, default=8765)
    parser.add_argument('--photos', default=DEFAULT_PHOTOS,
                        help='Folder with captures (default: ~/Pictures/2026_05_29)')
    parser.add_argument('--frames', default=DEFAULT_FRAMES)
    parser.add_argument('--frame-hint', default=CONFIG['frame_hint'],
                        help='Substring to auto-highlight default frame')
    args = parser.parse_args()

    CONFIG['frame_hint'] = args.frame_hint.lower()

    Handler.photos_dir = osp.abspath(args.photos)
    Handler.frames_dir = osp.abspath(args.frames)
    os.makedirs(Handler.photos_dir, exist_ok=True)

    httpd = HTTPServer((args.host, args.port), Handler)
    url = 'http://{}:{}/'.format(args.host, args.port)
    print('Frame picker: {}'.format(url))
    print('  Photos: {}'.format(Handler.photos_dir))
    print('  Frames: {}'.format(Handler.frames_dir))
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print('\nStopped.')


if __name__ == '__main__':
    main()
