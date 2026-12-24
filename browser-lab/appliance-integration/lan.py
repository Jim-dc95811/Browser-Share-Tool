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
                stderr=subprocess.DEVNULL, timeout=10, creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0),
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

