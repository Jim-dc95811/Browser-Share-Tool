#include "receiver_address.h"
#ifdef NDEBUG
#undef NDEBUG
#endif
#include <cassert>
#include <iostream>
int main(){
  using receiver::normalize;using receiver::read_only_resource;
  assert(normalize("192.168.2.44")=="http://192.168.2.44:8834/");
  assert(normalize(" http://192.168.2.44:8824/ \n")=="http://192.168.2.44:8824/");
  assert(normalize("10.1.2.3:65535"));assert(normalize("172.31.4.9:8834"));assert(normalize("127.0.0.1:50000"));
  for(auto x:{"","https://192.168.2.44:8834/","8.8.8.8","172.32.0.1","127.0.0.2","localhost","192.168.2.44:0","192.168.2.44:65536","192.168.02.44","192.168.2.44/extra","192.168.2.44:8824/?x=1","192.168.2.44@10.0.0.1","192.168.2.44.evil.test","192.168.2.44:8824\\@8.8.8.8","0xc0a8022c","3232236076","192.168.2.999","192.168.2.44//","192.168.2.44:-2","file:///C:/"}) assert(!normalize(x));
  std::string b="http://192.168.2.44:8834/";
  for(auto path:{"","index.html","filing-lady.webp","api/live?viewer=abc","api/init?sid=1","api/read?sid=1&offset=8","api/presentation"})assert(read_only_resource(b,b+path,"GET"));
  for(auto path:{"camera","recorder.html","api/start","api/chunk","api/finish","api/info","../api/live","api/live/../start","api/%6cive","index.html?q=x"})assert(!read_only_resource(b,b+path,"GET"));
  assert(!read_only_resource(b,b,"POST"));assert(!read_only_resource(b,"http://192.168.2.45:8834/api/live","GET"));
  assert(read_only_resource(b,"blob:"+b+"uuid","GET"));assert(!read_only_resource(b,"blob:http://8.8.8.8/uuid","GET"));
  std::cout<<"Receiver address and read-only endpoint tests passed\n";
}
