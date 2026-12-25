import json
import tempfile
import time
import unittest
import urllib.request
from pathlib import Path
from engine import Appliance, Inbox, SAMPLES, RATE, source_request, FRAME_BYTES, SUPPORTED

class TimelineTests(unittest.TestCase):
    def test_silent_hold_and_audio_epochs(self):
        q=Inbox();pix=bytes(FRAME_BYTES);q.frame(100000,pix,now=0)
        frame,silence=q.tick(0,None)
        self.assertIs(frame,pix);self.assertEqual(silence,bytes(SAMPLES*8))
        q.audio_epoch();sample=b"\x00\x00\x00\x3f"*2
        q.pcm(100000+1000000//30,1033,SAMPLES,sample*SAMPLES)
        _,pcm=q.tick(1,pix);self.assertEqual(pcm,sample*SAMPLES)
        q.audio_epoch()
        _,pcm=q.tick(2,pix);self.assertEqual(pcm,bytes(SAMPLES*8))
        q.pcm(100000+100000,2000,SAMPLES,sample*SAMPLES)
        _,pcm=q.tick(3,pix);self.assertEqual(pcm,sample*SAMPLES)
        self.assertEqual(q.epochs,2)
        self.assertEqual(q.audio_bytes,0)
    def test_file_filter_and_url(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"slide.PNG";p.write_bytes(b"image")
            self.assertEqual(source_request("file",p)[0],"file")
            p=Path(d)/"x.exe";p.touch()
            with self.assertRaises(RuntimeError):source_request("file",p)
        self.assertEqual(source_request("web","example.com"),("web","https://example.com"))
        for url in ("file:///C:/secret","https://u:p@example.com","javascript:alert(1)","http://"):
            with self.assertRaises((RuntimeError,ValueError)):source_request("web",url)
    def test_address_local_files(self):
        with tempfile.TemporaryDirectory() as d:
            for ext in SUPPORTED:
                p=Path(d)/("Local (test) #1"+ext.upper())
                p.touch()
                self.assertEqual(source_request("address",str(p)),source_request("file",p))
                self.assertEqual(source_request("address",'"'+str(p)+'"'),source_request("file",p))
            bad=Path(d)/"file.exe";bad.touch()
            for p in (bad,Path(d)/"missing.pdf"):
                with self.assertRaises(RuntimeError):source_request("address",str(p))
        with self.assertRaises(RuntimeError):source_request("address",r"C:\Absent\User.pdf")
        self.assertEqual(source_request("address","example.com"),("web","https://example.com"))
        self.assertEqual(source_request("address","http://192.168.2.44:8834"),("web","http://192.168.2.44:8834"))
    def test_read_only_lobby(self):
        a=Appliance("127.0.0.1",0)
        try:
            with urllib.request.urlopen(a.url) as r: self.assertIn(b"filing-lady.webp",r.read())
            with urllib.request.urlopen(a.url+"api/presentation") as r:
                info=json.load(r);self.assertEqual(info["mode"],"synchronized");self.assertEqual(info["delay"],10)
            with self.assertRaises(urllib.error.HTTPError) as e:urllib.request.urlopen(a.url+"camera")
            self.assertEqual(e.exception.code,404)
            self.assertEqual(a.resync()["mode"],"synchronized")
        finally:a.close()

if __name__=="__main__":unittest.main(verbosity=2)
