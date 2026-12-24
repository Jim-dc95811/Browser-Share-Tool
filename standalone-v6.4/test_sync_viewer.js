// Offline deterministic test of the actual viewer synchronization functions.
// Node is developer-only; no browser, network or actual audio clock is simulated.
"use strict";
const assert=require("node:assert/strict"),fs=require("node:fs"),vm=require("node:vm");
const code=fs.readFileSync(__dirname+"/viewer.html","utf8").match(/<script>([\s\S]*?)<\/script>/)[1].replace(/restart\(\);\s*$/,"");
function client(clockSkew=0){
 let now=0;
 const el=new Map();
 const v={currentTime:0,readyState:2,paused:true,muted:false,playbackRate:1,seeking:false,controls:false,
 buffered:{length:1,start:()=>0,end:()=>10000},addEventListener(){},pause(){this.paused=true;},play(){this.paused=false;return Promise.resolve();}};
 const get=id=>{if(id==="v")return v;if(!el.has(id))el.set(id,{value:"10",textContent:"",hidden:false,style:{},setAttribute(){},classList:{toggle(){}}});return el.get(id);};
 const env=vm.createContext({document:{getElementById:get},performance:{now:()=>now*1000},
 crypto:{getRandomValues(a){return a.fill(1);}},setInterval(){},setTimeout,clearTimeout,console,DOMException});
 vm.runInContext(code,env);
 vm.runInContext('clockOffset=100;current={mode:"synchronized",started:false,wantPlay:true,finalized:false};',env);
 function sample(t,position,running=true,startAt=100,limit=10000){
  now=t;env.sync={position,running,startAt,serverTime:t+100,limit,revision:1};
  vm.runInContext("current.sync=sync;syncPlayback(current);",env);
 }
 return {v,get,sample,tick(dt){if(!v.paused)v.currentTime+=dt*v.playbackRate*(1+clockSkew);},setNow(t){now=t;},run(s){return vm.runInContext(s,env);}};
}
(async()=>{
 const a=client(.001),b=client(-.001);
 a.sample(0,5,false,102);b.sample(0,5,false,102);
 assert(a.v.paused&&b.v.paused,"scheduled start holds both players");
 assert.equal(a.v.currentTime,5);assert.equal(b.v.currentTime,5);
 a.sample(2,5,true,102);b.sample(2,5,true,102);await new Promise(setImmediate);
 assert(!a.v.paused&&!b.v.paused,"both clients play at scheduled time");
 // Introduce a large late receiver error. The same shared reference forces seek.
 b.v.currentTime-=1.25;b.sample(2,5,true,102);
 assert.equal(b.v.currentTime,5);
 // Smaller drift should correct smoothly using playbackRate.
 b.v.currentTime-=.15;b.sample(2,5,true,102);
 assert(b.v.playbackRate>1&&b.v.playbackRate<=1.05);
 a.v.currentTime+=.16;a.sample(2,5,true,102);
 assert(a.v.playbackRate<1&&a.v.playbackRate>=.95);
 for(let i=1;i<=150;i++){a.tick(.1);b.tick(.1);a.sample(2+i*.1,5+i*.1);b.sample(2+i*.1,5+i*.1);}
 assert(Math.abs(a.v.currentTime-b.v.currentTime)<.09,"small drift converges on same playback point");
 console.log("Simulated two-clock separation after correction: "+Math.round(Math.abs(a.v.currentTime-b.v.currentTime)*1000)+" ms");
 // Stalled server clock: pause not extrapolate; upon resume, align again.
 a.sample(18,20,false,null,20);assert(a.v.paused);
 a.sample(19,20,false,120,22);assert(a.v.paused);
 a.sample(20,20,true,120,22);await new Promise(setImmediate);assert(!a.v.paused);
 // Stale metadata and missing target do not play blind.
 a.setNow(24);a.run("syncPlayback(current)");assert(a.v.paused);
 assert.match(a.get("recovery").textContent,/shared clock/);
 assert.equal(a.get("overlay").hidden,true,"clock recovery retains previous picture");
 a.sample(24,24,true,120,26);await new Promise(setImmediate);assert(!a.v.paused);
 assert.equal(a.get("recovery").textContent,"");
 // Audible autoplay denied: no hidden mute, only a user click retries.
 const c=client();let plays=0;
 c.v.play=function(){plays++;if(plays===1)return Promise.reject(new DOMException("Autoplay denied","NotAllowedError"));this.paused=false;return Promise.resolve();};
 c.sample(0,5,true,100);await new Promise(setImmediate);
 assert.equal(c.v.muted,false);assert(c.v.paused);assert.equal(c.get("play").hidden,false);
 c.sample(.1,5.1,true,100);assert.equal(plays,1);
 c.get("play").onclick();await new Promise(setImmediate);assert(!c.v.paused);assert.equal(c.v.muted,false);
 // Native user mute is preserved rather than being overridden by a recovery.
 c.v.muted=true;c.setNow(5);c.run("syncPlayback(current)");assert(c.v.paused);
 c.sample(5,10,true,100);await new Promise(setImmediate);assert(!c.v.paused&&c.v.muted);
 c.run("panel(false)");assert(c.get("panel").hidden);c.get("panelToggle").onclick();assert(!c.get("panel").hidden);
 console.log("PASS: scheduled start, hard seek, bounded rate correction, shared-clock hold, resume, stale metadata, picture retention, audible autoplay, native mute, panel.");
})().catch(e=>{console.error(e);process.exitCode=1;});
