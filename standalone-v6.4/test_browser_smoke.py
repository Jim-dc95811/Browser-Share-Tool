"""Optional developer-only Chromium smoke test. Needs Playwright and Chromium.
No camera, microphone, external site, or real desktop capture is used.
A synthetic canvas and generated tone replace only the source selection API;
real Chromium MediaRecorder, HTTP transport and MediaSource playback are tested.
Set CHROMIUM_PATH where needed; normal application has no extra dependencies.
"""
import os
import threading
import sys
from server import State, Server

source = r"""
Object.defineProperty(navigator.mediaDevices, 'getDisplayMedia', {configurable: true, value: async () => {
  const canvas = document.createElement('canvas');
  canvas.width=320; canvas.height=180;
  const ctx=canvas.getContext('2d');
  let n=0;
  const draw=()=>{ n++; ctx.fillStyle='#113355';ctx.fillRect(0,0,320,180);
    ctx.fillStyle='#55ccff';ctx.fillRect((n*4)%280,50,40,60);
    ctx.fillStyle='white';ctx.font='18px sans-serif';ctx.fillText('V6.4 synthetic source '+n,10,25); };
  draw();
  const timer=setInterval(draw,33);
  const stream=canvas.captureStream(30);
  const ac=new AudioContext();
  await ac.resume();
  const tone=ac.createOscillator(), gain=ac.createGain(), dest=ac.createMediaStreamDestination();
  tone.frequency.value=440;gain.gain.value=.02;tone.connect(gain);gain.connect(dest);tone.start();
  stream.addTrack(dest.stream.getAudioTracks()[0]);
  // Clean up when page closes; actual user source selection is not exercised.
  window.addEventListener('pagehide',()=>{clearInterval(timer);ac.close();},{once:true});
  return stream;
}});
"""
def main():
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("SKIPPED: optional developer dependency Playwright is not installed.")
        return 2
    state=State()
    viewer=Server(("127.0.0.1",0),state,False)
    capture=Server(("127.0.0.1",0),state,True,viewer.server_port)
    for s in (viewer,capture):
        threading.Thread(target=s.serve_forever,daemon=True).start()
    try:
        with sync_playwright() as pw:
            executable=os.environ.get("CHROMIUM_PATH") or (pw.chromium.executable_path if os.path.isfile(pw.chromium.executable_path) else None)
            if not executable:
                print("SKIPPED: Chromium executable not found. Set CHROMIUM_PATH or install Playwright Chromium.")
                return 2
            launch_args={"headless":True,"chromium_sandbox":os.name=="nt","args":["--autoplay-policy=no-user-gesture-required","--disable-dev-shm-usage"]}
            if executable:launch_args["executable_path"]=executable
            browser=pw.chromium.launch(**launch_args)
            try:
                recorder=browser.new_page()
                viewer_page=browser.new_page()
                errors=[]
                for page in (recorder,viewer_page):
                    page.on("pageerror",lambda e: errors.append(str(e)))
                    page.on("console",lambda m: errors.append(m.text) if m.type=="error" and ("Content Security Policy" in m.text or "violates" in m.text) else None)
                recorder.add_init_script(source)
                recorder.goto(f"http://127.0.0.1:{capture.server_port}/")
                recorder.locator("#addresses").wait_for()
                recorder.wait_for_function("document.getElementById('addresses').textContent.includes('http://')")
                recorder.wait_for_function("document.getElementById('actualMode').textContent==='synchronized'")
                assert recorder.locator("#mode").input_value()=="synchronized"
                assert recorder.locator("#groupDelay").input_value()=="10"
                with recorder.expect_popup() as camera:
                    recorder.locator("#openCamera").click()
                camera_page=camera.value
                camera_page.wait_for_load_state()
                assert camera_page.locator("h1").inner_text()=="Camera Viewer"
                camera_page.close()
                recorder.locator("#start").click()
                recorder.wait_for_function("document.getElementById('status').textContent.includes('Publishing')",timeout=20000)
                viewer_page.goto(f"http://127.0.0.1:{viewer.server_port}/")
                before=viewer_page.locator(".video").bounding_box()
                viewer_page.locator("#panelToggle").click()
                viewer_page.wait_for_function("document.getElementById('delay').disabled")
                assert viewer_page.locator("#delay").input_value()=="10"
                assert viewer_page.locator(".video").bounding_box()==before
                viewer_page.locator("#panelToggle").click()
                # Buffer fill and hardware/software playback can take several seconds.
                viewer_page.wait_for_function("document.getElementById('v').currentTime > 0.1 && !document.getElementById('v').paused", timeout=45000)
                t=viewer_page.locator("#v").evaluate("(v)=>v.currentTime")
                viewer_page.wait_for_function("(t)=>document.getElementById('v').currentTime > t+0.8",arg=t,timeout=15000)
                with state.lock:
                    assert state.session and state.session.end>0 and state.session.index.init
                    sid=state.session.sid;received=state.session.end;codec=state.session.mime
                print(f"Chromium encoded and played real WebM with CSP enabled: {codec}, {received} bytes, session {sid}")
                recorder.locator("#stop").click()
                recorder.wait_for_function("document.getElementById('status').textContent.includes('Stream ended')",timeout=15000)
                with state.lock:assert state.session.finished
                assert not errors,errors
                print("PASS: recorder and viewer scripts execute under CSP; same-origin requests, real encode, MSE playback and clean stop.")
            finally:browser.close()
    finally:
        for s in (capture,viewer):s.shutdown();s.server_close()

if __name__=="__main__":sys.exit(main())
