"""Windows end-to-end gate against the staged package; no private media."""
from pathlib import Path
import json, threading, time, subprocess
from http.server import BaseHTTPRequestHandler, HTTPServer
from playwright.sync_api import sync_playwright
from engine import Appliance, ROOT, runtime_tool

def until(check,timeout=45,desc="condition"):
    deadline=time.monotonic()+timeout
    while time.monotonic()<deadline:
        if check():return
        time.sleep(.2)
    raise AssertionError("Timed out: "+desc)

class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        body=b"""<!doctype html><style>body{margin:0;background:#123456;width:100vw;height:100vh}</style><body onclick="document.body.style.background='#c02020'"><h1 style='color:white'>Native browser integration</h1></body>"""
        self.send_response(200);self.send_header("Content-Type","text/html");self.send_header("Content-Length",str(len(body)));self.end_headers();self.wfile.write(body)

def run():
    base=ROOT/"integration-smoke";base.mkdir()
    http=HTTPServer(("127.0.0.1",0),Handler)
    threading.Thread(target=http.serve_forever,daemon=True).start()
    a=Appliance("127.0.0.1",0)
    def check_report(s,decode=True):
        assert s.finished.wait(55), "Source did not close"
        assert s.report and s.report["passed"],repr(s.report)
        assert s.report["published_bytes"]>0 and s.report["decoder_anchors"]>0,s.report
        if decode:
            subprocess.run([runtime_tool("ffmpeg"),"-v","error","-xerror","-i",str(s.log_dir/"live.webm"),"-f","null","-"],check=True,timeout=60)
            (s.log_dir/"live.webm").unlink()
        print(json.dumps(s.report),flush=True)
    def color(s,r,g,b):
        p=s.inbox.preview
        return p is not None and p[(360*1280+640)*4:(360*1280+640)*4+3]==bytes([b,g,r])
    def playing(p):
        return p.evaluate("(()=>{const v=document.querySelector('video');return v.readyState>=2&&!v.paused&&v.currentTime>0})()")
    try:
        with sync_playwright() as pw:
            browser=pw.chromium.launch(channel="msedge",headless=True,args=["--autoplay-policy=no-user-gesture-required"])
            p=browser.new_page();p.goto(a.url)
            until(lambda:p.locator("#waitingArt").is_visible(),desc="Filing Lady waiting screen")
            s=a.start("web",f"http://127.0.0.1:{http.server_port}/",base/"web",smoke=True)
            until(lambda:color(s,18,52,86) or s.finished.is_set(),desc="native web content")
            assert not s.finished.is_set(),repr(s.report)
            assert s.command(2,200,200,0,0,0);assert s.command(3,200,200,0,0,0)
            until(lambda:color(s,192,32,32),desc="browser click forwarded")
            until(lambda:playing(p) or s.finished.is_set(),timeout=55,desc="first receiver plays")
            assert not s.finished.is_set(),repr(s.report)
            p2=browser.new_page();p2.goto(a.url)
            until(lambda:playing(p2) or s.finished.is_set(),timeout=35,desc="late receiver plays")
            assert not s.finished.is_set(),repr(s.report)
            a.resync()
            until(lambda:playing(p) and playing(p2) and abs(p.evaluate("document.querySelector('video').currentTime")-p2.evaluate("document.querySelector('video').currentTime"))<0.8,timeout=35,desc="two receivers resync")
            s.stop();check_report(s)
            # Exercise the actual native local-file path without user media.
            fixture=base/"fixture.webm"
            subprocess.run([runtime_tool("ffmpeg"),"-v","error","-f","lavfi","-i","testsrc2=size=640x360:rate=30","-f","lavfi","-i","anullsrc=r=48000:cl=stereo","-t","24","-c:v","libvpx","-deadline","realtime","-cpu-used","8","-c:a","libopus",str(fixture)],check=True)
            s=a.start("file",str(fixture),base/"file",smoke=True,limit=20)
            check_report(s);fixture.unlink()
            s=a.start("camera","",base/"camera",fake=True,smoke=True,limit=20)
            check_report(s);assert s.report["pcm_packets"]>0 and s.report["pictures"]>1,s.report
            browser.close()
    finally:
        a.close();http.shutdown();http.server_close()
    print("PASS: native web interaction, two synchronized Edge viewers, local file, simulated camera, three clean starts/stops and complete WebM decoding.",flush=True)

if __name__=="__main__":run()
