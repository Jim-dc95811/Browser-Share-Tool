"""Private V6.1 regression tests. No internet or optional packages required."""
import base64
import hashlib
import http.client
import json
from pathlib import Path
import re
import socket
import threading
import time
import unittest
from server import Server, State, Session, RequestError, MAX_READ, MAX_CHUNKS, MAX_CHUNK
from webm_index import WebMIndex, MAX_ANCHORS

class Clock:
    def __init__(self): self.t = 100.0
    def __call__(self): return self.t

class HTTPTests(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        self.state = State(clock=self.clock, idle_expiry=60)
        self.a = Server(("127.0.0.1", 0), self.state, True)
        self.b = Server(("127.0.0.1", 0), self.state, False, max_connections=2, viewer_hosts=("alias.test",))
        for srv in (self.a, self.b):
            threading.Thread(target=srv.serve_forever, kwargs={"poll_interval": .02}, daemon=True).start()
        self.sid = "hardening-session-123"
        self.start = json.dumps({"sid": self.sid, "mime": "video/webm;codecs=vp8,opus"}).encode()

    def tearDown(self):
        for srv in (self.a, self.b):
            srv.shutdown()
            srv.server_close()

    def req(self, srv, path, method="GET", body=None, headers=None):
        c = http.client.HTTPConnection("127.0.0.1", srv.server_port, timeout=4)
        try:
            c.request(method, path, body, headers or {})
            r = c.getresponse()
            return r.status, dict(r.getheaders()), r.read()
        finally:
            c.close()

    def raw(self, srv, request):
        with socket.create_connection(srv.server_address,timeout=4) as c:
            c.sendall(request)
            c.shutdown(socket.SHUT_WR)
            response = bytearray()
            while True:
                try: b = c.recv(65536)
                except ConnectionResetError: break
                if not b: break
                response.extend(b)
            return bytes(response)

    def host(self, srv): return f"127.0.0.1:{srv.server_port}"

    def test_camera_page_is_publisher_only(self):
        status, headers, body = self.req(self.a, "/camera")
        self.assertEqual(status, 200)
        self.assertEqual(headers["Permissions-Policy"], "camera=(self), microphone=(self)")
        self.assertIn(b"getUserMedia", body)
        script = re.search(r"<script>(.*?)</script>", body.decode().replace("\r\n", "\n").replace("\r", "\n"), re.S).group(1)
        digest = base64.b64encode(hashlib.sha256(script.encode()).digest()).decode()
        self.assertIn("'sha256-"+digest+"'", headers["Content-Security-Policy"])
        self.assertIn("frame-ancestors 'none'", headers["Content-Security-Policy"])
        self.assertEqual(self.req(self.b, "/camera")[0], 404)
        self.assertEqual(self.req(self.a, "/camera?test=1")[0], 400)
        for srv in (self.a, self.b):
            self.assertEqual(self.req(srv, "/")[1]["Permissions-Policy"], "camera=(), microphone=()")

    def test_normal_browser_headers_and_csp(self):
        for srv in (self.a, self.b):
            status, headers, body = self.req(srv, "/")
            self.assertEqual(status, 200)
            self.assertEqual(headers["X-Content-Type-Options"],"nosniff")
            self.assertEqual(headers["X-Frame-Options"],"DENY")
            self.assertEqual(headers["Cross-Origin-Resource-Policy"],"same-origin")
            self.assertEqual(headers["Cache-Control"],"no-store")
            self.assertNotIn("Python", headers["Server"])
            csp = headers["Content-Security-Policy"]
            self.assertIn("frame-ancestors 'none'",csp)
            self.assertIn("media-src 'self' blob:",csp)
            scripts = re.findall(r"<script(?:\s[^>]*)?>(.*?)</script\s*>",body.decode().replace("\r\n","\n").replace("\r","\n"),re.I|re.S)
            self.assertEqual(len(scripts),1)
            for script in scripts:
                h = base64.b64encode(hashlib.sha256(script.encode()).digest()).decode()
                self.assertIn("'sha256-"+h+"'",csp)
        same = {"Origin":"http://"+self.host(self.a), "Sec-Fetch-Site":"same-origin"}
        self.assertEqual(self.req(self.a,"/api/start","POST",self.start,same)[0],200)
        self.assertEqual(self.req(self.b,"/api/live",headers={"Sec-Fetch-Site":"same-origin"})[0],200)
        self.assertEqual(self.req(self.b,"/",headers={"Host":f"alias.test:{self.b.server_port}"})[0],200)
        self.assertEqual(self.req(self.b,"/api/start","POST",self.start)[0],405)
        self.assertEqual(self.req(self.b,"/server.py")[0],404)
        self.assertEqual(self.req(self.b,"/../LICENSE")[0],404)

    def test_host_and_origin_rejections(self):
        for srv in (self.a,self.b):
            self.assertEqual(self.req(srv,"/api/live",headers={"Host":f"untrusted.test:{srv.server_port}"})[0],403)
            self.assertEqual(self.req(srv,"/api/live",headers={"Origin":"http://untrusted.test"})[0],403)
            self.assertEqual(self.req(srv,"/api/live",headers={"Sec-Fetch-Site":"cross-site"})[0],403)
            self.assertEqual(self.req(srv,"/",headers={"Sec-Fetch-Site":"cross-site","Sec-Fetch-Mode":"navigate"})[0],200)
            raw = self.raw(srv,b"GET /api/live HTTP/1.1\r\nConnection: close\r\n\r\n")
            self.assertIn(b"400 Bad Request",raw)
            raw = self.raw(srv,(f"GET /api/live HTTP/1.1\r\nHost: {self.host(srv)}\r\nHost: {self.host(srv)}\r\n\r\n").encode())
            self.assertIn(b"400 Bad Request",raw)
        self.assertEqual(self.req(self.a,"/api/start","POST",self.start,{"Origin":"http://untrusted.test"})[0],403)
        self.assertIsNone(self.state.session)
        self.assertEqual(self.req(self.a,"/api/start","POST",self.start,{"Sec-Fetch-Site":"same-site"})[0],403)

    def test_strict_query_and_framing(self):
        for path in ("/api/live?delay=5&delay=10", "/api/live?extra=1",
                     "/api/live?delay=-1", "/api/live?delay=9007199254740992",
                     "/api/read?sid=x", "/api/live?delay", "/api/live?delay=",
                     "/api/live?"+ "&".join("a%d=x"%n for n in range(9))):
            with self.subTest(path=path):
                self.assertEqual(self.req(self.b,path)[0],400)
        self.assertEqual(self.req(self.b,"/api/live?"+"a"*4096)[0],414)
        self.assertEqual(self.req(self.b,"/api/live","GET",b"x")[0],400)
        host = self.host(self.a)
        for framing, status in [
            ("Content-Length: 2\r\nContent-Length: 2",400),
            ("Transfer-Encoding: chunked\r\nContent-Length: 2",400),
            ("Content-Length: +2",400),
            ("Content-Length: 8193",413),
        ]:
            req = f"POST /api/start HTTP/1.1\r\nHost: {host}\r\n{framing}\r\n\r\n{{}}".encode()
            response=self.raw(self.a,req)
            self.assertEqual(response.split(b" ", 2)[:2],[b"HTTP/1.1",str(status).encode()],response)
            self.assertIn(b"Connection: close",response)
        response=self.raw(self.a,(f"POST /api/start HTTP/1.1\r\nHost: {host}\r\nExpect: 100-continue\r\nContent-Length: 2\r\n\r\n").encode())
        self.assertIn(b"417 Expectation Failed",response)
        self.assertNotIn(b"100 Continue",response)
        self.assertEqual(self.req(self.a,"/api/start","POST",b"["*2000+b"]"*2000)[0],400)
        self.assertIsNone(self.state.session)

    def test_connection_cap_and_recovery(self):
        # Two keep-alive sockets occupy the two viewer slots deterministically.
        open_conns = []
        try:
            for _ in range(2):
                c=http.client.HTTPConnection("127.0.0.1",self.b.server_port,timeout=3)
                open_conns.append(c)
                c.request("GET","/api/live")
                r=c.getresponse()
                self.assertEqual(r.status,200);r.read()
            with socket.create_connection(self.b.server_address,timeout=3) as extra:
                # At capacity rejection occurs before another worker is spawned.
                self.assertIn(b"503 Service Unavailable",extra.recv(4096))
            self.assertEqual(self.req(self.a,"/api/start","POST",self.start)[0],200)
        finally:
            for c in open_conns:c.close()
        deadline=time.monotonic()+3
        while True:
            try:
                if self.req(self.b,"/api/live")[0]==200: break
            except (OSError,http.client.HTTPException): pass
            if time.monotonic()>deadline:self.fail("Connection slot not returned")
            time.sleep(.02)

    def test_idle_expiry_background_and_finish_grace(self):
        self.assertEqual(self.req(self.a,"/api/start","POST",self.start)[0],200)
        self.clock.t += 50
        self.assertEqual(self.req(self.a,"/api/finish?sid="+self.sid+"&seq=0","POST",b"{}")[0],200)
        self.clock.t += 20
        self.assertEqual(json.loads(self.req(self.b,"/api/live")[2])["live"]["sid"],self.sid)
        self.clock.t += 41
        deadline=time.monotonic()+2
        while self.state.session is not None and time.monotonic()<deadline: time.sleep(.02)
        self.assertIsNone(self.state.session)
        self.assertIsNone(json.loads(self.req(self.b,"/api/live")[2])["live"])
        self.assertEqual(self.req(self.a,"/api/start","POST",self.start)[0],200)
        self.clock.t+=61
        deadline=time.monotonic()+2
        while self.state.session is not None and time.monotonic()<deadline: time.sleep(.02)
        self.assertIsNone(self.state.session)

class ResourceTests(unittest.TestCase):
    def test_bounded_read_preserves_all_bytes(self):
        s=Session("resource-session","video/webm","",96*1024*1024,120,0)
        data=b"x"*(MAX_READ*2+37)
        s.chunks.append((0,data,0));s.end=len(data);s.resident=len(data)
        pos=0
        parts=[]
        while pos < s.end:
            b,n=s.read(pos)
            self.assertLessEqual(len(b),MAX_READ)
            self.assertEqual(n,pos+len(b))
            parts.append(b);pos=n
        self.assertEqual(b"".join(parts),data)

    def test_chunk_and_anchor_count_caps(self):
        s=Session("resource-session","video/webm","",96*1024*1024,120,0)
        # Test the RAM queue limit independently of the parser.
        s.index.feed=lambda data,stamp: None
        for i in range(MAX_CHUNKS+20):
            s.append(i,b"x",0)
        self.assertEqual(len(s.chunks),MAX_CHUNKS)
        self.assertEqual(s.resident,MAX_CHUNKS)
        self.assertEqual(s.base,20)
        idx=WebMIndex()
        for i in range(MAX_ANCHORS+5):idx.anchors.append((i,0))
        self.assertEqual(len(idx.anchors),MAX_ANCHORS)
        self.assertEqual(idx.anchors[0][0],5)

    def test_failed_parse_rolls_back_new_anchor(self):
        s=Session("resource-session","video/webm","",96*1024*1024,120,0)
        s.index.init=b"old"
        s.index.anchors.append((0,0))
        s.end=100
        def fail(data,stamp):
            s.index.init=b"bad"
            s.index.anchors.append((80,stamp))
            s.index.pending.extend(data)
            raise ValueError("test failure")
        s.index.feed=fail
        with self.assertRaises(RequestError) as cm:s.append(0,b"x",1)
        self.assertEqual(cm.exception.status,422)
        self.assertEqual(s.index.init,b"old")
        self.assertEqual(list(s.index.anchors),[(0,0)])
        self.assertFalse(s.index.pending)
        self.assertEqual(s.end,100)
        self.assertTrue(s.finished)

if __name__=="__main__":
    unittest.main(verbosity=2)
