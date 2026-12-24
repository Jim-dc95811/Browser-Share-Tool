"""Single-use, loopback-only source for the explicitly authorized camera beta."""
import http.server
import threading

PAGE = r"""<!doctype html><html><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Browser Broadcast Appliance — Camera</title>
<style>
body {margin:0;background:#0b141e;color:#e9f2fc;font:28px system-ui;overflow:hidden}
video {width:100vw;height:100vh;object-fit:contain;display:block;background:#101922}
#status {position:absolute;top:40%;width:100%;text-align:center;padding:20px;box-sizing:border-box}
</style></head><body>
<video id="camera" autoplay playsinline></video><div id="status">Starting camera and microphone…</div>
<script>
const v=document.getElementById('camera'), status=document.getElementById('status');
let stream=null, stopped=false;
function finish() {
  if (stopped) return;
  stopped=true;
  if(stream) stream.getTracks().forEach(t=>t.stop());
  v.pause(); v.srcObject=null; status.hidden=false; status.textContent='Camera stopped';
  console.log('BST_CAMERA_STOPPED');
}
async function launch() {
 try {
  stream=await navigator.mediaDevices.getUserMedia({
    video:{width:{ideal:1280},height:{ideal:720},frameRate:{ideal:30,max:30}},
    audio:{echoCancellation:true,noiseSuppression:false,autoGainControl:false}
  });
  if(stream.getVideoTracks().length!==1||stream.getAudioTracks().length!==1)
    throw Error('Both camera and microphone are required');
  for (const t of stream.getTracks()) t.addEventListener('ended',()=>{
    if(!stopped){console.log('BST_CAMERA_FAILED device track ended');finish();}
  });
  v.muted=false; v.volume=1; v.srcObject=stream;
  await v.play();
  if(!v.videoWidth) await new Promise((res,rej)=>{
    const timer=setTimeout(()=>rej(Error('No camera picture')),5000);
    v.addEventListener('loadeddata',()=>{clearTimeout(timer);res();},{once:true});
  });
  if(!v.videoWidth) throw Error('No camera picture');
  status.hidden=true;
  console.log('BST_CAMERA_READY width='+v.videoWidth+' height='+v.videoHeight+' tracks='+stream.getTracks().length);
  if(__DURATION_MS__>0)setTimeout(finish,__DURATION_MS__);
 } catch(e) {
  status.textContent='Camera unavailable: '+e.name+' '+e.message;
  console.log('BST_CAMERA_FAILED '+e.name+' '+e.message);finish();
 }
}
window.BSTCameraStop=finish;
window.addEventListener('pagehide',()=>{if(stream)stream.getTracks().forEach(t=>t.stop());});
launch();
</script></body></html>"""

def start_source(nonce, seconds):
    body=PAGE.replace("__DURATION_MS__",str(seconds*1000)).encode("utf-8")
    route="/"+nonce
    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path != route:
                self.send_error(404)
                return
            self.send_response(200)
            self.send_header("Content-Type","text/html; charset=utf-8")
            self.send_header("Content-Length",str(len(body)))
            self.send_header("Cache-Control","no-store")
            self.send_header("X-Content-Type-Options","nosniff")
            self.send_header("Permissions-Policy","camera=(self), microphone=(self), display-capture=()")
            self.send_header("Content-Security-Policy","default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; media-src 'self' blob:; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
            self.end_headers()
            self.wfile.write(body)
        def log_message(self,*args): pass
    server=http.server.ThreadingHTTPServer(("127.0.0.1",0),Handler)
    threading.Thread(target=server.serve_forever,daemon=True).start()
    return server
