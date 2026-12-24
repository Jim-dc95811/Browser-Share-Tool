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

FEATURE_STEP_S=.005
TEMPLATE_BEFORE_S=.30
TEMPLATE_AFTER_S=.38
SEARCH_S=.60
MIN_MATCH=.72
MIN_MARGIN=.045

def audio_features(path):
    """Two gain-insensitive envelope features on a 5 ms grid."""
    t=frame_times(path,"a")
    require(bool(t),"no decoded audio frame timestamps")
    a=array.array("f")
    a.frombytes(ffmpeg("-i",path,"-map","0:a:0","-ac",1,"-ar",48000,"-f","f32le","-"))
    n=240
    features=[]
    for i in range(0,len(a)-n+1,n):
        chunk=a[i:i+n]
        level=math.sqrt(sum(x*x for x in chunk)/n)
        edge=math.sqrt(sum((x-y)**2 for x,y in zip(chunk[1:],chunk[:-1]))/(n-1))
        features.append((math.log1p(1000*level),math.log1p(1000*edge)))
    return t[0]+n/2/48000,features

def normalized(values):
    mean=statistics.fmean(values)
    centered=[v-mean for v in values]
    norm=math.sqrt(sum(v*v for v in centered))
    return [v/norm for v in centered] if norm>1e-8 else None

def score_template(templates,features,start,length):
    window=features[start:start+length]
    if len(window)!=length:return -1.
    scores=[]
    for k in range(2):
        candidate=normalized([p[k] for p in window])
        if candidate is None or templates[k] is None: return -1.
        scores.append(sum(a*b for a,b in zip(templates[k],candidate)))
    return .8*scores[0]+.2*scores[1]

def match_template(source_audio,output_audio,s,o):
    """Compare waveform envelopes, never use matches to adjust output clock."""
    st,sf=source_audio; ot,of=output_audio
    first=round((s-TEMPLATE_BEFORE_S-st)/FEATURE_STEP_S)
    length=round((TEMPLATE_BEFORE_S+TEMPLATE_AFTER_S)/FEATURE_STEP_S)
    require(first>=0 and first+length<=len(sf),"source audio template out of range")
    template=sf[first:first+length]
    templates=[normalized([p[k] for p in template]) for k in range(2)]
    require(all(t is not None for t in templates),"source template lacks variation")
    source_start=st+first*FEATURE_STEP_S
    expected=source_start+(o-s)
    lo=max(0,math.ceil((expected-SEARCH_S-ot)/FEATURE_STEP_S))
    hi=min(len(of)-length,math.floor((expected+SEARCH_S-ot)/FEATURE_STEP_S))
    require(lo<=hi,"output template out of range")
    scores=[(score_template(templates,of,k,length),k) for k in range(lo,hi+1)]
    best,k=max(scores)
    # Neighboring grid points represent the same match; compare distinct
    # alternatives separated by at least 80 ms.
    alternatives=[v for v,j in scores if abs(j-k)*FEATURE_STEP_S>=.080-1e-9]
    second=max(alternatives,default=-1.)
    matched=ot+k*FEATURE_STEP_S
    skew=matched-expected
    confident=best>=MIN_MATCH and best-second>=MIN_MARGIN and abs(skew)<SEARCH_S-FEATURE_STEP_S
    return {"source_video_s":round(s,4),"output_video_s":round(o,4),
            "source_template_start_s":round(source_start,4),
            "output_template_start_s":round(matched,4),
            "relative_skew_ms":round(skew*1000,2),"match_score":round(best,4),
            "distinct_match_margin":round(best-second,4),"confident":confident}

def check_markers(source,output):
    sv,ov=video_marks(source),video_marks(output)
    require(len(sv)==len(MARKS),f"source marker count {len(sv)} != {len(MARKS)}")
    require(len(ov)==len(sv),f"output marker count {len(ov)} != {len(sv)}")
    sa,oa=audio_features(source),audio_features(output)
    result=[match_template(sa,oa,s,o) for s,o in zip(sv,ov)]
    skew=[x["relative_skew_ms"] for x in result]
    max_skew=max(map(abs,skew));drift=max(skew)-min(skew)
    confident=all(x["confident"] for x in result)
    return {"method":"v2 local audio-envelope template cross-correlation",
            "markers":result,"max_absolute_skew_ms":max_skew,"drift_spread_ms":round(drift,2),
            "all_matches_confident":confident,
            "passed":confident and max_skew<=MAX_SKEW_S*1000 and drift<=MAX_DRIFT_SPREAD_S*1000,
            "limits_ms":{"max_absolute_skew":180,"drift_spread":150},
            "match_limits":{"min_correlation":MIN_MATCH,"min_distinct_margin":MIN_MARGIN},
            "note":"Independent time-local shape matching; no correction of output timing; markers after 1 s only."}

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
        root=Path(d)
        results={}
        controls=(
            ("delayed_300ms","adelay=300:all=1",300),
            ("advanced_300ms","atrim=start=0.3,asetpts=PTS-STARTPTS",-300),
            ("resampled_quieter","aresample=44100,volume=0.5,aresample=48000",0),
            ("silenced","volume=0",None),
        )
        positive=check_markers(source,source)
        require(positive["passed"],"source self-match failed")
        for name,flt,target in controls:
            path=root/(name+".webm")
            ffmpeg("-y","-i",source,"-map","0:v:0","-map","0:a:0","-c:v","copy",
                   "-af",flt,"-c:a","libopus",path)
            report=check_markers(source,path)
            if target is None:
                require(not report["passed"] and not report["all_matches_confident"],
                        "silence falsely matched audible source")
            else:
                require(report["all_matches_confident"],f"ambiguous control: {name}")
                require(all(abs(x["relative_skew_ms"]-target)<=30 for x in report["markers"]),
                        f"incorrect measured control delay: {name}")
                require(report["passed"]==(target==0),f"wrong gate decision: {name}")
            results[name]={"max_skew_ms":report["max_absolute_skew_ms"],
                           "signed_marker_skews_ms":[x["relative_skew_ms"] for x in report["markers"]],
                           "all_matches_confident":report["all_matches_confident"],
                           "passed":report["passed"]}
        print(json.dumps({"marker_self_test":"PASS","method":"v2 template correlation",
                          "source_self_match_ms":positive["max_absolute_skew_ms"],
                          "controls":results},indent=2))

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    sub=parser.add_subparsers(dest="mode",required=True)
    mk=sub.add_parser("fixture");mk.add_argument("sound",type=Path);mk.add_argument("output",type=Path)
    selftest=sub.add_parser("selftest");selftest.add_argument("source",type=Path)
    compare=sub.add_parser("compare");compare.add_argument("source",type=Path);compare.add_argument("output",type=Path)
    en=sub.add_parser("integrate");en.add_argument("capture",type=Path);en.add_argument("source",type=Path);en.add_argument("output",type=Path)
    args=parser.parse_args()
    report={}
    try:
        if args.mode=="fixture": make_fixture(args.sound,args.output);return 0
        if args.mode=="selftest": marker_self_test(args.source);return 0
        if args.mode=="compare":
            report=check_markers(args.source,args.output)
            print(json.dumps(report,indent=2))
            return 0 if report["passed"] else 1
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
