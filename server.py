"""Browser Recorder V6: local capture + read-only LAN viewing, one Python process."""
import argparse
from collections import deque
import hashlib
import http.server
import json
from pathlib import Path
import re
import socket
import threading
import time
from urllib.parse import urlsplit, parse_qs
from webm_index import WebMIndex

ROOT = Path(__file__).resolve().parent
MAX_CHUNK = 16 * 1024 * 1024
MAX_JSON = 8192
STALE = 60
MIME = re.compile(r'^video/webm(?:\s*;\s*codecs\s*=\s*"?[a-z0-9., _-]+"?)?$', re.I)
SID = re.compile(r'^[a-zA-Z0-9-]{12,80}$')


class RequestError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


class Session:
    def __init__(self, sid, mime, quality, max_bytes, seconds, now):
        self.sid, self.mime, self.quality = sid, mime, quality
        self.max_bytes, self.seconds = max_bytes, seconds
        self.created = self.last = now
        self.index = WebMIndex()
        self.chunks = deque()  # offset, bytes, received time
        self.end = 0
        self.count = 0
        self.last_hash = None
        self.finished = False
        self.error = ""
        self.resident = 0

    @property
    def base(self):
        return self.chunks[0][0] if self.chunks else self.end

    def append(self, seq, data, now):
        digest = hashlib.sha256(data).digest()
        if seq == self.count - 1 and self.last_hash == digest:
            return self.count  # acknowledgement lost: safe retry
        if self.finished:
            raise RequestError(409, "Recording is closed")
        if seq != self.count:
            raise RequestError(409, f"Expected sequence {self.count}; received {seq}")
        try:
            self.index.feed(data, now)
        except (ValueError, OverflowError) as e:
            self.finished = True
            self.error = "WebM parse failed: " + str(e)
            raise RequestError(422, self.error)
        self.chunks.append((self.end, data, now))
        self.end += len(data)
        self.count += 1
        self.last_hash = digest
        self.last = now
        self.resident += len(data)
        # Retain a bounded history on the VM, regardless of viewer speed.
        while len(self.chunks) > 1 and (self.resident > self.max_bytes or now-self.chunks[0][2] > self.seconds):
            _, old, _ = self.chunks.popleft()
            self.resident -= len(old)
        while self.index.anchors and self.index.anchors[0][0] < self.base:
            self.index.anchors.popleft()
        return self.count

    def describe(self, now, delay):
        anchors = self.index.anchors
        # Choose a recent random access point at least delay seconds behind live.
        chosen = None
        if anchors:
            candidates = [a for a in anchors if a[1] <= self.last - delay]
            chosen = (candidates[-1] if candidates else anchors[0])[0]
        return {"sid": self.sid, "mime": self.mime, "quality": self.quality,
                "finished": self.finished, "error": self.error, "nextSequence": self.count,
                "base": self.base, "end": self.end, "join": chosen,
                "initReady": self.index.init is not None,
                "receivedBytes": self.end, "retainedBytes": self.resident,
                "idleSeconds": round(now-self.last, 1), "historySeconds": self.seconds}

    def read(self, offset):
        if offset < self.base:
            raise RequestError(410, "Requested media aged out; rejoin the live stream")
        if offset > self.end:
            raise RequestError(416, "Offset is beyond the stream")
        if offset == self.end:
            return b"", offset
        for start, data, _ in self.chunks:
            if start <= offset < start + len(data):
                return data[offset-start:], start+len(data)
        raise RequestError(410, "Requested bytes are no longer retained")


class State:
    def __init__(self, max_bytes=96*1024*1024, seconds=120, clock=time.monotonic):
        self.lock = threading.RLock()
        self.session = None
        self.max_bytes, self.seconds, self.clock = max_bytes, seconds, clock

    def start(self, info):
        sid = info.get("sid", "")
        mime = info.get("mime", "")
        quality = info.get("quality", "")
        if not isinstance(sid, str) or not SID.fullmatch(sid):
            raise RequestError(400, "Invalid session ID")
        if not isinstance(mime, str) or not MIME.fullmatch(mime) or len(mime) > 150:
            raise RequestError(400, "Expected a supported WebM video MIME type")
        if not isinstance(quality, str) or len(quality) > 100:
            raise RequestError(400, "Invalid quality")
        with self.lock:
            now = self.clock()
            s = self.session
            if s and s.sid == sid:
                return {"ok": True, "nextSequence": s.count}
            if s and not s.finished and now-s.last < STALE:
                raise RequestError(409, "A recording is already active. Stop it in the original tab.")
            self.session = Session(sid, mime, quality, self.max_bytes, self.seconds, now)
            return {"ok": True, "nextSequence": 0}

    def get(self, sid):
        if not self.session or self.session.sid != sid:
            raise RequestError(404, "Recording not found or replaced")
        return self.session


def lan_ips():
    # Enumerate assigned IPv4 addresses; no external network lookup.
    try:
        return sorted({x[4][0] for x in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET)
                       if not x[4][0].startswith("127.")})
    except OSError:
        return []


class Handler(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def setup(self):
        super().setup()
        self.connection.settimeout(20)

    def log_message(self, *args):
        pass

    def send(self, status, data=b"", ctype="application/octet-stream", extra=None):
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        for key, val in (extra or {}).items():
            self.send_header(key, str(val))
        self.end_headers()
        if data:
            self.wfile.write(data)

    def json(self, status, value):
        self.send(status, json.dumps(value).encode(), "application/json; charset=utf-8")

    def body(self, limit):
        if self.headers.get("Transfer-Encoding"):
            self.close_connection = True
            raise RequestError(400, "Expected Content-Length")
        try:
            n = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            self.close_connection = True
            raise RequestError(400, "Invalid body length")
        if not 0 < n <= limit:
            self.close_connection = True
            raise RequestError(413, "Invalid or oversized request")
        data = self.rfile.read(n)
        if len(data) != n:
            self.close_connection = True
            raise RequestError(400, "Incomplete upload")
        return data

    def run(self, method):
        try:
            u = urlsplit(self.path)
            q = parse_qs(u.query)
            def arg(name, default=""):
                return q.get(name, [default])[0]
            def number(name, default=None):
                try:
                    n = int(arg(name, default))
                    if n < 0: raise ValueError
                    return n
                except (TypeError, ValueError):
                    raise RequestError(400, "Invalid " + name)
            state = self.server.state
            local = self.server.capture
            if method == "POST":
                if not local:
                    self.close_connection = True
                    raise RequestError(405, "Viewer server is read-only")
                # A normal browser cannot cross-post arbitrary media from an unrelated origin.
                origin = self.headers.get("Origin")
                allowed = {f"http://localhost:{self.server.server_port}", f"http://127.0.0.1:{self.server.server_port}"}
                if origin and origin not in allowed:
                    self.close_connection = True
                    raise RequestError(403, "Open the recorder on this VM")
                if u.path == "/api/start":
                    try:
                        obj = json.loads(self.body(MAX_JSON))
                        if not isinstance(obj, dict): raise ValueError
                    except (ValueError, UnicodeError):
                        raise RequestError(400, "Invalid JSON")
                    return self.json(200, state.start(obj))
                if u.path == "/api/chunk":
                    data = self.body(MAX_CHUNK)
                    with state.lock:
                        s = state.get(arg("sid"))
                        next_seq = s.append(number("seq"), data, state.clock())
                    return self.json(200, {"ok": True, "nextSequence": next_seq})
                if u.path == "/api/finish":
                    self.body(MAX_JSON)
                    with state.lock:
                        s = state.get(arg("sid"))
                        if number("seq") != s.count:
                            raise RequestError(409, "Not all chunks have been acknowledged")
                        s.finished = True
                    return self.json(200, {"ok": True})
                self.close_connection = True
                raise RequestError(404, "Not found")
            if u.path == "/" or u.path == "/index.html":
                name = "recorder.html" if local else "viewer.html"
                return self.send(200, (ROOT/name).read_bytes(), "text/html; charset=utf-8")
            if u.path == "/api/info" and local:
                return self.json(200, {"viewerPort": self.server.viewer_port, "ips":lan_ips()})
            if u.path == "/api/live":
                delay = min(30, max(3, number("delay", "10")))
                with state.lock:
                    s = state.session
                    obj = s.describe(state.clock(), delay) if s else None
                return self.json(200, {"live": obj})
            if u.path == "/api/init":
                with state.lock:
                    s = state.get(arg("sid"))
                    data = s.index.init
                return self.send(200, data) if data else self.send(204)
            if u.path == "/api/read":
                with state.lock:
                    s = state.get(arg("sid"))
                    data, nxt = s.read(number("offset"))
                return self.send(200 if data else 204, data, extra={"X-Next-Offset": nxt})
            raise RequestError(404, "Not found")
        except RequestError as e:
            self.json(e.status, {"ok": False, "error": str(e)})
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, TimeoutError):
            self.close_connection = True
        except Exception as e:
            print("Request failed:", repr(e), flush=True)
            try:
                self.json(500, {"ok": False, "error": "Server error; see VM console"})
            except OSError:
                self.close_connection = True

    def do_GET(self):
        self.run("GET")

    def do_POST(self):
        self.run("POST")


class Server(http.server.ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, address, state, capture, viewer_port=8824):
        self.state, self.capture, self.viewer_port = state, capture, viewer_port
        super().__init__(address, Handler)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--capture-port", type=int, default=8823)
    p.add_argument("--viewer-port", type=int, default=8824)
    p.add_argument("--viewer-bind", default="0.0.0.0")
    p.add_argument("--buffer-mib", type=int, default=96)
    p.add_argument("--history-seconds", type=int, default=120)
    p.add_argument("--open", action="store_true", help="Open the local recorder when ready")
    args = p.parse_args()
    if not 32 <= args.buffer_mib <= 1024 or not 30 <= args.history_seconds <= 600:
        p.error("buffer-mib 32–1024; history-seconds 30–600")
    state = State(args.buffer_mib*1024*1024, args.history_seconds)
    with Server(("127.0.0.1", args.capture_port), state, True, args.viewer_port) as capture:
        with Server((args.viewer_bind, args.viewer_port), state, False) as viewer:
            worker = threading.Thread(target=capture.serve_forever, daemon=True)
            worker.start()
            print("Browser Recorder V6 — experimental buffered live streaming", flush=True)
            print(f"Recorder on VM: http://localhost:{args.capture_port}/", flush=True)
            for ip in lan_ips() or ["<VM-IP>"]:
                print(f"Viewer on Windows 10: http://{ip}:{args.viewer_port}/", flush=True)
            print(f"RAM history limit: {args.buffer_mib} MiB / {args.history_seconds} s. Leave this window open.", flush=True)
            if args.open:
                import webbrowser
                webbrowser.open(f"http://localhost:{args.capture_port}/")
            try:
                viewer.serve_forever()
            except KeyboardInterrupt:
                print("\nStopped.")
            finally:
                capture.shutdown()


if __name__ == "__main__":
    main()
