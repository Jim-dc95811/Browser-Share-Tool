// Bounded callback handoff for the local CEF live encoding experiment.
#pragma once
#include <atomic>
#include <cerrno>
#include <condition_variable>
#include <cstring>
#include <deque>
#include <thread>
#include <winsock2.h>
#include <ws2tcpip.h>
struct LivePipe {
  struct Header { int64_t us,pts; uint32_t n,rate,ch,kind; };
  static_assert(sizeof(Header)==32);
  struct Record { Header header; std::vector<char> bytes; };
  SOCKET fd=INVALID_SOCKET;
  bool winsock=false;
  std::mutex mutex;
  std::condition_variable cv;
  std::deque<Record> queue;
  std::thread worker;
  std::atomic<bool> failed{false};
  bool closing=false;
  size_t pending_bytes=0, peak_bytes=0;
  uint64_t pictures=0, packets=0;
  static constexpr size_t kMaxBytes=12*1280*720*4;
  bool open(int port,const std::string& nonce) {
    if(nonce.size()!=32 || nonce.find_first_not_of("0123456789abcdef")!=std::string::npos)return false;
    WSADATA data{};
    if(WSAStartup(MAKEWORD(2,2),&data)!=0)return false;
    winsock=true;
    fd=socket(AF_INET,SOCK_STREAM,IPPROTO_TCP);
    if(fd==INVALID_SOCKET)return false;
    sockaddr_in addr{}; addr.sin_family=AF_INET; addr.sin_port=htons(static_cast<u_short>(port));
    addr.sin_addr.s_addr=htonl(INADDR_LOOPBACK);
    if(connect(fd,reinterpret_cast<sockaddr*>(&addr),sizeof(addr))==SOCKET_ERROR)return false;
    u_long nonblocking=1;
    if(ioctlsocket(fd,FIONBIO,&nonblocking)!=0||!send(nonce.data(),nonce.size()))return false;
    worker=std::thread([this]{
      for (;;) {
        Record r;
        {
          std::unique_lock<std::mutex> l(mutex);
          cv.wait(l,[&]{return closing||failed||!queue.empty();});
          if (failed || (closing&&queue.empty())) break;
          r=std::move(queue.front()); queue.pop_front();
        }
        if (!send(&r.header,sizeof(r.header)) ||
            (!r.bytes.empty()&&!send(r.bytes.data(),r.bytes.size()))) {
          failed=true; break;
        }
        std::lock_guard<std::mutex> l(mutex);
        pending_bytes-=r.bytes.size()+sizeof(Header);
      }
      shutdown(fd,SD_SEND); closesocket(fd);
    });
    return true;
  }
  bool send(const void* data,size_t n) {
    auto* p=static_cast<const char*>(data);
    auto deadline=std::chrono::steady_clock::now()+std::chrono::seconds(3);
    while(n){
      if(std::chrono::steady_clock::now()>=deadline)return false;
      int written=::send(fd,p,static_cast<int>(std::min(n,size_t(65536))),0);
      if(written>0){p+=written;n-=written;continue;}
      if(written==SOCKET_ERROR&&WSAGetLastError()==WSAEWOULDBLOCK){
        fd_set writable;FD_ZERO(&writable);FD_SET(fd,&writable);
        timeval t{0,100000};
        if(select(0,nullptr,&writable,nullptr,&t)==SOCKET_ERROR)return false;
        continue;
      }
      return false;
    }
    return true;
  }
  void push(Header h,const void* p,size_t n) {
    if(fd==INVALID_SOCKET||failed) return;
    std::lock_guard<std::mutex> l(mutex);
    if(closing||pending_bytes+n+sizeof(Header)>kMaxBytes||queue.size()>=256) {
      failed=true;cv.notify_all();return;
    }
    Record r{h,{}};
    if(n) {
      r.bytes.resize(n);
      std::memcpy(r.bytes.data(),p,n);
    }
    pending_bytes+=n+sizeof(Header);
    peak_bytes=std::max(peak_bytes,pending_bytes);
    queue.push_back(std::move(r));cv.notify_one();
  }
  void paint(int64_t us,const void* p,int w,int h) {
    if(fd==INVALID_SOCKET) return;
    if(w!=1280||h!=720){failed=true;return;}
    push({us,0,uint32_t(w),uint32_t(h),0,0},p,size_t(w)*h*4);
    ++pictures;
  }
  void audio(int64_t us,int64_t pts,const float** data,int n,int rate,int ch,uint64_t stream) {
    if(fd==INVALID_SOCKET) return;
    if(rate!=44100||ch!=2||n<=0||n>8192||stream<1||!data[0]||!data[1]) {
      failed=true;return;
    }
    std::vector<float> samples(size_t(n)*2);
    for(int i=0;i<n;++i) for(int c=0;c<2;++c) {
      if(!std::isfinite(data[c][i])){failed=true;return;}
      samples[size_t(i)*2+c]=data[c][i];
    }
    push({us,pts,uint32_t(n),uint32_t(rate),2,1},samples.data(),samples.size()*sizeof(float));
    ++packets;
  }
  void audio_start(int64_t us, int rate, int ch) {
    if(fd!=INVALID_SOCKET)push({us,0,0,uint32_t(rate),uint32_t(ch),2},nullptr,0);
  }
  // The same authenticated loopback handoff carries fixed-size, local UI input.
  struct Command { int32_t type, a, b, c, d, e; };
  static_assert(sizeof(Command)==24);
  std::vector<char> commands;
  bool poll(std::vector<Command>& out) {
    char bytes[4096];
    for(int pass=0;pass<8;++pass){
      int n=recv(fd,bytes,sizeof(bytes),0);
      if(n==0)return false;
      if(n==SOCKET_ERROR) {
        if(WSAGetLastError()==WSAEWOULDBLOCK)break;
        return false;
      }
      commands.insert(commands.end(),bytes,bytes+n);
      if(commands.size()>65536)return false;
    }
    size_t used=0;
    while(commands.size()-used>=sizeof(Command)){
      Command cmd;std::memcpy(&cmd,commands.data()+used,sizeof(cmd));
      out.push_back(cmd);used+=sizeof(cmd);
    }
    commands.erase(commands.begin(),commands.begin()+used);
    return !failed;
  }
  void stop(int64_t us) {
    if(fd!=INVALID_SOCKET) push({us,0,0,0,0,1},nullptr,0);
  }
  void close() {
    if(!worker.joinable()) return;
    {std::lock_guard<std::mutex> l(mutex);closing=true;}
    cv.notify_all();worker.join();fd=INVALID_SOCKET;
  }
  ~LivePipe(){if(worker.joinable())close();else if(fd!=INVALID_SOCKET)closesocket(fd);if(winsock)WSACleanup();}
};

