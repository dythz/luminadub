'use strict';
const test=require('node:test');const assert=require('node:assert/strict');const {EventEmitter}=require('node:events');
const {validateAccount,summarize,fetchPod}=require('../app/runpod-monitor.cjs');
test('RunPod monitor uses the current fixed read-only endpoint and does not follow credential redirects',async()=>{
  let target,headers;
  const transport={get(url,options,callback){target=url;headers=options.headers;const req=new EventEmitter();req.destroy=()=>{};queueMicrotask(()=>{const res=new EventEmitter();res.statusCode=302;res.resume=()=>{};callback(res);});return req;}};
  await assert.rejects(fetchPod({podId:'abc123xyz',apiKey:'test-key-123456789012345'},transport),/HTTP 302/);
  assert.equal(target,'https://api.runpod.io/v2/pods/abc123xyz');assert.equal(headers.Authorization,'Bearer test-key-123456789012345');
  assert.throws(()=>validateAccount({podId:'../other',apiKey:'test-key-123456789012345'}));
});
test('RunPod monitoring returns only safe fields and distinguishes rate from stopped compute cost',()=>{
  const now=Date.parse('2026-11-28T15:00:00Z'),pod={id:'abc123xyz',name:'GPU',status:'RUNNING',cost:0.5,startedAt:'2026-11-28T13:00:00Z',env:{SECRET:'hidden'},gpu:{id:'RTX'}};
  assert.equal(summarize(pod,pod.id,now).estimate_usd,1);assert.equal(summarize({...pod,status:'EXITED'},pod.id,now).estimate_usd,null);
  assert.equal(summarize(pod,pod.id,now).env,undefined);assert.throws(()=>summarize(pod,'different'));
});
