// Dedicated read-only viewer for Browser Broadcast Appliance and BST V6.4.
// Windows x64, CEF Views (windowed rendering and normal OS audio).
#ifndef WIN32_LEAN_AND_MEAN
#define WIN32_LEAN_AND_MEAN
#endif
#ifndef NOMINMAX
#define NOMINMAX
#endif
#include <windows.h>
#include "include/cef_app.h"
#include "include/cef_client.h"
#include "include/cef_sandbox_win.h"
#include "include/cef_version.h"
#include "include/cef_permission_handler.h"
#include "include/cef_resource_request_handler.h"
#include "include/views/cef_browser_view.h"
#include "include/views/cef_browser_view_delegate.h"
#include "include/views/cef_label_button.h"
#include "include/views/cef_button_delegate.h"
#include "include/views/cef_textfield.h"
#include "include/views/cef_textfield_delegate.h"
#include "include/views/cef_box_layout.h"
#include "include/views/cef_window.h"
#include "include/views/cef_window_delegate.h"
#include "receiver_address.h"
#include <cstdio>
#include <filesystem>
#include <fstream>
#include <memory>
#include <mutex>
#include <utility>

namespace {
enum { JOIN=1, LEAVE=2, FULL=3, EXIT_FULL=4 };
constexpr auto kTitle = "Browser Broadcast Receiver";
struct State {
  std::mutex mutex;
  std::string base, test_url;
  bool full=false, test_passed=false, closing=false;
  std::filesystem::path settings;
  CefRefPtr<CefWindow> window;
  CefRefPtr<CefPanel> bar;
  CefRefPtr<CefTextfield> address;
  CefRefPtr<CefBrowser> browser;
  CefRefPtr<CefLabelButton> join_button;
  std::string origin() { std::lock_guard<std::mutex> lock(mutex); return base; }
  void origin(std::string s) {std::lock_guard<std::mutex> lock(mutex);base=std::move(s);}
  void title(const std::string& status) {
    if(window) window->SetTitle(std::string(kTitle)+" - "+status);
  }
  void fullscreen(bool value) {
    if(!window||!bar||full==value)return;
    full=value;bar->SetVisible(!value);window->SetFullscreen(value);window->Layout();
  }
  void join() {
    if(!browser||!address||closing)return;
    auto url=receiver::normalize(address->GetText().ToString());
    if(!url){title("Enter a private IPv4 address or the displayed viewer URL");address->RequestFocus();return;}
    origin(*url);address->SetText(*url);title("Connecting...");
    if(test_url.empty()&&!settings.empty()){
      std::error_code ec;
      std::filesystem::create_directories(settings.parent_path(),ec);
      if(!ec){std::ofstream out(settings,std::ios::trunc);out<<*url<<"\n";}
    }
    browser->GetMainFrame()->LoadURL(*url);
  }
  void leave() {
    if(!browser||closing)return;
    fullscreen(false);origin("");title("Enter the broadcaster address, then Join");
    browser->GetMainFrame()->LoadURL("about:blank");
    if(address)address->RequestFocus();
  }
};
class Client final : public CefClient,public CefLifeSpanHandler,public CefLoadHandler,
 public CefDisplayHandler,public CefRequestHandler,public CefResourceRequestHandler,
 public CefPermissionHandler,public CefDownloadHandler,public CefContextMenuHandler {
 public:
  explicit Client(std::shared_ptr<State> s):s_(std::move(s)){}
  CefRefPtr<CefLifeSpanHandler> GetLifeSpanHandler() override{return this;}
  CefRefPtr<CefLoadHandler> GetLoadHandler() override{return this;}
  CefRefPtr<CefDisplayHandler> GetDisplayHandler() override{return this;}
  CefRefPtr<CefRequestHandler> GetRequestHandler() override{return this;}
  CefRefPtr<CefPermissionHandler> GetPermissionHandler() override{return this;}
  CefRefPtr<CefDownloadHandler> GetDownloadHandler() override{return this;}
  CefRefPtr<CefContextMenuHandler> GetContextMenuHandler() override{return this;}
  // Intentionally no CefAudioHandler: playback is routed to Windows.
  void OnAfterCreated(CefRefPtr<CefBrowser> browser) override{
    s_->browser=browser;if(s_->join_button)s_->join_button->SetEnabled(true);
  }
  void OnBeforeClose(CefRefPtr<CefBrowser>) override{s_->closing=true;s_->browser=nullptr;}
  bool OnBeforePopup(CefRefPtr<CefBrowser>,CefRefPtr<CefFrame>,int,const CefString&,
    const CefString&,CefLifeSpanHandler::WindowOpenDisposition,bool,const CefPopupFeatures&,CefWindowInfo&,
    CefRefPtr<CefClient>&,CefBrowserSettings&,CefRefPtr<CefDictionaryValue>&,bool*) override{return true;}
  bool OnBeforeBrowse(CefRefPtr<CefBrowser>,CefRefPtr<CefFrame> frame,
      CefRefPtr<CefRequest> request,bool,bool) override{
    auto url=request->GetURL().ToString();auto base=s_->origin();
    return !frame->IsMain() || (url!="about:blank" &&
      (base.empty()||(url!=base&&url!=base+"index.html")));
  }
  CefRefPtr<CefResourceRequestHandler> GetResourceRequestHandler(CefRefPtr<CefBrowser>,
      CefRefPtr<CefFrame>,CefRefPtr<CefRequest>,bool,bool,const CefString&,bool&) override{return this;}
  ReturnValue OnBeforeResourceLoad(CefRefPtr<CefBrowser>,CefRefPtr<CefFrame>,
      CefRefPtr<CefRequest> request,CefRefPtr<CefCallback>) override{
    auto url=request->GetURL().ToString();auto method=request->GetMethod().ToString();
    return (url=="about:blank"&&method=="GET") ||
       receiver::read_only_resource(s_->origin(),url,method)?RV_CONTINUE:RV_CANCEL;
  }
  void OnProtocolExecution(CefRefPtr<CefBrowser>,CefRefPtr<CefFrame>,CefRefPtr<CefRequest>,bool& allow) override{allow=false;}
  bool OnRequestMediaAccessPermission(CefRefPtr<CefBrowser>,CefRefPtr<CefFrame>,
      const CefString&,uint32_t,CefRefPtr<CefMediaAccessCallback> callback) override{
    callback->Cancel();return true;
  }
  bool OnShowPermissionPrompt(CefRefPtr<CefBrowser>,uint64_t,const CefString&,uint32_t,
      CefRefPtr<CefPermissionPromptCallback> callback) override{
    callback->Continue(CEF_PERMISSION_RESULT_DENY);return true;
  }
  bool CanDownload(CefRefPtr<CefBrowser>,const CefString&,const CefString&) override{return false;}
  bool OnBeforeDownload(CefRefPtr<CefBrowser>,CefRefPtr<CefDownloadItem>,const CefString&,
      CefRefPtr<CefBeforeDownloadCallback>) override{return true;}
  void OnBeforeContextMenu(CefRefPtr<CefBrowser>,CefRefPtr<CefFrame>,CefRefPtr<CefContextMenuParams>,
      CefRefPtr<CefMenuModel> model) override{model->Clear();}
  void OnFullscreenModeChange(CefRefPtr<CefBrowser>,bool full) override{s_->fullscreen(full);}
  void OnLoadError(CefRefPtr<CefBrowser>,CefRefPtr<CefFrame> frame,ErrorCode code,
      const CefString&,const CefString& failed) override{
    if(frame->IsMain()&&code!=ERR_ABORTED&&failed.ToString()==s_->origin())
      s_->title("Could not connect - check address and Wi-Fi, then Join");
  }
  void OnLoadEnd(CefRefPtr<CefBrowser>,CefRefPtr<CefFrame> frame,int status) override{
    if(!frame->IsMain())return;
    auto url=frame->GetURL().ToString();
    if(url=="about:blank"){
      if(!s_->test_url.empty()&&s_->origin().empty()&&s_->address){
        s_->address->SetText(s_->test_url);s_->join();return;
      }
      frame->ExecuteJavaScript(R"JS(document.body.style.cssText='margin:0;background:#111b29;color:#e7edf6;display:grid;place-items:center;height:100vh;font:20px system-ui';
      document.body.textContent='Enter the broadcaster address above, then select Join.';)JS",url,0);
      return;
    }
    if(url!=s_->origin())return;
    if(status!=200){s_->title("Could not connect - check address and Wi-Fi, then Join");return;}
    s_->title("Connected");
    if(!s_->test_url.empty()){
      // Test-only observers run against the loopback fixture; no production
      // page modification, injected bridge or native messaging API.
      frame->ExecuteJavaScript(R"JS((()=>{
      let waiting=false, first=null, done=false;
      const timer=setInterval(()=>{
        const art=document.querySelector('#waitingArt'), v=document.querySelector('video');
        if(art&&!art.hidden&&art.offsetWidth&&!waiting){waiting=true;console.log('BST_RECEIVER_LOBBY');}
        if(!v||v.paused||v.muted||v.readyState<2)return;
        if(!v.getVideoPlaybackQuality||v.getVideoPlaybackQuality().totalVideoFrames<1)return;
        if(!MediaSource.isTypeSupported('video/webm; codecs="vp8,opus"'))return;
        if(first===null)first=v.currentTime;
        if(!done&&v.currentTime-first>1.5){done=true;clearInterval(timer);console.log('BST_RECEIVER_PLAY');}
      },200);
      })())JS",url,0);
    }
  }
  bool OnConsoleMessage(CefRefPtr<CefBrowser> browser,cef_log_severity_t,const CefString& message,
      const CefString&,int) override{
    if(s_->test_url.empty()||browser->GetMainFrame()->GetURL().ToString()!=s_->test_url)return false;
    const auto m=message.ToString();
    if(m=="BST_RECEIVER_LOBBY"||m=="BST_RECEIVER_PLAY"){
      std::printf("%s\n",m.c_str());std::fflush(stdout);
      // Exercise native fullscreen transitions before clean shutdown.
      if(m=="BST_RECEIVER_PLAY"&&!s_->test_passed){
        s_->fullscreen(true);s_->fullscreen(false);s_->test_passed=true;
        if(s_->window)s_->window->Close();
      }
      return true;
    }
    return false;
  }
 private:
  std::shared_ptr<State> s_;
  IMPLEMENT_REFCOUNTING(Client);
};
class Controls final : public CefButtonDelegate,public CefTextfieldDelegate{
 public:
  explicit Controls(std::shared_ptr<State> s):s_(std::move(s)){}
  void OnButtonPressed(CefRefPtr<CefButton> b) override{
    switch(b->GetID()){case JOIN:s_->join();break;case LEAVE:s_->leave();break;
    case FULL:s_->fullscreen(!s_->full);break;}
  }
  bool OnKeyEvent(CefRefPtr<CefTextfield>,const CefKeyEvent& e) override{
    if(e.type==KEYEVENT_RAWKEYDOWN&&e.windows_key_code==VK_RETURN){s_->join();return true;}return false;
  }
 private:
  std::shared_ptr<State> s_;
  IMPLEMENT_REFCOUNTING(Controls);
};
class ViewDelegate final : public CefBrowserViewDelegate{
 public:
  cef_runtime_style_t GetBrowserRuntimeStyle() override{return CEF_RUNTIME_STYLE_ALLOY;}
 private:
  IMPLEMENT_REFCOUNTING(ViewDelegate);
};
class WindowDelegate final : public CefWindowDelegate{
 public:
  explicit WindowDelegate(std::shared_ptr<State> s):s_(std::move(s)){}
  cef_runtime_style_t GetWindowRuntimeStyle() override{return CEF_RUNTIME_STYLE_ALLOY;}
  CefSize GetPreferredSize(CefRefPtr<CefView>) override{return CefSize(1050,720);}
  CefSize GetMinimumSize(CefRefPtr<CefView>) override{return CefSize(640,400);}
  void OnWindowCreated(CefRefPtr<CefWindow> window) override{
    s_->window=window;
    CefBoxLayoutSettings vertical;vertical.horizontal=false;
    auto layout=window->SetToBoxLayout(vertical);
    s_->bar=CefPanel::CreatePanel(nullptr);
    CefBoxLayoutSettings horizontal;horizontal.horizontal=true;
    horizontal.inside_border_horizontal_spacing=8;horizontal.inside_border_vertical_spacing=6;
    horizontal.between_child_spacing=8;horizontal.minimum_cross_axis_size=36;
    auto row=s_->bar->SetToBoxLayout(horizontal);
    CefRefPtr<Controls> controls=new Controls(s_);
    s_->address=CefTextfield::CreateTextfield(controls);
    s_->address->SetPlaceholderText("Broadcaster address (e.g. 192.168.2.44:8834)");
    if(!s_->settings.empty()){std::ifstream in(s_->settings);std::string saved;
      if(std::getline(in,saved)){auto url=receiver::normalize(saved);if(url)s_->address->SetText(*url);}}
    s_->bar->AddChildView(s_->address);row->SetFlexForView(s_->address,1);
    auto add=[&](const char* label,int id){
      auto b=CefLabelButton::CreateLabelButton(controls,label);b->SetID(id);s_->bar->AddChildView(b);return b;
    };
    s_->join_button=add("Join",JOIN);s_->join_button->SetEnabled(false);
    add("Disconnect",LEAVE);add("Fullscreen",FULL);
    window->AddChildView(s_->bar);
    CefBrowserSettings settings;
    auto view=CefBrowserView::CreateBrowserView(new Client(s_),"about:blank",settings,nullptr,nullptr,new ViewDelegate());
    if(!view){window->Close();return;}
    window->AddChildView(view);layout->SetFlexForView(view,1);
    view->SetPreferAccelerators(true);
    window->SetAccelerator(FULL,VK_F11,false,false,false,true);
    window->SetAccelerator(EXIT_FULL,VK_ESCAPE,false,false,false,true);
    s_->title("Enter the broadcaster address, then Join");
    window->Show();s_->address->RequestFocus();
  }
  bool CanClose(CefRefPtr<CefWindow>) override{
    return !s_->browser||s_->browser->GetHost()->TryCloseBrowser();
  }
  bool OnAccelerator(CefRefPtr<CefWindow>,int id) override{
    if(id==FULL){s_->fullscreen(!s_->full);return true;}
    if(id==EXIT_FULL&&s_->full){s_->fullscreen(false);return true;}return false;
  }
  void OnWindowDestroyed(CefRefPtr<CefWindow>) override{
    s_->window=nullptr;s_->bar=nullptr;s_->address=nullptr;s_->join_button=nullptr;CefQuitMessageLoop();
  }
 private:
  std::shared_ptr<State> s_;
  IMPLEMENT_REFCOUNTING(WindowDelegate);
};
class App final : public CefApp,public CefBrowserProcessHandler {
 public:
  explicit App(std::shared_ptr<State> s):s_(std::move(s)){}
  CefRefPtr<CefBrowserProcessHandler> GetBrowserProcessHandler() override{return this;}
  void OnBeforeCommandLineProcessing(const CefString& process,CefRefPtr<CefCommandLine> cmd) override{
    if(process.empty())cmd->AppendSwitchWithValue("autoplay-policy","no-user-gesture-required");
  }
  void OnContextInitialized() override{CefWindow::CreateTopLevelWindow(new WindowDelegate(s_));}
 private:
  std::shared_ptr<State> s_;
  IMPLEMENT_REFCOUNTING(App);
};
}
CEF_BOOTSTRAP_EXPORT int RunConsoleMain(int argc,char* argv[],void* sandbox_info,cef_version_info_t*){
  CefMainArgs args(GetModuleHandleW(nullptr));
  auto child=CefExecuteProcess(args,nullptr,sandbox_info);if(child>=0)return child;
  if(!sandbox_info){std::fprintf(stderr,"CEF sandbox required.\n");return 2;}
  auto s=std::make_shared<State>();
  if(argc==2){
    std::string v=argv[1];if(!v.starts_with("--self-test="))return 2;
    auto url=receiver::normalize(v.substr(12));
    if(!url||!url->starts_with("http://127.0.0.1:"))return 2;s->test_url=*url;
  }else if(argc!=1)return 2;
  // Only a last address is persisted. Each run gets its own temporary CEF profile.
  wchar_t local[32768];auto n=GetEnvironmentVariableW(L"LOCALAPPDATA",local,32768);
  if(n>0&&n<32768&&s->test_url.empty())s->settings=std::filesystem::path(local)/L"BrowserBroadcastReceiver"/L"last-address.txt";
  std::error_code ec;
  auto tmp=std::filesystem::temp_directory_path(ec);if(ec)return 2;
  auto cache=tmp/(L"bst-receiver-"+std::to_wstring(GetCurrentProcessId())+L"-"+std::to_wstring(GetTickCount64()));
  CefSettings settings;settings.no_sandbox=false;settings.command_line_args_disabled=true;
  CefString(&settings.root_cache_path)=cache.wstring();
  CefRefPtr<App> app=new App(s);
  if(!CefInitialize(args,settings,app,sandbox_info))return 2;
  CefRunMessageLoop();CefShutdown();
  std::filesystem::remove_all(cache,ec);
  return s->test_url.empty()||s->test_passed?0:1;
}
