'use strict';
const byId=id=>document.getElementById(id);
const connectionBridge=window.luminadub;
let connecting=false;
function status(message,error=false){byId('connection-status').textContent=message;byId('connection-status').dataset.error=String(error);}
byId('remote-form').addEventListener('submit',async event=>{
  event.preventDefault();if(connecting||!connectionBridge)return;
  connecting=true;byId('connect-remote').disabled=true;byId('open-local').disabled=true;
  status('Verificando a conexão com seu Pod…');
  try{
    const result=await connectionBridge.connectRemote({url:byId('remote-url').value.trim(),token:byId('remote-token').value.trim(),remember:byId('remember-remote').checked});
    if(!result.ok)throw new Error(result.error);
    byId('remote-token').value='';
  }catch(error){status(error.message,true)}
  finally{connecting=false;byId('connect-remote').disabled=false;byId('open-local').disabled=false;}
});
byId('open-local').addEventListener('click',async()=>{
  if(!connectionBridge)return;
  const result=await connectionBridge.useLocal();if(!result.ok)status(result.error,true);
});
byId('remote-guide').addEventListener('click',()=>connectionBridge?.openRemoteGuide());
if(connectionBridge)connectionBridge.getConnection().then(value=>{
  byId('remote-url').value=value.url||'';
  if(value.saved)status('Há uma conexão salva. Digite o token para trocar; use “Reconectar” para reutilizar.');
  if(value.saved){
    const button=document.createElement('button');button.type='button';button.className='text-button';button.textContent='Reconectar à conexão salva';
    button.onclick=async()=>{status('Reconectando…');const result=await connectionBridge.reconnectRemote();if(!result.ok)status(result.error,true)};
    byId('remote-form').after(button);
  }
}).catch(()=>status('Não foi possível ler a conexão salva.',true));

byId('monitor-save').onclick=async()=>{
  byId('monitor-save').disabled=true;
  try{const data=await connectionBridge.savePodMonitor({podId:byId('monitor-pod').value.trim(),apiKey:byId('monitor-key').value.trim()});byId('monitor-key').value='';byId('monitor-status').textContent=data.name+' · '+data.status+' · US$ '+data.rate_usd_hour+'/h';}
  catch(error){byId('monitor-status').textContent=error.message;}finally{byId('monitor-save').disabled=false;}
};
byId('monitor-remove').onclick=async()=>{try{await connectionBridge.removePodMonitor();byId('monitor-status').textContent='Chave removida.';}catch{byId('monitor-status').textContent='Nenhuma chave foi removida.';}};
connectionBridge.getPodMonitor().then(data=>{if(data.configured){byId('monitor-pod').value=data.podId;byId('monitor-status').textContent=data.name+' · '+data.status;}}).catch(()=>{});
