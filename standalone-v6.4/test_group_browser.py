"""Optional developer end-to-end test for a Chromium executable.
Uses actual MediaRecorder/MSE with synthetic canvas and tone, not real tab picker.
Run python test_group_browser.py with Playwright and Chromium installed.
CHROMIUM_PATH may name a compatible executable. Not needed to run V6.4.
"""
import os
import sys
import threading
import time
from server import State, Server
from test_browser_smoke import source

def main():
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("SKIPPED: developer Playwright is missing.");return 2
    with sync_playwright() as pw:
        executable=os.environ.get("CHROMIUM_PATH") or pw.chromium.executable_path
        if not os.path.isfile(executable):
            print("SKIPPED: browser executable unavailable.");return 2
        state=State();viewer=Server(("127.0.0.1",0),state,False)
        capture=Server(("127.0.0.1",0),state,True,viewer.server_port)
        for s in (capture,viewer):threading.Thread(target=s.serve_forever,daemon=True).start()
        c=f"http://127.0.0.1:{capture.server_port}/";v=f"http://127.0.0.1:{viewer.server_port}/"
        try:
            browser=pw.chromium.launch(executable_path=executable,headless=True,chromium_sandbox=os.name=="nt",args=["--autoplay-policy=no-user-gesture-required","--disable-dev-shm-usage"])
            try:
                pages=[browser.new_page() for _ in range(3)]
                pub,a,b=pages
                errors=[]
                for page in pages:
                    page.on("pageerror",lambda e: errors.append(str(e)))
                    page.on("console",lambda m:errors.append(m.text) if m.type=="error" and ("Content Security Policy" in m.text or "violates" in m.text) else None)
                pub.add_init_script(source)
                pub.goto(c);a.goto(v)
                a.locator("#message").wait_for()
                a.wait_for_function("document.getElementById('message').textContent.includes('Waiting for tab selection')")
                pub.wait_for_function("document.getElementById('actualMode').textContent==='synchronized'")
                assert pub.locator("#mode").input_value()=="synchronized"
                assert pub.locator("#groupDelay").input_value()=="10"
                pub.locator("#groupDelay").select_option("5")
                pub.locator("#applyMode").click()
                pub.wait_for_function("document.getElementById('actualMode').textContent==='synchronized'")
                pub.locator("#start").click()
                pub.wait_for_function("document.getElementById('status').textContent.includes('Publishing')",timeout=25000)
                ready="document.getElementById('v').currentTime>.1&&!document.getElementById('v').paused"
                a.wait_for_function(ready,timeout=40000)
                a.wait_for_timeout(2500);b.goto(v);b.wait_for_function(ready,timeout=30000)
                pub.wait_for_function("Number(document.getElementById('audience').textContent)>=2")
                def gap():
                    t0=time.monotonic();x=a.locator("#v").evaluate("(v)=>v.currentTime");t1=time.monotonic()
                    y=b.locator("#v").evaluate("(v)=>v.currentTime");t2=time.monotonic()
                    return abs(y-x-(t2-t0)/2)
                b.wait_for_timeout(5000)
                print(f"Late join approximate media separation: {gap():.3f} s")
                assert gap()<.7
                b.locator("#v").evaluate("(v)=>v.currentTime+=1")
                pub.locator("#resync").click()
                pub.wait_for_function("document.getElementById('presentationStatus').textContent.includes('resync')")
                a.wait_for_function(ready,timeout=30000);b.wait_for_function(ready,timeout=30000)
                b.wait_for_timeout(5000)
                print(f"After Resync All approximate media separation: {gap():.3f} s")
                assert gap()<.7
                pub.locator("#mode").select_option("independent");pub.locator("#applyMode").click()
                for page in (a,b):page.wait_for_function("!document.getElementById('delay').disabled")
                pub.locator("#stop").click()
                pub.wait_for_function("document.getElementById('status').textContent.includes('Stream ended')",timeout=15000)
                assert not errors,errors
                print("PASS: lobby, publisher, two viewers, group sync, mode change, clean stop. Not an acoustic measurement.")
            finally:browser.close()
        finally:
            for s in (capture,viewer):s.shutdown();s.server_close()
    return 0
if __name__=="__main__":sys.exit(main())
