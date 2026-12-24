"""Prove the packaged Python can bring up both real Tk windows and the lobby."""
import tkinter as tk
import urllib.request
from appliance import Presenter
root=tk.Tk()
p=Presenter(root,addresses=[])
root.update()
assert p.root.winfo_exists() and p.browser.winfo_exists()
assert p.qr.cget("image") and p.lady.cget("image")
assert p.lobby.cget("text")=="Waiting for media feed"
assert b"filing-lady.webp" in urllib.request.urlopen(p.appliance.url,timeout=5).read()
p.close()
root.mainloop()
print("PASS: bundled Python/Tk/Pillow, both windows, QR and waiting lobby.")
