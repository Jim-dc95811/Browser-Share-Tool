"""Explicitly authorize a bounded live camera and microphone beta."""
import shutil
import subprocess
import sys
import time
from pathlib import Path
from start import choose_lan_address, discover_lan_addresses, bindable, root

def main():
    if not (root/"WINDOWS_CAMERA_PASS.txt").is_file():
        raise SystemExit("The automated camera test has not passed. The package is not approved.")
    if not all(shutil.which(x) for x in ("ffmpeg","ffprobe")):
        raise SystemExit("FFmpeg and ffprobe must be installed and on PATH.")
    print("Browser Broadcast Appliance — Windows camera and microphone beta")
    print("Uses your existing V6.3 receiver, on separate port 8835. Does not modify V6.3 or R2.")
    v63=Path(input("Path to your extracted V6.3 folder: ").strip().strip('"')).resolve()
    if not (v63/"server.py").is_file() or not (v63/"viewer.html").is_file():
        raise SystemExit("V6.3 folder not found.")
    ip=choose_lan_address(discover_lan_addresses())
    if not bindable(ip):
        raise SystemExit("Selected LAN address is no longer assigned.")
    times=input("Camera test duration in seconds (blank = 120, range 20–600): ").strip()
    if times and (not times.isascii() or not times.isdecimal() or not 20<=int(times)<=600):
        raise SystemExit("Enter a number from 20 to 600.")
    seconds=int(times) if times else 120
    print(f"Audience link: http://{ip}:8835/")
    print("This will transmit the default camera and microphone to viewers on the selected LAN.")
    print("No desktop capture. No system audio capture. No permanent camera recording.")
    print("Keep the camera scene private until ready, and mute nearby audience devices to avoid feedback.")
    if input("Type START to authorize camera and microphone: ").strip()!="START":
        raise SystemExit("Canceled. No camera or microphone was opened.")
    print("The CEF sandbox remains enabled; granting read/execute permission only to the bundled runtime.")
    subprocess.run(["icacls",str(root/"runtime"),"/grant","*S-1-15-2-2:(OI)(CI)(RX)"],check=True)
    out=root/"runs"/time.strftime("%Y%m%d-%H%M%S")
    out.parent.mkdir(exist_ok=True)
    print("Test logs:",out)
    return subprocess.call([sys.executable,str(root/"burnin.py"),"--native",str(root/"runtime/bst_appliance.exe"),
                            "--camera-seconds",str(seconds),"--output",str(out),"--v63",str(v63),
                            "--viewer-host",ip,"--viewer-port","8835"])

if __name__=="__main__":
    sys.exit(main())
