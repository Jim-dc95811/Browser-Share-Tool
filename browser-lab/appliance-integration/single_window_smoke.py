"""Test packaged single-window lifecycle using a real synthetic Windows capture."""
import time
import tkinter as tk
import urllib.request
from pathlib import Path
from PIL import Image
import appliance as app
from appliance import Presenter
from region_source import dpi_awareness,native_size,normalize_region,RegionCapture

def until(root,predicate,seconds=10):
    end=time.monotonic()+seconds
    while time.monotonic()<end:
        root.update()
        if predicate():return
        time.sleep(.025)
    raise AssertionError("UI did not reach expected state")

def texts(widget):
    for child in widget.winfo_children():
        if "text" in child.keys():yield str(child.cget("text"))
        yield from texts(child)

def run():
    dpi_awareness()
    root=tk.Tk();root.withdraw()
    app.LOGS=app.ROOT/"integration-smoke"/"single-window"
    app.LOGS.parent.mkdir(exist_ok=True)
    p=Presenter(root,addresses=[])
    try:
        root.deiconify()
        until(root,lambda:str(p.region_button["state"])=="normal")
        assert root.title()=="The Screen Transporter"
        assert not any(isinstance(w,tk.Toplevel) for w in root.winfo_children())
        assert "Screen region" in list(texts(root))
        assert not set(texts(root)) & {"Dedicated Browser","Open file…","Go & broadcast","Camera / mic"}
        assert p.qr.cget("image") and p.lady.cget("image")
        assert "local-only" in p.firewall_status.get()
        assert not (app.ROOT/"runtime").exists()
        for kind in ("web","file","camera"):
            try:p.appliance.start(kind,"",app.LOGS)
            except ValueError:pass
            else:raise AssertionError("Non-region source accepted")
        def check_viewer():
            with urllib.request.urlopen(p.appliance.url, timeout=5) as response:
                page=response.read().decode("utf-8")
            assert "<title>The Screen Transporter — Viewer</title>" in page
            assert "filing-lady.webp" in page
        check_viewer()
        root.iconify();until(root,lambda:root.state()=="iconic")
        check_viewer();assert p.run is None
        root.deiconify();until(root,lambda:root.state()=="normal")
        p.region_button.invoke();until(root,lambda:p.region_ui and p.region_ui.overlay is not None)
        assert root.state()=="withdrawn"
        p.region_ui.cancel();until(root,lambda:root.state()=="normal" and p.region_ui is None and str(p.region_button["state"])=="normal")
        assert p.run is None
        # Own synthetic fixture, outside the app's dashboard.
        sw,sh=native_size()
        fixture=tk.Toplevel(root);fixture.overrideredirect(True);fixture.attributes("-topmost",True)
        fixture.geometry("440x340+100+100");fixture.configure(bg="#00ff00")
        root.update();fixture.lift()
        p.region_button.invoke()
        until(root,lambda:p.region_ui and p.region_ui.overlay is not None)
        ui=p.region_ui;ui.destroy_windows()
        ui.region=normalize_region((120,120,400,300,sw,sh))
        root.update();time.sleep(.3)
        with RegionCapture(ui.region) as cap:
            assert cap.image().getpixel((200,150))==(0,255,0), "Synthetic fixture not visible"
        ui.show_confirmation(Image.new("RGB",(1280,720),"#00ff00"))
        assert ui.system_audio.get() and not ui.mic_audio.get()
        ui.system_check.invoke()  # hosted desktop may have no audio endpoint
        ui.go_button.invoke()
        until(root,lambda:p.run and p.run.bytes>0 and str(ui.resync_control["state"])=="normal",55)
        assert root.state()=="iconic",root.state()
        # Restore dashboard on demand without stopping the source; resync from
        # the actual control window, then minimize and use the strip.
        root.deiconify();until(root,lambda:root.state()=="normal" and str(p.resync_button["state"])=="normal")
        with p.appliance.state.lock:
            revision=p.appliance.state.group.revision
            sid=p.appliance.state.session.sid
        p.resync_button.invoke()
        with p.appliance.state.lock:
            assert p.appliance.state.group.revision>revision and p.appliance.state.session.sid==sid
            revision=p.appliance.state.group.revision
        root.iconify();until(root,lambda:root.state()=="iconic")
        ui.resync_control.invoke()
        with p.appliance.state.lock:
            assert p.appliance.state.group.revision>revision and p.appliance.state.session.sid==sid
        ui.stop_control.invoke()
        until(root,lambda:p.run.finished.is_set() and p.region_ui is None and root.state()=="normal",45)
        assert p.run.report["passed"],p.run.report
        fixture.destroy()
        check_viewer()
        assert Path(app.ROOT.parent/"Start The Screen Transporter.bat").is_file()
        print("SINGLE_WINDOW_GATE=PASS one window; source guard; idle minimize/lobby; cancel; real GDI region; live minimize/restore; Resync All on dashboard and strip; Stop restores control window",flush=True)
    finally:
        p.close();root.mainloop()

if __name__=="__main__":run()
