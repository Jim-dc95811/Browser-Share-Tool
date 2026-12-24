import ipaddress
import json
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path

root = Path(__file__).resolve().parent
PRIVATE_LANS = tuple(ipaddress.IPv4Network(s) for s in
                     ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"))


def bindable(ip):
    # Verify that this is an address assigned to this machine, without
    # listening on a port or contacting a receiver.
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        try:
            sock.bind((ip, 0))
            return True
        except OSError:
            return False


def filter_lan_addresses(rows, check=bindable):
    found = {}
    for ip, label in rows:
        try:
            address = ipaddress.IPv4Address(ip)
        except (ipaddress.AddressValueError, TypeError):
            continue
        if not any(address in net for net in PRIVATE_LANS):
            continue
        value = str(address)
        if value in found or not check(value):
            continue
        found[value] = label
    return sorted(found.items(), key=lambda x: int(ipaddress.IPv4Address(x[0])))


def discover_lan_addresses():
    rows = []
    if sys.platform == "win32":
        # Query the operating system's configured IPv4 addresses and labels.
        # No Internet services, probing other machines, or routing changes.
        try:
            result = subprocess.check_output(
                ["powershell.exe", "-NoLogo", "-NoProfile", "-NonInteractive",
                 "-Command",
                 "Get-NetIPAddress -AddressFamily IPv4 -AddressState Preferred "
                 "-ErrorAction Stop | Select-Object IPAddress,InterfaceAlias "
                 "| ConvertTo-Json -Compress"],
                stderr=subprocess.DEVNULL, timeout=10,
                text=True, encoding="utf-8", errors="replace"
            ).strip().lstrip("\ufeff")
            records = json.loads(result) if result else []
            if isinstance(records, dict):
                records = [records]
            rows.extend((row.get("IPAddress"), row.get("InterfaceAlias") or "LAN")
                        for row in (records or []) if isinstance(row, dict))
        except (OSError, subprocess.SubprocessError, ValueError, TypeError):
            pass
    # The V6.3 hostname-based lookup is also a useful fallback.
    try:
        rows.extend((entry[4][0], "LAN") for entry in
                    socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET))
    except OSError:
        pass
    return filter_lan_addresses(rows)


def choose_lan_address(addresses, ask=input, say=print):
    if not addresses:
        say("No assigned private LAN IPv4 address found. Using this computer only.")
        return "127.0.0.1"
    if len(addresses) == 1:
        ip, label = addresses[0]
        say(f"Detected broadcasting LAN: {ip} ({label})")
        return ip
    say("Choose the LAN interface that your audience can reach:")
    for i, (ip, label) in enumerate(addresses, 1):
        say(f"  {i}. {ip} ({label})")
    say("  0. This computer only")
    while True:
        answer = ask("LAN interface number: ").strip()
        if answer.isascii() and answer.isdecimal():
            number = int(answer)
            if number == 0:
                return "127.0.0.1"
            if 1 <= number <= len(addresses):
                return addresses[number - 1][0]
        say("Select a displayed number.")


def main():
    if not (root/"WINDOWS_SMOKE_PASS.txt").is_file():
        raise SystemExit("The hosted Windows smoke test has not passed. This build is not approved for burn-in.")
    if not all(shutil.which(x) for x in ("ffmpeg","ffprobe")):
        raise SystemExit("FFmpeg and ffprobe must be installed and on PATH.")
    print("Browser Broadcast Appliance - Windows local-media engineering burn-in")
    print("Uses your own V6.3 folder, without modifying or running its publisher. Separate port 8834.")
    v63=Path(input("Path to your extracted V6.3 folder: ").strip().strip('"')).resolve()
    if not (v63/"server.py").is_file() or not (v63/"viewer.html").is_file():
        raise SystemExit("V6.3 folder not found.")
    ip = choose_lan_address(discover_lan_addresses())
    if not bindable(ip):
        raise SystemExit("The chosen LAN address is no longer assigned. Reconnect to the LAN and restart.")
    print(f"Audience URL: http://{ip}:8834/")
    source=input("Local WebM file path (blank = supplied 5-minute test): ").strip().strip('"')
    path=Path(source).resolve() if source else root/"burnin.webm"
    if not path.is_file() or path.suffix.lower()!=".webm":raise SystemExit("Local WebM not found.")
    print("The CEF browser sandbox stays enabled. Granting its required read/execute ACL only on the packaged runtime folder.")
    subprocess.run(["icacls",str(root/"runtime"),"/grant","*S-1-15-2-2:(OI)(CI)(RX)"],check=True)
    out=root/"runs"/time.strftime("%Y%m%d-%H%M%S")
    out.parent.mkdir(exist_ok=True)
    print("Test logs:",out)
    return subprocess.call([sys.executable,str(root/"burnin.py"),"--native",str(root/"runtime/bst_appliance.exe"),"--source",str(path),"--output",str(out),"--v63",str(v63),"--viewer-host",ip])


if __name__ == "__main__":
    sys.exit(main())
