#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Local Web Tool Starter — a small, dependency-free shell for local desktop tools.

Patterns kept from the reference app:
  * stdlib ThreadingHTTPServer bound to 127.0.0.1 only;
  * optional Chrome/Edge --app window with a dedicated, disposable profile;
  * Range-capable streaming endpoint (audio/files);
  * tiny server-rendered preview images + lazy loading in the browser;
  * one JSON state file; never writes the user's source directory.

Replace DEMO_TONES / scan_items() with your own read-only data source.
"""
from __future__ import annotations

import argparse
import errno
import hashlib
import json
import math
import os
import struct
import subprocess
import sys
import threading
import time
import wave
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlparse

APP_DIR = Path(__file__).resolve().parent
WEB_DIR = APP_DIR / 'web'
VAR_DIR = APP_DIR / 'var'
DEMO_DIR = APP_DIR / 'demo'
STATE_FILE = VAR_DIR / 'state.json'
STATE_LOCK = threading.Lock()
SERVER = None
TITLE = 'Local Web Tool'
ROOT = DEMO_DIR
ITEMS = {}
ITEMS_ORDER = []

DEMO_TONES = [
    ('warm-pad-a.wav', 196.0), ('warm-pad-e.wav', 246.94), ('warm-pad-g.wav', 293.66),
    ('warm-pad-c.wav', 329.63), ('warm-pad-d.wav', 392.0), ('warm-pad-f.wav', 440.0),
]


def log(*a):
    print(*a, flush=True)


def ensure_demo():
    """Generate a few tiny synthetic WAVs so the starter runs out of the box."""
    DEMO_DIR.mkdir(parents=True, exist_ok=True)
    for name, freq in DEMO_TONES:
        p = DEMO_DIR / name
        if p.is_file():
            continue
        sr, seconds = 22050, 1.8
        n = int(sr * seconds)
        with wave.open(str(p), 'wb') as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(sr)
            frames = bytearray()
            for i in range(n):
                t = i / sr
                fade = min(1.0, t / 0.12, (seconds - t) / 0.2)
                env = fade * (0.62 + 0.38 * math.sin(2 * math.pi * 0.7 * t))
                val = int(5200 * env * (math.sin(2 * math.pi * freq * t) + 0.25 * math.sin(2 * math.pi * freq * 2 * t)))
                frames += struct.pack('<h', max(-32768, min(32767, val)))
            w.writeframes(bytes(frames))


def scan_items(root: Path):
    """Read-only directory scan. Returns (ordered ids, {id: item})."""
    items, order = {}, []
    if not root.is_dir():
        return order, items
    for p in sorted(root.rglob('*')):
        if not p.is_file() or p.suffix.lower() not in ('.wav', '.mp3', '.flac', '.ogg'):
            continue
        try:
            rel = p.relative_to(root).as_posix()
            st = p.stat()
        except OSError:
            continue
        ident = hashlib.sha1(rel.encode('utf-8')).hexdigest()[:10]
        hue = int(hashlib.sha1(('hue:' + rel).encode('utf-8')).hexdigest()[:3], 16) % 360
        item = {'id': ident, 'name': p.stem, 'kind': p.suffix.lower().lstrip('.'), 'size': st.st_size,
                'hue': hue, 'url': f'/api/stream/{ident}', 'art': f'/api/art/{ident}'}
        items[ident] = dict(item, _path=str(p))
        order.append(ident)
    return order, items


def public_item(it):
    return {k: v for k, v in it.items() if not k.startswith('_')}


def default_state():
    return {'notes': '', 'plays': 0, 'last_id': None}


def load_state():
    try:
        obj = json.loads(STATE_FILE.read_text(encoding='utf-8'))
        if isinstance(obj, dict):
            d = default_state()
            d['notes'] = str(obj.get('notes', ''))[:8000]
            d['plays'] = int(obj.get('plays', 0))
            d['last_id'] = obj.get('last_id')
            return d
    except Exception:
        pass
    return default_state()


def save_state(d):
    VAR_DIR.mkdir(parents=True, exist_ok=True)
    tmp = STATE_FILE.with_suffix('.tmp')
    tmp.write_text(json.dumps(d, ensure_ascii=False, indent=2), encoding='utf-8')
    os.replace(tmp, STATE_FILE)


STATE = default_state()


class Handler(BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'
    server_version = 'LocalWebTool/1.0'

    def log_message(self, fmt, *args):
        if os.environ.get('LOCAL_WEB_TOOL_LOG') == '1':
            log('[http] ' + (fmt % args))

    def _send(self, status, body, ctype='application/json; charset=utf-8', extra=None, head=False):
        self.send_response(status)
        self.send_header('Content-Type', ctype)
        self.send_header('Content-Length', str(len(body)))
        self.send_header('X-Content-Type-Options', 'nosniff')
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if not head:
            try:
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                pass

    def _json(self, obj, status=200):
        self._send(status, json.dumps(obj, ensure_ascii=False).encode('utf-8'), extra={'Cache-Control': 'no-store'}, head=self.command == 'HEAD')

    def _err(self, msg, status=400):
        self._json({'ok': False, 'error': msg}, status)

    def _read_json(self):
        try:
            n = int(self.headers.get('Content-Length', '0') or 0)
        except ValueError:
            n = 0
        if n > 64 * 1024:
            raise ValueError('body too large')
        raw = self.rfile.read(n) if n else b'{}'
        obj = json.loads(raw.decode('utf-8') or '{}')
        if not isinstance(obj, dict):
            raise ValueError('JSON object required')
        return obj

    def do_GET(self):
        self._route(head=False)

    def do_HEAD(self):
        self._route(head=True)

    def do_POST(self):
        try:
            body = self._read_json()
        except Exception as e:
            return self._err('bad JSON: ' + str(e), 400)
        if self.path == '/api/state':
            with STATE_LOCK:
                notes = body.get('notes')
                if isinstance(notes, str):
                    STATE['notes'] = notes[:8000]
                played = body.get('played_id')
                if played in ITEMS:
                    STATE['plays'] = int(STATE.get('plays', 0)) + 1
                    STATE['last_id'] = played
                save_state(STATE)
                snap = dict(STATE)
            return self._json({'ok': True, 'state': snap})
        if self.path == '/api/shutdown':
            self._json({'ok': True, 'bye': True})
            threading.Thread(target=lambda: (time.sleep(0.2), SERVER.shutdown() if SERVER else None), daemon=True).start()
            return
        self._err('not found', 404)

    def _route(self, head=False):
        parsed = urlparse(self.path)
        path = unquote(parsed.path)
        try:
            if path == '/api/info':
                return self._json({'ok': True, 'title': TITLE, 'items': [public_item(ITEMS[i]) for i in ITEMS_ORDER],
                                   'root': ROOT.name, 'pages': 'web/', 'state_url': '/api/state'})
            if path == '/api/state':
                with STATE_LOCK:
                    return self._json({'ok': True, 'state': dict(STATE)})
            if path.startswith('/api/stream/'):
                return self._stream(path.split('/')[-1], head)
            if path.startswith('/api/art/'):
                return self._art(path.split('/')[-1], head)
            if path.startswith('/static/'):
                return self._static(path[len('/static/'):], head)
            if path in ('/', '/index.html'):
                return self._static('index.html', head)
            return self._err('not found', 404)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            pass

    def _static(self, rel, head=False):
        rel = rel.replace('\\', '/').lstrip('/')
        if '..' in rel.split('/'):
            return self._err('bad path', 400)
        fp = (WEB_DIR / rel).resolve()
        try:
            fp.relative_to(WEB_DIR.resolve())
        except ValueError:
            return self._err('bad path', 400)
        if not fp.is_file():
            return self._err('not found', 404)
        ctype = {'html': 'text/html; charset=utf-8', 'css': 'text/css; charset=utf-8', 'js': 'text/javascript; charset=utf-8', 'svg': 'image/svg+xml'}.get(fp.suffix.lstrip('.'), 'application/octet-stream')
        self._send(200, fp.read_bytes(), ctype, {'Cache-Control': 'no-cache'}, head)

    def _art(self, ident, head=False):
        """Tiny deterministic SVG preview. Swap for a server-side raster thumbnail cache."""
        it = ITEMS.get(ident)
        if not it:
            return self._err('not found', 404)
        h = it['hue']
        svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 96 96">'
               f'<defs><radialGradient id="g" cx="28%" cy="22%" r="90%"><stop offset="0" stop-color="hsl({h},85%,72%)"/>'
               f'<stop offset=".55" stop-color="hsl({(h+35)%360},72%,46%)"/><stop offset="1" stop-color="hsl({(h+80)%360},55%,22%)"/></radialGradient></defs>'
               f'<rect width="96" height="96" rx="18" fill="url(#g)"/>'
               f'<path d="M40 60V34l24-5v24" fill="none" stroke="rgba(255,255,255,.85)" stroke-width="4" stroke-linecap="round" stroke-linejoin="round"/>'
               f'<circle cx="35" cy="62" r="6" fill="rgba(255,255,255,.9)"/><circle cx="59" cy="55" r="6" fill="rgba(255,255,255,.9)"/></svg>').encode('utf-8')
        self._send(200, svg, 'image/svg+xml', {'Cache-Control': 'public, max-age=3600'}, head)

    def _stream(self, ident, head=False):
        it = ITEMS.get(ident)
        if not it:
            return self._err('not found', 404)
        fp = Path(it['_path'])
        try:
            total = fp.stat().st_size
        except OSError:
            return self._err('gone', 404)
        start, end = 0, total - 1
        status = 200
        rng = self.headers.get('Range')
        if rng:
            import re
            m = re.match(r'^bytes=(\d*)-(\d*)$', rng.strip())
            if m:
                a, b = m.groups()
                if a == '' and b:
                    start = max(0, total - int(b)); end = total - 1
                else:
                    start = int(a) if a else 0
                    end = int(b) if b else total - 1
                if start >= total or end < start:
                    self.send_response(416); self.send_header('Content-Range', f'bytes */{total}'); self.send_header('Content-Length', '0'); self.end_headers(); return
                end = min(end, total - 1); status = 206
        length = end - start + 1
        self.send_response(status)
        self.send_header('Content-Type', 'audio/wav' if it['kind'] == 'wav' else 'application/octet-stream')
        self.send_header('Content-Length', str(length))
        self.send_header('Accept-Ranges', 'bytes')
        if status == 206:
            self.send_header('Content-Range', f'bytes {start}-{end}/{total}')
        self.end_headers()
        if head:
            return
        try:
            with open(fp, 'rb') as f:
                f.seek(start)
                left = length
                while left > 0:
                    chunk = f.read(min(128 * 1024, left))
                    if not chunk:
                        break
                    self.wfile.write(chunk); left -= len(chunk)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            pass


class ToolServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def handle_error(self, request, client_address):
        if sys.exc_info()[0] in (ConnectionAbortedError, ConnectionResetError, BrokenPipeError, TimeoutError):
            return
        super().handle_error(request, client_address)


def find_browser():
    cands = [os.environ.get('LOCAL_WEB_TOOL_BROWSER', '')]
    if os.name == 'nt':
        cands += [os.path.expandvars(r'%ProgramFiles%\Google\Chrome\Application\chrome.exe'),
                  os.path.expandvars(r'%ProgramFiles(x86)%\Google\Chrome\Application\chrome.exe'),
                  os.path.expandvars(r'%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe'),
                  os.path.expandvars(r'%ProgramFiles%\Microsoft\Edge\Application\msedge.exe')]
    else:
        cands += ['/usr/bin/google-chrome', '/usr/bin/chromium', '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome']
    return next((c for c in cands if c and os.path.isfile(c)), None)


def open_window(url, width=1280, height=860):
    exe = find_browser()
    if not exe:
        return False
    VAR_DIR.mkdir(parents=True, exist_ok=True)
    args = [exe, f'--app={url}', f'--user-data-dir={VAR_DIR / "browser-profile"}', '--no-first-run', '--no-default-browser-check', f'--window-size={width},{height}']
    flags = subprocess.CREATE_NEW_PROCESS_GROUP if os.name == 'nt' else 0
    subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=flags)
    return True


def main():
    global SERVER, TITLE, ROOT, ITEMS_ORDER, ITEMS, STATE
    try:
        sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    except Exception:
        pass
    ap = argparse.ArgumentParser(description='Local Web Tool Starter')
    ap.add_argument('--port', type=int, default=int(os.environ.get('LOCAL_WEB_TOOL_PORT', '8765')))
    ap.add_argument('--root', default=None, help='read-only media folder (default: generated demo tones)')
    ap.add_argument('--title', default=os.environ.get('LOCAL_WEB_TOOL_TITLE', 'Local Web Tool'))
    ap.add_argument('--open', action='store_true')
    a = ap.parse_args()
    TITLE = a.title
    if a.root:
        ROOT = Path(a.root).expanduser().resolve()
    else:
        ensure_demo(); ROOT = DEMO_DIR
    ITEMS_ORDER, ITEMS = scan_items(ROOT)
    VAR_DIR.mkdir(parents=True, exist_ok=True)
    STATE = load_state()
    port = a.port
    for attempt in range(20):
        try:
            SERVER = ToolServer(('127.0.0.1', port), Handler); break
        except OSError as e:
            if e.errno in (errno.EADDRINUSE, 10048, 98): port += 1; continue
            raise
    url = f'http://127.0.0.1:{port}/'
    log(f'{TITLE}: {len(ITEMS_ORDER)} item(s) from {ROOT}')
    log(f'ready: {url}  (Ctrl+C to stop; keep this window open while using the app)')
    if a.open and not open_window(url):
        log('No Chrome/Edge found. Open the URL manually.')
    try:
        SERVER.serve_forever(poll_interval=0.3)
    except KeyboardInterrupt:
        pass
    finally:
        SERVER.server_close()
    log('bye')


if __name__ == '__main__':
    main()
