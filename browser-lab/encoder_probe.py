#!/usr/bin/env python3
"""Phase 0 of the independent browser transmitter: synthetic, offline encoder test.

No browser capture, no LAN server, no remote URLs, no microphone or audible
audio. The visual source moves, becomes still, then moves again; audio is silence.
Only Python 3, FFmpeg and FFprobe are required.
"""
import argparse
import json
import pathlib
import shutil
import subprocess
import tempfile
import threading
import time


def run_probe(seconds, root):
    for exe in ("ffmpeg", "ffprobe"):
        if not shutil.which(exe):
            raise RuntimeError(f"Required tool not found on PATH: {exe}")
    root.mkdir(parents=True, exist_ok=True)
    run_dir = pathlib.Path(tempfile.mkdtemp(prefix="probe-", dir=root))
    sample = run_dir / "output.webm"
    phase = seconds // 3
    graph = (
        f"testsrc2=size=1280x720:rate=30:duration={phase}[motion1];"
        f"color=c=0x305070:size=1280x720:rate=30:duration={phase}[still];"
        f"testsrc2=size=1280x720:rate=30:duration={phase}[motion2];"
        "[motion1][still][motion2]concat=n=3:v=1:a=0"
    )
    command = [
        "ffmpeg", "-hide_banner", "-nostdin", "-loglevel", "warning",
        "-re", "-f", "lavfi", "-i", graph,
        "-re", "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo",
        "-map", "0:v:0", "-map", "1:a:0", "-t", str(seconds),
        "-r", "30", "-c:v", "libvpx", "-pix_fmt", "yuv420p",
        "-deadline", "realtime", "-cpu-used", "6", "-threads", "4",
        "-b:v", "2500k", "-g", "60", "-keyint_min", "60",
        "-lag-in-frames", "0", "-c:a", "libopus", "-b:a", "128k",
        "-frame_duration", "20",
        "-f", "webm", "-live", "1", "-cluster_time_limit", "2000",
        "-flush_packets", "1", "pipe:1",
    ]
    started = time.monotonic()
    first = last = None
    max_gap = 0.0
    count = 0
    total = 0
    # Hard limit protects the local experiment from excessive output.
    byte_limit = seconds * 2_000_000 + 4_000_000
    with (run_dir / "encoder.log").open("wb") as log, sample.open("xb") as output:
        proc = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=log)
        watchdog = threading.Timer(seconds * 3 + 30, proc.kill)
        watchdog.daemon = True
        watchdog.start()
        try:
            while True:
                block = proc.stdout.read1(65536)
                if not block:
                    break
                now = time.monotonic()
                if first is None:
                    first = now
                if last is not None:
                    max_gap = max(max_gap, now - last)
                last = now
                total += len(block)
                count += 1
                if total > byte_limit:
                    raise RuntimeError("Output exceeded experiment byte limit")
                output.write(block)
            code = proc.wait()
            if code:
                raise RuntimeError(f"Encoder exit {code}; see {run_dir / 'encoder.log'}")
        finally:
            watchdog.cancel()
            if proc.poll() is None:
                proc.kill()
            proc.wait()
            proc.stdout.close()
    wall = time.monotonic() - started

    metadata = json.loads(subprocess.check_output([
        "ffprobe", "-v", "error", "-show_streams", "-show_packets",
        "-show_entries",
        "stream=index,codec_name,codec_type,width,height,r_frame_rate,sample_rate,channels:"
        "packet=stream_index,pts_time,duration_time,flags",
        "-of", "json", str(sample)
    ], timeout=60))
    streams = {s["codec_type"]: s for s in metadata["streams"]}
    tracks = {}
    for kind in ("video", "audio"):
        stream = streams[kind]
        packets = [p for p in metadata["packets"] if p["stream_index"] == stream["index"]]
        pts = [float(p["pts_time"]) for p in packets]
        durations = [float(p.get("duration_time") or 0) for p in packets]
        gaps = [b-a for a, b in zip(pts, pts[1:])]
        keys = [t for t, p in zip(pts, packets) if "K" in p.get("flags", "")]
        tracks[kind] = {
            "codec": stream["codec_name"], "packets": len(pts),
            "first_pts_s": round(pts[0], 6),
            "last_pts_s": round(pts[-1], 6),
            "end_pts_s": round(pts[-1]+durations[-1], 6),
            "max_pts_gap_s": round(max(gaps, default=0), 6),
            "monotonic_pts": all(delta > 0 for delta in gaps),
        }
        if kind == "video":
            tracks[kind].update(
                resolution=[stream["width"], stream["height"]],
                frame_rate=stream["r_frame_rate"],
                keyframes=len(keys),
                max_keyframe_interval_s=round(max((b-a for a,b in zip(keys,keys[1:])), default=0), 6),
                first_packet_keyframe=("K" in packets[0].get("flags", "")),
            )
        else:
            tracks[kind].update(sample_rate=int(stream["sample_rate"]), channels=stream["channels"])
    # Decode the entire finite sample; do not rely on metadata alone.
    decoded = subprocess.run([
        "ffmpeg", "-hide_banner", "-nostdin", "-v", "error", "-xerror",
        "-i", str(sample), "-map", "0:v:0", "-map", "0:a:0", "-f", "null", "-"
    ], capture_output=True, timeout=60)
    v, a = tracks["video"], tracks["audio"]
    end_delta = abs(a["end_pts_s"]-v["end_pts_s"])
    tests = {
        "exactly_one_video_and_one_audio": len(metadata["streams"]) == 2,
        "vp8_720p30": v["codec"] == "vp8" and v["resolution"] == [1280,720] and v["frame_rate"] == "30/1",
        "opus_stereo_48k": a["codec"] == "opus" and a["sample_rate"] == 48000 and a["channels"] == 2,
        "video_frame_count": v["packets"] == seconds * 30,
        "video_pts_continuous": v["monotonic_pts"] and v["max_pts_gap_s"] <= .035,
        "audio_pts_continuous": a["monotonic_pts"] and a["max_pts_gap_s"] <= .022,
        "full_video_and_audio_coverage": abs(v["end_pts_s"]-seconds) < .050 and abs(a["end_pts_s"]-seconds) < .050,
        "track_end_difference_under_50ms": end_delta < .050,
        "keyframe_interval_at_most_2_05s": v["first_packet_keyframe"] and v["keyframes"] >= 2 and v["max_keyframe_interval_s"] <= 2.05,
        "complete_decode": decoded.returncode == 0,
    }
    report = {
        "scope": "synthetic moving/still/moving visual with silent audio; no browser or network involved",
        "ffmpeg": subprocess.check_output(["ffmpeg", "-version"], text=True).splitlines()[0],
        "seconds_requested": seconds, "phase_seconds": phase, "wall_seconds": round(wall, 3),
        "output_bytes": total, "read_operations": count,
        "first_pipe_read_s": round(first-started, 3) if first else None,
        "max_observed_pipe_read_gap_s": round(max_gap, 3),
        "pipe_measurement_note": "OS reads are not media-chunk or cluster boundaries.",
        "tracks": tracks, "track_end_difference_s": round(end_delta, 6),
        "decode_error": decoded.stderr.decode(errors="replace"),
        "tests": tests, "passed": all(tests.values())
    }
    (run_dir / "report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))
    print(f"Local evidence folder: {run_dir}")
    return report["passed"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seconds", type=int, default=15, help="6–600 seconds, divisible by 3; paced in real time")
    parser.add_argument("--out", type=pathlib.Path, default=pathlib.Path("runs"), help="local run-output directory")
    args = parser.parse_args()
    if not 6 <= args.seconds <= 600 or args.seconds % 3:
        parser.error("--seconds must be 6–600 and divisible by 3")
    try:
        passed = run_probe(args.seconds, args.out)
    except (RuntimeError, OSError, ValueError, KeyError, subprocess.SubprocessError) as exc:
        parser.exit(2, f"Probe failed: {exc}\n")
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
