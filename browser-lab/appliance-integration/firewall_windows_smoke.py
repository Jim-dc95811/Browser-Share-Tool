"""Read-only Windows gate. Never create a firewall rule on hosted CI."""
import json
from pathlib import Path
from firewall_preflight import INSPECT, CREATE, _script, _ps, inspect, PUBLISHER
from lan import discover_lan_addresses

# Parse both elevated and non-elevated scripts against the real Windows PowerShell AST.
for body in (INSPECT, CREATE):
    source=_script(body,{"ip":"192.168.1.8","program":str(PUBLISHER)})
    answer=_ps(r"""
$tokens=$null;$errors=$null
[System.Management.Automation.Language.Parser]::ParseInput([string]$d.source,[ref]$tokens,[ref]$errors) | Out-Null
if ($errors.Count) {throw ('PowerShell syntax: '+($errors -join '; '))}
'PARSED'
""",{"source":source})
    assert answer=="PARSED",answer
assert PUBLISHER.is_file()
local=inspect("127.0.0.1")
assert not local["can_add"]
addresses=discover_lan_addresses()
if addresses:
    result=inspect(addresses[0][0])
    assert "status" in result
    if result.get("alias"):
        print("FIREWALL_ACTUAL_READ_ONLY="+result["status"],flush=True)
        assert result.get("ip")==addresses[0][0]
        if result["profile"]!="Private":assert not result["can_add"]
    else:print("FIREWALL_ACTUAL_QUERY_UNAVAILABLE: hosted policy/profile or permissions",flush=True)
else:print("FIREWALL_ACTUAL_QUERY_UNAVAILABLE: no selected private IPv4 interface",flush=True)
print("FIREWALL_GATE=PASS: PowerShell AST, packaged Python path, local-only mode, read-only hosted inspection; no elevated rule applied.",flush=True)
