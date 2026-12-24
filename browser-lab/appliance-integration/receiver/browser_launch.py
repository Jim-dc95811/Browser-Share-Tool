"""Open the requested locally installed browser; never download or install it."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import webbrowser

NAMES={"edge":"msedge","chrome":"chrome","firefox":"firefox"}
SUBDIR={"edge":"Microsoft/Edge/Application/msedge.exe",
        "chrome":"Google/Chrome/Application/chrome.exe",
        "firefox":"Mozilla Firefox/firefox.exe"}

def find_browser(name):
    if sys.platform=="win32":
        import winreg
        exe=NAMES[name]+".exe"
        for hive in (winreg.HKEY_CURRENT_USER,winreg.HKEY_LOCAL_MACHINE):
            for view in (0,winreg.KEY_WOW64_64KEY,winreg.KEY_WOW64_32KEY):
                try:
                    with winreg.OpenKey(hive,r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths"+"\\"+exe,0,winreg.KEY_READ|view) as key:
                        path=Path(os.path.expandvars(winreg.QueryValueEx(key,None)[0].strip('"')))
                        if path.is_file():return str(path)
                except OSError:pass
        for var in ("PROGRAMFILES","PROGRAMFILES(X86)","LOCALAPPDATA"):
            root=os.getenv(var)
            if root:
                path=Path(root)/SUBDIR[name]
                if path.is_file():return str(path)
        return shutil.which(exe)
    return next((p for n in {"edge":("microsoft-edge","msedge"),"chrome":("google-chrome","chromium","chromium-browser"),"firefox":("firefox",)}[name] if (p:=shutil.which(n))),None)

def open_publisher(name,url):
    if name=="default":
        if not webbrowser.open(url):raise OSError("No default browser was opened")
    else:
        executable=find_browser(name)
        if not executable:raise OSError(name+" is not installed or was not found")
        subprocess.Popen([executable,url],close_fds=True)
