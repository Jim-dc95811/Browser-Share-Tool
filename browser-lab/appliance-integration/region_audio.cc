// Windows WASAPI audio tap for the explicitly selected region source.
// No network listener or files; binary timestamped stereo float PCM on
// stdout. The parent PID lifetime bounds physical endpoint access.
#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>
#include <mmreg.h>
#include <mmdeviceapi.h>
#include <audioclient.h>
#include <wrl/client.h>
#include <io.h>
#include <fcntl.h>
#include <cstdio>
#include <cstdlib>
#include <cstdint>
#include <cstring>
#include <cmath>
#include <vector>
#include <algorithm>

using Microsoft::WRL::ComPtr;
constexpr UINT32 rate=44100;
#pragma pack(push,1)
struct Packet { uint64_t timestamp_us; uint32_t frames; uint32_t kind; };
#pragma pack(pop)
static_assert(sizeof(Packet)==16,"audio packet layout");
static uint64_t now_us(){
  LARGE_INTEGER c{},f{};
  QueryPerformanceCounter(&c); QueryPerformanceFrequency(&f);
  return static_cast<uint64_t>(c.QuadPart/f.QuadPart)*1000000ULL
      +static_cast<uint64_t>(c.QuadPart%f.QuadPart)*1000000ULL/f.QuadPart;
}
static bool write_packet(uint64_t stamp,UINT32 frames,UINT32 kind,const float* data){
  Packet p{stamp,frames,kind};
  return fwrite(&p,1,sizeof(p),stdout)==sizeof(p)
      && (!frames || fwrite(data,sizeof(float),size_t(frames)*2,stdout)==size_t(frames)*2)
      && fflush(stdout)==0;
}
static bool check(HRESULT hr,const char* where){
  if(SUCCEEDED(hr))return true;
  fprintf(stderr,"WASAPI %s failed: 0x%08lX\n",where,static_cast<unsigned long>(hr));fflush(stderr);
  return false;
}
struct Parent {
  HANDLE h{};
  explicit Parent(DWORD pid):h(OpenProcess(SYNCHRONIZE,FALSE,pid)){}
  ~Parent(){if(h)CloseHandle(h);}
  bool alive()const{return h&&WaitForSingleObject(h,0)==WAIT_TIMEOUT;}
};
struct Com {
  HRESULT hr{CoInitializeEx(nullptr,COINIT_MULTITHREADED)};
  ~Com(){if(SUCCEEDED(hr))CoUninitialize();}
};

#ifndef REGION_AUDIO_TEST_FIXTURE
static int capture(bool system, const Parent& parent){
  Com com;
  if(!check(com.hr,"COM initialization"))return 3;
  ComPtr<IMMDeviceEnumerator> enumerator;
  if(!check(CoCreateInstance(__uuidof(MMDeviceEnumerator),nullptr,CLSCTX_ALL,
      IID_PPV_ARGS(enumerator.GetAddressOf())),"endpoint enumerator"))return 3;
  ComPtr<IMMDevice> device;
  HRESULT hr=enumerator->GetDefaultAudioEndpoint(system?eRender:eCapture,eConsole,device.GetAddressOf());
  if(!check(hr, system?"default output":"default microphone"))return hr==HRESULT_FROM_WIN32(ERROR_NOT_FOUND)?4:3;
  ComPtr<IAudioClient> audio;
  if(!check(device->Activate(__uuidof(IAudioClient),CLSCTX_ALL,nullptr,
      reinterpret_cast<void**>(audio.GetAddressOf())),"audio client"))return 3;
  WAVEFORMATEXTENSIBLE fmt{};
  fmt.Format.wFormatTag=WAVE_FORMAT_EXTENSIBLE;
  fmt.Format.nChannels=2;fmt.Format.nSamplesPerSec=rate;
  fmt.Format.wBitsPerSample=32;fmt.Format.nBlockAlign=8;
  fmt.Format.nAvgBytesPerSec=rate*8;fmt.Format.cbSize=22;
  fmt.Samples.wValidBitsPerSample=32;fmt.dwChannelMask=3;
  fmt.SubFormat=GUID{0x00000003,0x0000,0x0010,{0x80,0x00,0x00,0xaa,0x00,0x38,0x9b,0x71}}; // IEEE float
  DWORD flags=AUDCLNT_STREAMFLAGS_AUTOCONVERTPCM|AUDCLNT_STREAMFLAGS_SRC_DEFAULT_QUALITY;
  if(system)flags|=AUDCLNT_STREAMFLAGS_LOOPBACK;
  if(!check(audio->Initialize(AUDCLNT_SHAREMODE_SHARED,flags,1000000,0,&fmt.Format,nullptr),
      "shared stereo float 44.1kHz"))return 3;
  ComPtr<IAudioCaptureClient> tap;
  if(!check(audio->GetService(IID_PPV_ARGS(tap.GetAddressOf())),"capture client"))return 3;
  if(!check(audio->Start(),"start capture"))return 3;
  if(!write_packet(now_us(),0,1,nullptr)){audio->Stop();return 0;}
  std::vector<float> samples;
  while(parent.alive()){
    UINT32 next=0;
    if(!check(tap->GetNextPacketSize(&next),"next capture packet")){audio->Stop();return 3;}
    while(next && parent.alive()){
      BYTE* data=nullptr;UINT32 frames=0;DWORD flags=0;UINT64 dev=0,qpc=0;
      if(!check(tap->GetBuffer(&data,&frames,&flags,&dev,&qpc),"capture buffer")){audio->Stop();return 3;}
      if(frames>44100){tap->ReleaseBuffer(frames);audio->Stop();return 3;}
      samples.resize(size_t(frames)*2);
      if(flags&AUDCLNT_BUFFERFLAGS_SILENT)std::fill(samples.begin(),samples.end(),0.0f);
      else if(frames&&data)memcpy(samples.data(),data,size_t(frames)*8);
      else std::fill(samples.begin(),samples.end(),0.0f);
      uint64_t stamp=qpc/10; // WASAPI QPC is in 100 ns units, at first sample.
      if((flags&AUDCLNT_BUFFERFLAGS_TIMESTAMP_ERROR)||!stamp){
        uint64_t now=now_us(),duration=uint64_t(frames)*1000000/rate;
        stamp=now>duration?now-duration:0;
      }
      if(!check(tap->ReleaseBuffer(frames),"release capture buffer")){audio->Stop();return 3;}
      // Never retain an acquired device buffer across a potentially blocking pipe write.
      if(frames&&!write_packet(stamp,frames,2,samples.data())){audio->Stop();return 0;}
      if(!check(tap->GetNextPacketSize(&next),"next capture packet")){audio->Stop();return 3;}
    }
    if(WaitForSingleObject(parent.h,4)!=WAIT_TIMEOUT)break;
  }
  audio->Stop();return 0;
}
#else
// CI-only fixture executable, not shipped. A pair of quiet, non-musical
// measurement tones exercise independent sources and timestamped mixing.
static int capture(bool system,const Parent& parent){
  constexpr UINT32 n=882;float data[n*2];
  uint64_t start=now_us(),cursor=0;
  if(!write_packet(start,0,1,nullptr))return 0;
  while(parent.alive()){
    uint64_t stamp=start+cursor*1000000/rate;
    uint64_t target=stamp+20000;
    while(parent.alive()&&now_us()<target)Sleep(2);
    for(UINT32 k=0;k<n;k++){
      uint64_t sample_time=start+(cursor+k)*1000000/rate;
      float v=(sample_time%2000000<1000000)?0.10f*std::sin(6.283185307179586*(system?440.0:660.0)*double(cursor+k)/rate):0.0f;
      data[2*k]=v;data[2*k+1]=v;
    }
    if(!write_packet(stamp,n,2,data))return 0;
    cursor+=n;
  }
  return 0;
}
#endif

int main(int argc,char** argv){
  if(argc!=3||(strcmp(argv[1],"system")&&strcmp(argv[1],"mic")))return 2;
  char* end=nullptr;unsigned long pid=strtoul(argv[2],&end,10);
  if(!pid||!end||*end)return 2;
  Parent parent(static_cast<DWORD>(pid));
  if(!parent.alive())return 2;
  _setmode(_fileno(stdout),_O_BINARY);
  setvbuf(stdout,nullptr,_IONBF,0);
  return capture(strcmp(argv[1],"system")==0,parent);
}
