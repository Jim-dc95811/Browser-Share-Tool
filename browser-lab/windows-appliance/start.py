import ipaddress, shutil, subprocess, sys, time
from pathlib import Path

root=Path(__file__).resolve().parent
if not (root/"WINDOWS_SMOKE_PASS.txt").is_file():
    raise SystemExit("The hosted Windows smoke test has not passed. This build is not approved for burn-in.")
if not all(shutil.which(x) for x in ("ffmpeg","ffprobe")):
    raise SystemExit("FFmpeg and ffprobe must be installed and on PATH.")
print("Browser Broadcast Appliance - Windows local-media engineering burn-in")
print("Uses your own V6.3 folder, without modifying or running its publisher. Separate port 8834.")
v63=Path(input("Path to your extracted V6.3 folder: ").strip().strip('"')).resolve()
if not (v63/"server.py").is_file() or not (v63/"viewer.html").is_file():
    raise SystemExit("V6.3 folder not found.")
ip=input("Viewer IPv4 address (blank = this computer only): ").strip() or "127.0.0.1"
address=ipaddress.IPv4Address(ip)
if not address.is_private or address.is_unspecified or address.is_multicast:
    raise SystemExit("Select an explicit private LAN IPv4 address or 127.0.0.1.")
source=input("Local WebM file path (blank = supplied 5-minute test): ").strip().strip('"')
path=Path(source).resolve() if source else root/"burnin.webm"
if not path.is_file() or path.suffix.lower()!=".webm":raise SystemExit("Local WebM not found.")
print("The CEF browser sandbox stays enabled. Granting its required read/execute ACL only on the packaged runtime folder.")
subprocess.run(["icacls",str(root/"runtime"),"/grant","*S-1-15-2-2:(OI)(CI)(RX)"],check=True)
out=root/"runs"/time.strftime("%Y%m%d-%H%M%S")
out.parent.mkdir(exist_ok=True)
print("Test logs:",out)
sys.exit(subprocess.call([sys.executable,str(root/"burnin.py"),"--native",str(root/"runtime/bst_appliance.exe"),"--source",str(path),"--output",str(out),"--v63",str(v63),"--viewer-host",ip]))
