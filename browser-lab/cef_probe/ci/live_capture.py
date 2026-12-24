#!/usr/bin/env python3
"""Finite live WebM gate: bounded native handoff, shared timeline, live encoder.
Local owned diagnostic fixture only. No network listener or publisher.
"""
import argparse
import fcntl
from collections import deque
import json
import os
from pathlib import Path
import queue
import struct
import subprocess
import sys
import threading
import time

from integrate_capture import FRAME_BYTES, WIDTH, HEIGHT, FPS, require, verify_tracks, check_markers

HEADER = struct.Struct("<qqIIII")
RATE = 44100
SAMPLES = RATE // FPS
DURATION = 17.5
COUNT = int(DURATION * FPS)
DELAY = 1.2


def read_exact(f, size):
    result = f.read(size)
    if len(result) != size:
        raise ValueError("truncated handoff")
    return result


class Inbox:
    def __init__(self):
        self.lock = threading.Condition()
        self.video = deque()
        self.audio = bytearray()
        self.origin = self.wall = self.anchor = self.pts = None
        self.first_audio_us = None
        self.pictures = self.packets = self.samples = 0
        self.consumed = self.sent = 0
        self.stopped = self.done = self.eof = False
        self.error = None
        self.last_paint = -1
        self.max_video = self.max_audio = 0
        self.offset_min = float("inf")
        self.offset_max = -float("inf")

    def reader(self, fd):
        try:
            with os.fdopen(fd, "rb") as f:
                while True:
                    raw = f.read(HEADER.size)
                    if not raw:
                        break
                    us, pts, n, rate, ch, kind = HEADER.unpack(raw)
                    require(us >= 0, "negative timestamp")
                    if kind == 0:
                        require((n, rate, ch) == (WIDTH, HEIGHT, 0), "invalid paint header")
                        payload = read_exact(f, FRAME_BYTES)
                        with self.lock:
                            require(us >= self.last_paint, "reversed paint timestamp")
                            self.last_paint = us
                            self.pictures += 1
                            if self.origin is None:
                                self.origin, self.wall = us, time.monotonic()
                            if not self.done and us < self.origin + int(DURATION*1e6):
                                require(len(self.video) < 84, "video inbox overflow")
                                self.video.append((us, payload))
                                self.max_video = max(self.max_video, len(self.video))
                            self.lock.notify_all()
                    elif kind == 1 and n:
                        require(0<n<=8192 and rate==RATE and ch==2, "invalid PCM header")
                        payload=read_exact(f,n*8)
                        with self.lock:
                            require(self.origin is not None, "audio arrived before first paint")
                            require(not self.stopped and not self.done, "unexpected late PCM")
                            if self.anchor is None:
                                self.first_audio_us, self.pts = us, pts
                                self.anchor=round((us-self.origin)*RATE/1e6)
                                require(self.anchor>=self.sent, "first PCM arrived after its deadline")
                            require(abs((pts-self.pts)*RATE/1000-self.samples)<=RATE*.002,
                                    "interior PCM timestamp discontinuity")
                            offset=us-(pts-self.pts)*1000
                            self.offset_min=min(self.offset_min,offset)
                            self.offset_max=max(self.offset_max,offset)
                            require(len(self.audio)+len(payload)<=RATE*8*3, "audio inbox overflow")
                            self.audio.extend(payload)
                            self.max_audio=max(self.max_audio,len(self.audio))
                            self.samples+=n
                            self.packets+=1
                            self.lock.notify_all()
                    elif kind == 1 and n==rate==ch==0:
                        with self.lock:
                            require(self.anchor is not None and not self.stopped, "unexpected audio stop")
                            self.stopped=True
                            self.lock.notify_all()
                    else:
                        raise ValueError("invalid handoff record")
        except Exception as e:
            with self.lock:
                self.error=str(e)
        finally:
            with self.lock:
                self.eof=True
                self.lock.notify_all()

    def tick(self, i, previous):
        with self.lock:
            require(not self.error, self.error)
            due=self.origin+i*1000000//FPS
            while self.video and self.video[0][0]<=due:
                _,previous=self.video.popleft()
            require(previous is not None,"no initial picture")
            lo=i*SAMPLES
            hi=lo+SAMPLES
            lead=SAMPLES if self.anchor is None else min(SAMPLES,max(0,self.anchor-lo))
            need=SAMPLES-lead
            avail=min(need,len(self.audio)//8)
            require(avail==need or self.stopped or self.eof,f"PCM underrun at tick {i}: need={need}, have={avail}, packets={self.packets}, pictures={self.pictures}, anchor={self.anchor}")
            packet=bytes(lead*8)+bytes(self.audio[:avail*8])+bytes((need-avail)*8)
            del self.audio[:avail*8]
            self.consumed+=avail
            self.sent=hi
            return previous,packet


def producer_mock(fd, source):
    """Real-time replay control; never reported as native CEF evidence."""
    import tempfile
    with tempfile.TemporaryDirectory(prefix="bst-replay-",dir=Path(__file__).parent) as d, os.fdopen(fd,"wb") as out:
        video=Path(d)/"video.bgra"; audio=Path(d)/"audio.pcm"
        subprocess.run(["ffmpeg","-v","error","-nostdin","-i",str(source),"-map","0:v:0",
            "-vf","scale=1280:720","-pix_fmt","bgra","-threads","1","-f","rawvideo",str(video)],check=True)
        subprocess.run(["ffmpeg","-v","error","-nostdin","-i",str(source),"-map","0:a:0","-ar",str(RATE),
            "-ac","2","-f","f32le",str(audio)],check=True)
        with video.open("rb") as v,audio.open("rb") as a:
            start=time.monotonic()
            for i in range(COUNT):
                due=start+i/FPS
                time.sleep(max(0,due-time.monotonic()))
                us=i*1000000//FPS
                picture=v.read(FRAME_BYTES)
                pcm=a.read(SAMPLES*8)
                if picture and i%2==0:
                    require(len(picture)==FRAME_BYTES,"partial replay picture")
                    out.write(HEADER.pack(us,0,WIDTH,HEIGHT,0,0))
                    out.write(picture)
                if pcm:
                    require(len(pcm)%8==0,"partial replay sample")
                    out.write(HEADER.pack(us,i*1000//FPS,len(pcm)//8,RATE,2,1))
                    out.write(pcm)
                    if a.tell()==audio.stat().st_size:
                        out.write(HEADER.pack(us,0,0,0,0,1))
                out.flush()
            time.sleep(1)


def feeder(fd, q, errors):
    try:
        with os.fdopen(fd,"wb") as f:
            while True:
                data=q.get(timeout=8)
                if data is None: break
                f.write(data)
                f.flush()
    except Exception as e:
        errors.append(str(e))


def run(args):
    out=args.output
    out.mkdir(parents=True,exist_ok=False)
    r,w=os.pipe()
    vr,vw=os.pipe()
    ar,aw=os.pipe()
    for fd in (r,vr,ar):
        try: fcntl.fcntl(fd,fcntl.F_SETPIPE_SZ,1048576)
        except OSError: pass # default kernel pipe capacity remains valid
    video_q,audio_q=queue.Queue(24),queue.Queue(64)
    errors=[]
    native_log=(out/"producer.log").open("wb")
    encoder_log=(out/"encoder.log").open("wb")
    if args.native:
        cmd=[str(args.native.resolve()),"--media="+str(args.source.resolve()),"--live-fd="+str(w)]
    else:
        cmd=[sys.executable,__file__,"--mock-producer",str(w),str(args.source.resolve())]
    producer=subprocess.Popen(cmd,pass_fds=(w,),stdout=native_log,stderr=subprocess.STDOUT)
    os.close(w)
    enc=subprocess.Popen(["ffmpeg","-hide_banner","-nostdin","-v","error","-filter_threads","2",
        "-thread_queue_size","16","-probesize","32","-analyzeduration","0","-f","rawvideo","-pixel_format","bgra","-video_size","1280x720",
        "-framerate","30","-i",f"pipe:{vr}","-thread_queue_size","128","-probesize","32","-analyzeduration","0","-f","f32le","-ar",str(RATE),
        "-ac","2","-i",f"pipe:{ar}","-map","0:v:0","-map","1:a:0",
        "-c:v","libvpx","-pix_fmt","yuv420p","-deadline","realtime","-cpu-used","12","-threads","4",
        "-b:v","2500k","-g","60","-keyint_min","60","-lag-in-frames","0",
        "-c:a","libopus","-ar","48000","-b:a","128k","-frame_duration","20",
        "-f","webm","-live","1","-cluster_time_limit","1000","-flush_packets","1","pipe:1"],
        pass_fds=(vr,ar),stdout=subprocess.PIPE,stderr=encoder_log)
    os.close(vr);os.close(ar)
    inbox=Inbox()
    live_bytes=0; total=0; first_media=None; last_media=None
    def drain():
        nonlocal live_bytes,total,first_media,last_media
        try:
            with (out/"live.webm").open("xb") as f:
                while data:=enc.stdout.read1(65536):
                    f.write(data);total+=len(data)
                    if producer.poll() is None:
                        live_bytes+=len(data)
                        if live_bytes>=65536:
                            now=time.monotonic()
                            if first_media is None:first_media=now
                            last_media=now
        except Exception as e:errors.append(str(e))
    threads=[threading.Thread(target=inbox.reader,args=(r,),daemon=True),
        threading.Thread(target=feeder,args=(vw,video_q,errors),daemon=True),
        threading.Thread(target=feeder,args=(aw,audio_q,errors),daemon=True),
        threading.Thread(target=drain,daemon=True)]
    for t in threads:t.start()
    try:
        with inbox.lock:
            require(inbox.lock.wait_for(lambda:inbox.origin is not None or inbox.eof,timeout=20)
                    and inbox.origin is not None,"no paint before timeout")
        previous=None
        max_lateness=0
        for i in range(COUNT):
            due=inbox.wall+DELAY+i/FPS
            time.sleep(max(0,due-time.monotonic()))
            max_lateness=max(max_lateness,time.monotonic()-due)
            require(not errors,"worker failure: "+str(errors))
            require(max_lateness<1.5,f"encoder scheduler fell behind at tick {i}: {max_lateness:.3f}s")
            previous,pcm=inbox.tick(i,previous)
            video_q.put(previous,timeout=3)
            audio_q.put(pcm,timeout=3)
        with inbox.lock:
            inbox.done=True
            require(inbox.stopped and inbox.consumed==inbox.samples,
                    "not all audio received and consumed before output ended")
            inbox.video.clear()
        video_q.put(None,timeout=3);audio_q.put(None,timeout=3)
        require(enc.wait(timeout=25)==0,"encoder failed")
        require(producer.wait(timeout=25)==0,"producer failed")
        for t in threads:t.join(timeout=5)
        require(not any(t.is_alive() for t in threads) and not errors and not inbox.error,
                "handoff thread failure: "+str(errors)+" "+str(inbox.error))
        require(first_media is not None and last_media-first_media>=5 and live_bytes>=65536,
                "no sustained media bytes produced before capture completed")
        tracks=verify_tracks(out/"live.webm",COUNT)
        markers=check_markers(args.source,out/"live.webm")
        result={"scope":"native CEF live callback encode" if args.native else "paced 15 fps paint fixture replay control only (30 fps output)",
            "live_bytes_while_producer_running":live_bytes,"total_bytes":total,
            "seconds_of_sustained_output_during_capture":round(last_media-first_media,3),
            "duration_s":DURATION,"pictures":inbox.pictures,"pcm_packets":inbox.packets,
            "pcm_samples":inbox.samples,"peak_queued_video_frames":inbox.max_video,
            "peak_queued_audio_bytes":inbox.max_audio,"video_inbox_limit_frames":84,
            "audio_inbox_limit_bytes":RATE*8*3, "playout_scheduler_delay_s":DELAY,"max_scheduler_lateness_ms":round(max_lateness*1000,2),
            "audio_anchor_ms":round(inbox.anchor/RATE*1000,2),
            "audio_receipt_offset_spread_ms":round((inbox.offset_max-inbox.offset_min)/1000,2),
            "tracks":tracks,"markers":markers,"passed":markers["passed"]}
        (out/"report.json").write_text(json.dumps(result,indent=2)+"\n")
        print(json.dumps(result,indent=2))
        require(markers["passed"],"marker sync gate failed")
    finally:
        for p in (producer,enc):
            if p.poll() is None:p.kill();p.wait()
        native_log.close();encoder_log.close()


if __name__=="__main__":
    if len(sys.argv)>1 and sys.argv[1]=="--mock-producer":
        producer_mock(int(sys.argv[2]),Path(sys.argv[3]))
    else:
        p=argparse.ArgumentParser()
        p.add_argument("--source",required=True,type=Path)
        p.add_argument("--output",required=True,type=Path)
        p.add_argument("--native",type=Path)
        run(p.parse_args())
