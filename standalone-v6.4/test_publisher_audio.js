// Mock only browser APIs. A missing audio track must never start a session.
"use strict";
const assert=require("node:assert/strict"),fs=require("node:fs"),vm=require("node:vm");
const script=fs.readFileSync(__dirname+"/recorder.html","utf8").match(/<script>([\s\S]*?)<\/script>/)[1];
const els=new Map(),requests=[];let stopped=false,wanted=false,surface="browser",hasAudio=false,opened,options;
const get=id=>{if(!els.has(id))els.set(id,{value:id==="quality"?"medium":"10",classList:{toggle(){}},textContent:"",disabled:false,replaceChildren(){}});return els.get(id);};
const track={stop(){stopped=true;},getSettings(){return {displaySurface:surface};}};
const env=vm.createContext({
 document:{getElementById:get},window:{addEventListener(){},MediaRecorder:{},open(...args){opened=args;}},
 navigator:{userAgent:"Edg/",mediaDevices:{async getDisplayMedia(opts){wanted=opts.audio;options=opts;return{getVideoTracks:()=>[track],getAudioTracks:()=>hasAudio?[track]:[],getTracks:()=>[track]};}}},
 crypto:{randomUUID:()=> "test-123"},fetch:async(path,options)=>{requests.push([path,options]);return {ok:false,json:async()=>({ips:[],viewerPort:8824,mode:"synchronized"})};},
 AbortController,Date,setInterval(){},clearInterval(){},setTimeout(){},clearTimeout(){},console
});
vm.runInContext(script,env);
(async()=>{
 await get("start").onclick();await new Promise(setImmediate);
 assert.equal(wanted,true);assert.equal(stopped,true);assert.match(get("status").textContent,/No audio track selected/);
 assert(!requests.some(([path])=>path==="/api/start"));assert.equal(get("start").disabled,false);
 console.log("PASS: missing tab audio rejects capture, releases track and never creates server session.");
 assert.equal(options.monitorTypeSurfaces,"exclude");assert.equal(options.video.displaySurface,"browser");
 stopped=false;surface="monitor";hasAudio=true;
 await get("start").onclick();await new Promise(setImmediate);
 assert.equal(stopped,true);assert.match(get("status").textContent,/Full desktop sharing is not supported/);
 assert(!requests.some(([path])=>path==="/api/start"));assert.equal(get("start").disabled,false);
 console.log("PASS: reported full desktop is rejected and released before a session begins.");
 get("openCamera").onclick();assert.deepEqual(opened,["/camera","_blank","noopener"]);
 console.log("PASS: Camera Viewer opens in a separate tab without an opener.");
})().catch(e=>{console.error(e);process.exitCode=1;});
