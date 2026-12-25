"""Derive the region-only candidate from the exact tested refinement package."""
import hashlib
import json
from pathlib import Path
import shutil
import sys

CHANGED={"system/appliance.py","system/README.md"}
NEW={"system/WINDOWS_REGION_ONLY_PASS.txt"}
MANIFEST="system/PACKAGE_MANIFEST.json"
BASE_COMMIT="fbe1679f14e8d3850c719d00f85c0c38220fdc54"
BASE_ARTIFACT=17869436924
BASE_RUN=51839260883
BASE_SHA256="e4ecb50d6927d6c164d42620f6b0b1d3954a6877e1f6417877e7fc7353ff243f"

def snap(root):
    files={}
    for p in sorted(root.rglob("*")):
        if p.is_file() and p.relative_to(root).as_posix()!=MANIFEST:
            with p.open("rb") as f: digest=hashlib.file_digest(f,"sha256").hexdigest()
            files[p.relative_to(root).as_posix()]={"sha256":digest,"bytes":p.stat().st_size}
    return files

def stage(package,src,record):
    assert {p.name for p in package.iterdir()}=={"Start The Screen Transporter.bat","system"}
    manifest=json.loads((package/MANIFEST).read_text(encoding="utf-8"))
    assert manifest["source_commit"]==BASE_COMMIT
    before=snap(package)
    assert before==manifest["files"],"Base package inventory/hash mismatch"
    record.write_text(json.dumps(before),encoding="utf-8")
    assert (package/"system/runtime/libcef.dll").is_file()
    shutil.rmtree(package/"system/runtime")
    for name in ("CEF-LICENSE.txt","CEF-CREDITS.html"):
        (package/"system"/name).unlink()
    for name in sorted(CHANGED):
        shutil.copyfile(src/name.removeprefix("system/"),package/name)
    print("EXACT_BASELINE_GATE=PASS",len(before),"manifest entries matched",flush=True)

def verify(package,record,commit):
    before=json.loads(record.read_text(encoding="utf-8"))
    after=snap(package)
    removed={n for n in before if n.startswith("system/runtime/") or n in {"system/CEF-LICENSE.txt","system/CEF-CREDITS.html"}}
    assert before.keys()-after.keys()==removed,(before.keys()-after.keys())^removed
    assert removed and not (package/"system/runtime").exists()
    assert after.keys()-before.keys()==NEW,after.keys()-before.keys()
    changed={n for n in before.keys() & after.keys() if before[n]!=after[n]}
    assert changed==CHANGED,changed
    data={"product":"The Screen Transporter","candidate":"region-only-windows-x64","source_commit":commit,
          "baseline":{"commit":BASE_COMMIT,"artifact":BASE_ARTIFACT,"run":BASE_RUN,"zip_sha256":BASE_SHA256},
          "verified_unchanged_files":len(before)-len(changed)-len(removed),
          "removed_cef_files":len(removed),"removed_cef_bytes":sum(before[n]["bytes"] for n in removed),
          "manifest_excludes":[MANIFEST],"file_count_excluding_manifest":len(after),
          "total_file_bytes_excluding_manifest":sum(v["bytes"] for v in after.values()),"files":after}
    (package/MANIFEST).write_text(json.dumps(data,indent=2)+"\n",encoding="utf-8")
    print("UNCHANGED_MEDIA_GATE=PASS",data["verified_unchanged_files"],"files unchanged; UI/docs updated and embedded browser removed",flush=True)
    print("REMOVED_CEF",data["removed_cef_files"],data["removed_cef_bytes"],flush=True)
    print("PACKAGE_MANIFEST",data["file_count_excluding_manifest"],data["total_file_bytes_excluding_manifest"],flush=True)

if __name__=="__main__":
    cmd,package,other,value=sys.argv[1:]
    if cmd=="stage":stage(Path(package),Path(other),Path(value))
    elif cmd=="verify":verify(Path(package),Path(other),value)
    else:raise ValueError(cmd)
