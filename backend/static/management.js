async function cancelSessions(sessions){
    if(!sessions.length)return;
    var response=await fetch('/api/queue/cancel',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({sessions:sessions})});
    var data=await response.json();if(!response.ok)throw new Error(data.error||'Não foi possível cancelar.');
    await renderQueue();
}
function sessionCancelled(sid){
    if(handledSessions[sid])return;handledSessions[sid]=true;
    if(activeSessions[sid])toast((activeSessions[sid].filename||'Vídeo')+': cancelado','info');
    if(!lastJobs.some(function(j){return j.session_id!==sid&&j.status==='running'})){
        document.getElementById('eq').classList.add('hidden');
        document.getElementById('progressBar').classList.remove('progress-active');
        document.getElementById('etaTime').textContent='Cancelado';
        setHeaderStatus('Cancelado','#a8bbc9','rgba(120,145,160,.1)');
    }
}
function stopUploads(root){
    if(!uploadControl)return;
    if(root)uploadControl.skipFolders.add(root);else uploadControl.stop=true;
    if(!root||splitRel(uploadControl.currentRel).root===root)uploadControl.controller?.abort();
    uploadPending=uploadPending.filter(function(p){return root&&splitRel(p.rel).root!==root});
}
async function cancelJobs(jobs,root,all){
    if(!confirm(all?'Cancelar a dublagem em andamento, os envios e os vídeos pendentes? Os vídeos já concluídos serão mantidos.':root?'Cancelar os itens pendentes e a dublagem desta pasta?':'Cancelar este vídeo? Se estiver dublando, o processamento será interrompido.'))return;
    try{
        if(all||root)stopUploads(root);
        await cancelSessions(jobs.filter(function(j){return ['queued','running'].includes(j.status)}).map(function(j){return j.session_id}));
        lastQueueKey='';renderQueue();toast('Cancelamento solicitado','info');
    }catch(error){toast(error.message,'err')}
}
function managementButton(label,action){
    var button=document.createElement('button');button.type='button';button.className='management-button';button.textContent=label;button.onclick=function(event){event.stopPropagation();action()};return button;
}
var queueCardBeforeManagement=jobCard;
jobCard=function(job){
    var card=queueCardBeforeManagement(job);
    if(['queued','running'].includes(job.status)){
        var button=managementButton(job.cancel_requested?'Cancelando…':'Cancelar vídeo',function(){cancelJobs([job])});button.disabled=!!job.cancel_requested;card.append(button);
    }
    return card;
};
var folderQueueBeforeManagement=folderCard;
folderCard=function(root,items){
    var card=folderQueueBeforeManagement(root,items),pending=items.filter(function(it){return ['queued','running','upload'].includes(it.state)});
    if(pending.length)card.append(managementButton('Cancelar pasta',function(){cancelJobs(items.filter(function(it){return !!it.job}).map(function(it){return it.job}),root)}));
    var rows=card.querySelectorAll('.lesson-row');
    rows.forEach(function(row,index){var it=items[index];if(it&&it.job&&['running','queued'].includes(it.state)){
        var button=managementButton(it.job.cancel_requested?'Cancelando…':'Cancelar',function(){cancelJobs([it.job])});button.disabled=!!it.job.cancel_requested;row.append(button);
    }});
    return card;
};
var drawQueueBeforeManagement=drawQueue;
drawQueue=function(){
    drawQueueBeforeManagement();
    var button=document.getElementById('cancelAllJobs');
    if(!button){button=managementButton('Cancelar toda a fila',function(){cancelJobs(lastJobs,null,true)});button.id='cancelAllJobs';document.getElementById('queueList').before(button);}
    button.hidden=!uploadControl&&!lastJobs.some(function(j){return ['queued','running'].includes(j.status)});
};
async function releasePlayer(ids){
    if(!ids.includes(currentPid))return;
    await saveCurrentPlayback();
    var video=document.getElementById('resultVideo');video.pause();currentPid=null;video.removeAttribute('src');video.load();closePlayer();
}
async function removeLibraryFolder(folder){
    var videos=allDownloads.filter(function(v){return v.rel_path&&v.rel_path.startsWith(folder+'/')});
    if(!confirm('Excluir a pasta “'+folder+'”, com '+videos.length+' vídeo(s) dublado(s), legendas e progresso? As cópias organizadas da biblioteca serão removidas. Os arquivos originais e uploads de entrada serão preservados.'))return;
    try{
        await releasePlayer(videos.map(function(v){return v.project_id}));
        var response=await fetch('/api/library/delete-folder',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({path:folder})});
        var data=await response.json();if(!response.ok)throw new Error(data.error);
        (data.deleted||[]).forEach(function(id){delete playbackState[id]});
        lastDownloadsKey='';await renderDownloads();toast('Pasta dublada excluída','ok');
    }catch(error){toast(error.message||'Não foi possível excluir a pasta.','err');renderDownloads();}
}
var libraryCardBeforeManagement=folderDownloadCard;
folderDownloadCard=function(root,videos,searching){
    var card=libraryCardBeforeManagement(root,videos,searching);
    card.querySelector('.p-4').append(managementButton('Excluir pasta',function(){removeLibraryFolder(root)}));
    card.querySelectorAll('.mod-label').forEach(function(header){
        var module=header.firstChild.textContent;
        header.append(managementButton('Excluir módulo',function(){removeLibraryFolder(root+'/'+module.split(' / ').join('/'))}));
    });
    return card;
};
deleteDownload=async function(video){
    if(!confirm('Excluir o vídeo dublado e suas legendas da biblioteca? O arquivo original e o upload de entrada serão preservados.'))return;
    try{
        await releasePlayer([video.project_id]);
        var response=await fetch('/api/downloads/'+video.project_id,{method:'DELETE'}),data=await response.json();
        if(!response.ok)throw new Error(data.error);
        delete playbackState[video.project_id];lastDownloadsKey='';renderDownloads();toast('Vídeo dublado excluído','ok');
    }catch(error){toast(error.message||'Não foi possível excluir.','err')}
};
lastDownloadsKey='';drawDownloads();lastQueueKey='';drawQueue();
