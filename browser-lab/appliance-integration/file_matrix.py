"""Native Windows local-file acceptance matrix. No external or personal media.
All fixtures synthetic; audio is a quiet non-musical 997 Hz measurement tone.
Only passing rendered frames/PCM count, not merely a running encoder.
"""
import argparse
from array import array
import json
import os
from pathlib import Path
import subprocess
import time

from PIL import Image, ImageDraw
from engine import Appliance, ROOT, SUPPORTED, source_request, runtime_tool

GREEN=(32,160,80)
BLUE=(32,64,192)
W,H=160,90

def ff(*args, **options):
    return subprocess.run([runtime_tool("ffmpeg"),"-nostdin","-hide_banner","-v","error",*map(str,args)],
                          check=True,timeout=45,capture_output=True,**options).stdout

def make_fixtures(folder):
    folder.mkdir(parents=True,exist_ok=True)
    paths={ext:folder/("Local media (test) #1"+ext) for ext in SUPPORTED}
    green=Image.new("RGB",(640,360),GREEN)
    blue=Image.new("RGB",(640,360),BLUE)
    for ext,fmt in ((".png","PNG"),(".jpg","JPEG"),(".jpeg","JPEG"),(".webp","WEBP"),(".bmp","BMP"),(".pdf","PDF")):
        green.save(paths[ext],format=fmt)
    green.save(paths[".gif"],format="GIF",save_all=True,append_images=[blue],duration=[1500,1500],loop=0)
    paths[".svg"].write_text('<svg xmlns="http://www.w3.org/2000/svg" width="640" height="360"><rect width="640" height="360" fill="#20a050"/></svg>',encoding="utf-8")
    for ext in (".html",".htm"):
        paths[ext].write_text('<!doctype html><meta charset="utf-8"><style>html,body{margin:0;width:100%;height:100%;background:#20a050}</style><body></body>',encoding="utf-8")
    paths[".txt"].write_text(("LOCAL FILE ACCEPTANCE TEST — plain text 0123456789\n"*55),encoding="utf-8")
    for ext,codecs in ((".webm",["-c:v","libvpx","-deadline","realtime","-cpu-used","8","-c:a","libopus"]),
                       (".mp4",["-c:v","libx264","-preset","ultrafast","-c:a","aac","-movflags","+faststart"]),
                       (".ogv",["-c:v","libtheora","-c:a","libvorbis"])):
        ff("-y","-f","lavfi","-i","color=c=0x20a050:s=320x180:r=15:d=4",
           "-f","lavfi","-i","color=c=0x2040c0:s=320x180:r=15:d=12",
           "-f","lavfi","-i","sine=frequency=997:sample_rate=44100:duration=16",
           "-filter_complex","[0:v][1:v]concat=n=2:v=1:a=0[v]","-map","[v]","-map","2:a","-af","volume=0.4",
           *codecs,"-pix_fmt","yuv420p",paths[ext])
    for ext,codec in ((".ogg","libvorbis"),(".opus","libopus"),(".wav","pcm_s16le"),(".mp3","libmp3lame")):
        ff("-y","-f","lavfi","-i","sine=frequency=997:sample_rate=44100:duration=16","-af","volume=0.4","-c:a",codec,paths[ext])
    assert all(f.is_file() and f.stat().st_size for f in paths.values())
    return paths

def color_fraction(frame,target):
    rgb=memoryview(frame)
    return sum(all(abs(rgb[i+c]-target[c])<=32 for c in range(3))
               for i in range(0,len(rgb),3))/(W*H)

def text_visible(frame):
    # Distinguish white page with visible dark characters from blank, black or
    # uniform frames. Text is densely repeated deliberately in the fixture.
    whites=color_fraction(frame,(255,255,255))
    darks=color_fraction(frame,(0,0,0))
    return whites>.45 and .003<darks<.35

def verify_output(output,ext,report,diagnostic):
    raw=ff("-xerror","-i",output,"-vf",f"fps=1,scale={W}:{H}","-an","-pix_fmt","rgb24","-f","rawvideo","pipe:1")
    size=W*H*3
    frames=[raw[i:i+size] for i in range(0,len(raw),size) if len(raw[i:i+size])==size]
    assert len(frames)>=3,"No decodable broadcast video frames"
    frames=frames[1:]
    Image.frombytes("RGB",(W,H),frames[-1]).resize((640,360)).save(diagnostic/"published-frame.png")
    green=max(color_fraction(f,GREEN) for f in frames)
    blue=max(color_fraction(f,BLUE) for f in frames)
    evidence={"decoded_frames":len(frames)+1,"green_fraction":round(green,3),"blue_fraction":round(blue,3)}
    audio=ext in (".ogg",".opus",".wav",".mp3",".webm",".mp4",".ogv")
    video=ext in (".webm",".mp4",".ogv",".gif")
    if audio:
        pcm=array("f");pcm.frombytes(ff("-xerror","-i",output,"-vn","-ac","1","-ar","8000","-f","f32le","pipe:1"))
        active=sum(abs(x)>.008 for x in pcm)
        evidence.update(audio_peak=round(max(map(abs,pcm),default=0),4),audible_samples=active,source_pcm_packets=report.get("pcm_packets",0))
    if ext==".txt":evidence["visible_text"]=any(text_visible(f) for f in frames)
    audio_ok=not audio or (evidence["source_pcm_packets"]>0 and evidence["audible_samples"]>=800)
    visual_ok=(evidence["visible_text"] if ext==".txt" else True if ext in (".ogg",".opus",".wav",".mp3") else green>.02 and (not video or blue>.02))
    return audio_ok and visual_ok,evidence

def run(native,base):
    paths=make_fixtures(base/"fixtures")
    a=Appliance("127.0.0.1",0,native=native)
    results=[]
    try:
        for ext in SUPPORTED:
            label=ext[1:]
            f=paths[ext]
            folder=base/label
            print(f"START {ext}: {f.name}",flush=True)
            row={"extension":ext,"passed":False}
            s=None
            try:
                assert source_request("address",str(f))==source_request("file",str(f))
                limit=12 if ext in (".webm",".mp4",".ogv",".ogg",".opus",".wav",".mp3") else 8
                s=a.start("file",f,folder,smoke=True,limit=limit)
                if not s.finished.wait(85):
                    s.stop();assert s.finished.wait(40),"Source failed to stop"
                    raise TimeoutError("Native broadcast did not finish before deadline")
                row["engine_report"]=s.report
                assert s.report and s.report.get("passed"),repr(s.report)
                assert s.report.get("decoder_anchors",0)>0 and s.report.get("published_bytes",0)>0,"No stream"
                row["passed"],row["evidence"]=verify_output(folder/"live.webm",ext,s.report,folder)
                if not row["passed"]:row["error"]="Expected picture content or measurement audio absent"
            except Exception as exc:
                row["error"]=str(exc)
            finally:
                if s is not None and not s.finished.is_set():
                    s.stop()
                    if not s.finished.wait(45):raise RuntimeError("Cannot continue: old source active")
                if (folder/"live.webm").exists():(folder/"live.webm").unlink()
                results.append(row)
                (base/"file-matrix.json").write_text(json.dumps(results,indent=2),encoding="utf-8")
                print("FILE_MATRIX "+json.dumps(row),flush=True)
    finally:a.close()
    print("FILE_MATRIX_SUMMARY "+json.dumps({r["extension"]:r["passed"] for r in results}),flush=True)
    # Failure is recorded per format; retain all diagnostics, do not publish a
    # product from this validation job. Step fails if any test fails.
    return 0 if all(r["passed"] for r in results) and len(results)==len(SUPPORTED) else 1

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("native",type=Path)
    p.add_argument("output",type=Path)
    p.add_argument("--fixtures-only",action="store_true")
    args=p.parse_args()
    args.output.mkdir(parents=True,exist_ok=True)
    if args.fixtures_only:
        make_fixtures(args.output/"fixtures");print("Fixture generation passed")
    else:raise SystemExit(run(args.native.resolve(),args.output.resolve()))
