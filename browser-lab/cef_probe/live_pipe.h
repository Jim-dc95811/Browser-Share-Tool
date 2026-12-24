// Bounded callback handoff for the local CEF live encoding experiment.
#pragma once
#include <atomic>
#include <cerrno>
#include <condition_variable>
#include <cstring>
#include <deque>
#include <fcntl.h>
#include <poll.h>
#include <signal.h>
#include <sys/stat.h>
#include <thread>
#include <unistd.h>
struct LivePipe {
  struct Header { int64_t us,pts; uint32_t n,rate,ch,kind; };
  static_assert(sizeof(Header)==32);
  struct Record { Header header; std::vector<char> bytes; };
  int fd=-1;
  std::mutex mutex;
  std::condition_variable cv;
  std::deque<Record> queue;
  std::thread worker;
  std::atomic<bool> failed{false};
  bool closing=false;
  size_t pending_bytes=0, peak_bytes=0;
  uint64_t pictures=0, packets=0;
  static constexpr size_t kMaxBytes=12*1280*720*4;
  bool open(int pipe_fd) {
    struct stat st{};
    if (pipe_fd<3 || fstat(pipe_fd,&st)!=0 || !S_ISFIFO(st.st_mode)) return false;
    int flags=fcntl(pipe_fd,F_GETFL);
    if (flags<0 || (flags&O_ACCMODE)!=O_WRONLY ||
        fcntl(pipe_fd,F_SETFD,FD_CLOEXEC)<0 ||
        fcntl(pipe_fd,F_SETFL,flags|O_NONBLOCK)<0) return false;
    fd=pipe_fd;
    worker=std::thread([this]{
      sigset_t sig; sigemptyset(&sig); sigaddset(&sig,SIGPIPE);
      pthread_sigmask(SIG_BLOCK,&sig,nullptr);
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
      ::close(fd);
    });
    return true;
  }
  bool send(const void* data,size_t n) {
    auto* p=static_cast<const char*>(data);
    auto deadline=std::chrono::steady_clock::now()+std::chrono::seconds(3);
    while(n) {
      if (std::chrono::steady_clock::now()>=deadline) return false;
      ssize_t written=::write(fd,p,n);
      if (written>0) {p+=written;n-=written;continue;}
      if (written<0&&errno==EINTR) continue;
      if (written<0&&(errno==EAGAIN||errno==EWOULDBLOCK)) {
        pollfd poll_fd{fd,POLLOUT,0};
        int rc=poll(&poll_fd,1,100);
        if (rc<0 && errno==EINTR) continue;
        if (rc<0 || (poll_fd.revents&(POLLERR|POLLHUP|POLLNVAL))) return false;
        continue;
      }
      return false;
    }
    return true;
  }
  void push(Header h,const void* p,size_t n) {
    if(fd<0||failed) return;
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
    if(fd<0) return;
    if(w!=1280||h!=720){failed=true;return;}
    push({us,0,uint32_t(w),uint32_t(h),0,0},p,size_t(w)*h*4);
    ++pictures;
  }
  void audio(int64_t us,int64_t pts,const float** data,int n,int rate,int ch,uint64_t stream) {
    if(fd<0) return;
    if(rate!=44100||ch!=2||n<=0||n>8192||stream!=1||!data[0]||!data[1]) {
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
  void stop(int64_t us) {
    if(fd>=0) push({us,0,0,0,0,1},nullptr,0);
  }
  void close() {
    if(!worker.joinable()) return;
    {std::lock_guard<std::mutex> l(mutex);closing=true;}
    cv.notify_all();worker.join();
  }
  ~LivePipe(){close();}
};
