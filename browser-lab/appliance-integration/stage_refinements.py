"""Stage only approved refinements from the final burn-in artifact; verify all other bytes."""
import hashlib
import json
from pathlib import Path
import shutil
import sys

CHANGED={"system/appliance.py","system/region_ui.py","system/README.md"}
NEW={"system/firewall_preflight.py","system/WINDOWS_REFINEMENTS_PASS.txt"}
MANIFEST="system/PACKAGE_MANIFEST.json"
BASE_COMMIT="34ccaeb0e7592a5c84d3b9decf12c36efc2a18bd"
BASE_ARTIFACT=17868856055
BASE_RUN=51836948502
BASE_SHA256="e58001d4ca6f4ab028ce1bbca83a79a605a17914a212cc71e1efd2fdbabdb1a8"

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
    for name in sorted(CHANGED | {"system/firewall_preflight.py"}):
        shutil.copyfile(src/name.removeprefix("system/"),package/name)
    print("EXACT_BASELINE_GATE=PASS",len(before),"manifest entries matched",flush=True)

def verify(package,record,commit):
    before=json.loads(record.read_text(encoding="utf-8"))
    after=snap(package)
    assert not before.keys()-after.keys(),before.keys()-after.keys()
    assert after.keys()-before.keys()==NEW,after.keys()-before.keys()
    changed={n for n in before.keys() & after.keys() if before[n]!=after[n]}
    assert changed==CHANGED,changed
    data={"product":"The Screen Transporter","candidate":"refinements-windows-x64","source_commit":commit,
          "baseline":{"commit":BASE_COMMIT,"artifact":BASE_ARTIFACT,"run":BASE_RUN,"zip_sha256":BASE_SHA256},
          "verified_unchanged_files":len(before)-len(changed),
          "manifest_excludes":[MANIFEST],"file_count_excluding_manifest":len(after),
          "total_file_bytes_excluding_manifest":sum(v["bytes"] for v in after.values()),"files":after}
    (package/MANIFEST).write_text(json.dumps(data,indent=2)+"\n",encoding="utf-8")
    print("UNCHANGED_MEDIA_GATE=PASS",data["verified_unchanged_files"],"files unchanged; only approved UI/docs and preflight added",flush=True)
    print("PACKAGE_MANIFEST",data["file_count_excluding_manifest"],data["total_file_bytes_excluding_manifest"],flush=True)

if __name__=="__main__":
    cmd,package,other,value=sys.argv[1:]
    if cmd=="stage":stage(Path(package),Path(other),Path(value))
    elif cmd=="verify":verify(Path(package),Path(other),value)
    else:raise ValueError(cmd)
