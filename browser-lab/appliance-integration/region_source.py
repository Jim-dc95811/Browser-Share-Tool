"""Explicit primary-display rectangle capture with opt-in Windows audio.

The GDI producer reads only the confirmed rectangle, not a full-screen image,
and letterboxes it before sending to the unchanged native handoff protocol.
No screenshots are written. Windows capture can include overlapping windows;
the rectangle selection is not an application isolation boundary.
"""
import ctypes as C
from ctypes import wintypes as W
import socket
import struct
import sys
import threading
import time
from region_audio import RegionAudio, MODES, qpc_clock, RATE

WIDTH, HEIGHT, FPS = 1280, 720, 30
HEADER = struct.Struct("<qqIIII")
COMMAND = struct.Struct("<iiiiii")
MIN_SIDE = 48
BAR_HEIGHT = 52


def normalize_region(value):
    """Six integers: x, y, width, height, confirmed primary display w/h."""
    try:
        if isinstance(value, str):
            value = value.split(",")
        if len(value) != 6:
            raise ValueError()
        x, y, w, h, sw, sh = map(int, value)
    except (ValueError, TypeError):
        raise RuntimeError("Invalid screen region.") from None
    if not (MIN_SIDE <= w <= sw <= 16384 and MIN_SIDE <= h <= sh <= 16384
            and x >= 4 and y >= 4 and x+w <= sw-4 and y+h <= sh-4):
        raise RuntimeError("Choose a rectangle inside the primary screen (at least 48 × 48).")
    if max(y, sh-y-h) < BAR_HEIGHT:
        raise RuntimeError("Leave a small strip above or below the rectangle for Stop.")
    return x, y, w, h, sw, sh


def parse_source_spec(value):
    """A legacy six-integer region is silent. Optional seventh token is mode."""
    parts=value.split(",") if isinstance(value,str) else value
    if not isinstance(parts,(tuple,list)) or len(parts) not in (6,7):
        raise RuntimeError("Invalid region source specification.")
    mode=parts[6] if len(parts)==7 else "silent"
    if mode not in MODES:raise RuntimeError("Invalid screen audio selection.")
    return normalize_region(parts[:6]),mode


def serialize_source_spec(value):
    rect,mode=parse_source_spec(value)
    return ",".join(map(str,rect if mode=="silent" else (*rect,mode)))


def dpi_awareness():
    if sys.platform == "win32":
        # Before creating Tk windows or asking for display dimensions.
        u = C.WinDLL("user32", use_last_error=True)
        f = u.SetProcessDpiAwarenessContext
        f.argtypes = [C.c_void_p]; f.restype = W.BOOL
        f(C.c_void_p(-4))


def native_size():
    if sys.platform != "win32":
        raise RuntimeError("Screen region capture requires Windows.")
    u = C.WinDLL("user32", use_last_error=True)
    return u.GetSystemMetrics(0), u.GetSystemMetrics(1)


class BitmapInfoHeader(C.Structure):
    _fields_ = [("biSize", W.DWORD), ("biWidth", W.LONG), ("biHeight", W.LONG),
                ("biPlanes", W.WORD), ("biBitCount", W.WORD), ("biCompression", W.DWORD),
                ("biSizeImage", W.DWORD), ("biXPelsPerMeter", W.LONG),
                ("biYPelsPerMeter", W.LONG), ("biClrUsed", W.DWORD),
                ("biClrImportant", W.DWORD)]


def api(dll, name, restype, *argtypes):
    f = getattr(dll, name); f.restype = restype; f.argtypes = argtypes
    return f


class RegionCapture:
    """Allocate a top-down 32-bit DIB sized exactly to the ROI."""
    def __init__(self, region):
        self.x,self.y,self.w,self.h,self.sw,self.sh = normalize_region(region)
        self.desktop = self.mem = self.bitmap = self.previous = None
        if native_size() != (self.sw,self.sh):
            raise RuntimeError("Display configuration changed. Select a new rectangle.")
        u = C.WinDLL("user32", use_last_error=True)
        g = C.WinDLL("gdi32", use_last_error=True)
        self.getdc = api(u,"GetDC",W.HDC,W.HWND)
        self.releasedc = api(u,"ReleaseDC",C.c_int,W.HWND,W.HDC)
        self.deletedc = api(g,"DeleteDC",W.BOOL,W.HDC)
        self.deleteobject = api(g,"DeleteObject",W.BOOL,W.HANDLE)
        self.selectobject = api(g,"SelectObject",W.HANDLE,W.HDC,W.HANDLE)
        self.blit = api(g,"BitBlt",W.BOOL,W.HDC,C.c_int,C.c_int,C.c_int,C.c_int,W.HDC,C.c_int,C.c_int,W.DWORD)
        self.flush = api(g,"GdiFlush",W.BOOL)
        try:
            self.desktop = self.getdc(None)
            if not self.desktop: raise OSError("Screen device unavailable")
            compatible = api(g,"CreateCompatibleDC",W.HDC,W.HDC)
            self.mem = compatible(self.desktop)
            if not self.mem: raise OSError("Screen capture device unavailable")
            dib = api(g,"CreateDIBSection",W.HANDLE,W.HDC,C.POINTER(BitmapInfoHeader),W.UINT,
                      C.POINTER(C.c_void_p),W.HANDLE,W.DWORD)
            header=BitmapInfoHeader(C.sizeof(BitmapInfoHeader),self.w,-self.h,1,32,0,0,0,0,0,0)
            self.bits=C.c_void_p()
            self.bitmap=dib(self.desktop,C.byref(header),0,C.byref(self.bits),None,0)
            if not self.bitmap or not self.bits.value: raise OSError("Cannot allocate region image")
            self.previous=self.selectobject(self.mem,self.bitmap)
            if not self.previous or self.previous == C.c_void_p(-1).value:
                self.previous=None; raise OSError("Cannot select region image")
        except Exception:
            self.close(); raise

    def image(self):
        from PIL import Image
        if native_size() != (self.sw,self.sh):
            raise RuntimeError("Display configuration changed. Capture stopped.")
        # SRCCOPY + CAPTUREBLT: include composited windows within the ROI.
        if not self.blit(self.mem,0,0,self.w,self.h,self.desktop,self.x,self.y,0x40CC0020):
            raise OSError("Screen region unavailable. Capture stopped.")
        if not self.flush(): raise OSError("Screen capture flush failed")
        return Image.frombytes("RGB",(self.w,self.h),C.string_at(self.bits,self.w*self.h*4),"raw","BGRX")

    def close(self):
        if self.previous: self.selectobject(self.mem,self.previous); self.previous=None
        if self.bitmap: self.deleteobject(self.bitmap); self.bitmap=None
        if self.mem: self.deletedc(self.mem); self.mem=None
        if self.desktop: self.releasedc(None,self.desktop); self.desktop=None

    def __enter__(self): return self
    def __exit__(self,*args): self.close()


def fitted_frame(image):
    """Preserve the selected aspect ratio; never stretch or expand the ROI."""
    from PIL import Image
    scale=min(WIDTH/image.width,HEIGHT/image.height)
    size=(max(1,round(image.width*scale)),max(1,round(image.height*scale)))
    resized=image.resize(size,Image.Resampling.BILINEAR)
    output=Image.new("RGB",(WIDTH,HEIGHT),"black")
    output.paste(resized,((WIDTH-size[0])//2,(HEIGHT-size[1])//2))
    return output


def start_region(spec,port,nonce):
    dpi_awareness()
    region,mode=parse_source_spec(spec)
    if len(nonce)!=32 or any(c not in "0123456789abcdef" for c in nonce):
        raise RuntimeError("Invalid local source handoff")
    stop=threading.Event()
    with RegionCapture(region) as cap, socket.create_connection(("127.0.0.1",port),timeout=10) as s:
        s.settimeout(5); s.sendall(nonce.encode("ascii"))
        def commands():
            data=b""
            try:
                while not stop.is_set():
                    try: packet=s.recv(4096)
                    except socket.timeout: continue
                    if not packet: break
                    data+=packet
                    while len(data)>=COMMAND.size:
                        command=COMMAND.unpack_from(data); data=data[COMMAND.size:]
                        if command[0]==11:return
            finally:stop.set()
        threading.Thread(target=commands,daemon=True).start()
        # Silent remains the default and never opens an audio endpoint.
        audio=None if mode=="silent" else RegionAudio(mode,stop,qpc_clock())
        guard=threading.Lock()
        def send(payload):
            with guard:s.sendall(payload)
        try:
            if audio:audio.open()
            if stop.is_set():return
            if audio:
                # Capture the first image and use QPC for both timelines.
                frame=fitted_frame(cap.image()).convert("RGBA").tobytes("raw","BGRA")
                epoch=audio.clock()
                send(HEADER.pack(0,0,WIDTH,HEIGHT,0,0)+frame)
                send(HEADER.pack(0,0,0,RATE,2,2))
                audio.start(epoch,lambda us,pts,n,b:send(HEADER.pack(us,pts,n,RATE,2,1)+b))
                due=time.monotonic_ns()+1_000_000_000//FPS
                stop.wait(max(0,(due-time.monotonic_ns())/1e9))
            else:
                # Preserve the established silent-source timing path.
                t0=time.monotonic_ns();due=t0
            while not stop.is_set():
                frame=fitted_frame(cap.image()).convert("RGBA").tobytes("raw","BGRA")
                stamp=max(0,audio.clock()-epoch) if audio else (time.monotonic_ns()-t0)//1000
                try:send(HEADER.pack(stamp,0,WIDTH,HEIGHT,0,0)+frame)
                except OSError:
                    if stop.is_set():break
                    raise
                due=max(due+1_000_000_000//FPS,time.monotonic_ns())
                stop.wait(max(0,(due-time.monotonic_ns())/1e9))
            if audio and audio.error:raise RuntimeError(audio.error)
        finally:
            if audio:audio.close()



if __name__=="__main__":
    # Internal local process. No listener or remote control endpoint.
    if len(sys.argv)!=4: raise SystemExit("Internal region producer")
    start_region(sys.argv[1],int(sys.argv[2]),sys.argv[3])
