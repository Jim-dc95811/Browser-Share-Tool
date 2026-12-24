#!/usr/bin/env python3
"""Offline CEF callback -> clock-aligned VP8/Opus WebM integration lab.

The input is the explicitly selected local original nonmusical test recording.
The native spool contains only the bytes that CEF actually delivered. This is
not a live relay, production queue, or proof of cross-device synchronization.
Receipt times share a monotonic clock; CEF packet PTS are used for continuity
and an estimated audio clock offset, never interpreted as Unix epoch times.
"""
import argparse
import array
import csv
import json
import math
from pathlib import Path
import statistics
import subprocess
import sys
import tempfile

WIDTH, HEIGHT, FPS = 1280, 720, 30
FRAME_BYTES = WIDTH * HEIGHT * 4
MARKS = (1.3, 3.8, 5.3, 7.3, 9.8, 11.3)
MAX_SKEW_S = .18
MAX_DRIFT_SPREAD_S = .15

def ffmpeg(*args, timeout=120):
    return subprocess.check_output(["ffmpeg", "-hide_banner", "-nostdin", "-v", "error", *map(str,args)], timeout=timeout)

def ffprobe(path, *args):
    return json.loads(subprocess.check_output(["ffprobe","-v","error",*args,"-of","json",str(path)],timeout=90))

def make_fixture(sound, out):
    # Only the existing audible diagnostic recording is used. The timestamps
    # are fixed in advance from its measured transient windows.
    boxes = ",".join("drawbox=x=0:y=0:w=iw:h=ih:color=white:t=fill:"
                     f"enable='between(t,{m},{m+.20})'" for m in MARKS)
    ffmpeg("-y","-f","lavfi","-i","testsrc2=size=640x360:rate=30",
           "-stream_loop","1","-i",sound,"-t","12","-vf",boxes,
           "-c:v","libvpx","-deadline","realtime","-b:v","600k",
           "-pix_fmt","yuv420p","-c:a","libopus","-b:a","48k","-ac","2",out)

def rows(path, keys):
    with path.open(newline="") as f:
        reader=csv.DictReader(f)
        if reader.fieldnames!=list(keys): raise ValueError(f"unexpected index format: {path.name}")
        return [tuple(int(r[k]) for k in keys) for r in reader]

def require(ok, what):
    if not ok: raise ValueError(what)

def audio_anchor(audio):
    """Single continuous stereo callback stream; do not invent missing samples."""
    require(1<len(audio)<=2000,"invalid PCM packet count")
    first=audio[0][1]; rate=audio[0][3]; frames=0; origins=[]
    require(8000<=rate<=96000,"unexpected audio sample rate")
    previous=None
    for us,pts,n,r,ch,stream in audio:
        require(n>0 and n<=8192 and r==rate and ch==2 and stream==1,"changed audio format or stream")
        require(previous is None or (us>=previous[0] and pts>previous[1]),"reversed receipt or PTS")
        # Millisecond quantization is allowed; actual interior gaps are not.
        require(abs((pts-first)*rate/1000-frames)<=rate*.002,"PCM timestamp discontinuity > 2 ms")
        origins.append(us-(pts-first)*1000)
        frames+=n; previous=(us,pts)
    require(frames<=2000000,"PCM capture limit")
    anchor=round(statistics.median(origins))
    spread=(max(origins)-min(origins))/1000
    return anchor,rate,frames,spread

def schedule(video, start, count):
    """Latest real paint at each deadline, no future image, no invented motion."""
    j=-1
    for tick in range(count):
        due=start+tick*1000000//FPS
        while j+1<len(video) and video[j+1][0]<=due: j+=1
        yield j

def encode_capture(root, out):
    video=rows(root/"video.csv",("receipt_us","width","height"))
    audio=rows(root/"audio.csv",("receipt_us","pts_ms","frames","rate","channels","stream"))
    require(1<len(video)<=640,"invalid picture count")
    require(all(w==WIDTH and h==HEIGHT for _,w,h in video),"unexpected picture size")
    require(all(0<=a[0]<=b[0] for a,b in zip(video,video[1:])),"paint timestamps not monotonic")
    require((root/"frames.bgra").stat().st_size==len(video)*FRAME_BYTES,"truncated or excess picture spool")
    anchor,rate,frames,spread=audio_anchor(audio)
    require((root/"pcm.f32").stat().st_size==frames*8,"truncated or excess audio spool")
    start=min(video[0][0],anchor)
    end=max(video[-1][0]+1000000/FPS,anchor+frames*1000000/rate)
    count=math.ceil((end-start)*FPS/1000000)
    require(1<count<=600,"integration capture exceeds 20 second bound")
    output_audio_frames=math.ceil(count*rate/FPS)
    lead=round((anchor-start)*rate/1000000)
    tail=output_audio_frames-lead-frames
    require(lead>=0 and tail>=0,"audio placement out of range")
    vpath=root/"timeline.bgra"; apath=root/"timeline.f32"
    prev=-2; repeated=0; blank=0; frame=None
    with (root/"frames.bgra").open("rb") as src,vpath.open("xb") as dst:
        for idx in schedule(video,start,count):
            if idx!=prev:
                if idx<0: frame=bytes(FRAME_BYTES)
                else:
                    src.seek(idx*FRAME_BYTES);frame=src.read(FRAME_BYTES)
                    require(len(frame)==FRAME_BYTES,"truncated picture")
            else: repeated+=1
            if idx<0: blank+=1
            dst.write(frame);prev=idx
    # Silence only outside the captured audio stream; interior PCM bytes
    # are written unmodified, without interpolation or artificial gap filling.
    with apath.open("xb") as dst,(root/"pcm.f32").open("rb") as src:
        dst.write(bytes(lead*8))
        while block:=src.read(1<<20): dst.write(block)
        dst.write(bytes(tail*8))
    ffmpeg("-y","-f","rawvideo","-pixel_format","bgra","-video_size",f"{WIDTH}x{HEIGHT}",
           "-framerate",FPS,"-i",vpath,"-f","f32le","-ar",rate,"-ac",2,"-i",apath,
           "-map","0:v:0","-map","1:a:0","-c:v","libvpx","-pix_fmt","yuv420p",
           "-deadline","realtime","-cpu-used",6,"-threads",4,"-b:v","2500k",
           "-g",60,"-keyint_min",60,"-lag-in-frames",0,
           "-c:a","libopus","-ar",48000,"-b:a","128k","-frame_duration",20,
           "-cluster_time_limit",2000,out,timeout=160)
    return {"raw_pictures":len(video),"raw_pcm_packets":len(audio),"input_sample_rate":rate,
            "pcm_frames":frames,"output_video_frames":count,"clock_start_us":start,
            "estimated_audio_anchor_us":anchor,"receipt_offset_spread_ms":round(spread,3),
            "repeated_frames":repeated,"pre_picture_blank_frames":blank,
            "audio_lead_silence_ms":round(1000*lead/rate,3),"audio_tail_silence_ms":round(1000*tail/rate,3),
            "note":"Audio offset estimate from callback receipt and PTS; no source marker used to align the output."}

def frame_times(path, kind):
    s=ffprobe(path,"-select_streams",kind+":0","-show_frames",
              "-show_entries","frame=best_effort_timestamp_time")
    return [float(f["best_effort_timestamp_time"]) for f in s["frames"]]

def video_marks(path):
    t=frame_times(path,"v")
    b=ffmpeg("-i",path,"-map","0:v:0","-vf","crop=iw/2:ih/2,scale=8:8,format=gray",
             "-fps_mode","passthrough","-f","rawvideo","-")
    require(len(b)==len(t)*64,"decoded video/PTS count differs")
    white=[sum(b[i:i+64])/64>225 for i in range(0,len(b),64)]
    runs=[]; begin=None
    for i,flag in enumerate(white+[False]):
        if flag and begin is None: begin=i
        if not flag and begin is not None:
            end=t[i] if i<len(t) else t[i-1]+1/FPS
            if .09<=end-t[begin]<=.45: runs.append(t[begin])
            begin=None
    return runs

def audio_rms(path):
    t=frame_times(path,"a")
    require(bool(t),"no decoded audio frame timestamps")
    a=array.array("f")
    a.frombytes(ffmpeg("-i",path,"-map","0:a:0","-ac",1,"-ar",48000,"-f","f32le","-"))
    # RMS of contiguous 10ms windows; absolute frame PTS origin.
    n=480
    return [(t[0]+(i+n/2)/48000,math.sqrt(sum(x*x for x in a[i:i+n])/n))
            for i in range(0,len(a)-n+1,n)]

def strongest(rms, center, span):
    candidates=[v for v in rms if abs(v[0]-center)<=span]
    require(bool(candidates),"missing audio marker window")
    return max(candidates,key=lambda p:p[1])

def check_markers(source, output):
    sv,ov=video_marks(source),video_marks(output)
    require(len(sv)==len(MARKS),f"source marker count {len(sv)} != {len(MARKS)}")
    require(len(ov)==len(sv),f"output marker count {len(ov)} != {len(sv)}")
    sa,oa=audio_rms(source),audio_rms(output)
    result=[]
    for s,o in zip(sv,ov):
        sp,sl=strongest(sa,s,.25)
        op,ol=strongest(oa,o+(sp-s),.45)
        require(sl>.012 and ol>.012,"audible marker too weak or missing")
        skew=(op-o)-(sp-s)
        result.append({"source_video_s":round(s,4),"source_audio_peak_s":round(sp,4),
                       "output_video_s":round(o,4),"output_audio_peak_s":round(op,4),
                       "relative_skew_ms":round(skew*1000,2)})
    skew=[x["relative_skew_ms"] for x in result]
    max_skew=max(map(abs,skew)); drift=max(skew)-min(skew)
    return {"markers":result,"max_absolute_skew_ms":max_skew,"drift_spread_ms":round(drift,2),
            "passed":max_skew<=MAX_SKEW_S*1000 and drift<=MAX_DRIFT_SPREAD_S*1000,
            "limits_ms":{"max_absolute_skew":180,"drift_spread":150},
            "note":"Coarse audible peak and visible flash check, not frame-exact lip sync; markers after 1 s only."}

def verify_tracks(output,count):
    data=ffprobe(output,"-show_streams","-show_packets","-show_entries",
                 "stream=index,codec_name,codec_type,width,height,r_frame_rate,sample_rate,channels:packet=stream_index,pts_time,duration_time,flags")
    streams={s["codec_type"]:s for s in data["streams"]}
    require(len(data["streams"])==2 and set(streams)=={"video","audio"},"expected exactly two tracks")
    v,a=streams["video"],streams["audio"]
    require(v["codec_name"]=="vp8" and (v["width"],v["height"])==(WIDTH,HEIGHT)
            and v["r_frame_rate"]=="30/1","unexpected video format")
    require(a["codec_name"]=="opus" and a["sample_rate"]=="48000" and a["channels"]==2,"unexpected audio format")
    ends={}; packets={}
    for kind,stream in streams.items():
        p=[p for p in data["packets"] if p["stream_index"]==stream["index"]]
        ts=[float(x["pts_time"]) for x in p]
        require(len(ts)>1 and all(0<b-a<=(.035 if kind=="video" else .022) for a,b in zip(ts,ts[1:])),"PTS continuity failure: "+kind)
        ends[kind]=ts[-1]+float(p[-1].get("duration_time") or 0)
        packets[kind]=len(ts)
    require(packets["video"]==count,"video packet count mismatch")
    require(abs(ends["video"]-ends["audio"])<.05,"track end mismatch")
    ffmpeg("-xerror","-i",output,"-map","0:v:0","-map","0:a:0","-f","null","-")
    return {"packet_counts":packets,"end_times_s":ends,"complete_decode":True}

def marker_self_test(source):
    with tempfile.TemporaryDirectory(prefix="bst-marker-control-") as d:
        delayed=Path(d)/"300ms-delayed.webm"
        ffmpeg("-y","-i",source,"-map","0:v:0","-map","0:a:0","-c:v","copy",
               "-af","adelay=300:all=1","-c:a","libopus",delayed)
        positive=check_markers(source,source)
        negative=check_markers(source,delayed)
        require(positive["passed"] and not negative["passed"],"marker self-test did not discriminate")
        print(json.dumps({"marker_self_test":"PASS","positive_max_skew_ms":positive["max_absolute_skew_ms"],
                          "negative_max_skew_ms":negative["max_absolute_skew_ms"]},indent=2))

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    sub=parser.add_subparsers(dest="mode",required=True)
    mk=sub.add_parser("fixture");mk.add_argument("sound",type=Path);mk.add_argument("output",type=Path)
    selftest=sub.add_parser("selftest");selftest.add_argument("source",type=Path)
    en=sub.add_parser("integrate");en.add_argument("capture",type=Path);en.add_argument("source",type=Path);en.add_argument("output",type=Path)
    args=parser.parse_args()
    report={}
    try:
        if args.mode=="fixture": make_fixture(args.sound,args.output);return 0
        if args.mode=="selftest": marker_self_test(args.source);return 0
        report={"scope":"offline local CEF callback integration; not a live broadcast"}
        report["capture_timeline"]=encode_capture(args.capture,args.output)
        report["tracks"]=verify_tracks(args.output,report["capture_timeline"]["output_video_frames"])
        report["markers"]=check_markers(args.source,args.output)
        report["passed"]=report["markers"]["passed"]
        args.output.with_suffix(".json").write_text(json.dumps(report,indent=2)+"\n")
        print(json.dumps(report,indent=2))
        print("integration_gate="+("PASS" if report["passed"] else "FAIL"))
        return 0 if report["passed"] else 1
    except (ValueError, OSError, KeyError, subprocess.SubprocessError) as e:
        if args.mode=="integrate":
            report["passed"]=False
            report["error"]=str(e)
            args.output.with_suffix(".json").write_text(json.dumps(report,indent=2)+"\n")
        print(f"integration_gate=FAIL: {e}",file=sys.stderr);return 2

if __name__=="__main__": raise SystemExit(main())
