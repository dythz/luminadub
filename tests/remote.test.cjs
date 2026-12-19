'use strict';
const {test}=require('node:test');
const assert=require('node:assert/strict');
const {EventEmitter}=require('node:events');
const {validateRemote,probeRemote,remoteHeaders}=require('../app/remote.cjs');
const token='test_only_012345678901234567890123456789';
test('video, upload and SSE requests get credentials only on the selected Pod origin',()=>{
  const connection=validateRemote({url:'https://abc-5000.proxy.runpod.net',token});
  for(const path of ['/api/upload/chunk','/api/events/job','/api/file/test/output/video.mp4']) assert.equal(remoteHeaders(connection.origin+path,{},connection).Authorization,'Bearer '+token);
  assert.equal(remoteHeaders('https://other-5000.proxy.runpod.net/',{Authorization:'Bearer '+token},connection).Authorization,undefined);
  assert.equal(remoteHeaders('https://example.com/',{authorization:'Bearer '+token},connection).authorization,undefined);
  assert.equal(remoteHeaders('http://127.0.0.1:5000/',{},connection).Authorization,undefined);
});
test('RunPod connections require an exact HTTPS proxy origin and a strong app token',()=>{
  assert.equal(validateRemote({url:'https://abc123-5000.proxy.runpod.net/',token}).origin,'https://abc123-5000.proxy.runpod.net');
  for(const url of ['http://abc-5000.proxy.runpod.net','https://abc-5000.proxy.runpod.net.evil.test','https://127.0.0.1','https://abc-99999.proxy.runpod.net','https://user:pass@abc-5000.proxy.runpod.net','https://abc-5000.proxy.runpod.net/?token=abc']) assert.throws(()=>validateRemote({url,token}));
  assert.throws(()=>validateRemote({url:'https://abc-5000.proxy.runpod.net',token:'short'}));
});
test('other GPU providers connect through any public HTTPS origin',()=>{
  for(const url of ['https://gpu.example.com','https://algo-1234.trycloudflare.com','https://instancia.proxy.vast.ai']){
    assert.equal(validateRemote({url,token}).origin,new URL(url).origin);
  }
  for(const url of ['http://gpu.example.com','https://127.0.0.1','https://localhost','https://192.168.0.10','https://gpu.local','https://user:pass@gpu.example.com','https://gpu.example.com:8443','https://gpu.example.com/path','https://[::1]']) assert.throws(()=>validateRemote({url,token}),undefined,url);
});
test('connection probe sends the token only in a header and rejects redirects',async()=>{
  const connection=validateRemote({url:'https://abc-5000.proxy.runpod.net',token});
  let seen;
  const transport={get(url,options,callback){
    seen={url,options};const req=new EventEmitter();req.destroy=()=>{};
    process.nextTick(()=>{const response=new EventEmitter();response.statusCode=302;response.resume=()=>{};callback(response)});return req;
  }};
  await assert.rejects(probeRemote(connection,transport));
  assert.equal(seen.url,connection.origin+'/api/remote/health');
  assert.equal(seen.options.headers.Authorization,'Bearer '+token);
  assert.ok(!seen.url.includes(token));
});
test('probe verifies application identity before opening a remote page',async()=>{
  const connection=validateRemote({url:'https://abc-5000.proxy.runpod.net',token});
  function transport(payload){return {get(url,options,callback){const req=new EventEmitter();req.destroy=()=>{};process.nextTick(()=>{const response=new EventEmitter();response.statusCode=200;callback(response);response.emit('data',JSON.stringify(payload));response.emit('end')});return req;}};}
  assert.equal((await probeRemote(connection,transport({service:'luminadub',protocol:1,authenticated:true}))).protocol,1);
  await assert.rejects(probeRemote(connection,transport({service:'other'})));
});
