// Browser Share Tool browser lab, Phase 1A: raw callback instrumentation.
// Linux x64 / CEF 158. No broadcaster, network listener, or browser recording API.
#include "include/cef_app.h"
#include "include/cef_client.h"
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
#include <filesystem>
#include <memory>
#include <mutex>
#include <string>
#include <unistd.h>
#include <fstream>
#include <vector>
#include "live_pipe.h"

namespace {
constexpr int kWidth = 1280, kHeight = 720, kDurationMs = 18000;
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
struct CaptureSpool {
  std::ofstream pictures, video_index, pcm, audio_index;
  bool active=false, failed=false;
  uint64_t picture_count=0, packet_count=0, pcm_frames=0;
  void open(const std::filesystem::path& dir) {
    std::error_code ec;
    if (!std::filesystem::create_directory(dir,ec) || ec) {
      failed=true; return;
    }
    std::filesystem::permissions(dir,std::filesystem::perms::owner_all,
        std::filesystem::perm_options::replace,ec);
    if (ec) { failed=true; return; }
    pictures.open(dir/"frames.bgra", std::ios::binary);
    video_index.open(dir/"video.csv");
    pcm.open(dir/"pcm.f32",std::ios::binary);
    audio_index.open(dir/"audio.csv");
    active=bool(pictures)&&bool(video_index)&&bool(pcm)&&bool(audio_index);
    failed=!active;
    video_index<<"receipt_us,width,height\n";
    audio_index<<"receipt_us,pts_ms,frames,rate,channels,stream\n";
  }
  void paint(int64_t us,const void* data,int w,int h) {
    if (!active||failed) return;
    // At most 640 full 720p BGRA frames, ~2.36 GB (short lab only).
    if (w!=kWidth || h!=kHeight || picture_count>=640) { failed=true; return; }
    pictures.write(static_cast<const char*>(data),size_t(w)*h*4);
    video_index<<us<<','<<w<<','<<h<<'\n';
    ++picture_count;
    if (!pictures||!video_index) failed=true;
  }
  void audio(int64_t us,int64_t pts,const float** data,int frames,int rate,int ch,uint64_t stream) {
    if (!active||failed) return;
    // No silent replacement for an unexpected gap, invalid sample, or format.
    if (ch!=2||rate<8000||rate>96000||frames<=0||frames>8192||
        packet_count>=2000||pcm_frames+frames>2000000||!data[0]||!data[1]) {failed=true;return;}
    std::vector<float> interleaved(size_t(frames)*2);
    for (int i=0;i<frames;++i) for(int c=0;c<2;++c) {
      if (!std::isfinite(data[c][i])) {failed=true;return;}
      interleaved[size_t(i)*2+c]=data[c][i];
    }
    pcm.write(reinterpret_cast<const char*>(interleaved.data()),interleaved.size()*sizeof(float));
    audio_index<<us<<','<<pts<<','<<frames<<','<<rate<<','<<ch<<','<<stream<<'\n';
    ++packet_count; pcm_frames+=frames;
    if (!pcm||!audio_index) failed=true;
  }
  void close() {
    if (!active) return;
    pictures.close(); video_index.close(); pcm.close(); audio_index.close();
    if (!pictures||!video_index||!pcm||!audio_index) failed=true;
  }
};

struct Stats {
  std::mutex mutex;
  CaptureSpool capture;
  LivePipe live;
  Clock::time_point start = Clock::now(), last_paint{};
  uint64_t paints=0, changed=0, last_hash=0, audio_packets=0, audio_frames=0;
  uint64_t audio_starts=0, audio_stops=0, audio_errors=0, pts_reversals=0;
  int width=0, height=0, sample_rate=0, channels=0, load_errors=0, local_media_aborts=0;
  bool media_play_resolved=false, media_ended=false, media_failed=false;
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

class ProbeClient final : public CefClient, public CefRenderHandler,
    public CefAudioHandler, public CefLifeSpanHandler, public CefLoadHandler,
    public CefDisplayHandler {
 public:
  explicit ProbeClient(std::shared_ptr<Stats> stats, bool media, std::string source_url)
      : stats_(std::move(stats)), media_(media), source_url_(std::move(source_url)) {}
  CefRefPtr<CefRenderHandler> GetRenderHandler() override { return this; }
  CefRefPtr<CefAudioHandler> GetAudioHandler() override { return this; }
  CefRefPtr<CefLifeSpanHandler> GetLifeSpanHandler() override { return this; }
  CefRefPtr<CefLoadHandler> GetLoadHandler() override { return this; }
  CefRefPtr<CefDisplayHandler> GetDisplayHandler() override { return this; }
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
    s.capture.paint(std::chrono::duration_cast<std::chrono::microseconds>(now-s.start).count(),buffer,w,h);
    s.live.paint(std::chrono::duration_cast<std::chrono::microseconds>(now-s.start).count(),buffer,w,h);
  }
  // Return true only in the explicitly requested local probe process.
  // CEF captures PCM and mutes its normal audio output.
  bool GetAudioParameters(CefRefPtr<CefBrowser>, CefAudioParameters& p) override {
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
    s.capture.audio(std::chrono::duration_cast<std::chrono::microseconds>(now-s.start).count(),
        pts,data,frames,s.sample_rate,s.channels,s.audio_starts);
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
    std::lock_guard<std::mutex> l(stats_->mutex); ++stats_->audio_errors;
  }
  void OnAfterCreated(CefRefPtr<CefBrowser> browser) override {
    if (!CefPostDelayedTask(TID_UI,new CloseTask(browser),kDurationMs))
      browser->GetHost()->CloseBrowser(true);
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
  void OnContextInitialized() override {
    CefWindowInfo window;
    window.SetAsWindowless(0);
    CefBrowserSettings settings;
    settings.windowless_frame_rate=30;
    if (!media_) url_="data:text/html;base64,"+CefBase64Encode(kFixture,sizeof(kFixture)-1).ToString();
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

// Encode a local Linux path for a file URL without accepting arbitrary URLs.
std::string file_url(const std::filesystem::path& p) {
  const char* hex="0123456789ABCDEF";
  std::string url="file://";
  for (unsigned char c: p.string()) {
    if ((c>='A'&&c<='Z')||(c>='a'&&c<='z')||(c>='0'&&c<='9')||
        c=='/'||c=='-'||c=='_'||c=='.'||c=='~') url+=char(c);
    else { url+='%'; url+=hex[c>>4]; url+=hex[c&15]; }
  }
  return url;
}
} // namespace

NO_STACK_PROTECTOR
int main(int argc,char* argv[]) {
  CefMainArgs args(argc,argv);
  int subprocess=CefExecuteProcess(args,nullptr,nullptr);
  if (subprocess>=0) return subprocess;
  if (geteuid()==0) {
    std::fprintf(stderr,"Run as a regular user with the Chromium sandbox enabled.\n");
    return 2;
  }
  bool media=false;
  std::string url;
  std::filesystem::path capture_dir;
  int live_fd=-1;
  if ((argc==2||argc==3) && std::string(argv[1]).starts_with("--media=")) {
    std::error_code ec;
    auto p=std::filesystem::canonical(std::string(argv[1]).substr(8),ec);
    if (ec || p.extension()!=".webm" || !std::filesystem::is_regular_file(p,ec) || ec) {
      std::fprintf(stderr,"Select an existing local .webm file you are authorized to play.\n");
      return 2;
    }
    url=file_url(p); media=true;
    if (argc==3) {
      if (std::string(argv[2]).starts_with("--live-fd=")) {
        auto value=std::string(argv[2]).substr(10);
        auto [end,ec]=std::from_chars(value.data(),value.data()+value.size(),live_fd);
        if(ec!=std::errc{}||end!=value.data()+value.size()||live_fd<3) return 2;
      } else {
      if (!std::string(argv[2]).starts_with("--capture=") ||
          std::string(argv[2]).size()<=10) {
        std::fprintf(stderr,"Supply a new private directory with --capture.\n"); return 2;
      }
      capture_dir=std::string(argv[2]).substr(10);
      }
    }
  } else if (argc!=1) {
    std::fprintf(stderr,"Usage: bst_cef_probe [--media=/absolute/local.webm [--capture=/new/private-dir|--live-fd=N]]\n");
    return 2;
  }
  CefSettings settings;
  settings.windowless_rendering_enabled=true;
  settings.no_sandbox=false;
  settings.command_line_args_disabled=true;
  auto stats=std::make_shared<Stats>();
  if (!capture_dir.empty()) {
    stats->capture.open(capture_dir);
    if (stats->capture.failed) {
      std::fprintf(stderr,"Could not create private capture directory.\n"); return 2;
    }
  }
  if (live_fd>=0 && !stats->live.open(live_fd)) {
    std::fprintf(stderr,"Invalid live handoff pipe.\n"); return 2;
  }
  CefRefPtr<ProbeApp> app=new ProbeApp(stats,std::move(url),media);
  if (!CefInitialize(args,settings,app,nullptr)) {
    std::fprintf(stderr,"CEF initialization did not complete.\n");
    return 2;
  }
  CefRunMessageLoop();
  CefShutdown();
  stats->capture.close();
  stats->live.close();
  stats->report();
  const bool capture_ok=capture_dir.empty() || (!stats->capture.failed &&
    stats->capture.picture_count==stats->paints && stats->capture.packet_count==stats->audio_packets &&
    stats->capture.picture_count>1 && stats->capture.packet_count>0);
  if (!capture_dir.empty())
    std::printf("capture_gate=%s raw_pictures=%llu pcm_packets=%llu\n",
      capture_ok?"PASS":"FAIL",(unsigned long long)stats->capture.picture_count,
      (unsigned long long)stats->capture.packet_count);
  const bool live_ok=live_fd<0 || (!stats->live.failed && stats->live.pictures==stats->paints &&
      stats->live.packets==stats->audio_packets && stats->live.pictures>1 && stats->live.packets>0);
  if (live_fd>=0) std::printf("live_handoff_gate=%s peak_queue_bytes=%zu pictures=%llu packets=%llu\n",
      live_ok?"PASS":"FAIL",stats->live.peak_bytes,(unsigned long long)stats->live.pictures,(unsigned long long)stats->live.packets);
  const bool visual_ok=stats->loaded && !stats->create_failed && !stats->load_errors &&
    stats->paints>1 && stats->changed>0 && stats->width==kWidth && stats->height==kHeight;
  // A direct-media navigation abort alone is not a pass: we require
  // playback resolution, natural completion, audible PCM, intact timestamps,
  // and all other visual/load checks. This is a short fixture gate only.
  const bool audio_ok=!media || (stats->local_media_aborts<=1 &&
    stats->media_play_resolved && stats->media_ended && !stats->media_failed &&
    stats->audio_packets>0 && stats->audio_starts>0 && stats->audio_stops>0 &&
    stats->audio_frames>=static_cast<uint64_t>(stats->sample_rate) &&
    stats->sample_rate>0 && stats->channels>0 && stats->peak>0.0 &&
    stats->audio_errors==0 && stats->pts_reversals==0);
  std::printf("callback_gate=%s (not an A/V sync or encoding test)\n",
      visual_ok && audio_ok && capture_ok && live_ok ? "PASS":"FAIL");
  return visual_ok && audio_ok && capture_ok && live_ok ? 0:1;
}
