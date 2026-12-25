"""Local consent, preview and visible live boundary for screen-region source."""
import tkinter as tk
from tkinter import ttk, messagebox
from PIL import ImageTk
from region_source import normalize_region, native_size, RegionCapture, fitted_frame, BAR_HEIGHT


def selection_from_points(a,b,screen):
    x,y=min(a[0],b[0]),min(a[1],b[1])
    w,h=abs(b[0]-a[0]),abs(b[1]-a[1])
    return normalize_region((x,y,w,h,*screen))


class RegionUI:
    def __init__(self, root, browser, start, stop, restore):
        self.root=root; self.browser=browser
        self.start_callback=start; self.stop_callback=stop;self.restore=restore
        self.windows=[]; self.active=True; self.committed=False
        self.screen=native_size(); self.origin=None; self.rect=None
        self.overlay=None;self.status=None
        self.root.after(250,self.select)

    def destroy_windows(self):
        for w in self.windows:
            try: w.destroy()
            except tk.TclError: pass
        self.windows.clear()

    def cancel(self):
        if not self.active:return
        if self.committed:
            if self.status:self.status.set("Stopping…")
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
        self.canvas.create_text(sw//2,66,text="Leave a small strip above or below for the Stop control.",fill="white",font=("Segoe UI",11))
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
                image=fitted_frame(capture.image());image.thumbnail((560,315))
        except Exception as exc:
            self.finish();messagebox.showerror("Screen region",str(exc),parent=self.browser);return
        x,y,w,h,sw,sh=self.region
        dlg=tk.Toplevel(self.root);self.windows.append(dlg)
        dlg.title("Confirm screen region");dlg.resizable(False,False);dlg.attributes("-topmost",True)
        dlg.geometry(f"600x450+{max(0,(sw-600)//2)}+{max(0,(sh-450)//2)}")
        dlg.protocol("WM_DELETE_WINDOW",self.cancel);dlg.bind("<Escape>",lambda e:self.cancel())
        ttk.Label(dlg,text=f"Selected region: {w} × {h} pixels",font=("Segoe UI",14,"bold")).pack(pady=(10,4))
        self.photo=ImageTk.PhotoImage(image,master=dlg)
        ttk.Label(dlg,image=self.photo).pack()
        ttk.Label(dlg,text="Silent capture. Anything that enters this rectangle may be seen.",wraplength=570).pack(pady=(7,4))
        row=ttk.Frame(dlg);row.pack(pady=5)
        ttk.Button(row,text="Cancel",command=self.cancel).pack(side="left",padx=5)
        ttk.Button(row,text="Start broadcast",style="Accent.TButton",command=self.commit).pack(side="left",padx=5)
        dlg.focus_force()

    def commit(self):
        if not self.active or self.committed:return
        self.committed=True; self.destroy_windows()
        x,y,w,h,sw,sh=self.region
        # Red outline is outside the captured pixels. No controls inside ROI.
        for left,top,width,height in ((x-3,y-3,w+6,3),(x-3,y+h,w+6,3),(x-3,y,3,h),(x+w,y,3,h)):
            b=self.window(f"{width}x{height}+{left}+{top}","#cd3b30")
            b.deiconify()
        control_width=min(440,sw)
        top=y-BAR_HEIGHT if y>=BAR_HEIGHT else y+h+4
        left=min(max(0,x),sw-control_width)
        b=self.window(f"{control_width}x40+{left}+{top}","#a92f27")
        self.status=tk.StringVar(value="Starting screen region…")
        tk.Label(b,textvariable=self.status,fg="white",bg="#a92f27",font=("Segoe UI",10,"bold")).pack(side="left",padx=10)
        tk.Button(b,text="Stop",command=self.cancel,font=("Segoe UI",10,"bold"),takefocus=True).pack(side="right",padx=5,pady=3)
        b.bind("<Escape>",lambda e:self.cancel());b.deiconify();b.lift()
        # Let the selection and preview windows disappear before obtaining live pixels.
        self.root.after(300,self.start)

    def start(self):
        if self.active and self.committed:self.start_callback(self.region)

    def update(self,run):
        if not self.active or not self.committed:return
        if self.status and run and not run.finished.is_set():
            self.status.set("ON AIR  •  Screen region  •  Silent" if run.bytes else "Starting screen region…")
