"""Local consent, preview and visible live boundary for screen-region source."""
import time
import tkinter as tk
from tkinter import ttk, messagebox
from PIL import ImageTk
from region_source import normalize_region, native_size, RegionCapture, fitted_frame, BAR_HEIGHT
from region_audio import MODE_LABEL


def selection_from_points(a,b,screen):
    x,y=min(a[0],b[0]),min(a[1],b[1])
    w,h=abs(b[0]-a[0]),abs(b[1]-a[1])
    return normalize_region((x,y,w,h,*screen))


class RegionUI:
    def __init__(self, root, browser, start, stop, restore, resync):
        self.root=root; self.browser=browser
        self.start_callback=start; self.stop_callback=stop;self.restore=restore
        self.resync_callback=resync; self.resync_until=0; self.live_run=None; self.stopping=False
        self.windows=[]; self.active=True; self.committed=False
        self.screen=native_size(); self.origin=None; self.rect=None
        self.overlay=None;self.status=None;self.mode="silent"
        self.root.after(250,self.select)

    def destroy_windows(self):
        for w in self.windows:
            try: w.destroy()
            except tk.TclError: pass
        self.windows.clear()

    def cancel(self):
        if not self.active:return
        if self.committed:
            self.stopping=True
            if self.status:self.status.set("Stopping…")
            if hasattr(self,"resync_control"):self.resync_control.configure(state="disabled")
            self.stop_callback()
        else:self.finish()

    def finish(self):
        if not self.active:return
        self.active=False;self.destroy_windows();self.restore()

    def window(self,geometry,bg="#123344"):
        w=tk.Toplevel(self.root); w.withdraw()
        w.overrideredirect(True);w.configure(bg=bg)
        w.geometry(geometry);w.attributes("-topmost",True)
        self.windows.append(w);return w

    def select(self):
        if not self.active:return
        sw,sh=self.screen
        if native_size()!=self.screen:
            self.finish();return
        self.overlay=self.window(f"{sw}x{sh}+0+0","#0c1721")
        self.overlay.attributes("-alpha",0.42)
        self.canvas=tk.Canvas(self.overlay,bg="#0c1721",highlightthickness=0,cursor="crosshair")
        self.canvas.pack(fill="both",expand=True)
        self.canvas.create_text(sw//2,35,text="Drag around the content to share  •  Esc cancels",fill="white",font=("Segoe UI",18,"bold"))
        self.canvas.create_text(sw//2,66,text="Leave a small strip above or below for live controls.",fill="white",font=("Segoe UI",11))
        self.overlay.bind("<Escape>",lambda e:self.cancel())
        self.canvas.bind("<ButtonPress-1>",self.down)
        self.canvas.bind("<B1-Motion>",self.motion)
        self.canvas.bind("<ButtonRelease-1>",self.up)
        self.overlay.deiconify();self.overlay.lift();self.overlay.focus_force()

    def down(self,e):
        self.origin=(e.x,e.y)
        if self.rect:self.canvas.delete(self.rect)
        self.rect=self.canvas.create_rectangle(e.x,e.y,e.x,e.y,outline="#65f5bc",width=3)

    def motion(self,e):
        if self.origin is not None:self.canvas.coords(self.rect,*self.origin,e.x,e.y)

    def up(self,e):
        if self.origin is None:return
        try: self.region=selection_from_points(self.origin,(e.x,e.y),self.screen)
        except RuntimeError as exc:
            self.origin=None
            self.canvas.delete("err")
            self.canvas.create_text(self.screen[0]//2,95,text=str(exc),fill="#ffdf89",font=("Segoe UI",12,"bold"),tags="err")
            return
        self.destroy_windows()
        self.root.after(300,self.confirm)

    def confirm(self):
        if not self.active:return
        try:
            with RegionCapture(self.region) as capture:
                image=fitted_frame(capture.image())
        except Exception as exc:
            self.finish();messagebox.showerror("Screen region",str(exc),parent=self.browser);return
        self.show_confirmation(image)

    def show_confirmation(self,image):
        """Fit content to available pixels at the actual Tk font scale.

        Buttons are packed first at the bottom, not after the image. The
        dialog is resizable and the preview shrinks to its remaining space.
        """
        x,y,w,h,sw,sh=self.region
        dlg=tk.Toplevel(self.root);dlg.withdraw();self.windows.append(dlg)
        self.confirm_dialog=dlg
        dlg.title("Confirm screen region");dlg.resizable(True,True);dlg.attributes("-topmost",True)
        dlg.protocol("WM_DELETE_WINDOW",self.cancel);dlg.bind("<Escape>",lambda e:self.cancel())
        # Tk point fonts and geometry pixels use different units at high DPI.
        # Measure the actual widget requests before assigning a geometry.
        scale=max(1.0,float(dlg.tk.call("tk","scaling"))/(96/72))
        available_w=max(160,sw-64);available_h=max(160,sh-100)
        target_w=min(available_w,max(600,round(600*scale)))
        body=ttk.Frame(dlg,padding=(12,10));body.pack(fill="both",expand=True)
        row=ttk.Frame(body);row.pack(side="bottom",fill="x",pady=(6,0))
        self.cancel_button=ttk.Button(row,text="Cancel",command=self.cancel,takefocus=True)
        self.go_button=ttk.Button(row,text="Start broadcast",style="Accent.TButton",command=self.commit,takefocus=True)
        self.go_button.pack(side="right",padx=(4,0))
        self.cancel_button.pack(side="right",padx=(0,4))
        dlg.update_idletasks()
        # Stack buttons if their measured natural widths do not fit.
        if self.go_button.winfo_reqwidth()+self.cancel_button.winfo_reqwidth()+40>target_w:
            self.go_button.pack_forget();self.cancel_button.pack_forget()
            self.go_button.pack(side="top",fill="x",pady=(0,4))
            self.cancel_button.pack(side="top",fill="x")
        audio_panel=ttk.Frame(body);audio_panel.pack(side="bottom",fill="x",pady=(4,0))
        self.system_audio=tk.BooleanVar(dlg,value=True)
        self.mic_audio=tk.BooleanVar(dlg,value=False)
        self.system_check=ttk.Checkbutton(audio_panel,text="System audio (all default output sounds)",variable=self.system_audio)
        self.mic_check=ttk.Checkbutton(audio_panel,text="Microphone (default input)",variable=self.mic_audio)
        self.system_check.pack(anchor="w")
        self.mic_check.pack(anchor="w")
        caption=ttk.Label(audio_panel,text="Anything inside the rectangle may be seen. Uncheck system audio for silence; microphone is off by default.",
                          wraplength=max(100,target_w-44),justify="left")
        caption.pack(fill="x",pady=(4,0))
        title=ttk.Label(body,text=f"Selected region: {w} × {h} pixels",
                        font=("Segoe UI",14,"bold"),wraplength=max(100,target_w-44))
        title.pack(side="top",fill="x",pady=(0,5))
        preview=tk.Canvas(body,bg="#101922",highlightthickness=0,height=1,width=1)
        preview.pack(side="top",fill="both",expand=True)
        dlg.update_idletasks()
        fixed_h=body.winfo_reqheight()
        # Allow the image to shrink, not the consent controls.
        target_h=min(available_h,max(fixed_h+60,round(450*scale)))
        target_w=max(1,min(available_w,max(target_w,row.winfo_reqwidth()+24)))
        dlg.geometry(f"{target_w}x{target_h}+{max(0,(sw-target_w)//2)}+{max(0,(sh-target_h)//2)}")
        dlg.minsize(min(target_w,max(200,row.winfo_reqwidth()+24)),min(target_h,fixed_h+36))
        def paint(_=None):
            if not dlg.winfo_exists():return
            cw,ch=preview.winfo_width(),preview.winfo_height()
            if min(cw,ch)<2:return
            pic=image.copy()
            pic.thumbnail((cw,ch))
            self.photo=ImageTk.PhotoImage(pic,master=dlg)
            preview.delete("all")
            preview.create_image(cw//2,ch//2,image=self.photo)
        preview.bind("<Configure>",paint)
        dlg.deiconify();dlg.update_idletasks();paint()
        dlg.lift();self.cancel_button.focus_force()

    def commit(self):
        if not self.active or self.committed:return
        self.mode=("both" if self.system_audio.get() and self.mic_audio.get() else
                   "system" if self.system_audio.get() else "mic" if self.mic_audio.get() else "silent")
        self.committed=True; self.destroy_windows()
        x,y,w,h,sw,sh=self.region
        # Red outline is outside the captured pixels. No controls inside ROI.
        for left,top,width,height in ((x-3,y-3,w+6,3),(x-3,y+h,w+6,3),(x-3,y,3,h),(x+w,y,3,h)):
            b=self.window(f"{width}x{height}+{left}+{top}","#cd3b30")
            b.deiconify()
        # The region validator guarantees at least BAR_HEIGHT pixels on one
        # side. Scale controls up if there is room, but never move into ROI.
        above=y;below=sh-y-h
        use_above=above>=below
        space=above if use_above else below
        scale=max(1.0,float(self.root.tk.call("tk","scaling"))/(96/72))
        control_height=min(space-8,max(40,round(40*scale)))
        control_width=min(sw,max(500,round(500*scale)))
        top=y-control_height-4 if use_above else y+h+4
        left=min(max(0,x),sw-control_width)
        b=self.window(f"{control_width}x{control_height}+{left}+{top}","#a92f27")
        self.control_window=b
        self.status=tk.StringVar(value="Starting region…")
        # Pixel-sized font is deliberate: the small live strip is measured
        # in physical pixels and must never clip its Stop button.
        font_px=max(12,min(24,round(control_height*.32)))
        def control(label,command,state="normal"):
            return tk.Button(b,text=label,command=command,font=("Segoe UI",-font_px,"bold"),
                             state=state,takefocus=True,padx=6,pady=0,borderwidth=1,highlightthickness=1)
        self.stop_control=control("Stop",self.cancel)
        self.resync_control=control("Resync All",self.resync,"disabled")
        buttons=(self.stop_control,self.resync_control)
        b.update_idletasks()
        while (max(c.winfo_reqheight() for c in buttons)>control_height-2 or
               sum(c.winfo_reqwidth() for c in buttons)>control_width-140) and font_px>9:
            font_px-=1
            for c in buttons:c.configure(font=("Segoe UI",-font_px,"bold"))
            b.update_idletasks()
        self.stop_control.pack(side="right",padx=4,pady=0,fill="y")
        self.resync_control.pack(side="right",padx=4,pady=0,fill="y")
        self.live_label=tk.Label(b,textvariable=self.status,fg="white",bg="#a92f27",
                                 font=("Segoe UI",-font_px,"bold"))
        self.live_label.pack(side="left",padx=6,fill="both",expand=True)
        b.bind("<Escape>",lambda e:self.cancel());b.deiconify();b.lift()
        # Let the selection and preview windows disappear before obtaining live pixels.
        self.root.after(300,self.start)

    def start(self):
        if self.active and self.committed:self.start_callback(self.region if self.mode=="silent" else (*self.region,self.mode))

    def resync(self):
        run=self.live_run
        if not self.active or not self.committed or self.stopping or not run or run.finished.is_set() or not run.bytes:
            return
        try:
            accepted=self.resync_callback()
        except Exception:
            accepted=False
        self.resync_until=time.monotonic()+2.5
        self.status.set("Resync requested" if accepted else "Resync unavailable")

    def update(self,run):
        if not self.active or not self.committed:return
        self.live_run=run
        ready=bool(run and not run.finished.is_set() and run.bytes and not self.stopping)
        self.resync_control.configure(state="normal" if ready else "disabled")
        if self.status and run and not run.finished.is_set() and not self.stopping:
            if time.monotonic()>=self.resync_until:
                self.status.set("ON AIR • "+MODE_LABEL[self.mode] if run.bytes else "Starting • "+MODE_LABEL[self.mode])
