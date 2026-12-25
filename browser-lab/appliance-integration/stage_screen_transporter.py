"""Stage branding-only release from a known complete Windows artifact, verify untouched bytes."""
import hashlib
import json
import shutil
import sys
from pathlib import Path

OLD = "Browser Broadcast Appliance"
NEW = "The Screen Transporter"
old_bat = "Start Browser Broadcast Appliance.bat"
new_bat = "Start The Screen Transporter.bat"
BRANDED = ("appliance.py", "camera_source.py", "receiver/viewer.html")
PREVIOUS = {
    "commit": "e0068d4d569070fefd558328fcb68a2b156f2815",
    "run": 51830665023,
    "artifact": 17865198706,
    "zip_sha256": "683a5b1a553051be90bc5e9c4b1119d29073e0269cca330d9486de7ddb11afb1",
}
GATE = "system/WINDOWS_SCREEN_TRANSPORTER_PASS.txt"
MANIFEST = "system/PACKAGE_MANIFEST.json"


def snapshot(root):
    result = {}
    for p in sorted(root.rglob("*")):
        if p.is_file():
            with p.open("rb") as stream:
                digest = hashlib.file_digest(stream, "sha256").hexdigest()
            result[p.relative_to(root).as_posix()] = {"sha256": digest, "bytes": p.stat().st_size}
    return result


def stage(package, source, baseline_path):
    assert {x.name for x in package.iterdir()} == {old_bat, "system"}, "Unexpected original root layout"
    system = package / "system"
    for name in ("WINDOWS_REGION_AUDIO_PASS.txt", "WINDOWS_REGION_UI_PASS.txt",
                 "WINDOWS_INTEGRATION_PASS.txt", "runtime/bst_appliance.exe",
                 "runtime/libcef.dll", "tools/ffmpeg.exe", "tools/ffprobe.exe",
                 "tools/region_audio.exe", "python/python.exe", "python/pythonw.exe",
                 "receiver/filing-lady.webp", "engine.py", "region_source.py",
                 "region_audio.py", "region_ui.py", "receiver/server.py", "webm_mse.py"):
        assert (system / name).is_file(), f"Incomplete baseline: {name}"
    assert "REGION_AUDIO_GATE=PASS" in (system / "WINDOWS_REGION_AUDIO_PASS.txt").read_text(encoding="utf-8-sig")
    baseline_path.write_text(json.dumps(snapshot(package)), encoding="utf-8")
    for name in BRANDED:
        old = (system / name).read_text(encoding="utf-8")
        new = (source / name).read_text(encoding="utf-8")
        assert OLD in old and new == old.replace(OLD, NEW), f"Non-branding change in {name}"
        shutil.copyfile(source / name, system / name)
    old = (package / old_bat).read_text(encoding="utf-8")
    new = (source / new_bat).read_text(encoding="utf-8")
    assert new == old.replace(OLD, NEW), "Launcher behavior changed"
    # Explicit Windows newlines; launcher still uses relative paths and bundled Python.
    (package / new_bat).write_bytes(new.replace("\n", "\r\n").encode("utf-8"))
    (package / old_bat).unlink()
    shutil.copyfile(source / "README.md", system / "README.md")
    print("BRANDING_STAGE_GATE=PASS — exact brand string replacements only; original package inventory recorded", flush=True)


def verify(package, baseline_path, commit):
    before = json.loads(baseline_path.read_text(encoding="utf-8"))
    after = snapshot(package)
    removed = {old_bat}
    added = {new_bat, GATE}
    modified = {"system/" + p for p in BRANDED} | {"system/README.md"}
    assert before.keys() - after.keys() == removed, f"Unexpected removed files: {before.keys() - after.keys()}"
    assert after.keys() - before.keys() == added, f"Unexpected added files: {after.keys() - before.keys()}"
    changed = {name for name in before.keys() & after.keys() if before[name] != after[name]}
    assert changed == modified, f"Unexpected modified files: {changed}"
    assert (package / GATE).read_text(encoding="utf-8-sig").startswith("SCREEN_TRANSPORTER_GATE=PASS")
    data = {"product": NEW, "candidate": "final-burn-in-windows-x64", "source_commit": commit,
            "baseline": PREVIOUS, "verified_unchanged_files": len(before) - len(removed) - len(modified),
            "manifest_excludes": [MANIFEST], "file_count_excluding_manifest": len(after),
            "total_file_bytes_excluding_manifest": sum(v["bytes"] for v in after.values()),
            "files": after}
    (package / MANIFEST).write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    print("UNCHANGED_RUNTIME_GATE=PASS", data["verified_unchanged_files"],
          "previous files byte-identical; only approved branding/docs and renamed launcher changed.", flush=True)
    print("PACKAGE_MANIFEST", data["file_count_excluding_manifest"], data["total_file_bytes_excluding_manifest"], flush=True)


if __name__ == "__main__":
    action, package, other, value = sys.argv[1:]
    package = Path(package)
    if action == "stage":
        stage(package, Path(other), Path(value))
    elif action == "verify":
        verify(package, Path(other), value)
    else:
        raise ValueError(action)
