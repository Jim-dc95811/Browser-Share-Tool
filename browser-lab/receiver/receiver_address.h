#pragma once
#include <array>
#include <charconv>
#include <string>
#include <string_view>
#include <optional>

namespace receiver {
inline std::optional<unsigned> decimal(std::string_view value, unsigned limit) {
  if (value.empty() || value.size() > 5 || (value.size() > 1 && value.front() == '0')) return {};
  unsigned n=0; auto result=std::from_chars(value.data(),value.data()+value.size(),n);
  if(result.ec!=std::errc{} || result.ptr!=value.data()+value.size() || n>limit) return {};
  return n;
}
// Accept the printed LAN viewer URL or a canonical private IPv4 address. No DNS,
// paths, credentials, unusual address spellings, or Internet navigation.
inline std::optional<std::string> normalize(std::string_view value) {
  while(!value.empty() && (value.front()==' '||value.front()=='\t'||value.front()=='\r'||value.front()=='\n')) value.remove_prefix(1);
  while(!value.empty() && (value.back()==' '||value.back()=='\t'||value.back()=='\r'||value.back()=='\n')) value.remove_suffix(1);
  if(value.size()>64)return {};
  if(value.starts_with("http://"))value.remove_prefix(7);
  if(value.ends_with('/'))value.remove_suffix(1);
  auto colon=value.find(':');
  auto host=value.substr(0,colon);
  auto port=colon==std::string_view::npos?std::optional<unsigned>(8834):decimal(value.substr(colon+1),65535);
  if(!port||!*port)return {};
  std::array<unsigned,4> octets{};
  auto rest=host;
  for(size_t i=0;i<4;++i){
    auto dot=rest.find('.');
    if((i<3)!=(dot!=std::string_view::npos))return {};
    auto part=decimal(rest.substr(0,dot),255);if(!part)return {};
    octets[i]=*part;
    if(i<3)rest.remove_prefix(dot+1);
  }
  bool allowed=octets[0]==10||(octets[0]==172&&octets[1]>=16&&octets[1]<=31)||
    (octets[0]==192&&octets[1]==168)||(octets[0]==127&&octets[1]==0&&octets[2]==0&&octets[3]==1);
  if(!allowed)return {};
  return "http://"+std::string(host)+(*port==80?"":":"+std::to_string(*port))+"/";
}
inline bool read_only_resource(std::string_view base,std::string_view url,std::string_view method) {
  if(method!="GET"||base.empty())return false;
  // MSE blob and inline images do not make LAN requests. Scope blobs to the
  // chosen origin; reject other network origins and publisher/control routes.
  if(url.starts_with("blob:")&&url.substr(5).starts_with(base))return true;
  if(url.starts_with("data:image/"))return true;
  if(!url.starts_with(base))return false;
  auto target=url.substr(base.size());
  auto q=target.find('?');auto path=target.substr(0,q);
  if(path.empty()||path=="index.html"||path=="filing-lady.webp"||path=="favicon.ico")return q==std::string_view::npos;
  return path=="api/live"||path=="api/init"||path=="api/read"||path=="api/presentation";
}
}
