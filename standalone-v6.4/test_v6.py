"""Offline protocol tests with real synthetic WebM video/audio if FFmpeg is installed.
No external network access, no actual browser capture or MSE playback.
Run: python test_v6.py
"""
import json
import pathlib
import random
import shutil
import socket
import subprocess
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from server import Server, State, RequestError
from webm_index import WebMIndex, header, CLUSTER

FFMPEG = shutil.which("ffmpeg")
FFPROBE = shutil.which("ffprobe")


def raw(url, data=None):
    req = urllib.request.Request(url, data=data, method="POST" if data is not None else "GET")
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            return r.status, r.headers, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.headers, e.read()


def obj(url, data=None):
    code, _, b = raw(url, data)
    return code, json.loads(b)


class Clock:
    def __init__(self):
        self.t = 100.0
    def __call__(self):
        return self.t


@unittest.skipUnless(FFMPEG and FFPROBE, "FFmpeg + FFprobe needed for synthetic media")
class MediaTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.dir = pathlib.Path(cls.tmp.name)
        cls.files = {}
        for codec in ("vp8", "vp9"):
            dest = cls.dir / (codec+".webm")
            encoder = "libvpx" if codec == "vp8" else "libvpx-vp9"
            subprocess.run([FFMPEG,"-v","error","-f","lavfi","-i","testsrc2=size=320x180:rate=30",
                "-f","lavfi","-i","sine=frequency=440:sample_rate=48000","-t","12",
                "-c:v",encoder,"-b:v","300k","-g","60","-c:a","libopus",
                "-cluster_time_limit","2000","-live","1","-y",str(dest)],check=True)
            cls.files[codec] = dest.read_bytes()

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def index(self, data, maximum=16000):
        d = WebMIndex()
        randomizer = random.Random(510)
        k = 0
        while k < len(data):
            n = randomizer.randint(1, maximum)
            d.feed(data[k:k+n], k/50000)
            k += n
        self.assertIsNotNone(d.init)
        self.assertGreater(len(d.anchors), 2)
        self.assertEqual(len(d.pending), 0)
        for off, _ in d.anchors:
            self.assertEqual(data[off:off+4], b"\x1f\x43\xb6\x75")
        return d

    def decode(self, data, codec, name):
        p = self.dir / (name+".webm")
        p.write_bytes(data)
        r = subprocess.run([FFPROBE,"-v","error","-show_entries","stream=codec_name","-of","json",str(p)],check=True,capture_output=True,text=True)
        self.assertEqual({x["codec_name"] for x in json.loads(r.stdout)["streams"]},{codec,"opus"})
        subprocess.run([FFMPEG,"-v","error","-xerror","-i",str(p),"-f","null","-"],check=True)

    def test_fragmentation_late_join_vp8_and_vp9(self):
        for codec, data in self.files.items():
            with self.subTest(codec=codec):
                idx = self.index(data)
                self.decode(idx.init+data[idx.anchors[-2][0]:],codec,"join-"+codec)

    def test_unknown_size_cluster_stream(self):
        # Chromium MediaRecorder can use unknown-sized Clusters. Convert finite
        # FFmpeg fixture Cluster sizes to unknown without changing any offsets.
        data = bytearray(self.files["vp8"])
        idx = self.index(data)
        for off, _ in idx.anchors:
            ident, _, n = header(data, off)
            self.assertEqual(ident, CLUSTER)
            size_len=n-4
            unknown=(1<<(7*size_len+1))-1
            data[off+4:off+n]=unknown.to_bytes(size_len,"big")
        indexed=self.index(data, maximum=3000)
        self.assertEqual([a[0] for a in idx.anchors],[a[0] for a in indexed.anchors])
        self.decode(indexed.init+bytes(data[indexed.anchors[-2][0]:]),"vp8","unknown-size-join")

    def test_http_live_transport(self):
        clock=Clock()
        state=State(max_bytes=1024*1024,seconds=120,clock=clock)
        a=Server(("127.0.0.1",0),state,True)
        b=Server(("127.0.0.1",0),state,False)
        for s in (a,b):
            threading.Thread(target=s.serve_forever,daemon=True).start()
        capture="http://127.0.0.1:"+str(a.server_port)
        viewer="http://127.0.0.1:"+str(b.server_port)
        sid="session-test-1234"
        data=self.files["vp8"]
        try:
            self.assertEqual(raw(capture+"/")[0],200)
            self.assertEqual(raw(viewer+"/")[0],200)
            self.assertEqual(obj(viewer+"/api/live")[1]["live"],None)
            start=json.dumps({"sid":sid,"mime":"video/webm;codecs=vp8,opus","quality":"test"}).encode()
            self.assertEqual(raw(viewer+"/api/start",start)[0],405)
            self.assertEqual(obj(capture+"/api/start",start),(200,{"ok":True,"nextSequence":0}))
            # Start is idempotent; unrelated publisher cannot take over.
            self.assertEqual(obj(capture+"/api/start",start)[1]["nextSequence"],0)
            other=start.replace(sid.encode(),b"other-session-1234")
            self.assertEqual(raw(capture+"/api/start",other)[0],409)
            # A client disconnects during an upload; no incomplete bytes become visible.
            with socket.create_connection(a.server_address, timeout=5) as c:
                c.sendall(("POST /api/chunk?sid="+sid+"&seq=0 HTTP/1.0\r\nHost: 127.0.0.1:"+str(a.server_port)+"\r\nContent-Length: 1000\r\n\r\nabc").encode())
                c.shutdown(socket.SHUT_WR)
                reply=b""
                while True:
                    packet=c.recv(4096)
                    if not packet: break
                    reply+=packet
                self.assertIn(b"400 Bad Request",reply)
            self.assertEqual(obj(viewer+"/api/live")[1]["live"]["end"],0)
            step=19001
            received_data=b""
            seq=0
            for i in range(0,len(data),step):
                payload=data[i:i+step]
                path=capture+"/api/chunk?sid="+sid+"&seq="+str(seq)
                clock.t+=.4
                self.assertEqual(obj(path,payload),(200,{"ok":True,"nextSequence":seq+1}))
                self.assertEqual(obj(path,payload),(200,{"ok":True,"nextSequence":seq+1}))
                # Different data under the same sequence must not be accepted.
                self.assertEqual(raw(path,b"different")[0],409)
                self.assertEqual(raw(capture+"/api/chunk?sid="+sid+"&seq="+str(seq+2),b"x")[0],409)
                # Viewer consumes all currently available source bytes exactly once.
                while True:
                    code,h,part=raw(viewer+"/api/read?sid="+sid+"&offset="+str(len(received_data)))
                    if code==204:break
                    self.assertEqual(code,200)
                    received_data+=part
                    self.assertEqual(int(h["X-Next-Offset"]),len(received_data))
                seq+=1
            self.assertEqual(received_data,data)
            # A second viewer's independent request does not advance or terminate
            # the publisher, or change the first viewer's read position.
            code, hdr, first=raw(viewer+"/api/read?sid="+sid+"&offset=0")
            self.assertEqual(code,200)
            self.assertEqual(first,data[:int(hdr["X-Next-Offset"])])
            self.assertEqual(obj(viewer+"/api/live")[1]["live"]["finished"],False)
            self.assertEqual(raw(capture+"/api/finish?sid="+sid+"&seq=0",b"{}")[0],409)
            self.assertEqual(raw(capture+"/api/finish?sid="+sid+"&seq="+str(seq),b"{}")[0],200)
            meta=obj(viewer+"/api/live?delay=3")[1]["live"]
            self.assertTrue(meta["finished"])
            self.assertEqual(meta["end"],len(data))
            self.assertIsNotNone(meta["join"])
            init=raw(viewer+"/api/init?sid="+sid)[2]
            combined=init
            pos=meta["join"]
            while pos<meta["end"]:
                code,h,part=raw(viewer+"/api/read?sid="+sid+"&offset="+str(pos))
                self.assertEqual(code,200)
                pos=int(h["X-Next-Offset"]);combined+=part
            self.decode(combined,"vp8","http-late-join")
            self.assertEqual(raw(viewer+"/api/read?sid="+sid+"&offset="+str(meta["end"]+1))[0],416)
            self.assertEqual(raw(viewer+"/api/read?sid=stale-session&offset=0")[0],404)
            self.assertEqual(raw(capture+"/api/start",other)[0],200)
        finally:
            for s in (a,b):
                s.shutdown();s.server_close()

    def test_bounded_retention_and_expired_offset(self):
        clock=Clock()
        state=State(max_bytes=150000,seconds=120,clock=clock)
        state.start({"sid":"session-test-5678","mime":"video/webm;codecs=vp8,opus","quality":"test"})
        s=state.session
        data=self.files["vp8"]
        n=18000
        for j,i in enumerate(range(0,len(data),n)):
            clock.t+=.5
            s.append(j,data[i:i+n],clock.t)
            self.assertLessEqual(s.resident,150000)
        self.assertGreater(s.base,0)
        with self.assertRaises(RequestError) as e:s.read(0)
        self.assertEqual(e.exception.status,410)
        meta=s.describe(clock.t,5)
        self.assertIsNotNone(meta["join"])
        self.assertGreaterEqual(meta["join"],s.base)
        self.decode(s.index.init+data[meta["join"]:], "vp8","retained-join")

    def test_time_retention_and_stale_publisher(self):
        clock=Clock()
        state=State(max_bytes=2*1024*1024,seconds=5,clock=clock)
        state.start({"sid":"time-session-1234","mime":"video/webm;codecs=vp8,opus","quality":"test"})
        s=state.session
        data=self.files["vp8"]
        for j,i in enumerate(range(0,len(data),18000)):
            clock.t+=.5
            s.append(j,data[i:i+18000],clock.t)
        self.assertGreater(s.base,0)
        self.assertLessEqual(clock.t-s.chunks[0][2],5)
        clock.t+=61
        state.start({"sid":"new-session-1234","mime":"video/webm;codecs=vp8,opus"})
        self.assertNotEqual(s.sid,state.session.sid)

if __name__=="__main__":
    unittest.main(verbosity=2)
