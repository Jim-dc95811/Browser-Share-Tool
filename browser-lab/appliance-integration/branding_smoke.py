"""Windows packaged UI and read-only viewer branding regression."""
import tkinter as tk
import urllib.request
from appliance import Presenter
from camera_source import PAGE
from pathlib import Path


def labels(widget):
    for child in widget.winfo_children():
        if "text" in child.keys():
            yield child.cget("text")
        yield from labels(child)


root = tk.Tk()
p = Presenter(root, addresses=[])
try:
    root.update()
    assert p.root.title() == "The Screen Transporter — Broadcaster"
    assert p.browser.title() == "The Screen Transporter — Browser"
    assert "The Screen Transporter" in list(labels(root))
    assert "Dedicated Browser" in list(labels(p.browser))
    assert "Screen region" in list(labels(p.browser))
    assert p.qr.cget("image") and p.lady.cget("image")
    assert p.lobby.cget("text") == "Waiting for media feed"
    assert "local-only" in p.firewall_status.get()
    assert str(p.firewall_button.cget("state"))=="disabled"
    assert not p.resync_region()
    with urllib.request.urlopen(p.appliance.url, timeout=5) as response:
        page = response.read().decode("utf-8")
    assert "<title>The Screen Transporter — Viewer</title>" in page
    assert "<h1>The Screen Transporter</h1>" in page
    assert "filing-lady.webp" in page
    assert "<title>The Screen Transporter — Camera</title>" in PAGE
    launcher = Path(__file__).resolve().parent.parent / "Start The Screen Transporter.bat"
    assert launcher.is_file()
    assert 'start "" "%~dp0system\\python\\pythonw.exe" "%~dp0system\\appliance.py"' in launcher.read_text()
    assert {p.name for p in launcher.parent.iterdir()} == {"Start The Screen Transporter.bat", "system"}
    print("SCREEN_TRANSPORTER_UI_GATE=PASS: branded two-window GUI, QR, File Lady, loopback viewer, camera page, and launcher layout.", flush=True)
finally:
    p.close()
    root.mainloop()
