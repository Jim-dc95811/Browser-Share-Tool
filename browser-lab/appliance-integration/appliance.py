"""Single-window screen-region broadcaster. No embedded browser required."""
from io import BytesIO
import sys
import time
import tkinter as tk
from tkinter import ttk, messagebox, simpledialog
import threading

from PIL import Image, ImageTk
from engine import Appliance, ROOT, qr_png
from lan import discover_lan_addresses
from region_source import dpi_awareness, native_size
from region_ui import RegionUI
from firewall_preflight import inspect as inspect_firewall, describe as describe_firewall, scopes as audience_scopes, allow_approved

NAVY="#152739"; BLUE="#1761a0"; TEAL="#007980"; LIGHT="#edf3f9"; WHITE="#ffffff"; MUTED="#526479"
APP_HOME=ROOT.parent
LOGS=ROOT/"runs"

class RegionAppliance(Appliance):
    """The existing transport is unchanged; only confirmed rectangles are accepted."""
    def start(self,kind,value,log_dir,**options):
        if kind!="region":raise ValueError("Only screen region is supported.")
        return super().start(kind,value,log_dir,**options)


class Presenter:
    def __init__(self,root,*,addresses=None):
        self.root=root;self.appliance=None;self.addresses=addresses
        self.closing=False;self.run=None;self.region_run=None;self.region_ui=None
        self.firewall_info=None;self.firewall_generation=0;self.firewall_pending=False;self.firewall_ip=None
        self.root.title("The Screen Transporter")
        self.root.configure(bg=LIGHT)
        self.root.protocol("WM_DELETE_WINDOW",self.close)
        sw,sh=native_size()
        factor=max(1.0,min(float(root.tk.call("tk","scaling"))/(96/72),sw/1050,sh/850))
        def font(size,bold=False):
            return ("Segoe UI",-round(size*factor),"bold" if bold else "normal")
        s=ttk.Style(root);s.theme_use("clam")
        s.configure("TFrame",background=LIGHT);s.configure("Card.TFrame",background=WHITE)
        s.configure("TLabel",background=LIGHT,foreground=NAVY,font=font(14))
        s.configure("Title.TLabel",font=font(27,True),foreground=NAVY)
        s.configure("Sub.TLabel",font=font(13),foreground=MUTED)
        s.configure("Card.TLabel",background=WHITE,foreground=NAVY,font=font(14))
        s.configure("Metric.TLabel",background=WHITE,foreground=NAVY,font=font(24,True))
        s.configure("TButton",font=font(14,True),padding=8)
        s.configure("Accent.TButton",background=BLUE,foreground=WHITE)
        s.map("Accent.TButton",background=[("active","#0f4c80"),("disabled","#a0b9cb")],foreground=[("disabled",WHITE)])
        s.configure("Stop.TButton",background="#a6423d",foreground=WHITE)
        s.map("Stop.TButton",background=[("active","#81312e"),("disabled","#b7a6a5")])
        self.setup_console()
        self.fit_window()
        self.root.after(80,self.refresh)
        if addresses is None:
            self.network_result=None
            def discover():
                self.network_result=discover_lan_addresses()
            threading.Thread(target=discover,daemon=True).start()
            self.root.after(100,self.poll_discovery)
        else:self.configure_addresses(addresses)


    def fit_window(self):
        self.root.update_idletasks()
        sw,sh=native_size()
        w=min(max(500,self.root.winfo_reqwidth()),sw-40)
        h=min(self.root.winfo_reqheight(),sh-100)
        self.root.geometry(f"{w}x{h}+{max(0,(sw-w)//2)}+{max(0,(sh-h)//2)}")
        self.root.minsize(min(w,420),min(h,self.root.winfo_reqheight()))

    def setup_console(self):
        # Put the primary action first, then joining and small operational metrics.
        shell=ttk.Frame(self.root,padding=12);shell.pack(fill="both",expand=True)
        ttk.Label(shell,text="The Screen Transporter",style="Title.TLabel").pack(anchor="w")
        ttk.Label(shell,text="Synchronized screen sharing",style="Sub.TLabel").pack(anchor="w",pady=(0,8))
        controls=ttk.Frame(shell);controls.pack(fill="x",pady=(0,5))
        self.region_button=ttk.Button(controls,text="Screen region",style="Accent.TButton",command=self.select_region,state="disabled")
        self.region_button.pack(side="left",fill="x",expand=True,padx=(0,4))
        self.resync_button=ttk.Button(controls,text="Resync All",command=self.resync_region,state="disabled")
        self.resync_button.pack(side="left",padx=(0,4))
        self.stop_button=ttk.Button(controls,text="Stop",style="Stop.TButton",command=self.stop_region,state="disabled")
        self.stop_button.pack(side="right")
        self.status=tk.StringVar(value="Select the audience network.")
        ttk.Label(shell,textvariable=self.status,wraplength=460).pack(fill="x",pady=(0,8))
        metrics=ttk.Frame(shell);metrics.pack(fill="x",pady=(0,8))
        self.timing=tk.StringVar(value="00:00:00");self.published=tk.StringVar(value="0.0 MB");self.audience=tk.StringVar(value="0")
        for name,var in [("Time",self.timing),("Published",self.published),("Viewers",self.audience)]:
            c=ttk.Frame(metrics,style="Card.TFrame",padding=6);c.pack(side="left",fill="both",expand=True,padx=(0,3))
            ttk.Label(c,text=name,style="Card.TLabel").pack(anchor="w")
            ttk.Label(c,textvariable=var,style="Metric.TLabel").pack(anchor="w")
        net=ttk.Frame(shell,style="Card.TFrame",padding=10);net.pack(fill="x")
        ttk.Label(net,text="Audience network",style="Card.TLabel").pack(anchor="w")
        self.interface=tk.StringVar(value="Detecting network…")
        self.lan_combo=ttk.Combobox(net,textvariable=self.interface,state="disabled")
        self.lan_combo.pack(fill="x",pady=(3,4))
        self.lan_combo.bind("<<ComboboxSelected>>",lambda _:self.bind_lan())
        self.address=tk.StringVar(value="Starting audience service…")
        url_row=ttk.Frame(net,style="Card.TFrame");url_row.pack(fill="x")
        self.url_entry=ttk.Entry(url_row,textvariable=self.address,state="readonly",width=28)
        self.url_entry.pack(side="left",fill="x",expand=True)
        self.copy_button=ttk.Button(url_row,text="Copy",command=self.copy_url,state="disabled")
        self.copy_button.pack(side="right",padx=(4,0))
        fw_row=ttk.Frame(net,style="Card.TFrame");fw_row.pack(fill="x",pady=(4,0))
        self.firewall_status=tk.StringVar(value="Firewall: waiting for audience network")
        ttk.Label(fw_row,textvariable=self.firewall_status,style="Card.TLabel",wraplength=300).pack(side="left",fill="x",expand=True)
        self.firewall_button=ttk.Button(fw_row,text="Firewall…",command=self.firewall_dialog,state="disabled")
        self.firewall_button.pack(side="right",padx=(4,0))
        self.join_panel=ttk.Frame(net,style="Card.TFrame");self.join_panel.pack(fill="x",pady=(6,0))
        self.blank_qr=ImageTk.PhotoImage(Image.new("RGB",(140,140),WHITE))
        self.qr=ttk.Label(self.join_panel,background=WHITE,image=self.blank_qr);self.qr.pack(side="left")
        pic=Image.open(ROOT/"receiver"/"filing-lady.webp");pic.thumbnail((110,110))
        self.lady_photo=ImageTk.PhotoImage(pic)
        self.lady=ttk.Label(self.join_panel,image=self.lady_photo,background=WHITE);self.lady.pack(side="right")
        self.lobby=ttk.Label(self.join_panel,text="Waiting for media feed",style="Card.TLabel",wraplength=220,justify="center")
        self.lobby.pack(side="left",fill="x",expand=True,padx=8)
        ttk.Label(shell,text="720p / 30 FPS  •  VP8 + Opus  •  10s shared delay",style="Sub.TLabel",wraplength=460).pack(anchor="w",pady=(7,0))
        ttk.Label(shell,text="Keep this dashboard outside the selected region while on air. System audio includes all default output sounds.",style="Sub.TLabel",wraplength=460).pack(anchor="w",pady=(4,0))

    def copy_url(self):
        if self.appliance:
            self.root.clipboard_clear();self.root.clipboard_append(self.appliance.url)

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
        if self.firewall_pending or self.region_ui:return
        ip=self.lan_choices.get(self.interface.get())
        if not ip:return
        if self.appliance:self.appliance.close();self.appliance=None
        self.run=None
        self.region_button.configure(state="disabled")
        self.firewall_ip=ip;self.firewall_info=None;self.firewall_button.configure(state="disabled")
        self.qr.configure(image=self.blank_qr)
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
            self.appliance=RegionAppliance(ip)
            self.address.set(self.appliance.url)
            photo=Image.open(BytesIO(qr_png(self.appliance.url))).convert("RGB").resize((140,140),Image.Resampling.NEAREST)
            self.qr_photo=ImageTk.PhotoImage(photo);self.qr.configure(image=self.qr_photo)
            self.status.set("Ready. Draw a screen region to begin.")
        except Exception as e:
            if self.appliance:self.appliance.close();self.appliance=None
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


    def select_region(self):
        if self.closing or self.firewall_pending or not self.appliance or self.region_ui:return
        if self.run and not self.run.finished.is_set():return
        self.window_state=self.root.state()
        self.root.withdraw()
        try:
            # RegionUI uses its second parent only for local error messages.
            self.region_ui=RegionUI(self.root,self.root,self.start_region,self.stop_region,self.restore_region,self.resync_region)
        except Exception as e:
            self.restore_region();messagebox.showerror("Screen region",str(e),parent=self.root)

    def start_region(self,region):
        if self.closing or not self.region_ui or not self.appliance:return
        ui=self.region_ui
        # Restore a taskbar entry in the minimized state only after consent;
        # give Windows time to remove the dashboard before capture begins.
        self.root.iconify()
        self.root.after(250,lambda:self.begin_region(ui,region))

    def begin_region(self,ui,region):
        if self.closing or self.region_ui is not ui or not ui.active or ui.stopping:return
        try:
            LOGS.mkdir(exist_ok=True)
            folder=LOGS/(time.strftime("%Y%m%d-%H%M%S")+"-"+str(time.time_ns())[-6:])
            self.run=self.appliance.start("region",region,folder)
            self.region_run=self.run
            self.lan_combo.configure(state="disabled")
        except Exception as e:
            self.region_ui.finish()
            messagebox.showerror("Broadcast",str(e),parent=self.root)

    def stop_region(self):
        if self.region_run and not self.region_run.finished.is_set():self.region_run.stop()
        elif self.region_ui:self.region_ui.finish()

    def restore_region(self):
        self.region_ui=None;self.region_run=None
        if self.closing:return
        self.root.deiconify()
        if self.window_state=="zoomed":self.root.state("zoomed")

    def resync_region(self):
        if self.appliance and self.region_run is self.run and self.run and not self.run.finished.is_set() and self.run.bytes:
            self.appliance.resync()
            return True
        return False

    def refresh(self):
        if self.closing:return
        idle=not self.run or self.run.finished.is_set()
        available=bool(self.appliance and not self.firewall_pending and idle and not self.region_ui)
        self.region_button.configure(state="normal" if available else "disabled")
        live=bool(self.run and not idle and self.region_run is self.run)
        self.resync_button.configure(state="normal" if live and self.run.bytes else "disabled")
        self.stop_button.configure(state="normal" if live else "disabled")
        self.copy_button.configure(state="normal" if self.appliance else "disabled")
        if self.appliance:
            with self.appliance.state.lock:
                viewers=self.appliance.state.audience(time.monotonic())
            self.audience.set(str(viewers))
        if self.run:
            self.status.set(self.run.status)
            elapsed=int(self.run.elapsed());self.timing.set(f"{elapsed//3600:02}:{elapsed//60%60:02}:{elapsed%60:02}")
            self.published.set(f"{self.run.bytes/1e6:.1f} MB")
            self.lobby.configure(text="Waiting for media feed" if idle or not self.run.bytes else "Broadcasting")
        if self.appliance and not self.firewall_pending:
            self.lan_combo.configure(state="readonly" if idle and not self.region_ui else "disabled")
            self.firewall_button.configure(state="normal" if idle and not self.region_ui and self.firewall_ip!="127.0.0.1" else "disabled")
        if self.region_ui and self.region_run:
            if self.region_run.finished.is_set():self.region_ui.finish()
            else:self.region_ui.update(self.region_run)
        self.root.after(100,self.refresh)

    def close(self):
        if self.closing:return
        self.closing=True
        if self.region_ui:self.region_ui.finish()
        if self.run:self.run.stop()
        self.closed=False
        def close_worker():
            try:
                if self.appliance:self.appliance.close()
            finally:self.closed=True
        threading.Thread(target=close_worker,daemon=True).start()
        def poll():
            if self.closed:self.root.destroy()
            else:self.root.after(100,poll)
        self.root.after(100,poll)

def main():
    if sys.platform!="win32":raise SystemExit("The Screen Transporter runtime is Windows x64.")
    dpi_awareness()
    root=tk.Tk();root.withdraw()
    try:
        for rel in ("tools/ffmpeg.exe","tools/region_audio.exe","python/python.exe"):
            if not (ROOT/rel).is_file():raise RuntimeError(f"Incomplete package: {rel} missing.")
    except Exception as e:
        messagebox.showerror("The Screen Transporter",str(e),parent=root);root.destroy();return 1
    Presenter(root);root.deiconify();root.mainloop();return 0
if __name__=="__main__":sys.exit(main())
