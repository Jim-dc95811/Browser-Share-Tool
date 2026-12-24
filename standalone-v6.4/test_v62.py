"""V6.2 private beta tests: shared media clock, timestamps, QR and LAN control boundaries."""
import hashlib
import json
import threading
import unittest
from unittest.mock import patch
from sync_clock import GroupClock
from join_qr import matrix, qr_png
from server import State, Server, RequestError
from webm_index import WebMIndex
from test_v6 import Clock, raw, obj, FFMPEG, FFPROBE
import subprocess
import tempfile
from pathlib import Path

class SyncTests(unittest.TestCase):
    def test_clock_start_late_join_and_drift(self):
        g=GroupClock()
        a=g.sample(100,0,0,5)
        self.assertEqual(a["startAt"],105)
        self.assertFalse(a["running"])
        a=g.sample(105.1,0,5.1,5)
        self.assertTrue(a["running"])
        self.assertAlmostEqual(a["position"],.1)
        b=g.sample(107.3,0,7.3,5)
        self.assertAlmostEqual(b["position"],2.3)
        # Both late and early viewers receive the same point at the same server time.
        self.assertEqual(b,g.sample(107.3,0,7.3,5))
        g.reset(108,3,2.5)
        self.assertFalse(g.sample(109,0,9,5)["running"])
        self.assertAlmostEqual(g.sample(111,0,11,5)["position"],3.5)

    def test_stalled_source_recovery_and_finish(self):
        g=GroupClock();g.reset(100,3)
        self.assertTrue(g.sample(101,0,9,5)["running"])
        stall=g.sample(110,0,9,5)
        self.assertEqual(stall["position"],8.65)
        self.assertFalse(stall["running"])
        self.assertIsNone(stall["startAt"])
        self.assertEqual(g.sample(130,0,9,5)["position"],8.65)
        recovery=g.sample(131,0,14,5)
        self.assertEqual(recovery["startAt"],132)
        self.assertAlmostEqual(g.sample(133,0,16,5)["position"],9.65)
        done=g.sample(150,0,16,5,True)
        self.assertEqual(done["position"],16)
        self.assertFalse(g.sample(160,0,16,5,True)["running"])

    def test_age_out_recovers_and_new_session_rebases(self):
        g=GroupClock();g.reset(100,2)
        a=g.sample(101,10,30,10)
        self.assertEqual(a["position"],20)
        self.assertEqual(a["startAt"],103.5)
        self.assertFalse(a["running"])
        rev=a["revision"]
        g.reset(110)
        self.assertGreater(g.sample(111,0,0,10)["revision"],rev)

    def test_audience_expiry_and_limit(self):
        st=State();st.viewer_limit=2
        self.assertEqual(st.audience(10,"a"),1)
        self.assertEqual(st.audience(11,"a"),1)
        self.assertEqual(st.audience(11,"b"),2)
        self.assertEqual(st.audience(11,"c"),2)
        self.assertEqual(st.audience(24),0)
        self.assertEqual(st.audience(25,"c"),1)

    def test_qr_matches_reference_matrix(self):
        url="http://192.168.2.44:8824/"
        flat=bytes(x for row in matrix(url) for x in row)
        # Independent ReportLab version 3-L, byte mode, mask 0 reference.
        self.assertEqual(hashlib.sha256(flat).hexdigest(),"85ffaa80bfbbbfefa019eb0f121b173ed7cce858984faac16278f6245af69c32")
        self.assertTrue(qr_png(url).startswith(b"\x89PNG\r\n\x1a\n"))
        with self.assertRaises(ValueError):matrix("x"*54)

    @unittest.skipUnless(FFMPEG and FFPROBE,"FFmpeg required")
    def test_real_media_timestamps_and_video_only(self):
        with tempfile.TemporaryDirectory() as d:
            for audio in (True,False):
                path=Path(d)/("av.webm" if audio else "video.webm")
                cmd=[FFMPEG,"-v","error","-f","lavfi","-i","testsrc2=size=160x120:rate=15"]
                if audio:cmd+=["-f","lavfi","-i","sine=frequency=440:sample_rate=48000"]
                cmd+=["-t","4","-c:v","libvpx","-g","15","-cluster_time_limit","1000","-live","1"]
                if audio:cmd+=["-c:a","libopus"]
                subprocess.run(cmd+["-y",str(path)],check=True)
                data=path.read_bytes();idx=WebMIndex()
                for i in range(0,len(data),1793):idx.feed(data[i:i+1793],i/10000)
                self.assertGreater(idx.latest_media,3.8)
                self.assertLess(idx.latest_media,4.1)
                self.assertEqual([a[0] for a in idx.media_anchors],[a[0] for a in idx.anchors])
                self.assertTrue(all(t>=0 for _,t in idx.media_anchors))
                self.assertGreaterEqual(len(idx.media_anchors),3)
                # Original bytes reconstruct exactly; no timestamp rewriting.
                off=idx.media_anchors[-2][0]
                joined=Path(d)/"joined.webm";joined.write_bytes(idx.init+data[off:])
                subprocess.run([FFMPEG,"-v","error","-xerror","-i",str(joined),"-f","null","-"],check=True)

class ControlTests(unittest.TestCase):
    def setUp(self):
        self.clock=Clock();self.st=State(clock=self.clock)
        self.capture=Server(("127.0.0.1",0),self.st,True)
        self.viewer=Server(("127.0.0.1",0),self.st,False)
        for s in (self.capture,self.viewer):threading.Thread(target=s.serve_forever,kwargs={"poll_interval":.02},daemon=True).start()
        self.c=f"http://127.0.0.1:{self.capture.server_port}"
        self.v=f"http://127.0.0.1:{self.viewer.server_port}"
    def tearDown(self):
        for s in (self.viewer,self.capture):s.shutdown();s.server_close()
    def conf(self,path,mode="synchronized",delay=10,resync=False):
        return obj(path+"/api/presentation",json.dumps({"mode":mode,"delay":delay,"resync":resync}).encode())
    def test_startup_default_and_independent_fallback(self):
        for path in (self.c, self.v):
            settings = obj(path+"/api/presentation")[1]
            self.assertEqual(settings["mode"], "synchronized")
            self.assertEqual(settings["delay"], 10)
        self.assertEqual(self.conf(self.c, mode="independent")[0], 200)
        self.assertEqual(obj(self.v+"/api/presentation")[1]["mode"], "independent")
        self.assertEqual(self.conf(self.c, mode="synchronized")[0], 200)
        self.assertEqual(obj(self.v+"/api/presentation")[1]["mode"], "synchronized")

    def test_waiting_heartbeat_controls_and_qr(self):
        self.assertEqual(obj(self.v+"/api/live?viewer="+"1"*32)[1]["viewers"],1)
        self.assertEqual(obj(self.v+"/api/live?viewer="+"2"*32)[1]["viewers"],2)
        self.assertIsNone(obj(self.v+"/api/live")[1]["live"])
        self.assertEqual(obj(self.v+"/api/live?viewer=wrong")[0],400)
        self.assertEqual(self.conf(self.v)[0],405)
        self.assertEqual(self.conf(self.c,delay=7)[0],400)
        self.assertEqual(self.conf(self.c)[0],200)
        self.assertEqual(obj(self.v+"/api/live")[1]["mode"],"synchronized")
        self.assertEqual(raw(self.v+"/api/qr?ip=192.168.2.44")[0],404)
        with patch("server.lan_ips",return_value=["192.168.2.44"]):
            code,head,data=raw(self.c+"/api/qr?ip=192.168.2.44")
            self.assertEqual(code,200);self.assertEqual(head["Content-Type"],"image/png")
            self.assertTrue(data.startswith(b"\x89PNG"))
            self.assertEqual(raw(self.c+"/api/qr?ip=8.8.8.8")[0],400)
        self.assertEqual(raw(self.v+"/filing-lady.webp")[0],200)
        self.clock.t+=13
        self.assertEqual(obj(self.c+"/api/presentation")[1]["viewers"],0)

    def test_two_clients_and_resync_anchor_selection(self):
        sid="test-group-session-123"
        self.st.start({"sid":sid,"mime":"video/webm;codecs=vp8"})
        s=self.st.session;s.index.init=b"init"
        s.index.anchors.extend([(100,90),(200,92),(300,94),(400,96)])
        s.index.media_anchors.extend([(100,0),(200,2),(300,4),(400,6)])
        s.index.latest_media=12;s.last=100;s.end=600
        self.assertEqual(self.conf(self.c,delay=5)[0],200)
        a=obj(self.v+"/api/live?delay=20&viewer="+"1"*32)[1]["live"]
        b=obj(self.v+"/api/live?delay=5&viewer="+"2"*32)[1]["live"]
        self.assertEqual(a["sync"],b["sync"])
        self.assertEqual(a["delay"],5);self.assertEqual(a["join"],300)
        self.assertEqual(a["join"],b["join"])
        self.clock.t+=4;s.index.latest_media=16
        sample=obj(self.v+"/api/live")[1]["live"]["sync"]
        self.assertTrue(sample["running"])
        self.assertGreater(sample["position"],a["sync"]["position"])
        self.assertEqual(self.conf(self.c,delay=5,resync=True)[0],200)
        new=obj(self.v+"/api/live")[1]["live"]["sync"]
        self.assertGreater(new["revision"],sample["revision"])
        self.assertEqual(new["startAt"],self.clock.t+2.5)
        self.assertEqual(self.conf(self.c,mode="independent")[0],200)
        self.assertIsNone(obj(self.v+"/api/live")[1]["live"]["sync"])

if __name__=="__main__":unittest.main()
