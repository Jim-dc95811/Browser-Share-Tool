"""Windows integration: capture pixels of a known local test window and
verify encoded output has no surrounding red pixels or non-silent audio.
Never test against user desktop contents. This requires an interactive CI
desktop; no synthetic substitution is permitted for the actual GDI gate.
"""
import json, subprocess, time, tkinter as tk
from pathlib import Path
from engine import Appliance, ROOT, runtime_tool
from region_source import dpi_awareness,native_size,RegionCapture

def run():
    dpi_awareness()
    sw,sh=native_size()
    assert sw>=640 and sh>=480, f"Insufficient interactive desktop: {sw}x{sh}"
    x,y=100,100
    region=(x+20,y+20,400,300,sw,sh)
    root=tk.Tk();a=None
    root.overrideredirect(True);root.attributes("-topmost",True)
    root.geometry(f"440x340+{x}+{y}");root.configure(bg="#ff0000")
    interior=tk.Frame(root,bg="#00ff00",borderwidth=0,highlightthickness=0)
    interior.place(x=20,y=20,width=400,height=300)
    try:
        root.update();root.lift();root.update()
        time.sleep(.5);root.update()
        with RegionCapture(region) as cap:
            im=cap.image()
            # Must be actual Windows capture of the observed test ROI.
            for p in ((0,0),(399,299),(200,150)):
                assert im.getpixel(p)==(0,255,0),f"GDI did not capture fixture at {p}: {im.getpixel(p)}"
        a=Appliance("127.0.0.1",0)
        base=ROOT/"integration-smoke"/"region"
        s=a.start("region",region,base,smoke=True,limit=18)
        change=None;resynced=False;deadline=time.monotonic()+65
        while not s.finished.is_set() and time.monotonic()<deadline:
            root.update()
            if s.started is not None and s.elapsed()>5 and s.bytes and not resynced:
                with a.state.lock:
                    prior=a.state.group.revision
                    sid=a.state.session.sid
                    a.resync()
                    assert a.state.group.revision>prior and a.state.session.sid==sid and a.active is s
                resynced=True
            if s.started is not None and s.elapsed()>7 and change is None:
                interior.configure(bg="#0000ff");root.update();change=True
            time.sleep(.02)
        assert s.finished.is_set(), "Region source did not finish"
        assert resynced,"Live shared-clock resync not tested"
        r=s.report
        assert r and r["passed"] and r["published_bytes"]>0 and r["pcm_packets"]==0,r
        f=base/"live.webm"
        cmd=[runtime_tool("ffmpeg"),"-v","error","-xerror","-i",str(f)]
        video=subprocess.check_output(cmd+["-vf","fps=1,scale=160:90","-an","-pix_fmt","rgb24","-f","rawvideo","pipe:1"],timeout=60)
        stride=160*90*3
        assert len(video)%stride==0 and len(video)//stride>=12
        green=blue=0
        for off in range(0,len(video),stride):
            frame=video[off:off+stride]
            pix=tuple(frame[(45*160+80)*3:(45*160+80)*3+3])
            g= pix[1]>200 and pix[0]<45 and pix[2]<45
            b= pix[2]>200 and pix[0]<45 and pix[1]<45
            assert g or b,f"Unexpected center pixel: {pix}"
            green+=g;blue+=b
            # Border pixels outside the selected 4:3 picture must stay black.
            for px in (2,157):
                k=(45*160+px)*3
                assert max(frame[k:k+3])<30, "Letterbox contains source pixels"
            assert not any(frame[i]>190 and frame[i+1]<60 and frame[i+2]<60 for i in range(0,stride,3)), "Red surrounding pixels leaked"
        assert green>=3 and blue>=3,(green,blue)
        sound=subprocess.check_output(cmd+["-vn","-f","s16le","pipe:1"],timeout=60)
        assert len(sound)>1000 and not any(sound),"Capture unexpectedly contains audible PCM"
        print("REGION_GATE=PASS",json.dumps({"green_frames":green,"blue_frames":blue,"audible":False,"resynced_without_source_restart":resynced,"report":r}),flush=True)
        f.unlink()
    finally:
        if a:a.close()
        root.destroy()

if __name__=="__main__":run()
