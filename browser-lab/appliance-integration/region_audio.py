"""Windows region audio selection, bounded QPC-aligned mixing, local pipe input.
No audio is saved. No helper is opened in silent mode. The user's choices
are the only endpoints opened; no implicit fallbacks.
"""
import array
import collections
import ctypes as C
import math
import os
from pathlib import Path
import queue
import struct
import subprocess
import threading
import time

RATE=44100
BLOCK=882   # 20 ms
BLOCK_BYTES=BLOCK*8
PACKET=struct.Struct("<QII")
MODES=("silent","system","mic","both")
MODE_LABEL={"silent":"Silent","system":"System audio","mic":"Microphone","both":"System + mic"}
NO_WINDOW=getattr(subprocess,"CREATE_NO_WINDOW",0)
HELPER=Path(__file__).resolve().parent/"tools"/"region_audio.exe"

def selected_inputs(mode):
    if mode not in MODES:raise RuntimeError("Invalid region audio selection")
    return {"silent":(),"system":("system",),"mic":("mic",),"both":("system","mic")}[mode]

def qpc_clock():
    """WASAPI's timestamp and video frames share the Windows QPC clock."""
    k=C.WinDLL("kernel32",use_last_error=True)
    counter=k.QueryPerformanceCounter;frequency=k.QueryPerformanceFrequency
    for f in (counter,frequency):
        f.argtypes=[C.POINTER(C.c_longlong)];f.restype=C.c_int
    freq=C.c_longlong()
    if not frequency(C.byref(freq)) or freq.value<=0:raise RuntimeError("QPC unavailable")
    def clock():
        value=C.c_longlong()
        if not counter(C.byref(value)):raise RuntimeError("QPC unavailable")
        return value.value*1000000//freq.value
    return clock

def exact(stream,n):
    data=stream.read(n)
    if len(data)!=n:raise EOFError("Audio helper closed its pipe")
    return data

class AudioTap:
    def __init__(self,kind):
        self.kind=kind;self.ready=threading.Event();self.closing=False
        self.error=None;self.packets=queue.Queue(maxsize=250);self.proc=None
    def start(self):
        if not HELPER.is_file():raise RuntimeError("Region audio helper missing. Extract the complete package.")
        self.proc=subprocess.Popen([str(HELPER),self.kind,str(os.getpid())],stdin=subprocess.DEVNULL,
                                    stdout=subprocess.PIPE,stderr=None,creationflags=NO_WINDOW)
        self.thread=threading.Thread(target=self.reader,daemon=True);self.thread.start()
    def reader(self):
        try:
            _,n,kind=PACKET.unpack(exact(self.proc.stdout,PACKET.size))
            if n!=0 or kind!=1:raise RuntimeError("Invalid audio helper handshake")
            self.ready.set()
            while not self.closing:
                stamp,n,kind=PACKET.unpack(exact(self.proc.stdout,PACKET.size))
                if kind!=2 or not 0<n<=RATE:raise RuntimeError("Invalid capture packet")
                data=exact(self.proc.stdout,n*8)
                self.packets.put_nowait((stamp,n,data))
        except Exception as e:
            if not self.closing:
                self.error=f"{MODE_LABEL[self.kind]} capture stopped: {e}"
        finally:self.ready.set()
    def check(self):
        if self.error:raise RuntimeError(self.error)
        if self.proc is not None and self.proc.poll() is not None:
            raise RuntimeError(f"{MODE_LABEL[self.kind]} device unavailable or disconnected (see producer.log).")
    def close(self):
        self.closing=True
        if self.proc is not None:
            if self.proc.poll() is None:self.proc.terminate()
            try:self.proc.wait(timeout=3)
            except subprocess.TimeoutExpired:self.proc.kill();self.proc.wait()
            self.thread.join(timeout=2)
            self.proc.stdout.close()

class Timeline:
    """Each device is placed on the common QPC sample timeline. A gap is
    silence; overlaps are clipped; the queue has a strict memory bound."""
    def __init__(self):
        self.segments=collections.deque();self.floor=0;self.last_end=None
        self.max_segments=160
    def push(self,stamp,n,data,epoch):
        begin=round((stamp-epoch)*RATE/1000000)
        # Preserve the regular sample sequence on jitter below 2 ms; reanchor
        # on true gaps. This also bounds long-term independent device drift.
        if self.last_end is not None and abs(begin-self.last_end)<=round(RATE*.002):
            begin=self.last_end
        end=begin+n
        self.last_end=end
        floor=max(self.floor,self.segments[-1][0]+len(self.segments[-1][1])//8 if self.segments else self.floor)
        if end<=floor:return
        if begin<floor:
            data=data[(floor-begin)*8:];begin=floor
        if len(self.segments)>=self.max_segments:raise RuntimeError("Region audio timeline overflow")
        self.segments.append((begin,data))
    def read(self,begin,n):
        end=begin+n;out=bytearray(n*8)
        while self.segments and self.segments[0][0]<end:
            s,data=self.segments.popleft();e=s+len(data)//8
            lo=max(begin,s);hi=min(end,e)
            if hi>lo:out[(lo-begin)*8:(hi-begin)*8]=data[(lo-s)*8:(hi-s)*8]
            if e>end:
                self.segments.appendleft((end,data[(end-s)*8:]));break
        self.floor=end
        return out

def mixed(blocks):
    """One source retains unity gain; two are averaged for headroom.
    Sanitize non-finite input and clip to valid float range."""
    if not blocks:return bytes(BLOCK_BYTES)
    arrays=[]
    for data in blocks:
        a=array.array("f");a.frombytes(data);arrays.append(a)
    if len({len(a) for a in arrays})!=1:raise RuntimeError("Mismatched audio block")
    gain=1/len(arrays)
    values=array.array("f",(max(-1.,min(1.,sum(v if math.isfinite(v) else 0. for v in row)*gain))
                            for row in zip(*arrays)))
    return values.tobytes()

class RegionAudio:
    def __init__(self,mode,stop,clock):
        self.mode=mode;self.stop=stop;self.clock=clock
        self.taps=[AudioTap(k) for k in selected_inputs(mode)]
        self.thread=None;self.error=None
    def open(self):
        try:
            for t in self.taps:t.start()
            for t in self.taps:
                if not t.ready.wait(8):raise RuntimeError(f"{MODE_LABEL[t.kind]} did not open")
                t.check()
        except Exception:self.close();raise
    def start(self,epoch,send):
        if not self.taps:return
        def run():
            timelines=[Timeline() for _ in self.taps];cursor=0
            try:
                # Let device capture buffers arrive before writing each
                # timestamped audio span. Existing encoder delay is 1.2 s.
                while not self.stop.is_set():
                    due=epoch+(cursor+BLOCK)*1000000//RATE+180000
                    if self.stop.wait(max(0,(due-self.clock())/1000000)):break
                    if self.clock()-due>700000:raise RuntimeError("Region audio scheduler fell behind")
                    for tap,tl in zip(self.taps,timelines):
                        tap.check()
                        while True:
                            try:stamp,n,data=tap.packets.get_nowait()
                            except queue.Empty:break
                            tl.push(stamp,n,data,epoch)
                    data=mixed([tl.read(cursor,BLOCK) for tl in timelines])
                    send(cursor*1000000//RATE,cursor*1000//RATE,BLOCK,data)
                    cursor+=BLOCK
            except Exception as e:
                if not self.stop.is_set():self.error=str(e);self.stop.set()
        self.thread=threading.Thread(target=run,daemon=True);self.thread.start()
    def close(self):
        self.stop.set()
        for tap in self.taps:tap.close()
        if self.thread:self.thread.join(timeout=6)
