"""Windows region audio gate: real GDI fixture, native pipe, common clock,
existing WebM encoder and decoded picture/audio evidence. Fixture helper
tests both channels without touching a microphone. Actual loopback uses
a quiet, isolated test tone on the CI runner's default output, if available.
"""
import array
import io
import json
import math
import subprocess
import sys
import threading
import time
import tkinter as tk
import wave
from engine import Appliance,ROOT,runtime_tool
from region_source import dpi_awareness,native_size
from region_audio import qpc_clock

SR=48000

def pcm(path):
    raw=subprocess.check_output([runtime_tool("ffmpeg"),"-v","error","-xerror","-i",str(path),
                                 "-vn","-ac","1","-ar",str(SR),"-f","f32le","pipe:1"],timeout=45)
    a=array.array("f");a.frombytes(raw);return a

def rgb(path):
    return subprocess.check_output([runtime_tool("ffmpeg"),"-v","error","-xerror","-i",str(path),
             "-vf","fps=10,scale=16:10","-an","-pix_fmt","rgb24","-f","rawvideo","pipe:1"],timeout=45)

def rms(a):
    return math.sqrt(sum(x*x for x in a)/max(1,len(a)))

def amp(a,f):
    # Measure target-frequency amplitude in non-musical test signal.
    step=2*math.pi*f/SR
    r=sum(x*math.cos(k*step) for k,x in enumerate(a))
    i=sum(x*math.sin(k*step) for k,x in enumerate(a))
    return 2*math.hypot(r,i)/max(1,len(a))

def run_fixture():
    dpi_awareness();clock=qpc_clock()
    sw,sh=native_size();assert sw>=640 and sh>=480
    region=(120,120,400,300,sw,sh)
    root=tk.Tk();root.overrideredirect(True);root.attributes("-topmost",True)
    root.geometry("440x340+100+100");root.configure(bg="#ff0000")
    box=tk.Frame(root,bg="#00ff00",borderwidth=0,highlightthickness=0)
    box.place(x=20,y=20,width=400,height=300)
    a=Appliance("127.0.0.1",0)
    try:
        root.update();root.lift();root.update()
        for mode in ("system","mic","both"):
            base=ROOT/"integration-smoke"/("audio-fixture-"+mode)
            s=a.start("region",(*region,mode),base,smoke=True,limit=8)
            deadline=time.monotonic()+45
            while not s.finished.is_set() and time.monotonic()<deadline:
                # Exact same QPC-based on/off phase as the native fixture.
                box.configure(bg="#00ff00" if clock()%2000000<1000000 else "#0000ff")
                root.update();time.sleep(.008)
            assert s.finished.is_set(), "Region audio source did not close"
            assert s.report and s.report["passed"],s.report
            assert s.report["pcm_packets"]>150 and s.report["region_audio"]==mode,s.report
            path=base/"live.webm";samples=pcm(path);pixels=rgb(path)
            stride=16*10*3
            assert len(pixels)%stride==0 and len(pixels)//stride>=65
            colors=[]
            for p in range(0,len(pixels),stride):
                r,g,b=pixels[p+((5*16+8)*3):p+((5*16+8)*3)+3]
                colors.append(1 if g>160 and b<65 else 0 if b>160 and g<65 else -1)
            match=total=audible=quiet=0;amps=[]
            for i in range(3,min(len(colors)-3,len(samples)//(SR//10)-1)):
                # Ignore frames close to a transition (video interpolation,
                # actual pixel refresh and Opus pre-skip).
                cur=colors[i]
                if cur<0 or any(c!=cur for c in colors[i-2:i+3]):continue
                block=samples[i*(SR//10):(i+1)*(SR//10)]
                audible_now=rms(block)>0.013
                total+=1;match+=int(cur==int(audible_now))
                if audible_now:
                    audible+=1;amps.append((amp(block,440),amp(block,660)))
                else:quiet+=1
            assert total>=18 and audible>=6 and quiet>=6,(total,audible,quiet,colors)
            assert match/total>=.85,(mode,match,total)
            f440=max(v[0] for v in amps);f660=max(v[1] for v in amps)
            if mode=="system":assert f440>.045 and f660<.012,(f440,f660)
            if mode=="mic":assert f660>.045 and f440<.012,(f440,f660)
            if mode=="both":assert f440>.023 and f660>.023,(f440,f660)
            print("REGION_AUDIO_FIXTURE_PASS",json.dumps({"mode":mode,"phase_match":f"{match}/{total}",
                 "440Hz":round(f440,4),"660Hz":round(f660,4),"report":s.report}),flush=True)
            path.unlink()
    finally:a.close();root.destroy()

def wave_tone():
    output=io.BytesIO();data=array.array("h",(round(3500*math.sin(2*math.pi*880*k/SR)) for k in range(3*SR)))
    with wave.open(output,"wb") as f:
        f.setnchannels(1);f.setsampwidth(2);f.setframerate(SR);f.writeframes(data.tobytes())
    return output.getvalue()

def run_real():
    import winsound
    dpi_awareness()
    sw,sh=native_size();assert sw>=640 and sh>=480
    root=tk.Tk();root.overrideredirect(True);root.attributes("-topmost",True)
    root.geometry("440x340+100+100");root.configure(bg="#00ff00")
    root.update();root.lift();root.update()
    a=Appliance("127.0.0.1",0)
    tone_errors=[];player=None
    try:
        base=ROOT/"integration-smoke"/"audio-real-loopback"
        s=a.start("region",(120,120,400,300,sw,sh,"system"),base,smoke=True,limit=7)
        deadline=time.monotonic()+50
        while not s.finished.is_set() and time.monotonic()<deadline:
            root.update()
            if s.started and s.elapsed()>1 and player is None:
                def play():
                    try:winsound.PlaySound(wave_tone(),winsound.SND_MEMORY|winsound.SND_NODEFAULT)
                    except RuntimeError as e:tone_errors.append(str(e))
                player=threading.Thread(target=play);player.start()
            time.sleep(.012)
        assert s.finished.is_set(),"Real loopback did not finish"
        if player:player.join(timeout=5)
        log=(base/"producer.log").read_text(errors="replace")
        if not s.report["passed"] and ("default output failed: 0x80070490" in log or
                                      "default output failed: 0x88890010" in log):
            print("REGION_NATIVE_LOOPBACK_UNAVAILABLE: hosted runner has no active default render endpoint.",flush=True)
            return
        assert s.report["passed"] and not tone_errors,(s.report,tone_errors,log)
        path=base/"live.webm";samples=pcm(path)
        score=max(amp(samples[i:i+SR//10],880) for i in range(0,len(samples)-SR//10,SR//10))
        assert score>.015,f"Actual WASAPI loopback tone missing: {score}"
        print("REGION_NATIVE_LOOPBACK_PASS",json.dumps({"880Hz_amplitude":round(score,4),"report":s.report}),flush=True)
        path.unlink()
    finally:a.close();root.destroy()

if __name__=="__main__":
    if sys.argv[1:]==["fixture"]:run_fixture()
    elif sys.argv[1:]==["real"]:run_real()
    else:raise SystemExit("Specify fixture or real")
