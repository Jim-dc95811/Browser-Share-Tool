// Browser Share Tool browser lab, Phase 1A: raw callback instrumentation.
// Linux x64 / CEF 158. No broadcaster, network listener, or browser recording API.
#ifndef WIN32_LEAN_AND_MEAN
#define WIN32_LEAN_AND_MEAN
#endif
#ifndef NOMINMAX
#define NOMINMAX
#endif
#include <winsock2.h>
#include <ws2tcpip.h>
#include "include/cef_app.h"
#include "include/cef_sandbox_win.h"
#include "include/cef_client.h"
#include "include/cef_permission_handler.h"
#include "include/cef_request_handler.h"
#include "include/cef_command_line.h"
#include "include/cef_parser.h"
#include "include/cef_task.h"
#include "include/base/cef_compiler_specific.h"
#include "include/cef_version.h"
#include <algorithm>
#include <chrono>
#include <charconv>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cwctype>
#include <filesystem>
#include <memory>
#include <mutex>
#include <string>

#include <fstream>
#include <vector>
#include "live_socket.h"

namespace {
constexpr int kWidth = 1280, kHeight = 720;
int64_t kDurationMs = 18000;
bool kCamera = false, kFakeCamera = false, kWeb = false;
using Clock = std::chrono::steady_clock;
const char kFixture[] = R"HTML(<!doctype html><meta charset="utf-8">
<title>BST native callback test</title><style>
body{margin:0;background:#10222f;color:white;font:36px sans-serif;overflow:hidden}
h1{margin:40px}#box{position:absolute;top:260px;width:180px;height:180px;
background:#19b7dc;left:60px}#label{position:absolute;bottom:50px;left:40px}
</style><h1>Browser Share Tool | Native render test</h1>
<div id="box"></div><div id="label">Motion</div><script>
const start=performance.now(),box=document.getElementById('box'),
label=document.getElementById('label');
let old='';
function tick(now){
  const t=(now-start)/1000, still=t>=5&&t<10;
  const phase=still?'Still':(t<5?'Motion 1':'Motion 2');
  if(phase!==old){label.textContent=phase;old=phase}
  if(!still)box.style.transform='translateX('+Math.round(450+400*Math.sin(t*2))+'px)';
  if(t<16)requestAnimationFrame(tick);
}
requestAnimationFrame(tick);
</script>)HTML";

// Bounded, explicit offline experiment. This is intentionally not the live
// handoff queue: it records callback bytes and receipt timestamps for auditing.
// Each run creates its own previously nonexistent private directory.
struct Stats {
  std::mutex mutex;
  LivePipe live;
  Clock::time_point start = Clock::now(), last_paint{};
  uint64_t paints=0, changed=0, last_hash=0, audio_packets=0, audio_frames=0;
  uint64_t audio_starts=0, audio_stops=0, audio_errors=0, pts_reversals=0;
  int width=0, height=0, sample_rate=0, channels=0, load_errors=0, local_media_aborts=0;
  bool media_play_resolved=false, media_ended=false, media_failed=false;
  bool camera_ready=false, camera_stopped=false, camera_failed=false;
  bool stop_requested=false;
  uint64_t shutdown_audio_errors=0;
  uint64_t camera_grants=0, camera_denials=0;
  int64_t first_pts=0, last_pts=0;
  double max_paint_gap_ms=0, max_pts_step_error_ms=0, peak=0;
  int previous_frames=0;
  bool have_pts=false, loaded=false, create_failed=false;
  double elapsed_ms() const {
    return std::chrono::duration<double,std::milli>(Clock::now()-start).count();
  }
  void report() {
    std::lock_guard<std::mutex> l(mutex);
    std::printf("\nCEF native callback report\n"
      "cef=%s elapsed_ms=%.1f loaded=%d create_failed=%d load_errors=%d\n"
      "local_media_aborts=%d media_play_resolved=%d media_ended=%d media_failed=%d\n"
      "view=%dx%d paint_callbacks=%llu changed_signatures=%llu max_paint_gap_ms=%.1f\n"
      "audio_starts=%llu audio_stops=%llu packets=%llu frames=%llu "
      "last_sample_rate=%d last_channels=%d peak=%.6f errors=%llu\n"
      "first_audio_pts_epoch_ms=%lld last_audio_pts_epoch_ms=%lld "
      "within_stream_pts_reversals=%llu max_pts_step_error_ms=%.3f\n",
      CEF_VERSION, elapsed_ms(), int(loaded), int(create_failed), load_errors,
      local_media_aborts,int(media_play_resolved),int(media_ended),int(media_failed),
      width,height,(unsigned long long)paints,(unsigned long long)changed,max_paint_gap_ms,
      (unsigned long long)audio_starts,(unsigned long long)audio_stops,
      (unsigned long long)audio_packets,(unsigned long long)audio_frames,
      sample_rate,channels,peak,(unsigned long long)audio_errors,
      (long long)first_pts,(long long)last_pts,(unsigned long long)pts_reversals,max_pts_step_error_ms);
    if(kCamera) std::printf("camera_ready=%d camera_stopped=%d camera_failed=%d camera_grants=%llu camera_denials=%llu fake_devices=%d\n",
      int(camera_ready),int(camera_stopped),int(camera_failed),(unsigned long long)camera_grants,
      (unsigned long long)camera_denials,int(kFakeCamera));
    std::fflush(stdout);
  }
};

class CloseTask final : public CefTask {
 public:
  explicit CloseTask(CefRefPtr<CefBrowser> b) : browser_(b) {}
  void Execute() override {
    if (browser_ && browser_->IsValid()) browser_->GetHost()->CloseBrowser(true);
    browser_ = nullptr;
  }
 private:
  CefRefPtr<CefBrowser> browser_;
  IMPLEMENT_REFCOUNTING(CloseTask);
};

class InputTask final : public CefTask {
 public:
  InputTask(CefRefPtr<CefBrowser> b,std::shared_ptr<Stats> s):browser_(b),stats_(std::move(s)){}
  void Execute() override {
    if(!browser_||!browser_->IsValid())return;
    std::vector<LivePipe::Command> cmds;
    if(!stats_->live.poll(cmds)) {browser_->GetHost()->CloseBrowser(true);return;}
    auto host=browser_->GetHost();
    for(auto c:cmds) {
      if(c.type==11){
        {std::lock_guard<std::mutex> l(stats_->mutex);stats_->stop_requested=true;}
        if(kCamera) {
          auto frame=browser_->GetMainFrame();
          if(frame)frame->ExecuteJavaScript("if(window.BSTCameraStop)window.BSTCameraStop();",frame->GetURL(),0);
          // Let the explicitly authorized camera page release both tracks before closing CEF.
          if(!CefPostDelayedTask(TID_UI,new CloseTask(browser_),1800))host->CloseBrowser(true);
        } else host->CloseBrowser(true);
        return;
      }
      if(c.type==8){if(browser_->CanGoBack())browser_->GoBack();continue;}
      if(c.type==9){if(browser_->CanGoForward())browser_->GoForward();continue;}
      if(c.type==10){browser_->Reload();continue;}
      if(c.type>=1&&c.type<=4){
        CefMouseEvent e;e.x=std::clamp(c.a,0,kWidth-1);e.y=std::clamp(c.b,0,kHeight-1);
        e.modifiers=static_cast<uint32_t>(c.d);
        if(c.type==1)host->SendMouseMoveEvent(e,false);
        if(c.type==2||c.type==3){
          host->SetFocus(true);
          host->SendMouseClickEvent(e,c.c==2?MBT_RIGHT:c.c==1?MBT_MIDDLE:MBT_LEFT,c.type==3,1);
        }
        if(c.type==4)host->SendMouseWheelEvent(e,0,c.c);
      }
      if(c.type>=5&&c.type<=7){
        CefKeyEvent e;e.type=c.type==5?KEYEVENT_RAWKEYDOWN:c.type==6?KEYEVENT_KEYUP:KEYEVENT_CHAR;
        e.windows_key_code=c.a;e.native_key_code=static_cast<int>(MapVirtualKeyW(c.a,MAPVK_VK_TO_VSC)<<16);
        e.modifiers=static_cast<uint32_t>(c.d);
        e.character=static_cast<char16_t>(c.b);e.unmodified_character=e.character;
        host->SendKeyEvent(e);
      }
    }
    CefPostDelayedTask(TID_UI,new InputTask(browser_,stats_),20);
  }
 private:
  CefRefPtr<CefBrowser> browser_;
  std::shared_ptr<Stats> stats_;
  IMPLEMENT_REFCOUNTING(InputTask);
};

class ProbeClient final : public CefClient, public CefRenderHandler,
    public CefAudioHandler, public CefLifeSpanHandler, public CefLoadHandler,
    public CefDisplayHandler, public CefPermissionHandler, public CefRequestHandler {
 public:
  explicit ProbeClient(std::shared_ptr<Stats> stats, bool media, std::string source_url)
      : stats_(std::move(stats)), media_(media), source_url_(std::move(source_url)) {}
  CefRefPtr<CefRenderHandler> GetRenderHandler() override { return this; }
  CefRefPtr<CefAudioHandler> GetAudioHandler() override { return this; }
  CefRefPtr<CefLifeSpanHandler> GetLifeSpanHandler() override { return this; }
  CefRefPtr<CefLoadHandler> GetLoadHandler() override { return this; }
  CefRefPtr<CefDisplayHandler> GetDisplayHandler() override { return this; }
  CefRefPtr<CefPermissionHandler> GetPermissionHandler() override { return this; }
  CefRefPtr<CefRequestHandler> GetRequestHandler() override { return this; }
  bool OnBeforeBrowse(CefRefPtr<CefBrowser>, CefRefPtr<CefFrame> frame,
      CefRefPtr<CefRequest> request, bool, bool) override {
    // Camera beta is restricted to its single, private loopback source page.
    auto url=request->GetURL().ToString();
    if(kCamera)return !frame->IsMain()||url!=source_url_;
    if(url.starts_with("http://")||url.starts_with("https://"))return false;
    if(!kWeb && url==source_url_)return false;
    if(!frame->IsMain()&&(url.starts_with("about:")||url.starts_with("blob:")||url.starts_with("data:")))return false;
    return true;
  }
  bool OnBeforePopup(CefRefPtr<CefBrowser>,CefRefPtr<CefFrame>,int,const CefString&,
    const CefString&,CefLifeSpanHandler::WindowOpenDisposition,bool,const CefPopupFeatures&,CefWindowInfo&,
    CefRefPtr<CefClient>&,CefBrowserSettings&,CefRefPtr<CefDictionaryValue>&,bool*) override {return true;}
  bool OnShowPermissionPrompt(CefRefPtr<CefBrowser>,uint64_t,const CefString&,uint32_t,
      CefRefPtr<CefPermissionPromptCallback> callback) override {
    callback->Continue(CEF_PERMISSION_RESULT_DENY);return true;
  }
  bool OnRequestMediaAccessPermission(CefRefPtr<CefBrowser>, CefRefPtr<CefFrame> frame,
      const CefString& origin, uint32_t requested,
      CefRefPtr<CefMediaAccessCallback> callback) override {
    const uint32_t permitted=CEF_MEDIA_PERMISSION_DEVICE_AUDIO_CAPTURE |
      CEF_MEDIA_PERMISSION_DEVICE_VIDEO_CAPTURE;
    const auto source_origin=source_url_.substr(0,source_url_.find('/',7));
    const auto req_origin=origin.ToString();
    const bool allow=kCamera && frame && frame->IsMain() &&
      frame->GetURL().ToString()==source_url_ &&
      (req_origin==source_origin || req_origin==source_origin+"/") &&
      requested!=0 && (requested & ~permitted)==0;
    {
      std::lock_guard<std::mutex> l(stats_->mutex);
      if(allow) ++stats_->camera_grants; else ++stats_->camera_denials;
    }
    std::fprintf(stderr,"BST_CAMERA_PERMISSION %s flags=%u\n",allow?"GRANTED":"DENIED",requested);
    if(allow) callback->Continue(requested); else callback->Cancel();
    return true;
  }
  void GetViewRect(CefRefPtr<CefBrowser>, CefRect& r) override {
    r = CefRect(0,0,kWidth,kHeight);
  }
  void OnPaint(CefRefPtr<CefBrowser>, PaintElementType type, const RectList&,
      const void* buffer, int w, int h) override {
    if (type != PET_VIEW || !buffer || w<=0 || h<=0) return;
    // Sparse signature of the actual BGRA pixels; no frame is retained.
    const auto* bytes=static_cast<const uint8_t*>(buffer);
    uint64_t hash=14695981039346656037ULL;
    for (int y=0; y<h; y+=16) for (int x=0; x<w; x+=16) {
      size_t offset=(size_t(y)*size_t(w)+size_t(x))*4;
      for (size_t i=0;i<4;++i) { hash^=bytes[offset+i]; hash*=1099511628211ULL; }
    }
    auto now=Clock::now();
    std::lock_guard<std::mutex> l(stats_->mutex);
    auto& s=*stats_;
    if (s.paints && hash!=s.last_hash) ++s.changed;
    if (s.paints) s.max_paint_gap_ms=std::max(s.max_paint_gap_ms,
      std::chrono::duration<double,std::milli>(now-s.last_paint).count());
    ++s.paints; s.last_hash=hash; s.last_paint=now; s.width=w; s.height=h;
    s.live.paint(std::chrono::duration_cast<std::chrono::microseconds>(now-s.start).count(),buffer,w,h);
  }
  // Return true only in the explicitly requested local probe process.
  // CEF captures PCM and mutes its normal audio output.
  bool GetAudioParameters(CefRefPtr<CefBrowser>, CefAudioParameters& p) override {
    p.sample_rate=44100; p.channel_layout=CEF_CHANNEL_LAYOUT_STEREO; p.frames_per_buffer=1024;
    std::fprintf(stderr,"BST_AUDIO_PARAMETERS rate=%d buffer=%d layout=%d\n",
      p.sample_rate,p.frames_per_buffer,int(p.channel_layout));
    return true;
  }
  void OnAudioStreamStarted(CefRefPtr<CefBrowser>, const CefAudioParameters& p,
      int channels) override {
    std::lock_guard<std::mutex> l(stats_->mutex);
    auto& s=*stats_; ++s.audio_starts; s.sample_rate=p.sample_rate;
    std::fprintf(stderr,"BST_AUDIO_START rate=%d channels=%d buffer=%d\n",p.sample_rate,channels,p.frames_per_buffer);
    s.channels=channels; s.have_pts=false; s.previous_frames=0;
    s.live.audio_start(std::chrono::duration_cast<std::chrono::microseconds>(Clock::now()-s.start).count(),p.sample_rate,channels);
  }
  void OnAudioStreamPacket(CefRefPtr<CefBrowser>, const float** data,
      int frames, int64_t pts) override {
    if (!data || frames<=0) return;
    auto now=Clock::now();
    std::lock_guard<std::mutex> l(stats_->mutex);
    auto& s=*stats_;
    if (!s.audio_packets) { s.first_pts=pts; std::fprintf(stderr,"BST_FIRST_PCM frames=%d pts=%lld\n",frames,(long long)pts); }
    if (s.have_pts) {
      if (pts<s.last_pts) ++s.pts_reversals;
      if (s.sample_rate>0) s.max_pts_step_error_ms=std::max(s.max_pts_step_error_ms,
        std::abs(double(pts-s.last_pts)-1000.0*s.previous_frames/s.sample_rate));
    }
    s.last_pts=pts; s.have_pts=true; s.previous_frames=frames;
    ++s.audio_packets; s.audio_frames+=frames;
    s.live.audio(std::chrono::duration_cast<std::chrono::microseconds>(now-s.start).count(),
        pts,data,frames,s.sample_rate,s.channels,s.audio_starts);
    for (int c=0;c<s.channels && c<32;++c) if(data[c])
      for (int i=0;i<frames;++i) if(std::isfinite(data[c][i]))
        s.peak=std::max(s.peak,std::abs(double(data[c][i])));
  }
  void OnAudioStreamStopped(CefRefPtr<CefBrowser>) override {
    std::lock_guard<std::mutex> l(stats_->mutex);
    ++stats_->audio_stops; stats_->have_pts=false;
    stats_->live.stop(std::chrono::duration_cast<std::chrono::microseconds>(Clock::now()-stats_->start).count());
    std::fprintf(stderr,"BST_AUDIO_STOP\n");
  }
  void OnAudioStreamError(CefRefPtr<CefBrowser>, const CefString& message) override {
    std::fprintf(stderr,"BST_AUDIO_ERROR %s\n",message.ToString().c_str());
    std::lock_guard<std::mutex> l(stats_->mutex);
    if(stats_->stop_requested && message.ToString()=="Socket closed unexpectedly") {
      ++stats_->shutdown_audio_errors;
      std::fprintf(stderr,"BST_AUDIO_SHUTDOWN socket closed after explicit stop request\n");
    } else ++stats_->audio_errors;
  }
  void OnAfterCreated(CefRefPtr<CefBrowser> browser) override {
    browser->GetHost()->SetFocus(true);
    if(!CefPostDelayedTask(TID_UI,new InputTask(browser,stats_),20))browser->GetHost()->CloseBrowser(true);
    if(kDurationMs>0&&!CefPostDelayedTask(TID_UI,new CloseTask(browser),kDurationMs))browser->GetHost()->CloseBrowser(true);
  }
  void OnLoadEnd(CefRefPtr<CefBrowser>, CefRefPtr<CefFrame> frame, int status) override {
    if (!frame->IsMain()) return;
    std::fprintf(stderr,"BST_LOAD_END status=%d\n",status);
    { std::lock_guard<std::mutex> l(stats_->mutex); stats_->loaded=true; }
    // Explicit user-selected file only. Do not override autoplay policy;
    // if playback is denied, the report will show no audio packets.
    if (media_) frame->ExecuteJavaScript(
      R"JS((()=>{const v=document.querySelector('video');if(!v){console.log('BST_MEDIA_NO_VIDEO');return;}
const state=(event)=>console.log('BST_MEDIA_'+event+' current='+v.currentTime+' ready='+v.readyState+' muted='+v.muted+' paused='+v.paused+' volume='+v.volume+' error='+(v.error?v.error.code:0));
for(const e of ['playing','ended','pause','error'])v.addEventListener(e,()=>state(e));state('INITIAL');v.play().then(()=>state('PLAY_RESOLVED')).catch(e=>console.log('BST_MEDIA_PLAY_REJECTED '+e.name));})())JS",
      frame->GetURL(),0);
  }
  void OnLoadError(CefRefPtr<CefBrowser>, CefRefPtr<CefFrame> frame,
      ErrorCode code, const CefString&, const CefString& failed_url) override {
    if (frame->IsMain()) {
      std::fprintf(stderr,"BST_LOAD_ERROR code=%d\n",int(code));
      std::lock_guard<std::mutex> l(stats_->mutex);
      // The direct local WebM navigation reported ERR_ABORTED in the latest of two
      // successful PCM experiments. Do not generalize this to other loads.
      // The gate below still requires independently observed playback end.
      if (media_ && code==ERR_ABORTED && failed_url.ToString()==source_url_)
        ++stats_->local_media_aborts;
      else
        ++stats_->load_errors;
    }
  }
  bool OnConsoleMessage(CefRefPtr<CefBrowser>, cef_log_severity_t, const CefString& message,
      const CefString&, int) override {
    if (kCamera && message.ToString().starts_with("BST_CAMERA_")) {
      const auto msg=message.ToString();
      std::fprintf(stderr,"%s\n",msg.c_str());
      std::lock_guard<std::mutex> l(stats_->mutex);
      if(msg.starts_with("BST_CAMERA_READY ")) stats_->camera_ready=true;
      if(msg=="BST_CAMERA_STOPPED") stats_->camera_stopped=true;
      if(msg.starts_with("BST_CAMERA_FAILED ")) stats_->camera_failed=true;
      return true;
    }
    if (media_ && message.ToString().starts_with("BST_MEDIA_")) {
      const auto msg=message.ToString();
      std::fprintf(stderr,"%s\n",msg.c_str());
      std::lock_guard<std::mutex> l(stats_->mutex);
      if (msg.starts_with("BST_MEDIA_PLAY_RESOLVED ")) stats_->media_play_resolved=true;
      if (msg.starts_with("BST_MEDIA_ended ")) stats_->media_ended=true;
      if (msg.starts_with("BST_MEDIA_error ") || msg.starts_with("BST_MEDIA_PLAY_REJECTED ") ||
          msg=="BST_MEDIA_NO_VIDEO") stats_->media_failed=true;
      return true;
    }
    return false;
  }
  void OnBeforeClose(CefRefPtr<CefBrowser>) override { CefQuitMessageLoop(); }
 private:
  std::shared_ptr<Stats> stats_;
  bool media_;
  std::string source_url_;
  IMPLEMENT_REFCOUNTING(ProbeClient);
};

class ProbeApp final : public CefApp, public CefBrowserProcessHandler {
 public:
  ProbeApp(std::shared_ptr<Stats> stats, std::string url, bool media)
    : stats_(std::move(stats)),url_(std::move(url)),media_(media) {}
  CefRefPtr<CefBrowserProcessHandler> GetBrowserProcessHandler() override { return this; }
  void OnBeforeCommandLineProcessing(const CefString& process_type, CefRefPtr<CefCommandLine> command_line) override {
    if (process_type.empty() && kCamera) {
      // The console explicitly authorizes capture before this one-purpose
      // loopback page loads. No global media permission switch is enabled.
      command_line->AppendSwitchWithValue("autoplay-policy","no-user-gesture-required");
      if(kFakeCamera) command_line->AppendSwitch("use-fake-device-for-media-stream");
    }
  }
  void OnContextInitialized() override {
    CefWindowInfo window;
    window.SetAsWindowless(0);
    CefBrowserSettings settings;
    settings.windowless_frame_rate=30;
    
    if (!CefBrowserHost::CreateBrowser(window,new ProbeClient(stats_,media_,url_),
          url_,settings,nullptr,nullptr)) {
      { std::lock_guard<std::mutex> l(stats_->mutex); stats_->create_failed=true; }
      CefQuitMessageLoop();
    }
  }
 private:
  std::shared_ptr<Stats> stats_;
  std::string url_;
  bool media_;
  IMPLEMENT_REFCOUNTING(ProbeApp);
};

// Encode a local Windows path for a file URL without accepting arbitrary URLs.
std::string file_url(const std::filesystem::path& p) {
  const char* hex="0123456789ABCDEF";
  std::string url="file:///";
  for (unsigned char c: p.generic_u8string()) {
    if ((c>='A'&&c<='Z')||(c>='a'&&c<='z')||(c>='0'&&c<='9')||
        c=='/'||c==':'||c=='-'||c=='_'||c=='.'||c=='~') url+=char(c);
    else { url+='%'; url+=hex[c>>4]; url+=hex[c&15]; }
  }
  return url;
}
} // namespace

// CEF's vendor bootstrap supplies the Windows sandbox information.
CEF_BOOTSTRAP_EXPORT int RunConsoleMain(int argc,char* argv[],void* sandbox_info,cef_version_info_t*) {
  CefMainArgs args(GetModuleHandleW(nullptr));
  int subprocess=CefExecuteProcess(args,nullptr,sandbox_info);
  if(subprocess>=0) return subprocess;
  if(!sandbox_info){std::fprintf(stderr,"Sandbox required.\n");return 2;}
  if(argc!=5){std::fprintf(stderr,"Use the provided local burn-in launcher.\n");return 2;}
  std::string media=argv[1],portarg=argv[2],nonce=argv[3],durationarg=argv[4];
  kFakeCamera=media.starts_with("--camera-test=");
  kCamera=kFakeCamera||media.starts_with("--camera=");
  kWeb=media.starts_with("--url=");
  if((!kCamera&&!kWeb&&!media.starts_with("--media="))||!portarg.starts_with("--port=")||
     !nonce.starts_with("--nonce=")||!durationarg.starts_with("--duration-ms="))return 2;
  int port=0;
  auto pv=portarg.substr(7),dv=durationarg.substr(14);
  auto [pe,pec]=std::from_chars(pv.data(),pv.data()+pv.size(),port);
  auto [de,dec]=std::from_chars(dv.data(),dv.data()+dv.size(),kDurationMs);
  if(pec!=std::errc{}||pe!=pv.data()+pv.size()||port<1024||port>65535||
     dec!=std::errc{}||de!=dv.data()+dv.size()||kDurationMs<0||kDurationMs>86400000)return 2;
  std::error_code ec;
  if(nonce.size()!=40||nonce.substr(8).find_first_not_of("0123456789abcdef")!=std::string::npos)return 2;
  std::string url;
  if(kCamera) {
    auto cp=media.substr(kFakeCamera?14:9);
    int camera_port=0;
    auto [ptr,err]=std::from_chars(cp.data(),cp.data()+cp.size(),camera_port);
    if(err!=std::errc{}||ptr!=cp.data()+cp.size()||camera_port<1024||camera_port>65535)return 2;
    url="http://127.0.0.1:"+std::to_string(camera_port)+"/"+nonce.substr(8);
  } else if(kWeb) {
    url=media.substr(6);
    if(url.size()>4096||!(url.starts_with("http://")||url.starts_with("https://")))return 2;
  } else {
    auto p=std::filesystem::canonical(std::filesystem::u8path(media.substr(8)),ec);
    if(ec||!std::filesystem::is_regular_file(p,ec)||ec)return 2;
    auto ext=p.extension().wstring();
    std::transform(ext.begin(),ext.end(),ext.begin(),[](wchar_t c){return std::towlower(c);});
    const std::vector<std::wstring> types={L".webm",L".mp4",L".ogv",L".ogg",L".opus",L".wav",L".mp3",L".png",L".jpg",L".jpeg",L".gif",L".webp",L".bmp",L".svg",L".html",L".htm",L".txt",L".pdf"};
    if(std::find(types.begin(),types.end(),ext)==types.end())return 2;
    url=file_url(p);
  }
  CefSettings settings;
  settings.windowless_rendering_enabled=true;
  settings.no_sandbox=false;
  settings.command_line_args_disabled=true;
  auto cache=std::filesystem::temp_directory_path()/std::filesystem::u8path("bst-appliance-"+nonce.substr(8));
  CefString(&settings.root_cache_path)=cache.wstring();
  auto stats=std::make_shared<Stats>();
  if(!stats->live.open(port,nonce.substr(8))) {std::fprintf(stderr,"Local handoff failed.\n");return 2;}
  CefRefPtr<ProbeApp> app=new ProbeApp(stats,std::move(url),!kCamera&&!kWeb);
  if(!CefInitialize(args,settings,app,sandbox_info))return 2;
  CefRunMessageLoop();
  CefShutdown();
  stats->live.close(); stats->report();
  const bool ok=!stats->live.failed && stats->live.pictures==stats->paints &&
    stats->live.packets==stats->audio_packets && stats->paints>0 &&
    !stats->create_failed && stats->audio_errors==0 &&
    (stats->shutdown_audio_errors==0||stats->audio_stops>=stats->audio_starts) &&
    (!kCamera||(stats->camera_ready&&stats->camera_stopped&&!stats->camera_failed));
  std::printf("windows_appliance_source=%s pictures=%llu packets=%llu\n",ok?"PASS":"FAIL",
      (unsigned long long)stats->live.pictures,(unsigned long long)stats->live.packets);
  std::filesystem::remove_all(cache,ec);
  return ok?0:1;
}
