"""Continuous, bounded native picture/PCM to the proven V6.4 viewer service.

Only the audience listener is exposed to the selected LAN interface. The
source handoff and encoder inputs are loopback. No media files are stored.
"""
import collections
import contextlib
import hmac
import ipaddress
import json
import os
from pathlib import Path
import queue
import re
import secrets
import socket
import struct
import subprocess
import sys
import threading
import time
from urllib.parse import urlsplit

from camera_source import start_source
from region_source import serialize_source_spec, parse_source_spec
from webm_mse import WebMOrder
from lan import bindable

ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT/"receiver"))
from server import State, Server
from join_qr import qr_png
WIDTH,HEIGHT,FPS,RATE=1280,720,30,44100
FRAME_BYTES=WIDTH*HEIGHT*4
SAMPLES=RATE//FPS
HEADER=struct.Struct("<qqIIII")
COMMAND=struct.Struct("<iiiiii")
DELAY=1.2
NO_WINDOW=getattr(subprocess,"CREATE_NO_WINDOW",0)
SUPPORTED=(".webm",".ogg",".opus",".wav",".mp3",".png",".jpg",".jpeg",".gif",".webp",".bmp",".svg",".html",".htm")
FILTERS=[("Browser media and documents"," ".join("*"+x for x in SUPPORTED)),
         ("Video","*.webm"),("Audio","*.ogg *.opus *.wav *.mp3"),
         ("Pictures","*.png *.jpg *.jpeg *.gif *.webp *.bmp *.svg"),
         ("Local pages","*.html *.htm")]

def require(value, message):
    if not value:raise RuntimeError(message)

def source_request(kind,value):
    if kind=="address":
        # The location field displays the local path after Open file; Go/Enter
        # must reopen that file instead of treating the drive colon as a port.
        text=str(value).strip()
        local=text[1:-1] if len(text)>=2 and text[0]==text[-1]=='"' else text
        if Path(local).is_absolute() or re.match(r"^[A-Za-z]:[\\/]",local):
            return source_request("file",local)
        return source_request("web",text)
    if kind=="camera":return kind,""
    if kind=="region":return kind,serialize_source_spec(value)
    if kind=="file":
        p=Path(value).expanduser().resolve()
        require(p.is_file() and p.suffix.lower() in SUPPORTED,"Select a supported local file.")
        return kind,str(p)
    require(kind=="web","Unknown source type")
    value=value.strip()
    require(value and not value.lower().startswith(("javascript:","data:","file:","blob:","about:")),"Enter an HTTP or HTTPS address.")
    if "://" not in value:value="https://"+value
    parsed=urlsplit(value)
    _=parsed.port
    require(parsed.scheme in ("http","https") and parsed.hostname and not parsed.username and not parsed.password and
            len(value)<=4096 and not any(ord(c)<32 for c in value),"Enter a valid HTTP or HTTPS address (no embedded credentials).")
    return kind,value

def listen():
    s=socket.socket(socket.AF_INET,socket.SOCK_STREAM)
    s.bind(("127.0.0.1",0));s.listen(1);return s

def read_exact(f,n):
    b=f.read(n)
    require(len(b)==n,"Truncated native handoff")
    return b

def runtime_tool(name):
    p=ROOT/"tools"/(name+".exe")
    if p.is_file():return str(p)
    # Developer tests deliberately use their provisioned executable.
    if os.environ.get("BST_DEV_TEST")=="1":
        import shutil
        x=shutil.which(name)
        if x:return x
    raise RuntimeError("Bundled "+name+" is missing. Extract the complete package.")

def input_queue_options(ffmpeg):
    cmd=[ffmpeg,"-hide_banner","-loglevel","error","-nostdin","-thread_queue_size","16",
         "-f","lavfi","-i","color=c=black:s=32x32:r=30","-frames:v","1","-f","null","-"]
    r=subprocess.run(cmd,capture_output=True,text=True,errors="replace",timeout=20,creationflags=NO_WINDOW)
    if r.returncode==0:return ["-thread_queue_size","16"],["-thread_queue_size","128"]
    require("thread_queue_size" in r.stderr and "cannot be applied to input" in r.stderr,
            "FFmpeg input preflight failed: "+r.stderr.strip())
    r=subprocess.run(cmd[:5]+cmd[7:],capture_output=True,text=True,errors="replace",timeout=20,creationflags=NO_WINDOW)
    require(r.returncode==0,"FFmpeg input preflight failed: "+r.stderr.strip())
    return [],[]

class Inbox:
    """Retain a bounded timeline of native frames and PCM spans.

    An audio epoch begins on the first packet after stream-start/stop.
    Map its device PTS to the source monotonic receipt clock, preserve each
    packet's samples, and fill only genuinely absent intervals with silence.
    """
    def __init__(self):
        self.lock=threading.Condition()
        self.video=collections.deque()
        self.audio=collections.deque()
        self.origin=self.wall=self.preview=self.conn=None
        self.anchor_us=self.anchor_pts=None
        self.epoch_samples=0
        self.samples=0;self.packets=0;self.pictures=0
        self.audio_bytes=0;self.max_audio=0;self.max_video=0
        self.sent=0;self.error=None;self.eof=False;self.stopping=False
        self.last_paint=-1;self.epochs=0;self.dropped_samples=0
        self.command_lock=threading.Lock()

    def frame(self,us,data,now=None):
        with self.lock:
            require(us>=self.last_paint,"Reversed paint timestamp")
            self.last_paint=us
            if self.origin is None:self.origin,self.wall=us,time.monotonic() if now is None else now
            self.preview=data;self.pictures+=1
            if not self.stopping:
                require(len(self.video)<84,"Native video queue overflow")
                self.video.append((us,data));self.max_video=max(self.max_video,len(self.video))
            self.lock.notify_all()

    def audio_epoch(self):
        with self.lock:
            self.anchor_us=self.anchor_pts=None;self.epoch_samples=0

    def pcm(self,us,pts,n,data):
        with self.lock:
            if self.origin is None:
                # Audio before first paint is outside the video timeline.
                self.dropped_samples+=n;return
            self.packets+=1;self.samples+=n
            if self.stopping:return
            if self.anchor_pts is None:
                self.anchor_us=us;self.anchor_pts=pts;self.epoch_samples=0;self.epochs+=1
            elif abs((pts-self.anchor_pts)*RATE/1000-self.epoch_samples)>RATE*.025:
                # Discontinuous source clock (seek/restart); establish a new epoch.
                self.anchor_us=us;self.anchor_pts=pts;self.epoch_samples=0;self.epochs+=1
            start=round((self.anchor_us-self.origin)*RATE/1e6)+self.epoch_samples
            self.epoch_samples+=n
            # Clip an overlap at an epoch transition, not the preceding audio.
            floor=self.audio[-1][0]+len(self.audio[-1][1])//8 if self.audio else self.sent
            trim=min(n,max(0,floor-start))
            start+=trim;data=data[trim*8:];self.dropped_samples+=trim
            if data:
                require(self.audio_bytes+len(data)<=RATE*8*4,"Native audio queue overflow")
                self.audio.append((start,data));self.audio_bytes+=len(data)
                self.max_audio=max(self.max_audio,self.audio_bytes)

    def reader(self,listener,nonce):
        try:
            listener.settimeout(25)
            conn,_=listener.accept();listener.close()
            with conn:
                conn.settimeout(10)
                with conn.makefile("rb") as f:
                    require(hmac.compare_digest(read_exact(f,32),nonce.encode()),"Native handoff authorization failed")
                    conn.settimeout(None)
                    with self.lock:self.conn=conn;self.lock.notify_all()
                    while True:
                        raw=f.read(HEADER.size)
                        if not raw:break
                        require(len(raw)==HEADER.size,"Truncated native record")
                        us,pts,n,a,ch,kind=HEADER.unpack(raw)
                        require(us>=0,"Invalid native time")
                        if kind==0:
                            require((n,a,ch)==(WIDTH,HEIGHT,0),"Invalid native picture")
                            self.frame(us,read_exact(f,FRAME_BYTES))
                        elif kind==2:
                            require((n,a,ch)==(0,RATE,2),"Invalid audio device format")
                            self.audio_epoch()
                        elif kind==1 and n:
                            require(0<n<=8192 and a==RATE and ch==2,"Invalid native PCM")
                            self.pcm(us,pts,n,read_exact(f,n*8))
                        elif kind==1 and n==a==ch==0:self.audio_epoch()
                        else:raise RuntimeError("Unknown native handoff record")
        except Exception as e:
            if not self.stopping:self.error=str(e)
        finally:
            with self.lock:self.conn=None;self.eof=True;self.lock.notify_all()

    def command(self,*values):
        if len(values)!=6:return False
        with self.command_lock:
            try:
                if self.conn is None:return False
                self.conn.sendall(COMMAND.pack(*values))
                return True
            except OSError:return False

    def tick(self,i,previous):
        with self.lock:
            due=self.origin+i*1000000//FPS
            while self.video and self.video[0][0]<=due:_,previous=self.video.popleft()
            require(previous is not None,"No initial picture")
            lo=i*SAMPLES;hi=lo+SAMPLES
            result=bytearray(SAMPLES*8)
            while self.audio and self.audio[0][0]<hi:
                start,data=self.audio.popleft();self.audio_bytes-=len(data)
                end=start+len(data)//8
                a=max(lo,start);b=min(hi,end)
                if b>a:result[(a-lo)*8:(b-lo)*8]=data[(a-start)*8:(b-start)*8]
                if end>hi:
                    tail=data[(hi-start)*8:];self.audio.appendleft((hi,tail));self.audio_bytes+=len(tail)
                    break
            self.sent=hi
            return previous,bytes(result)

    def close(self):
        with self.lock:self.stopping=True
        self.command(11,0,0,0,0,0)

def feeder(listener,q,errors,abort):
    try:
        listener.settimeout(25);conn,_=listener.accept();listener.close()
        with conn:
            conn.settimeout(5)
            while not abort.is_set():
                try:data=q.get(timeout=.5)
                except queue.Empty:continue
                if data is None:break
                conn.sendall(data)
    except Exception as e:
        if not abort.is_set():errors.append(str(e))

class SessionRun:
    def __init__(self,state,native,kind,value,log_dir,*,fake=False,smoke=False,limit=None):
        self.state=state;self.native=Path(native);self.kind,self.value=source_request(kind,value)
        self.log_dir=Path(log_dir);self.fake=fake;self.smoke=smoke;self.limit=limit
        require(not fake or (smoke and kind=="camera"),"Simulated devices are CI-only.")
        require(not smoke or kind!="camera" or fake,"Never record physical camera content.")
        self.inbox=Inbox();self.stop_event=threading.Event();self.finished=threading.Event()
        self.abort=threading.Event();self.bytes=0;self.started=None;self.status="Preparing source"
        self.error=None;self.report=None;self.worker=None
        self.camera_server=None
    def start(self):
        self.worker=threading.Thread(target=self.run,daemon=True);self.worker.start();return self
    def stop(self):self.stop_event.set()
    def command(self,*values):return self.inbox.command(*values)
    def elapsed(self):return self.report.get("seconds",0) if self.finished.is_set() and self.report else 0 if self.started is None else time.monotonic()-self.started

    def run(self):
        process=enc=None;threads=[];listeners=[];session=None
        errors=[];max_late=0;vq,aq=queue.Queue(24),queue.Queue(64);order=WebMOrder()
        try:
            self.log_dir.mkdir(parents=True,exist_ok=False)
            ffmpeg=runtime_tool("ffmpeg");vopt,aopt=input_queue_options(ffmpeg)
            if self.stop_event.is_set():return
            h,vl,al=[listen() for _ in range(3)];listeners=[h,vl,al]
            nonce=secrets.token_hex(16)
            if self.kind=="region":
                python=Path(sys.executable)
                if python.name.lower()=="pythonw.exe":python=python.with_name("python.exe")
                producer=[str(python),str(ROOT/"region_source.py"),self.value,str(h.getsockname()[1]),nonce]
            elif self.kind=="camera":
                self.camera_server=start_source(nonce,0)
                source_arg=("--camera-test=" if self.fake else "--camera=")+str(self.camera_server.server_port)
            elif self.kind=="file":source_arg="--media="+self.value
            else:source_arg="--url="+self.value
            if self.kind!="region":
                producer=[str(self.native),source_arg,"--port="+str(h.getsockname()[1]),"--nonce="+nonce,"--duration-ms=0"]
            native_log=self.log_dir/"producer.log";encoder_log=self.log_dir/"encoder.log"
            with native_log.open("wb") as nlog, encoder_log.open("wb") as elog:
                self.status="Opening selected screen region" if self.kind=="region" else "Opening dedicated browser"
                process=subprocess.Popen(producer,cwd=ROOT if self.kind=="region" else self.native.parent,stdin=subprocess.DEVNULL,stdout=nlog,stderr=subprocess.STDOUT,creationflags=NO_WINDOW)
                rd=threading.Thread(target=self.inbox.reader,args=(h,nonce),daemon=True);rd.start();threads.append(rd)
                timeout=time.monotonic()+35
                with self.inbox.lock:
                    while self.inbox.origin is None and not self.inbox.eof and not self.stop_event.is_set() and time.monotonic()<timeout:
                        self.inbox.lock.wait(.25)
                if self.stop_event.is_set():return
                require(self.inbox.origin is not None and not self.inbox.error,"No source picture: "+str(self.inbox.error or "timeout"))
                self.state.start({"sid":"appliance-"+nonce,"mime":"video/webm;codecs=vp8,opus","quality":"Appliance 720p30"})
                session=self.state.session
                self.started=time.monotonic();self.status="Publishing"
                enc=subprocess.Popen([ffmpeg,"-hide_banner","-nostdin","-v","error","-filter_threads","2",
                    *vopt,"-probesize","32","-analyzeduration","0","-f","rawvideo","-pixel_format","bgra","-video_size","1280x720","-framerate","30","-i",f"tcp://127.0.0.1:{vl.getsockname()[1]}",
                    *aopt,"-probesize","32","-analyzeduration","0","-f","f32le","-ar",str(RATE),"-ac","2","-i",f"tcp://127.0.0.1:{al.getsockname()[1]}",
                    "-map","0:v:0","-map","1:a:0","-c:v","libvpx","-pix_fmt","yuv420p","-deadline","realtime","-cpu-used","12","-threads","4","-b:v","2500k","-g","60","-keyint_min","60","-lag-in-frames","0",
                    "-c:a","libopus","-ar","48000","-b:a","128k","-frame_duration","20","-f","webm","-live","1","-cluster_time_limit","1000","-flush_packets","1","pipe:1"],stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=elog,creationflags=NO_WINDOW)
                def drain():
                    try:
                        with (self.log_dir/"live.webm").open("xb") if self.smoke else contextlib.nullcontext() as f:
                            seq=0
                            while raw:=enc.stdout.read1(65536):
                                for data in order.feed(raw):
                                    if f is not None:f.write(data)
                                    with self.state.lock:session.append(seq,data,time.monotonic())
                                    seq+=1;self.bytes+=len(data)
                            order.finish()
                    except Exception as e:errors.append(str(e))
                threads2=[threading.Thread(target=feeder,args=(vl,vq,errors,self.abort),daemon=True),
                          threading.Thread(target=feeder,args=(al,aq,errors,self.abort),daemon=True),
                          threading.Thread(target=drain,daemon=True)]
                threads+=threads2
                for th in threads2:th.start()
                i=0;previous=None
                while not self.stop_event.is_set():
                    if self.limit is not None and i>=round(self.limit*FPS):break
                    due=self.inbox.wall+DELAY+i/FPS
                    if self.stop_event.wait(max(0,due-time.monotonic())):break
                    max_late=max(max_late,time.monotonic()-due)
                    require(max_late<1.5,"Encoder scheduler fell behind")
                    require(not errors and not self.inbox.error,str(errors)+" "+str(self.inbox.error))
                    require(process.poll() is None and not self.inbox.eof,"Source producer exited")
                    require(enc.poll() is None,"Encoder exited; see encoder.log")
                    previous,pcm=self.inbox.tick(i,previous)
                    try:vq.put(previous,timeout=3);aq.put(pcm,timeout=3)
                    except queue.Full:raise RuntimeError("Encoder input stalled")
                    i+=1
                self.status="Stopping; draining viewer buffer"
                self.inbox.close()
                vq.put(None,timeout=4);aq.put(None,timeout=4)
                require(enc.wait(timeout=25)==0,"WebM encoder did not close cleanly")
                # Explicit native close releases camera permissions/device handles.
                require(process.wait(timeout=20)==0,"Source did not close cleanly")
                for th in threads:th.join(timeout=5)
                require(not any(th.is_alive() for th in threads) and not errors and not self.inbox.error,str(errors)+" "+str(self.inbox.error))
                require(i==0 or self.bytes>0,"No WebM output")
                self.report={"passed":True,"kind":self.kind,"fake_devices":self.fake,
                   "seconds":i/FPS,"published_bytes":self.bytes,"pictures":self.inbox.pictures,
                   "pcm_packets":self.inbox.packets,"audio_epochs":self.inbox.epochs,
                   "source_samples":self.inbox.samples,"clipped_source_samples":self.inbox.dropped_samples,
                   "scheduler_lateness_ms":round(max_late*1000,2),"peak_frames":self.inbox.max_video,
                   "peak_pcm_bytes":self.inbox.max_audio,"webm_order":order.report(),
                   "decoder_anchors":len(session.index.anchors)}
        except Exception as exc:
            self.error=str(exc)
            if self.kind=="region" and parse_source_spec(self.value)[1]!="silent":
                # Native helper errors are printed to the local producer log.
                # Provide a useful error without exposing any captured samples.
                try:
                    tail=(self.log_dir/"producer.log").read_text(errors="replace")[-2048:]
                    messages=[line.strip() for line in tail.splitlines()
                              if "WASAPI " in line or "capture stopped:" in line or "device unavailable" in line]
                    if messages:self.error+=" — "+messages[-1][:240]
                except OSError:pass
            self.status="Stopped: "+self.error
            self.report={"passed":False,"kind":self.kind,"error":self.error,"published_bytes":self.bytes}
        finally:
            self.inbox.close()
            self.abort.set()
            for proc in (process,enc):
                if proc is not None and proc.poll() is None:
                    proc.kill();proc.wait()
            if self.inbox.conn is not None:
                try:self.inbox.conn.shutdown(socket.SHUT_RDWR)
                except OSError:pass
            for listener in listeners:listener.close()
            for th in threads:th.join(timeout=2)
            if self.camera_server:
                self.camera_server.shutdown();self.camera_server.server_close()
            if session is not None:
                with self.state.lock:
                    session.finished=True;session.finished_at=time.monotonic()
            if self.report:
                if self.kind=="region":self.report["region_audio"]=parse_source_spec(self.value)[1]
                with contextlib.suppress(OSError):
                    (self.log_dir/"report.json").write_text(json.dumps(self.report,indent=2)+"\n")
            if not self.error:self.status="Ready for next source"
            self.finished.set()

class Appliance:
    def __init__(self,host,port=8834,native=None):
        ip=ipaddress.IPv4Address(host)
        require(ip.is_loopback or any(ip in ipaddress.IPv4Network(n) for n in
                ("10.0.0.0/8","172.16.0.0/12","192.168.0.0/16")),"Choose an assigned private LAN address.")
        require(bindable(host),"Selected interface is not assigned.")
        self.state=State();self.server=Server((host,port),self.state,False)
        threading.Thread(target=self.server.serve_forever,daemon=True).start()
        self.url=f"http://{host}:{self.server.server_port}/"
        self.native=Path(native or ROOT/"runtime"/"bst_appliance.exe")
        self.active=None
    def start(self,kind,value,log_dir,**options):
        require(self.active is None or self.active.finished.is_set(),"Stop the current source before starting another.")
        self.active=SessionRun(self.state,self.native,kind,value,log_dir,**options).start();return self.active
    def resync(self):
        return self.state.configure({"mode":"synchronized","delay":10,"resync":True})
    def close(self):
        if self.active and not self.active.finished.is_set():
            self.active.stop();self.active.finished.wait(50)
        self.server.shutdown();self.server.server_close()
