"""Windows gate: actual appliance viewer, silent test pattern, two native clients.
This is a test dependency only; the distributed receiver has no Python/FFmpeg.
"""
from pathlib import Path
import argparse, base64, importlib, shutil, subprocess, sys, tempfile, threading, time

def run(runtime, receiver_src, order_src):
    with tempfile.TemporaryDirectory(prefix="bst-receiver-smoke-") as d:
        root = Path(d)
        shutil.copytree(receiver_src, root / "viewer")
        viewer = root / "viewer"
        if not (viewer / "filing-lady.webp").exists():
            (viewer / "filing-lady.webp").write_bytes(base64.b64decode((viewer / "filing-lady.webp.b64").read_text()))
        sys.path.insert(0, str(viewer))
        sys.path.insert(0, str(order_src))
        mod = importlib.import_module("server")
        from webm_mse import WebMOrder
        state = mod.State()
        srv = mod.Server(("127.0.0.1", 0), state, False)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        clients = []
        messages = []
        def launch():
            p = subprocess.Popen([str(runtime / "bst_receiver.exe"),
                f"--self-test=http://127.0.0.1:{srv.server_port}/"],
                cwd=runtime, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                text=True, encoding="utf-8", errors="replace")
            i = len(clients)
            clients.append(p)
            messages.append(set())
            def drain():
                for line in p.stdout:
                    line = line.strip()
                    print(f"client {i}: {line}", flush=True)
                    if line.startswith("BST_RECEIVER_"):
                        messages[i].add(line)
            threading.Thread(target=drain, daemon=True).start()
            return i
        def until(predicate, timeout, what):
            end = time.monotonic()+timeout
            while time.monotonic()<end:
                if predicate(): return
                if any(p.poll() not in (None,0) for p in clients):
                    raise RuntimeError(f"Client failed during {what}: {messages}")
                time.sleep(.1)
            raise TimeoutError(f"{what}: {messages}")
        try:
            first=launch()
            until(lambda:"BST_RECEIVER_LOBBY" in messages[first],45,"native waiting screen")
            # FFmpeg emits a visual test pattern and a silent Opus track.
            data=subprocess.run(["ffmpeg","-nostdin","-v","error","-f","lavfi","-i",
                "testsrc2=size=320x180:rate=15","-f","lavfi","-i","anullsrc=r=48000:cl=stereo",
                "-t","35","-c:v","libvpx","-deadline","realtime","-cpu-used","8","-g","30",
                "-lag-in-frames","0","-c:a","libopus","-f","webm","-live","1",
                "-cluster_time_limit","1000","pipe:1"],capture_output=True,check=True,timeout=70).stdout
            order=WebMOrder(); chunks=order.feed(data);order.finish()
            assert order.clusters>=15
            sid="receiver-smoke-0001"
            state.start({"sid":sid,"mime":"video/webm;codecs=vp8,opus","quality":"Receiver smoke"})
            with state.lock:
                session=state.get(sid)
                for i,chunk in enumerate(chunks):session.append(i,chunk,time.monotonic())
                assert session.index.init and session.index.latest_media>25
            second=launch()
            until(lambda:all("BST_RECEIVER_PLAY" in m for m in messages),65,"two native windows decoding/advancing")
            for p in clients:
                assert p.wait(timeout=20)==0, "Native clean shutdown failed"
            print("PASS: native CEF waiting page, VP8/Opus MSE video playback, late join, fullscreen request and clean exit.",flush=True)
        finally:
            for p in clients:
                if p.poll() is None:
                    p.kill();p.wait(timeout=10)
            srv.shutdown();srv.server_close()

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("runtime",type=Path)
    p.add_argument("viewer",type=Path)
    p.add_argument("order",type=Path)
    a=p.parse_args()
    run(a.runtime.resolve(),a.viewer.resolve(),a.order.resolve())
