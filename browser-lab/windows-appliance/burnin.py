#!/usr/bin/env python3
"""Finite live WebM gate: bounded native handoff, shared timeline, live encoder.
Local owned diagnostic fixture only. No network listener or publisher.
"""
import argparse
from collections import deque
import json
import os
from pathlib import Path
import queue
import struct
import socket
import secrets
import hmac
import math
import subprocess
import sys
import threading
import tempfile
import time

from integrate_capture import FRAME_BYTES, WIDTH, HEIGHT, FPS, require, verify_tracks, check_markers
from webm_mse import WebMOrder
from camera_source import start_source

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

    def reader(self, listener, nonce):
        try:
            listener.settimeout(25)
            conn,_=listener.accept()
            listener.close()
            conn.settimeout(10)
            with conn, conn.makefile("rb") as f:
                require(hmac.compare_digest(read_exact(f,32),nonce.encode()),"native handoff token mismatch")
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



def listen():
    s=socket.socket(socket.AF_INET,socket.SOCK_STREAM)
    s.bind(("127.0.0.1",0));s.listen(1)
    return s

def feeder(listener,q,errors):
    try:
        listener.settimeout(25)
        conn,_=listener.accept()
        listener.close()
        conn.settimeout(5)
        with conn:
            while True:
                data=q.get(timeout=8)
                if data is None: break
                conn.sendall(data)
    except Exception as e:
        errors.append(str(e))

def encoder_input_queue_options():
    """Probe the actual installed executable: newer FFmpeg reserves this option for muxers."""
    cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin",
           "-thread_queue_size", "16", "-f", "lavfi", "-i",
           "color=c=black:s=32x32:r=30", "-frames:v", "1", "-f", "null", "-"]
    result = subprocess.run(cmd, capture_output=True, text=True, errors="replace", timeout=20)
    if result.returncode == 0:
        print("FFmpeg: explicit input packet queues supported", flush=True)
        return ["-thread_queue_size", "16"], ["-thread_queue_size", "128"]
    if "thread_queue_size" in result.stderr and "cannot be applied to input" in result.stderr:
        # FFmpeg 9.1: input-side queues are now managed internally.
        # Retain the existing bounded Python queues and backpressure checks.
        retry = cmd[:5] + cmd[7:]
        check = subprocess.run(retry, capture_output=True, text=True, errors="replace", timeout=20)
        require(check.returncode == 0, "FFmpeg input preflight failed: " + check.stderr.strip())
        print("FFmpeg: native input queue defaults (output-only thread_queue_size)", flush=True)
        return [], []
    require(False, "FFmpeg input preflight failed: " + result.stderr.strip())


def source_duration(source):
    """Read duration metadata, or derive a bounded estimate from actual packets.

    MediaRecorder and other live WebM files often omit Segment Duration.
    Scan only packet metadata, never decode or alter the selected source.
    """
    probe = ["ffprobe", "-v", "error"]
    content = subprocess.check_output(
        [*probe, "-show_entries", "format=duration", "-of", "json", str(source)],
        timeout=30,
    )

    def finite(value):
        try:
            number = float(value)
            return number if math.isfinite(number) else None
        except (TypeError, ValueError):
            return None

    duration = finite(json.loads(content).get("format", {}).get("duration"))
    if duration is not None and duration > 0:
        return duration, "container metadata"

    print("WebM duration missing; measuring packet timeline (source unchanged)...", flush=True)
    first = last = None
    packet_count = 0
    # Use a temporary file rather than holding an hour of packet metadata in RAM.
    with tempfile.TemporaryFile(mode="w+t", encoding="utf-8") as packets:
        result = subprocess.run(
            [*probe, "-show_entries", "packet=pts_time,dts_time,duration_time",
             "-of", "compact=p=0:nk=0", str(source)],
            stdout=packets, stderr=subprocess.PIPE, text=True, errors="replace", timeout=180,
        )
        require(result.returncode == 0 and not result.stderr.strip(),
                "Cannot read the WebM packet timeline: " + result.stderr.strip())
        packets.seek(0)
        for line in packets:
            fields = dict(piece.split("=", 1) for piece in line.strip().split("|") if "=" in piece)
            pts = finite(fields.get("pts_time"))
            if pts is None:
                pts = finite(fields.get("dts_time"))
            if pts is None:
                continue
            length = finite(fields.get("duration_time"))
            end = pts + max(0.0, length or 0.0)
            first = pts if first is None else min(first, pts)
            last = end if last is None else max(last, end)
            packet_count += 1
    require(packet_count >= 2 and first is not None and last is not None and last > first,
            "WebM has neither duration metadata nor a usable packet timeline")
    return last - first, "packet timeline estimate"


def run(args):
    global DURATION, COUNT
    camera=bool(args.camera_seconds)
    require(camera != bool(args.source),"Choose exactly one source: local file or camera")
    require(not args.fake_camera or (camera and args.smoke),"Fake devices are reserved for the automated camera test")
    require(not (camera and args.smoke and not args.fake_camera),"Do not save real camera or microphone output")
    video_queue_args,audio_queue_args=encoder_input_queue_options()
    if camera:
        require(20<=args.camera_seconds<=600,"Camera beta test duration must be 20 to 600 seconds")
        source=None
        duration=args.camera_seconds
        duration_method="scheduled live camera test"
        # Native browser has a bounded window to start and stop the camera.
        # Extra output time drains all PCM and the receiver delay.
        DURATION=math.ceil((duration+12)*FPS)/FPS
        print(f"Camera and microphone test: {duration}s of live source; {'simulated devices' if args.fake_camera else 'physical default devices'}",flush=True)
    else:
        source=args.source.resolve()
        require(source.is_file() and source.suffix.lower()==".webm","Choose an existing local WebM")
        duration,duration_method=source_duration(source)
        require(11.9<=duration<=3600,"Local source must be 12 seconds to 1 hour")
        print(f"Source duration {duration:.3f}s ({duration_method})",flush=True)
        DURATION=math.ceil((duration+5.48)*FPS)/FPS
    COUNT=round(DURATION*FPS)
    out=args.output.resolve();out.mkdir(parents=True,exist_ok=False)
    native_log=(out/"producer.log").open("wb")
    encoder_log=(out/"encoder.log").open("wb")
    handoff,vl,al=listen(),listen(),listen()
    nonce=secrets.token_hex(16)
    state=viewer=camera_server=None
    producer=enc=None
    errors=[]
    total=live_bytes=0
    first_media=last_media=None
    inbox=Inbox()
    webm_order=WebMOrder()
    vq,aq=queue.Queue(24),queue.Queue(64)
    try:
        if args.v63:
            sys.path.insert(0,str(args.v63.resolve()))
            from server import State,Server
            state=State()
            state.start({"sid":"appliance-"+nonce,"mime":"video/webm;codecs=vp8,opus","quality":"Native camera 720p30" if camera else "Native appliance 720p30"})
            state.configure({"mode":"synchronized","delay":10,"resync":False})
            # Only this read-only viewer socket is exposed, to the explicit IP.
            viewer=Server((args.viewer_host,args.viewer_port),state,False)
            threading.Thread(target=viewer.serve_forever,daemon=True).start()
            print(f"VIEWER http://{args.viewer_host}:{viewer.server_port}/",flush=True)
        if camera:
            camera_server=start_source(nonce,duration)
            mode="--camera-test=" if args.fake_camera else "--camera="
            source_arg=mode+str(camera_server.server_port)
            native_ms=(duration+8)*1000
        else:
            source_arg="--media="+str(source)
            native_ms=max(18000,math.ceil((duration+7)*1000))
        cmd=[str(args.native.resolve()),source_arg,"--port="+str(handoff.getsockname()[1]),
             "--nonce="+nonce,"--duration-ms="+str(native_ms)]
        producer=subprocess.Popen(cmd,stdout=native_log,stderr=subprocess.STDOUT,cwd=args.native.resolve().parent)
        enc=subprocess.Popen(["ffmpeg","-hide_banner","-nostdin","-v","error","-filter_threads","2",
          *video_queue_args,"-probesize","32","-analyzeduration","0","-f","rawvideo",
          "-pixel_format","bgra","-video_size","1280x720","-framerate","30","-i",f"tcp://127.0.0.1:{vl.getsockname()[1]}",
          *audio_queue_args,"-probesize","32","-analyzeduration","0","-f","f32le","-ar",str(RATE),"-ac","2",
          "-i",f"tcp://127.0.0.1:{al.getsockname()[1]}","-map","0:v:0","-map","1:a:0",
          "-c:v","libvpx","-pix_fmt","yuv420p","-deadline","realtime","-cpu-used","12","-threads","4","-b:v","2500k",
          "-g","60","-keyint_min","60","-lag-in-frames","0","-c:a","libopus","-ar","48000","-b:a","128k",
          "-frame_duration","20","-f","webm","-live","1","-cluster_time_limit","1000","-flush_packets","1","pipe:1"],
          stdout=subprocess.PIPE,stderr=encoder_log)
        def drain():
            nonlocal total,live_bytes,first_media,last_media
            import contextlib
            try:
                with (out/"live.webm").open("xb") if args.smoke else contextlib.nullcontext() as f:
                    seq=0
                    while raw:=enc.stdout.read1(65536):
                        for data in webm_order.feed(raw):
                            if f is not None:f.write(data)
                            total+=len(data)
                            if state:
                                with state.lock:state.session.append(seq,data,time.monotonic())
                                seq+=1
                            if producer.poll() is None:
                                live_bytes+=len(data)
                                if live_bytes>=65536:
                                    now=time.monotonic()
                                    if first_media is None:first_media=now
                                    last_media=now
                    webm_order.finish()
            except Exception as e:errors.append(str(e))
        threads=[threading.Thread(target=inbox.reader,args=(handoff,nonce),daemon=True),
            threading.Thread(target=feeder,args=(vl,vq,errors),daemon=True),
            threading.Thread(target=feeder,args=(al,aq,errors),daemon=True),
            threading.Thread(target=drain,daemon=True)]
        for t in threads:t.start()
        with inbox.lock:
            require(inbox.lock.wait_for(lambda:inbox.origin is not None or inbox.eof,timeout=30) and inbox.origin is not None,"No paint before timeout")
        previous=None;max_lateness=0
        for i in range(COUNT):
            due=inbox.wall+DELAY+i/FPS
            time.sleep(max(0,due-time.monotonic()))
            max_lateness=max(max_lateness,time.monotonic()-due)
            require(not errors,str(errors))
            require(max_lateness<1.5,f"Encoder scheduler fell behind at tick {i}: {max_lateness:.3f}s")
            previous,pcm=inbox.tick(i,previous)
            require(enc.poll() is None, "FFmpeg exited early; inspect encoder.log")
            try:
                vq.put(previous,timeout=3);aq.put(pcm,timeout=3)
            except queue.Full as exc:
                raise ValueError("Encoder input stalled; inspect encoder.log and producer.log") from exc
            if i%300==0:
                print(f"{i//FPS}s | published {total/1e6:.2f} MB | peak queued frames {inbox.max_video} | max scheduler lateness {max_lateness*1000:.1f} ms",flush=True)
        with inbox.lock:
            inbox.done=True
            require(inbox.stopped and inbox.consumed==inbox.samples,"Not all audio received and consumed before output ended")
            inbox.video.clear()
        vq.put(None,timeout=3);aq.put(None,timeout=3)
        require(enc.wait(timeout=25)==0,"Encoder failed")
        require(producer.wait(timeout=25)==0,"Native gate failed; inspect producer.log")
        for t in threads:t.join(timeout=5)
        require(not any(t.is_alive() for t in threads) and not errors and not inbox.error,str(errors)+" "+str(inbox.error))
        require(first_media is not None and last_media-first_media>=5 and live_bytes>=65536,"No sustained encoded output during capture")
        if camera:
            require(inbox.samples/RATE>=duration-2,"Camera microphone capture stopped earlier than requested")
        result={"scope":"Windows native camera/microphone broadcast beta" if camera else "Windows native local file broadcast burn-in","fake_camera":args.fake_camera,"duration_s":DURATION,"source_duration_s":round(duration,3),"source_duration_method":duration_method,
            "live_bytes":live_bytes,"total_bytes":total,"seconds_of_live_output":round(last_media-first_media,3),
            "pictures":inbox.pictures,"pcm_packets":inbox.packets,"pcm_samples":inbox.samples,
            "max_scheduler_lateness_ms":round(max_lateness*1000,2),"peak_queued_video_frames":inbox.max_video,
            "peak_queued_audio_bytes":inbox.max_audio,"audio_receipt_offset_spread_ms":round((inbox.offset_max-inbox.offset_min)/1000,2),
            "webm_order":webm_order.report(),"passed":True}
        if args.smoke:
            result["tracks"]=verify_tracks(out/"live.webm",COUNT)
            if not camera:
                result["markers"]=check_markers(source,out/"live.webm")
                result["passed"]=result["markers"]["passed"]
        if state:
            with state.lock:
                state.session.finished=True;state.session.finished_at=time.monotonic()
                result["viewer_parser"]={"init_ready":state.session.index.init is not None,
                    "anchors":len(state.session.index.anchors),"received":state.session.end,"error":state.session.error}
                require(result["viewer_parser"]["init_ready"] and result["viewer_parser"]["anchors"]>0,"Viewer parser did not find init and anchors")
        (out/"report.json").write_text(json.dumps(result,indent=2)+"\n")
        print(json.dumps(result,indent=2),flush=True)
        require(result["passed"],"Gate failed")
        if viewer and not args.smoke:time.sleep(12)
    finally:
        for proc in (producer,enc):
            if proc is not None and proc.poll() is None:proc.kill();proc.wait()
        for listener in (handoff,vl,al):listener.close()
        if viewer:viewer.shutdown();viewer.server_close()
        if camera_server:camera_server.shutdown();camera_server.server_close()
        native_log.close();encoder_log.close()

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--source",type=Path)
    p.add_argument("--camera-seconds",type=int,default=0)
    p.add_argument("--fake-camera",action="store_true")
    p.add_argument("--output",required=True,type=Path)
    p.add_argument("--native",type=Path,required=True)
    p.add_argument("--v63",type=Path)
    p.add_argument("--viewer-host",default="127.0.0.1")
    p.add_argument("--viewer-port",type=int,default=8834)
    p.add_argument("--smoke",action="store_true")
    run(p.parse_args())


