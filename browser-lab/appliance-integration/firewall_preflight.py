"""Read-only Windows application-rule preflight and explicitly approved private-LAN rule.

No automatic elevation, profile change, firewall disable, broad exception, external
network probe, or rule deletion. An application rule is evidence, not proof of
effective policy or end-to-end reachability.
"""
import base64
import hashlib
import ipaddress
import json
import os
from pathlib import Path
import subprocess
import sys

PORT = 8834
PRIVATE = tuple(ipaddress.IPv4Network(n) for n in ("10.0.0.0/8","172.16.0.0/12","192.168.0.0/16"))
ROOT = Path(__file__).resolve().parent
PUBLISHER = ROOT / "python" / "pythonw.exe"

def private_network(value):
    n = ipaddress.IPv4Network(value, strict=True)
    if not any(n.subnet_of(p) for p in PRIVATE):
        raise ValueError("Only explicit private IPv4 audience networks are allowed.")
    return n

def scopes(value):
    parts = [x.strip() for x in value.split(",") if x.strip()]
    if not 1 <= len(parts) <= 16:
        raise ValueError("Specify one to sixteen private IPv4 addresses or CIDR networks.")
    return [str(x) for x in sorted(set(private_network(x) for x in parts))]

def local_scope(ip, prefix):
    return str(private_network(str(ipaddress.IPv4Network(f"{ip}/{int(prefix)}", strict=False))))

def rule_name(program, ip, alias, remote):
    data = json.dumps([os.path.normcase(program), ip, alias.casefold(), remote], ensure_ascii=True)
    return "ScreenTransporter-" + hashlib.sha256(data.encode()).hexdigest()[:24]

def _payload(data):
    return base64.b64encode(json.dumps(data,ensure_ascii=True).encode()).decode("ascii")

def _script(body, data):
    # No user text is interpolated into PowerShell source; JSON is data.
    return "$ErrorActionPreference='Stop'; [Console]::OutputEncoding=[Text.UTF8Encoding]::new($false); " +            "$d=([Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('" + _payload(data) + "')) | ConvertFrom-Json);\n" + body

def _encode(script):
    return base64.b64encode(script.encode("utf-16-le")).decode("ascii")

def _ps(body, data, timeout=30):
    if sys.platform != "win32":
        raise RuntimeError("Windows firewall inspection is only available on Windows.")
    powershell = Path(os.environ.get("SystemRoot",r"C:\Windows"))/"System32"/"WindowsPowerShell"/"v1.0"/"powershell.exe"
    result = subprocess.run([str(powershell),"-NoLogo","-NoProfile","-NonInteractive","-EncodedCommand",_encode(_script(body,data))],
                           capture_output=True,text=True,encoding="utf-8",errors="replace",
                           timeout=timeout,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
    if result.returncode:
        raise RuntimeError("Windows did not complete the firewall operation (policy, permissions, or cancellation).")
    return result.stdout.strip().lstrip("\ufeff")

INSPECT = r"""
$a=Get-NetIPAddress -IPAddress ([string]$d.ip) -AddressFamily IPv4
$connections=@(Get-NetConnectionProfile -InterfaceIndex $a.InterfaceIndex)
if ($connections.Count -ne 1) {throw 'No unique connection profile'}
$cat=[string]$connections[0].NetworkCategory
$profile=if ($cat -eq 'DomainAuthenticated') {'Domain'} else {$cat}
$p=Get-NetFirewallProfile -PolicyStore ActiveStore -Name $profile
$rules=@()
$filters=@(Get-NetFirewallApplicationFilter -PolicyStore ActiveStore | Where-Object {
    [Environment]::ExpandEnvironmentVariables([string]$_.Program) -ieq [string]$d.program -or
    [Environment]::ExpandEnvironmentVariables([string]$_.Program) -like '*\system\python\pythonw.exe'
})
foreach($f in $filters) {
    foreach($r in @($f | Get-NetFirewallRule)) {
        if ([string]$r.Direction -ne 'Inbound') {continue}
        $port=$r | Get-NetFirewallPortFilter
        $addr=$r | Get-NetFirewallAddressFilter
        $iface=$r | Get-NetFirewallInterfaceFilter
        $service=$r | Get-NetFirewallServiceFilter
        $rules+=@{name=[string]$r.Name; program=[Environment]::ExpandEnvironmentVariables([string]$f.Program);
            enabled=[string]$r.Enabled; action=[string]$r.Action; profile=[string]$r.Profile;
            protocol=[string]$port.Protocol; localport=@($port.LocalPort | ForEach-Object {[string]$_});
            local=@($addr.LocalAddress | ForEach-Object {[string]$_}); remote=@($addr.RemoteAddress | ForEach-Object {[string]$_});
            interface=@($iface.InterfaceAlias | ForEach-Object {[string]$_}); service=[string]$service.Service;
            edge=[string]$r.EdgeTraversalPolicy}
    }
}
@{ip=[string]$a.IPAddress; prefix=[int]$a.PrefixLength; alias=[string]$a.InterfaceAlias;
  profile=$profile; enabled=[string]$p.Enabled; inbound=[string]$p.AllowInboundRules;
  localrules=[string]$p.AllowLocalFirewallRules; rules=@($rules)} | ConvertTo-Json -Depth 6 -Compress
"""

def covers_port(rule):
    if rule.get("protocol","").lower() not in ("tcp","6","any","256"):
        return False
    for port in rule.get("localport",[]):
        if port.lower()=="any" or port==str(PORT): return True
        try:
            lo,hi=map(int,port.split("-"))
            if lo<=PORT<=hi:return True
        except ValueError: pass
    return False

def classify(ip, program, info):
    if info.get("ip") != ip or not info.get("alias"):
        raise ValueError("Selected interface not verified")
    profile=info.get("profile","Unknown")
    rules=info.get("rules",[])
    current=[r for r in rules if r.get("program","").casefold()==program.casefold()]
    stale=[r for r in rules if r not in current]
    relevant=[r for r in current if r.get("enabled")=="True" and covers_port(r) and
              (profile in [p.strip() for p in r.get("profile","").split(",")] or r.get("profile")=="Any")]
    allows=[r for r in relevant if r.get("action")=="Allow"]
    blocks=[r for r in relevant if r.get("action")=="Block"]
    eligible=(profile=="Private" and info.get("enabled")=="True" and
              info.get("inbound")!="False" and info.get("localrules")!="False")
    scope=None
    try: scope=local_scope(ip,info["prefix"])
    except (ValueError,TypeError,KeyError): eligible=False
    exact=[]
    for r in allows:
        try:
            remote=r.get("remote",[])
            if not remote: continue
            for n in remote: private_network(n)
            if (r.get("profile")=="Private" and r.get("protocol","").lower() in ("tcp","6")
                and r.get("localport")==[str(PORT)] and r.get("local")==[ip]
                and r.get("interface")==[info["alias"]] and r.get("service")=="Any"
                and r.get("edge")=="Block"):
                exact.append(r)
        except (ValueError,TypeError): pass
    if profile!="Private": status="Firewall: "+profile+" profile — no automatic rule"
    elif info.get("enabled")!="True": status="Firewall: not enabled or state unknown"
    elif info.get("inbound")=="False" or info.get("localrules")=="False": status="Firewall: managed policy restricts inbound rules"
    elif blocks: status="Firewall: app-specific block rule found"
    elif exact and len(exact)==len(allows): status="Firewall: scoped app rule found"
    elif allows: status="Firewall: existing app allow rule — review scope"
    elif stale: status="Firewall: old package path detected"
    else: status="Firewall: no matching app rule found"
    return dict(info, status=status, program=program, scope=scope,
                can_add=bool(eligible and not blocks and not allows), exact=len(exact),
                stale=len(stale), current=len(current), allows=len(allows), blocks=len(blocks))

def inspect(ip, program=PUBLISHER):
    program=str(program)
    if ip=="127.0.0.1":
        return {"ip":ip,"status":"Firewall: local-only — no LAN rule needed","can_add":False}
    try:
        ip=str(ipaddress.IPv4Address(ip))
        if not any(ipaddress.IPv4Address(ip) in n for n in PRIVATE):
            raise ValueError("Not a private IPv4 interface")
        if not Path(program).is_file(): raise ValueError("Bundled publisher missing")
        return classify(ip,program,json.loads(_ps(INSPECT,{"ip":ip,"program":program})))
    except (OSError,ValueError,RuntimeError,TypeError,subprocess.SubprocessError):
        return {"ip":ip,"program":program,"status":"Firewall: inspection unavailable; verify receiver connection","can_add":False}

CREATE = r"""
$a=Get-NetIPAddress -IPAddress ([string]$d.ip) -AddressFamily IPv4
if ([string]$a.InterfaceAlias -cne [string]$d.alias) {throw 'Interface changed'}
$c=@(Get-NetConnectionProfile -InterfaceIndex $a.InterfaceIndex)
if ($c.Count -ne 1 -or [string]$c[0].NetworkCategory -ne 'Private') {throw 'Not a Private network'}
$p=Get-NetFirewallProfile -PolicyStore ActiveStore -Name Private
if ([string]$p.Enabled -ne 'True' -or [string]$p.AllowInboundRules -eq 'False' -or [string]$p.AllowLocalFirewallRules -eq 'False') {throw 'Policy does not allow local private rule'}
if (!(Test-Path -LiteralPath ([string]$d.program) -PathType Leaf)) {throw 'Publisher moved'}
if (Get-NetFirewallRule -PolicyStore PersistentStore -Name ([string]$d.name) -ErrorAction SilentlyContinue) {throw 'Rule already exists; inspect instead'}
New-NetFirewallRule -PolicyStore PersistentStore -Name ([string]$d.name) -DisplayName 'The Screen Transporter audience (Private)' -Enabled True -Direction Inbound -Action Allow -Profile Private -Program ([string]$d.program) -Protocol TCP -LocalPort 8834 -LocalAddress ([string]$d.ip) -RemoteAddress ([string[]]$d.remote) -InterfaceAlias ([string]$d.alias) -EdgeTraversalPolicy Block | Out-Null
"""

def allow_approved(info, remote):
    """Call only after explicit scope approval. Revalidate before requesting UAC."""
    remote=scopes(",".join(remote))
    ip=info["ip"]
    now=inspect(ip)
    if not now.get("can_add") or now.get("alias")!=info.get("alias") or now.get("program")!=info.get("program"):
        raise RuntimeError("Firewall or interface changed. Review the current inspection again.")
    program=now["program"]
    data=dict(ip=ip,program=program,alias=now["alias"],remote=remote,name=rule_name(program,ip,now["alias"],remote))
    encoded=_encode(_script(CREATE,data))
    # Elevation is only for this one narrowly scoped rule, after a separate visible consent dialog.
    wrapper=r"""
$exe=Join-Path $env:SystemRoot 'System32\WindowsPowerShell\v1.0\powershell.exe'
$p=Start-Process -FilePath $exe -ArgumentList @('-NoLogo','-NoProfile','-NonInteractive','-EncodedCommand',[string]$d.command) -Verb RunAs -Wait -PassThru
exit $p.ExitCode
"""
    _ps(wrapper,{"command":encoded},timeout=180)
    return inspect(ip)

def describe(info):
    lines=[info["status"],"", "Application-specific inspection only; remote access is not proven."]
    if info.get("alias"):
        lines += ["",f"Adapter: {info['alias']} ({info['ip']})",f"Profile: {info['profile']}",
                  f"Publisher: {info['program']}",f"TCP port: {PORT}",
                  f"Current app rules: {info['current']}; old paths: {info['stale']}",
                  f"Matching allow: {info['allows']}; block: {info['blocks']}"]
        if info.get("scope"):lines.append("Default audience range: "+info["scope"])
    lines += ["","Existing firewall rules are never removed or changed by this tool. Confirm access from an actual receiver."]
    return "\n".join(lines)
