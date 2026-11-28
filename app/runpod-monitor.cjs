'use strict';
const https=require('node:https');
function validateAccount(input){
  if(!input||!/^[a-z0-9]{5,64}$/.test(input.podId||'')||typeof input.apiKey!=='string'||!/^[\x21-\x7e]{20,1024}$/.test(input.apiKey))throw new Error('Informe o ID do Pod e uma chave de leitura válida.');
  return {podId:input.podId,apiKey:input.apiKey};
}
function summarize(data,podId,now=Date.now()){
  if(!data||data.id!==podId||typeof data.status!=='string')throw new Error('Resposta do Pod incompatível.');
  const rate=typeof data.cost==='number'&&Number.isFinite(data.cost)&&data.cost>=0?data.cost:null;
  const start=Date.parse(data.startedAt);
  const seconds=data.status==='RUNNING'&&Number.isFinite(start)?Math.max(0,(now-start)/1000):0;
  return {configured:true,podId,name:String(data.name||podId).slice(0,120),status:data.status,gpu:String(data.gpu?.id||'').slice(0,120),rate_usd_hour:rate,started_at:data.startedAt||null,estimate_usd:rate===null||data.status!=='RUNNING'?null:rate*seconds/3600,checked_at:now};
}
function fetchPod(account,transport=https){
  const {podId,apiKey}=validateAccount(account);
  return new Promise((resolve,reject)=>{
    const req=transport.get('https://api.runpod.io/v2/pods/'+podId,{headers:{Authorization:'Bearer '+apiKey,Accept:'application/json'},timeout:15000},res=>{
      if(res.statusCode!==200){res.resume();reject(new Error('RunPod respondeu HTTP '+res.statusCode+'. Confira a chave com permissão pods:read.'));return;}
      let body='';res.on('data',chunk=>{body+=chunk;if(body.length>262144)req.destroy(new Error('Resposta do Pod maior que o esperado.'));});
      res.on('end',()=>{try{resolve(summarize(JSON.parse(body),podId));}catch{reject(new Error('Resposta do Pod incompatível.'));}});
      res.on('error',()=>reject(new Error('A leitura do Pod foi interrompida.')));
    });
    req.on('timeout',()=>req.destroy(new Error('Tempo de leitura do Pod excedido.')));
    req.on('error',()=>reject(new Error('Não foi possível consultar o RunPod.')));
  });
}
module.exports={validateAccount,summarize,fetchPod};
