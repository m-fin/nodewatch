"""HTTP dashboard: static UI plus /api/status JSON. Binds for LAN viewing."""
import json
import mimetypes
import os
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

from nw.collect import collect_all
from nw.config import load_config
from nw.util import scrub

STATIC_DIR = Path(__file__).resolve().parent / "static"


class SnapshotCache:
    def __init__(self, cfg, interval):
        self.cfg = cfg
        self.interval = max(5, int(interval or 15))
        self.lock = threading.Lock()
        self.data = {"time": 0, "panels": {}}
        self._stop = threading.Event()
        self.thread = threading.Thread(target=self._loop, daemon=True)

    def start(self):
        self.thread.start()
        threading.Thread(target=self.refresh, daemon=True).start()

    def stop(self):
        self._stop.set()

    def refresh(self):
        snap = collect_all(self.cfg)
        with self.lock:
            self.data = snap
        return snap

    def get(self):
        with self.lock:
            return self.data

    def _loop(self):
        while not self._stop.wait(self.interval):
            try:
                self.refresh()
            except Exception:
                pass


def lan_urls(port):
    urls = ["http://127.0.0.1:%s" % port]
    try:
        hostname = socket.gethostname()
        for info in socket.getaddrinfo(hostname, None, socket.AF_INET):
            ip = info[4][0]
            if ip and not ip.startswith("127."):
                url = "http://%s:%s" % (ip, port)
                if url not in urls:
                    urls.append(url)
    except OSError:
        pass
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.connect(("1.1.1.1", 80))
        ip = sock.getsockname()[0]
        sock.close()
        url = "http://%s:%s" % (ip, port)
        if url not in urls:
            urls.append(url)
    except OSError:
        pass
    return urls


def make_handler(snapshot_fn, static_dir=None):
    static_root = Path(static_dir) if static_dir else STATIC_DIR

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):
            return

        def _send(self, code, body, content_type):
            if isinstance(body, str):
                body = body.encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            path = urlparse(self.path).path
            if path == "/api/status":
                payload = scrub(snapshot_fn())
                self._send(200, json.dumps(payload), "application/json; charset=utf-8")
                return
            if path == "/health":
                self._send(200, '{"ok":true}', "application/json; charset=utf-8")
                return
            rel = "index.html" if path in ("/", "/index.html") else path.lstrip("/")
            target = (static_root / rel).resolve()
            try:
                target.relative_to(static_root.resolve())
            except ValueError:
                self._send(403, "forbidden", "text/plain")
                return
            if target.is_file():
                ctype = mimetypes.guess_type(str(target))[0] or "application/octet-stream"
                self._send(200, target.read_bytes(), ctype)
                return
            # tests may omit static files; still serve a tiny page
            if path in ("/", "/index.html"):
                self._send(200, "<!doctype html><title>NodeWatch</title><h1>NodeWatch</h1>",
                           "text/html; charset=utf-8")
                return
            self._send(404, "not found", "text/plain")

    return Handler


def serve(cfg=None, host=None, port=None):
    cfg = cfg or load_config()
    host = host or cfg.get("bind") or "0.0.0.0"
    port = int(port or cfg.get("port") or 8787)
    cache = SnapshotCache(cfg, cfg.get("poll_seconds") or 15)
    cache.start()
    handler = make_handler(cache.get, STATIC_DIR)
    httpd = ThreadingHTTPServer((host, port), handler)
    urls = lan_urls(port)
    print("NodeWatch dashboard", flush=True)
    for url in urls:
        print("  " + url, flush=True)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        cache.stop()
        httpd.server_close()
