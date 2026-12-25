"""Two-window dedicated presenter application. No ordinary browser required."""
import base64
from io import BytesIO
from pathlib import Path
import subprocess
import sys
import time
import tkinter as tk
from tkinter import ttk, filedialog, messagebox, simpledialog
import threading

from PIL import Image, ImageTk
from engine import Appliance, ROOT, FILTERS, source_request, qr_png, WIDTH, HEIGHT
from lan import discover_lan_addresses
from region_source import dpi_awareness, parse_source_spec
from region_audio import MODE_LABEL
from region_ui import RegionUI
from firewall_preflight import inspect as inspect_firewall, describe as describe_firewall, scopes as audience_scopes, allow_approved

NAVY="#152739"; BLUE="#1761a0"; TEAL="#007980"; LIGHT="#edf3f9"; WHITE="#ffffff"; MUTED="#526479"
APP_HOME=ROOT.parent
LOGS=ROOT/"runs"

class Presenter:
    def __init__(self,root,*,addresses=None,native=None,acl=True):
        self.root=root;self.native=native;self.acl=acl; self.appliance=None
        self.addresses=addresses;self.closing=False;self.pending_source=None;self.run=None
        self.region_ui=None;self.region_start_queued=False;self.region_run=None
        self.firewall_info=None;self.firewall_generation=0;self.firewall_pending=False;self.firewall_ip=None
        self.last_frame=None;self.last_motion=0;self.last_status="";self.preview_photo=None
        self.root.title("The Screen Transporter — Broadcaster")
        self.root.geometry("550x800+35+35");self.root.minsize(480,680);self.root.configure(bg=LIGHT)
        self.browser=tk.Toplevel(root);self.browser.title("The Screen Transporter — Browser")
        self.browser.geometry("970x690+600+35");self.browser.minsize(720,480)
        self.browser.configure(bg=LIGHT)
        self.root.protocol("WM_DELETE_WINDOW",self.close);self.browser.protocol("WM_DELETE_WINDOW",self.close)
        s=ttk.Style(root);s.theme_use("clam")
        s.configure("TFrame",background=LIGHT);s.configure("Card.TFrame",background=WHITE)
        s.configure("TLabel",background=LIGHT,foreground=NAVY,font=("Segoe UI",11))
        s.configure("Title.TLabel",font=("Segoe UI",23,"bold"),foreground=NAVY)
        s.configure("Sub.TLabel",font=("Segoe UI",10),foreground=MUTED)
        s.configure("Card.TLabel",background=WHITE,foreground=NAVY,font=("Segoe UI",12))
        s.configure("Metric.TLabel",background=WHITE,foreground=NAVY,font=("Segoe UI",21,"bold"))
        s.configure("TButton",font=("Segoe UI",10,"bold"),padding=8)
        s.configure("Accent.TButton",background=BLUE,foreground=WHITE)
        s.map("Accent.TButton",background=[("active","#0f4c80"),("disabled","#a0b9cb")],foreground=[("disabled",WHITE)])
        s.configure("Stop.TButton",background="#a6423d",foreground=WHITE)
        s.map("Stop.TButton",background=[("active","#81312e"),("disabled","#b7a6a5")])
        self.setup_console();self.setup_browser()
        self.root.after(80,self.refresh)
        if addresses is None:
            self.network_result=None
            def discover():
                self.network_result=discover_lan_addresses()
            threading.Thread(target=discover,daemon=True).start()
            self.root.after(100,self.poll_discovery)
        else:self.configure_addresses(addresses)

    def setup_console(self):
        shell=ttk.Frame(self.root,padding=20);shell.pack(fill="both",expand=True)
        ttk.Label(shell,text="The Screen Transporter",style="Title.TLabel").pack(anchor="w")
        ttk.Label(shell,text="Broadcaster  •  Synchronized playback",style="Sub.TLabel").pack(anchor="w",pady=(0,16))
        net=ttk.Frame(shell,style="Card.TFrame",padding=16);net.pack(fill="x")
        ttk.Label(net,text="Audience network",style="Card.TLabel").pack(anchor="w")
        self.interface=tk.StringVar(value="Detecting network…")
        self.lan_combo=ttk.Combobox(net,textvariable=self.interface,state="disabled")
        self.lan_combo.pack(fill="x",pady=(5,8))
        self.lan_combo.bind("<<ComboboxSelected>>",lambda _:self.bind_lan())
        self.address=tk.StringVar(value="Starting audience service…")
        ttk.Label(net,textvariable=self.address,style="Card.TLabel",wraplength=460).pack(anchor="w")
        fw_row=ttk.Frame(net,style="Card.TFrame");fw_row.pack(fill="x",pady=(4,0))
        self.firewall_status=tk.StringVar(value="Firewall: waiting for audience network")
        ttk.Label(fw_row,textvariable=self.firewall_status,style="Sub.TLabel",wraplength=320).pack(side="left",fill="x",expand=True)
        self.firewall_button=ttk.Button(fw_row,text="Firewall…",command=self.firewall_dialog,state="disabled")
        self.firewall_button.pack(side="right",padx=(4,0))
        self.join_panel=ttk.Frame(net,style="Card.TFrame");self.join_panel.pack(fill="x",pady=(12,0))
        self.qr=ttk.Label(self.join_panel,background=WHITE);self.qr.pack(side="left",padx=(0,16))
        pic=Image.open(ROOT/"receiver"/"filing-lady.webp");pic.thumbnail((190,175))
        self.lady_photo=ImageTk.PhotoImage(pic)
        self.lady=ttk.Label(self.join_panel,image=self.lady_photo,background=WHITE);self.lady.pack(side="right")
        self.lobby=ttk.Label(net,text="Waiting for media feed",style="Card.TLabel");self.lobby.pack(anchor="center",pady=(8,0))
        ttk.Label(shell,text="Broadcast status",style="Sub.TLabel").pack(anchor="w",pady=(16,4))
        self.status=tk.StringVar(value="Ready — select a source in the dedicated browser.")
        ttk.Label(shell,textvariable=self.status,wraplength=480).pack(anchor="w",pady=(0,10))
        metrics=ttk.Frame(shell);metrics.pack(fill="x")
        self.timing=tk.StringVar(value="00:00");self.published=tk.StringVar(value="0 MB");self.audience=tk.StringVar(value="0")
        for name,var in [("Time",self.timing),("Published",self.published),("Viewers",self.audience)]:
            c=ttk.Frame(metrics,style="Card.TFrame",padding=11);c.pack(side="left",fill="both",expand=True,padx=(0,5))
            ttk.Label(c,text=name,style="Card.TLabel").pack(anchor="w");ttk.Label(c,textvariable=var,style="Metric.TLabel").pack(anchor="w")
        buttons=ttk.Frame(shell);buttons.pack(fill="x",pady=16)
        self.resync_button=ttk.Button(buttons,text="Resync All",style="Accent.TButton",command=self.resync,state="disabled")
        self.resync_button.pack(side="left",fill="x",expand=True,padx=(0,8))
        self.stop_button=ttk.Button(buttons,text="Stop broadcast",style="Stop.TButton",command=self.stop,state="disabled")
        self.stop_button.pack(side="left",fill="x",expand=True)
        ttk.Label(shell,text="720p / 30 FPS  •  VP8 + Opus  •  10s shared delay",style="Sub.TLabel",wraplength=470).pack(anchor="w")
        ttk.Label(shell,text="Share only authorized content on your trusted LAN.",
                 style="Sub.TLabel",wraplength=470).pack(anchor="w",pady=(10,0))

    def setup_browser(self):
        shell=ttk.Frame(self.browser,padding=14);shell.pack(fill="both",expand=True)
        ttk.Label(shell,text="Dedicated Browser",style="Title.TLabel").pack(anchor="w")
        toolbar=ttk.Frame(shell);toolbar.pack(fill="x",pady=(8,6))
        for label,cmd in [("Back",8),("Forward",9),("Reload",10)]:
            ttk.Button(toolbar,text=label,command=lambda c=cmd:self.send(c)).pack(side="left",padx=(0,4))
        self.location=tk.StringVar()
        self.entry=ttk.Entry(toolbar,textvariable=self.location,font=("Segoe UI",11));self.entry.pack(side="left",fill="x",expand=True,padx=4)
        self.entry.bind("<Return>",lambda _:self.open_url())
        ttk.Button(toolbar,text="Go & broadcast",style="Accent.TButton",command=self.open_url).pack(side="left",padx=(4,0))
        actions=ttk.Frame(shell);actions.pack(fill="x",pady=(0,10))
        ttk.Button(actions,text="Open file…",command=self.open_file).pack(side="left",padx=(0,5))
        ttk.Button(actions,text="Camera / mic",command=self.camera).pack(side="left",padx=(0,5))
        ttk.Button(actions,text="Screen region",command=self.select_region).pack(side="left",padx=(0,5))
        ttk.Button(actions,text="Stop",style="Stop.TButton",command=self.stop).pack(side="left")
        self.live_text=tk.StringVar(value="NOT BROADCASTING")
        ttk.Label(actions,textvariable=self.live_text,style="Sub.TLabel").pack(side="right")
        self.preview=tk.Canvas(shell,bg="#101922",highlightthickness=0,takefocus=1)
        self.preview.pack(fill="both",expand=True)
        self.preview.bind("<Configure>",lambda _:self.draw_preview(force=True))
        self.preview.bind("<ButtonPress-1>",lambda e:self.mouse(e,2))
        self.preview.bind("<ButtonRelease-1>",lambda e:self.mouse(e,3))
        self.preview.bind("<Motion>",lambda e:self.mouse(e,1))
        self.preview.bind("<MouseWheel>",lambda e:self.mouse(e,4))
        self.preview.bind("<KeyPress>",self.key_press)
        self.preview.bind("<KeyRelease>",self.key_release)
        self.preview_box=(0,0,1,1)
        ttk.Label(shell,text="Browser mode excludes address bar, controls and desktop. Screen region mode shares only the confirmed rectangle; overlapping content may be visible.",
          style="Sub.TLabel",wraplength=930).pack(anchor="w",pady=(8,0))
        self.draw_preview(force=True)

    def poll_discovery(self):
        if self.closing:return
        if self.network_result is None:self.root.after(100,self.poll_discovery);return
        self.configure_addresses(self.network_result)

    def configure_addresses(self,addresses):
        self.addresses=list(addresses)
        self.lan_choices={f"{ip}  ({label})":ip for ip,label in self.addresses}
        self.lan_choices["This computer only"]="127.0.0.1"
        self.lan_combo.configure(values=list(self.lan_choices),state="readonly")
        if len(addresses)==1:self.interface.set(next(iter(self.lan_choices)))
        elif not addresses:self.interface.set("This computer only")
        else:
            self.interface.set("Select audience network")
            self.address.set("Select the host LAN interface to display the QR code.")
            return
        self.bind_lan()

    def bind_lan(self):
        if self.run and not self.run.finished.is_set():return
        if self.firewall_pending:return
        ip=self.lan_choices.get(self.interface.get())
        if not ip:return
        if self.appliance:self.appliance.close();self.appliance=None
        self.firewall_ip=ip;self.firewall_info=None;self.firewall_button.configure(state="disabled")
        self.qr.configure(image="")
        self.address.set("Checking audience network…")
        if ip=="127.0.0.1":
            self.firewall_info=inspect_firewall(ip)
            self.firewall_status.set(self.firewall_info["status"])
            self.start_audience(ip)
            return
        self.firewall_status.set("Firewall: checking bundled publisher…")
        self.firewall_worker(ip,lambda:inspect_firewall(ip),start_listener=True)

    def firewall_worker(self,ip,operation,*,start_listener=False):
        if self.closing or self.firewall_pending:return
        self.firewall_pending=True;self.firewall_generation+=1;generation=self.firewall_generation
        self.firewall_button.configure(state="disabled");self.lan_combo.configure(state="disabled")
        result={}
        def work():
            try:result["info"]=operation()
            except Exception as e:
                result["error"]=str(e);result["info"]=inspect_firewall(ip)
        threading.Thread(target=work,daemon=True).start()
        def poll():
            if self.closing or generation!=self.firewall_generation:return
            if "info" not in result:self.root.after(100,poll);return
            self.firewall_pending=False;self.firewall_info=result["info"]
            self.firewall_status.set(self.firewall_info["status"])
            self.lan_combo.configure(state="readonly")
            self.firewall_button.configure(state="normal" if ip!="127.0.0.1" else "disabled")
            if start_listener:self.start_audience(ip)
            elif "error" in result:
                self.firewall_status.set("Firewall: rule not confirmed; recheck")
                messagebox.showwarning("Firewall",result["error"],parent=self.root)
        self.root.after(100,poll)

    def start_audience(self,ip):
        if self.closing:return
        try:
            self.appliance=Appliance(ip,native=self.native)
            self.address.set(self.appliance.url)
            photo=Image.open(BytesIO(qr_png(self.appliance.url))).convert("RGB").resize((175,175),Image.Resampling.NEAREST)
            self.qr_photo=ImageTk.PhotoImage(photo);self.qr.configure(image=self.qr_photo)
            self.status.set("Waiting for media feed. Audience can join now.")
        except Exception as e:
            self.status.set(str(e));self.address.set("Audience listener unavailable")
            messagebox.showerror("Audience network",str(e),parent=self.root)

    def firewall_dialog(self):
        if self.firewall_pending or not self.firewall_info or self.firewall_ip=="127.0.0.1":return
        if self.run and not self.run.finished.is_set():return
        info=self.firewall_info;ip=self.firewall_ip
        if not info.get("can_add"):
            if messagebox.askyesno("Firewall preflight",describe_firewall(info)+"\n\nCheck again?",parent=self.root):
                self.firewall_status.set("Firewall: checking bundled publisher…")
                self.firewall_worker(ip,lambda:inspect_firewall(ip))
            return
        choice=messagebox.askyesnocancel("Firewall preflight",describe_firewall(info)+"\n\nYes: review a narrowly scoped Private-network rule.\nNo: recheck.\nCancel: leave unchanged.",parent=self.root)
        if choice is None:return
        if not choice:
            self.firewall_status.set("Firewall: checking bundled publisher…")
            self.firewall_worker(ip,lambda:inspect_firewall(ip));return
        value=simpledialog.askstring("Authorized audience","Confirm the authorized private IPv4 network(s), one or more CIDRs separated by commas.\nThe detected LAN subnet is filled in; change only for explicitly authorized routed audiences.",initialvalue=info["scope"],parent=self.root)
        if value is None:return
        try:remote=audience_scopes(value)
        except ValueError as e:
            messagebox.showerror("Audience scope",str(e),parent=self.root);return
        text="Request administrator approval to add ONE inbound Windows Firewall rule?\n\n"
        text+=f"Program: {info['program']}\nProtocol/port: TCP 8834\nProfile: Private only\nInterface: {info['alias']}\nLocal address: {ip}\nAllowed audience: {', '.join(remote)}\nEdge traversal: blocked\n\nExisting rules and profiles will not be changed."
        if not messagebox.askyesno("Approve firewall rule",text,parent=self.root,default="no"):return
        self.firewall_status.set("Firewall: waiting for administrator approval…")
        self.firewall_worker(ip,lambda:allow_approved(info,remote))

    def open_url(self):
        try:
            kind,val=source_request("address",self.location.get())
            self.location.set(val);self.request(kind,val)
        except Exception as e:messagebox.showerror("Address",str(e),parent=self.browser)
    def open_file(self):
        f=filedialog.askopenfilename(parent=self.browser,title="Choose supported browser content",filetypes=FILTERS)
        if f:
            try:
                kind,val=source_request("file",f);self.location.set(val);self.request(kind,val)
            except Exception as e:messagebox.showerror("Open file",str(e),parent=self.browser)
    def camera(self):
        if messagebox.askyesno("Camera and microphone","Broadcast the default camera and microphone to the connected audience?",parent=self.browser):
            self.location.set("Camera / microphone");self.request("camera","")
    def select_region(self):
        if self.firewall_pending:return
        if not self.appliance:
            messagebox.showinfo("Audience network","Select the broadcaster LAN interface first.",parent=self.root);return
        if self.region_ui or self.region_start_queued:return
        if self.run and not self.run.finished.is_set():
            if not messagebox.askyesno("Switch source","Stop the existing broadcast and select a screen region?",parent=self.browser):return
            self.stop();self.region_start_queued=True
            self.root.after(100,self.wait_region)
        else:self.open_region_picker()

    def wait_region(self):
        if self.closing or not self.region_start_queued:return
        if self.run and not self.run.finished.is_set():
            self.root.after(100,self.wait_region);return
        self.region_start_queued=False
        self.open_region_picker()

    def open_region_picker(self):
        self.window_states=(self.root.state(),self.browser.state())
        self.root.withdraw();self.browser.withdraw()
        try:
            self.region_ui=RegionUI(self.root,self.browser,self.start_region,self.stop_region,self.restore_region,self.resync_region)
        except Exception as e:
            self.restore_region();messagebox.showerror("Screen region",str(e),parent=self.browser)

    def start_region(self,region):
        if self.closing or not self.region_ui:return
        self.location.set("Screen region • "+MODE_LABEL[parse_source_spec(region)[1]])
        self.request("region",region)
        if self.run and self.run.kind=="region" and not self.run.finished.is_set():
            self.region_run=self.run
        else:self.region_ui.finish()

    def stop_region(self):
        if self.region_run and not self.region_run.finished.is_set():
            self.stop()
        elif self.region_ui:
            self.region_ui.finish()

    def restore_region(self):
        self.region_ui=None;self.region_run=None
        if self.closing:return
        self.root.deiconify();self.browser.deiconify()
        for win,state in zip((self.root,self.browser),self.window_states):
            if state=="zoomed":win.state("zoomed")

    def request(self,kind,value):
        if self.firewall_pending:
            messagebox.showinfo("Audience network","Wait for firewall preflight to finish.",parent=self.root);return
        if not self.appliance:
            messagebox.showinfo("Audience network","Select the broadcaster LAN interface first.",parent=self.root);return
        self.pending_source=(kind,value)
        if self.run and not self.run.finished.is_set():
            self.run.stop();self.status.set("Switching source; draining previous stream")
        else:self.begin_pending()
    def begin_pending(self):
        if not self.pending_source or self.closing:return
        kind,value=self.pending_source;self.pending_source=None
        try:
            LOGS.mkdir(exist_ok=True)
            folder=LOGS/(time.strftime("%Y%m%d-%H%M%S")+"-"+str(time.time_ns())[-6:])
            self.run=self.appliance.start(kind,value,folder)
            self.last_frame=None;self.lan_combo.configure(state="disabled")
            self.draw_preview(force=True)
        except Exception as e:messagebox.showerror("Broadcast",str(e),parent=self.root)
    def stop(self):
        self.pending_source=None
        if self.run:self.run.stop()
    def resync(self):
        if self.appliance and self.run and not self.run.finished.is_set() and self.run.bytes:
            self.appliance.resync();self.status.set("Resync requested for all receivers.")
            return True
        return False
    def resync_region(self):
        if self.region_run is self.run and self.region_run is not None:
            return self.resync()
        return False
    def send(self,kind,a=0,b=0,c=0,d=0,e=0):
        if self.run and self.run.kind!="region" and not self.run.finished.is_set():self.run.command(kind,a,b,c,d,e)
    @staticmethod
    def modifiers(state):
        # CEF event flags: shift=2, control=4, alt=8, left=16.
        return (2 if state&1 else 0)|(4 if state&4 else 0)|(8 if state&0x20000 else 0)|(16 if state&0x100 else 0)
    def mouse(self,event,kind):
        x,y,w,h=self.preview_box
        if not (x<=event.x<x+w and y<=event.y<y+h):return
        if kind==1:
            now=time.monotonic()
            if now-self.last_motion<.04:return
            self.last_motion=now
        if kind==2:self.preview.focus_set()
        self.send(kind,int((event.x-x)*WIDTH/w),int((event.y-y)*HEIGHT/h),
            event.delta if kind==4 else 0,self.modifiers(event.state))
    def key_press(self,e):
        self.send(5,e.keycode,0,0,self.modifiers(e.state))
        if e.char and ord(e.char)<=0xffff and not (e.state&4):
            self.send(7,ord(e.char),ord(e.char),0,self.modifiers(e.state))
        return "break"
    def key_release(self,e):
        self.send(6,e.keycode,0,0,self.modifiers(e.state));return "break"
    def draw_preview(self,force=False):
        cw=max(1,self.preview.winfo_width());ch=max(1,self.preview.winfo_height())
        w=min(cw,int(ch*16/9));h=max(1,int(w*9/16));w=max(1,w)
        x=(cw-w)//2;y=(ch-h)//2;self.preview_box=(x,y,w,h)
        frame=self.run.inbox.preview if self.run and not self.run.finished.is_set() else None
        if not force and frame is self.last_frame:return
        self.last_frame=frame
        self.preview.delete("all")
        if frame:
            image=Image.frombytes("RGBA",(WIDTH,HEIGHT),frame,"raw","BGRA")
            image=image.convert("RGB").resize((w,h),Image.Resampling.BILINEAR)
            self.preview_photo=ImageTk.PhotoImage(image)
            self.preview.create_image(x,y,image=self.preview_photo,anchor="nw")
        else:
            self.preview.create_text(cw//2,ch//2-16,text="Ready to broadcast",fill="white",font=("Segoe UI",22,"bold"))
            self.preview.create_text(cw//2,ch//2+22,text="Enter an address, open a file, or select a capture source.",fill="#a7bfce",font=("Segoe UI",12))
    def refresh(self):
        if self.closing:return
        if self.appliance:
            with self.appliance.state.lock:
                viewers=self.appliance.state.audience(time.monotonic())
            self.audience.set(str(viewers))
        if self.run:
            done=self.run.finished.is_set()
            if not self.firewall_pending and self.firewall_ip and self.firewall_ip!="127.0.0.1":
                self.firewall_button.configure(state="normal" if done else "disabled")
            self.stop_button.configure(state="disabled" if done else "normal")
            self.resync_button.configure(state="normal" if not done and self.run.bytes else "disabled")
            self.status.set(self.run.status)
            elapsed=int(self.run.elapsed());self.timing.set(f"{elapsed//3600:02}:{elapsed//60%60:02}:{elapsed%60:02}")
            self.published.set(f"{self.run.bytes/1e6:.1f} MB")
            self.live_text.set("NOT BROADCASTING" if done else "ON AIR" if self.run.bytes else "OPENING SOURCE")
            self.lobby.configure(text="Waiting for media feed" if done or not self.run.bytes else "Broadcasting  •  Synchronized")
            if done or not self.run.bytes:
                if not self.lady.winfo_manager():self.lady.pack(side="right")
            elif self.lady.winfo_manager():self.lady.pack_forget()
            if done and not self.firewall_pending:
                self.lan_combo.configure(state="readonly")
                if self.pending_source:self.begin_pending()
            self.draw_preview()
        if self.region_ui and self.region_run:
            if self.region_run.finished.is_set():self.region_ui.finish()
            else:self.region_ui.update(self.region_run)
        self.root.after(100,self.refresh)
    def close(self):
        if self.closing:return
        self.closing=True
        self.pending_source=None;self.region_start_queued=False
        if self.region_ui:self.region_ui.finish()
        self.status.set("Closing appliance securely…")
        if self.run:self.run.stop()
        def close_worker():
            if self.appliance:self.appliance.close()
            self.closed=True
        self.closed=False
        threading.Thread(target=close_worker,daemon=True).start()
        def poll():
            if self.closed:self.root.destroy()
            else:self.root.after(100,poll)
        self.root.after(100,poll)

def main():
    # Boot both local windows; no ordinary browser is opened.
    if sys.platform!="win32":raise SystemExit("The integrated appliance runtime is Windows x64.")
    dpi_awareness()
    root=tk.Tk();root.withdraw()
    try:
        runtime=ROOT/"runtime"
        if not (runtime/"bst_appliance.exe").is_file():raise RuntimeError("Incomplete package: native browser missing.")
        if not (ROOT/"tools"/"ffmpeg.exe").is_file():raise RuntimeError("Incomplete package: encoder missing.")
        subprocess.run(["icacls",str(runtime),"/grant","*S-1-15-2-2:(OI)(CI)(RX)"],check=True,
                       stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
    except Exception as e:
        messagebox.showerror("The Screen Transporter",str(e),parent=root);root.destroy();return 1
    root.deiconify();Presenter(root);root.mainloop();return 0
if __name__=="__main__":sys.exit(main())
