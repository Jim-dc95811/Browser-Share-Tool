"""Developer-only MSE probe for the generated diagnostic WebM output."""
import base64
import http.server
import json
from pathlib import Path
import sys
import threading
from playwright.sync_api import sync_playwright
from webm_mse import WebMOrder

def vint(data, pos, ident=False):
    lead=data[pos]
    if not lead: raise ValueError("invalid EBML VINT")
    n=9-lead.bit_length()
    value=int.from_bytes(data[pos:pos+n],"big")
    if not ident:
        value &= (1<<(7*n))-1
        if value==(1<<(7*n))-1: value=None
    return value,n

def split(data):
    pos=0
    parts=[]
    while pos<len(data):
        ident,n=vint(data,pos,True)
        size,m=vint(data,pos+n)
        if ident==0x1f43b675: break
        stop=pos+n+m+(0 if ident==0x18538067 else size)
        if stop>len(data) or stop<=pos: raise ValueError("bad preamble")
        parts.append((ident,data[pos:stop]))
        pos=stop
    assert pos<len(data) and any(i==0x1654ae6b for i,_ in parts)
    assert any(i==0x1549a966 for i,_ in parts)
    core=b"".join(part for i,part in parts if i in (0x1a45dfa3,0x18538067,0x1549a966,0x1654ae6b))
    return data[:pos],core,data[pos:],[hex(i) for i,_ in parts]

JS=r"""
async ({init, media})=>{
 const bytes=base64=>Uint8Array.from(atob(base64),c=>c.charCodeAt(0));
 const v=document.createElement('video');v.muted=true;document.body.replaceChildren(v);
 const ms=new MediaSource();v.src=URL.createObjectURL(ms);
 const error=()=>({code:v.error?.code??null,message:v.error?.message??null});
 let stage="sourceopen",sb;
 function event(target,good,operation){
  return new Promise((resolve,reject)=>{
   const cleanup=()=>{clearTimeout(timer);target.removeEventListener(good,yes);target.removeEventListener("error",bad);target.removeEventListener("abort",bad);};
   const yes=()=>{cleanup();resolve()};
   const bad=()=>{cleanup();reject(Error("error/abort "+JSON.stringify(error())))};
   const timer=setTimeout(()=>{cleanup();reject(Error("timeout "+JSON.stringify(error())))},5000);
   target.addEventListener(good,yes,{once:true});target.addEventListener("error",bad,{once:true});target.addEventListener("abort",bad,{once:true});
   try{if(operation)operation()}catch(e){cleanup();reject(e)}
  })
 }
 try{
  if(ms.readyState!=="open")await event(ms,"sourceopen");
  stage="addSourceBuffer";
  sb=ms.addSourceBuffer("video/webm;codecs=vp8,opus");ms.duration=Infinity;
  stage="initialization";
  await event(sb,"updateend",()=>sb.appendBuffer(bytes(init)));
  const body=bytes(media);
  for(let off=0;off<body.length;off+=65536){
   stage="append media at "+off;
   await event(sb,"updateend",()=>sb.appendBuffer(body.subarray(off,off+65536)));
  }
  stage="playback";ms.endOfStream();await v.play();
  const until=performance.now()+6000;
  while(v.currentTime<.4&&performance.now()<until&&!v.error)await new Promise(r=>setTimeout(r,100));
  const res={ok:v.currentTime>=.4&&!v.error,stage,time:v.currentTime,ready:v.readyState,buffered:v.buffered.length,videoWidth:v.videoWidth,error:error()};
  v.pause();return res;
 }catch(e){return {ok:false,stage,exception:String(e),error:error()}}
 finally{v.pause();v.removeAttribute("src");v.load()}
}
"""

def main():
    raw=Path(sys.argv[1]).read_bytes()
    init,core,media,ids=split(raw)
    adapter=WebMOrder()
    ordered=b"".join(part for off in range(0,len(raw),65536) for part in adapter.feed(raw[off:off+65536]))
    adapter.finish()
    ordered_init,_,ordered_media,_=split(ordered)
    print("Block order adapter",json.dumps(adapter.report()),flush=True)
    assert len(ordered)==len(raw)
    print("WebM preamble:",ids, "init bytes:",len(init),"core:",len(core),"media:",len(media),flush=True)
    class Page(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path!="/": self.send_error(404);return
            body=b"<!doctype html><title>Local MSE test</title>"
            self.send_response(200);self.send_header("Content-Type","text/html");self.send_header("Content-Length",str(len(body)));self.end_headers();self.wfile.write(body)
    server=http.server.ThreadingHTTPServer(("127.0.0.1",0),Page)
    threading.Thread(target=server.serve_forever,daemon=True).start()
    report={}
    try:
        with sync_playwright() as p:
            browser=p.chromium.launch(channel="msedge",headless=True,chromium_sandbox=True)
            try:
                for name,h,body in (("original",init,media),("ordered",ordered_init,ordered_media)):
                    page=browser.new_page()
                    cdp=page.context.new_cdp_session(page)
                    cdp.send("Media.enable")
                    for event in ("Media.playerErrorsRaised","Media.playerMessagesLogged"):
                        cdp.on(event,lambda d,e=event:print(e,json.dumps(d),flush=True))
                    page.goto(f"http://127.0.0.1:{server.server_port}/")
                    enc=lambda b:base64.b64encode(b).decode("ascii")
                    report[name]=page.evaluate(JS,{"init":enc(h),"media":enc(body)})
                    print(name,json.dumps(report[name]),flush=True)
                    page.close()
            finally:browser.close()
    finally:server.shutdown();server.server_close()
    Path("mse-report.json").write_text(json.dumps(report,indent=2))
    print("MSE REPORT",json.dumps(report),flush=True)
    return 0 if report["ordered"]["ok"] else 1

if __name__=="__main__":sys.exit(main())
