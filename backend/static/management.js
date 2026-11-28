// Native <dialog> keeps keyboard focus inside the confirmation and Escape cancels.
var managementConfirmationOpen=false;
function confirmManagement(options){
    if(managementConfirmationOpen)return Promise.resolve(false);
    managementConfirmationOpen=true;
    return new Promise(function(resolve){
        var previousFocus=document.activeElement;
        var dialog=document.createElement('dialog');dialog.className='management-dialog';
        dialog.setAttribute('aria-labelledby','managementDialogTitle');
        dialog.setAttribute('aria-describedby','managementDialogDescription managementDialogDetail');
        var icon=document.createElement('span');icon.className='management-dialog-icon';icon.setAttribute('aria-hidden','true');icon.textContent=options.kind==='delete'?'−':'Ⅱ';
        var title=document.createElement('h2');title.id='managementDialogTitle';title.textContent=options.title;
        var description=document.createElement('p');description.id='managementDialogDescription';description.textContent=options.description;
        var detail=document.createElement('p');detail.id='managementDialogDetail';detail.className='management-dialog-detail';detail.textContent=options.detail;
        var actions=document.createElement('div');actions.className='management-dialog-actions';
        var cancel=document.createElement('button');cancel.type='button';cancel.className='management-dialog-cancel';cancel.textContent='Voltar';cancel.autofocus=true;
        var accept=document.createElement('button');accept.type='button';accept.className='management-dialog-accept';accept.textContent=options.accept;
        cancel.onclick=function(){dialog.close('cancel')};accept.onclick=function(){dialog.close('accept')};
        actions.append(cancel,accept);dialog.append(icon,title,description,detail,actions);
        dialog.addEventListener('close',function(){
            var accepted=dialog.returnValue==='accept';dialog.remove();managementConfirmationOpen=false;
            if(previousFocus&&previousFocus.isConnected)previousFocus.focus({preventScroll:true});
            resolve(accepted);
        },{once:true});
        document.body.append(dialog);dialog.showModal();cancel.focus({preventScroll:true});
    });
}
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
    if(!await confirmManagement({title:all?'Cancelar toda a fila?':root?'Cancelar esta pasta?':'Cancelar este vídeo?',description:all?'Os envios, a dublagem em andamento e os vídeos pendentes serão interrompidos.':root?'Os envios e as dublagens pendentes ou em andamento desta pasta serão interrompidos.':'Se o vídeo estiver dublando, o processamento será interrompido.',detail:'Os vídeos já concluídos serão mantidos na biblioteca.',accept:all?'Cancelar fila':root?'Cancelar pasta':'Cancelar vídeo'}))return;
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
    if(job.status==='running'&&queuePauseState&&queuePauseState.paused){
        card.classList.remove('live');card.querySelector('.card-sub').textContent=job.paused?'Pausado':(job.stage||'Processando')+' · Pausando…';
        var icon=card.querySelector('.material-symbols-outlined');icon.classList.remove('animate-spin');icon.textContent='pause';
    }

    if(['queued','running'].includes(job.status)){
        var button=managementButton(job.cancel_requested?'Cancelando…':'Cancelar vídeo',function(){cancelJobs([job])});button.disabled=!!job.cancel_requested;card.append(button);
    }
    return card;
};
var folderQueueBeforeManagement=folderCard;
folderCard=function(root,items){
    var card=folderQueueBeforeManagement(root,items),pending=items.filter(function(it){return ['queued','running','upload'].includes(it.state)});
    if(pending.length&&queuePauseState&&queuePauseState.paused){card.classList.remove('live');card.querySelector('.card-sub').textContent=items.some(function(it){return it.job&&it.job.status==='running'&&!it.job.paused})?'Pausando…':'Fila pausada';}
    if(pending.length)card.append(managementButton('Cancelar pasta',function(){cancelJobs(items.filter(function(it){return !!it.job}).map(function(it){return it.job}),root)}));
    var rows=card.querySelectorAll('.lesson-row');
    rows.forEach(function(row,index){var it=items[index];if(it&&it.job&&['running','queued'].includes(it.state)){
        var button=managementButton(it.job.cancel_requested?'Cancelando…':'Cancelar',function(){cancelJobs([it.job])});button.disabled=!!it.job.cancel_requested;row.append(button);
        if(queuePauseState&&queuePauseState.paused){var icon=row.querySelector('.material-symbols-outlined');icon.classList.remove('animate-spin');icon.textContent='pause';}
    }});
    return card;
};
var queuePauseState=null;
function applyQueuePause(state){
    if(!state||typeof state.paused!=='boolean')return;
    if(JSON.stringify(state)!==JSON.stringify(queuePauseState))lastQueueKey='';
    queuePauseState=state;
}
async function toggleQueuePause(){
    var button=document.getElementById('pauseQueue');button.disabled=true;
    try{
        var response=await fetch('/api/queue/pause',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({paused:!queuePauseState.paused})});
        var data=await response.json();if(!response.ok)throw new Error(data.error||'Não foi possível alterar a pausa.');
        applyQueuePause(data.pause);lastQueueKey='';drawQueue();renderQueue();
        toast(data.pause.paused?'Pausa solicitada':'Fila retomada','info');
    }catch(error){toast(error.message,'err')}finally{button.disabled=false;}
}
var islandBeforePause=updateIsland;
updateIsland=function(jobs){
    islandBeforePause(jobs);
    if(!queuePauseState||!queuePauseState.paused)return;
    var waiting=jobs.some(function(j){return j.status==='running'&&!j.paused});
    var text=waiting?'Pausando…':'Fila pausada';
    document.getElementById('heroStatus').textContent=text;
    document.getElementById('islandStage').textContent=text;
    document.getElementById('eq').classList.add('hidden');
    document.getElementById('progressBar').classList.remove('progress-active');
    setHeaderStatus(text,'#a8bbc9','rgba(120,145,160,.1)');
};
var drawQueueBeforeManagement=drawQueue;
drawQueue=function(){
    drawQueueBeforeManagement();
    var button=document.getElementById('cancelAllJobs');
    if(!button){button=managementButton('Cancelar toda a fila',function(){cancelJobs(lastJobs,null,true)});button.id='cancelAllJobs';document.getElementById('queueList').before(button);}
    button.hidden=!uploadControl&&!lastJobs.some(function(j){return ['queued','running'].includes(j.status)});
    var pause=document.getElementById('pauseQueue'),notice=document.getElementById('queuePauseNotice');
    if(!pause){
        pause=managementButton('Pausar fila',toggleQueuePause);pause.id='pauseQueue';pause.classList.add('queue-pause-button');button.before(pause);
        notice=document.createElement('p');notice.id='queuePauseNotice';notice.className='queue-pause-notice';notice.setAttribute('role','status');button.after(notice);
    }
    pause.hidden=!queuePauseState||(!queuePauseState.paused&&!lastJobs.some(function(j){return ['queued','running'].includes(j.status)}));
    pause.textContent=queuePauseState&&queuePauseState.paused?'Retomar fila':'Pausar fila';
    pause.setAttribute('aria-pressed',String(!!(queuePauseState&&queuePauseState.paused)));
    notice.hidden=!queuePauseState||!queuePauseState.paused;
    if(!notice.hidden){
        var waiting=lastJobs.some(function(j){return j.status==='running'&&!j.paused});
        notice.textContent=waiting?'Pausando… aguardando o processamento chegar a um ponto seguro. Os próximos vídeos ficam na fila.':'Fila pausada. Retome quando quiser continuar. Seus envios podem continuar enquanto a dublagem aguarda.';
    }

};
async function releasePlayer(ids){
    if(!ids.includes(currentPid))return;
    await saveCurrentPlayback();
    var video=document.getElementById('resultVideo');video.pause();currentPid=null;video.removeAttribute('src');video.load();closePlayer();
}
async function removeLibraryFolder(folder){
    var videos=allDownloads.filter(function(v){return v.rel_path&&v.rel_path.startsWith(folder+'/')});
    if(!await confirmManagement({kind:'delete',title:'Excluir esta pasta?',description:folder+' · '+videos.length+(videos.length===1?' vídeo dublado':' vídeos dublados'),detail:'Os vídeos dublados, legendas e progresso desta pasta serão excluídos da biblioteca. Seus arquivos originais e envios de entrada serão preservados. Essa ação não pode ser desfeita.',accept:'Excluir pasta'}))return;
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
    if(!await confirmManagement({kind:'delete',title:'Excluir este vídeo?',description:video.filename||'Vídeo dublado',detail:'O vídeo dublado, suas legendas e o progresso serão excluídos da biblioteca. O arquivo original e o envio de entrada serão preservados. Essa ação não pode ser desfeita.',accept:'Excluir vídeo'}))return;
    try{
        await releasePlayer([video.project_id]);
        var response=await fetch('/api/downloads/'+video.project_id,{method:'DELETE'}),data=await response.json();
        if(!response.ok)throw new Error(data.error);
        delete playbackState[video.project_id];lastDownloadsKey='';renderDownloads();toast('Vídeo dublado excluído','ok');
    }catch(error){toast(error.message||'Não foi possível excluir.','err')}
};
lastDownloadsKey='';drawDownloads();lastQueueKey='';drawQueue();
