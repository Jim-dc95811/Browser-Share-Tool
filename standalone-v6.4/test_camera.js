// Mock browser device APIs; verifies control and resource lifecycle, not real hardware.
"use strict";
const assert=require("node:assert/strict"),fs=require("node:fs"),vm=require("node:vm");
const script=fs.readFileSync(__dirname+"/camera.html","utf8").match(/<script>([\s\S]*?)<\/script>/)[1];
function testEnv(mic=true){
 const nodes=new Map(),events={},calls=[],tracks=[];
 const video={srcObject:null,muted:false,paused:true,play(){this.paused=false;return Promise.resolve();},pause(){this.paused=true;},requestFullscreen(){return Promise.resolve();}};
 function Option(text,value){this.text=text;this.value=value;}
 const get=id=>{
  if(id==="preview")return video;
  if(!nodes.has(id))nodes.set(id,{value:"",options:[],disabled:false,textContent:"",classList:{toggle(){}},replaceChildren(...opts){this.options=opts;this.value=opts[0]?.value||"";},add(opt){this.options.push(opt);}});
  return nodes.get(id);
 };
 function track(kind,deviceId){const t={kind,stopped:false,events:{},getSettings(){return{deviceId}},stop(){this.stopped=true;},addEventListener(n,fn){this.events[n]=fn;}};tracks.push(t);return t;}
 const devices=[{kind:"videoinput",deviceId:"cam1",label:"USB camera"},{kind:"audioinput",deviceId:"mic1",label:"USB microphone"}];
 const mediaDevices={enumerateDevices:async()=>devices,getUserMedia:async constraints=>{
  calls.push(constraints);const v=track("video","cam1"),a=mic?track("audio","mic1"):null;
  return {getTracks:()=>a?[v,a]:[v],getAudioTracks:()=>a?[a]:[],getVideoTracks:()=>[v]};
 }};
 vm.runInContext(script,vm.createContext({document:{getElementById:get},navigator:{mediaDevices},window:{addEventListener(n,fn){events[n]=fn;}},Option}));
 return {get,video,tracks,calls,events};
}
(async()=>{
 const e=testEnv();await new Promise(setImmediate);
 e.get("camera").value="cam1";e.get("mic").value="mic1";
 await e.get("start").onclick();
 assert.equal(e.calls[0].video.deviceId.exact,"cam1");assert.equal(e.calls[0].audio.deviceId.exact,"mic1");
 assert(!e.video.paused&&!e.video.muted);assert.equal(e.tracks.length,2);
 e.get("stop").onclick();assert(e.tracks.every(t=>t.stopped));assert.equal(e.video.srcObject,null);
 await e.get("start").onclick();e.events.pagehide();assert(e.tracks.every(t=>t.stopped));
 const f=testEnv(false);await f.get("start").onclick();assert.equal(f.video.srcObject,null);assert(f.tracks.every(t=>t.stopped));assert.match(f.get("status").textContent,/microphone are required/);
 console.log("PASS: mocked camera/mic selection, audible preview, stop/restart, pagehide cleanup, missing-audio rejection.");
})().catch(e=>{console.error(e);process.exitCode=1;});
