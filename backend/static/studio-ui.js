/* Tools for persistent courses, targeted voice corrections and remote monitoring. */
function toolElement(tag,text,className){var el=document.createElement(tag);if(text!==undefined)el.textContent=text;if(className)el.className=className;return el;}
function toolDialog(title){
    var previous=document.activeElement,dialog=toolElement('dialog',undefined,'management-dialog studio-dialog');
    var heading=toolElement('h2',title);heading.id='studioDialogTitle';dialog.setAttribute('aria-labelledby',heading.id);
    var close=managementButton('Fechar',function(){dialog.close()});close.classList.add('studio-close');
    dialog.append(heading,close);dialog.addEventListener('keydown',function(event){event.stopPropagation()});
    dialog.addEventListener('close',function(){dialog.querySelectorAll('audio').forEach(function(a){a.pause();a.removeAttribute('src');a.load()});dialog.remove();if(previous&&previous.isConnected)previous.focus({preventScroll:true})},{once:true});
    document.body.append(dialog);dialog.showModal();close.focus();return dialog;
}
async function toolFetch(url,options){var response=await fetch(url,options),data=await response.json();if(!response.ok)throw new Error(data.error||'Operação não concluída');return data;}
function toolPost(value){return {method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(value)};}
function listenPreview(url){if(typeof url!=='string'||!url.startsWith('/api/file/'))return;var dialog=toolDialog('Prévia de voz'),audio=toolElement('audio');audio.controls=true;audio.src=url;dialog.append(audio);}
var studioDrafts={};
async function openStudio(pid){
    var dialog=toolDialog('Corrigir uma fala'),status=toolElement('p','Carregando as falas…');dialog.append(status);
    var player=document.getElementById('resultVideo');player.pause();
    try{
        var data=await toolFetch('/api/studio/'+encodeURIComponent(pid));if(!dialog.open)return;
        if(!data.editable)status.textContent='Esta aula antiga não guardou os segmentos de voz. A prévia pode ser gerada, mas é necessário dublar novamente a aula para habilitar a substituição.';
        else status.textContent='Edite uma fala, ouça uma prévia e aplique quando estiver satisfeito. O vídeo anterior é mantido até a nova montagem ficar pronta.';
        var label=toolElement('label','Fala'),select=toolElement('select');select.setAttribute('aria-label','Fala para corrigir');
        data.cues.forEach(function(cue){var option=toolElement('option',fmtTime(cue.start)+' · '+cue.text.slice(0,95));option.value=cue.index;select.append(option)});
        var textLabel=toolElement('label','Texto da voz em português'),text=toolElement('textarea');text.maxLength=600;text.rows=4;text.setAttribute('aria-label','Texto da fala');
        function choose(){var cue=data.cues.find(function(c){return c.index===Number(select.value)});text.value=studioDrafts[pid+':'+select.value]||cue.text;}
        select.onchange=choose;text.oninput=function(){studioDrafts[pid+':'+select.value]=text.value};choose();
        var preview=managementButton('Gerar prévia desta fala',function(){submit('preview')}),apply=managementButton('Refazer esta fala e remontar',function(){submit('replace')}),audio=toolElement('audio');audio.controls=true;audio.hidden=true;apply.disabled=!data.editable;
        dialog.append(label,select,textLabel,text,preview,apply,audio);
        async function submit(kind){
            preview.disabled=true;apply.disabled=true;
            try{
                if(kind==='replace')await releasePlayer([pid]);
                var task=await toolFetch('/api/studio/'+encodeURIComponent(pid),toolPost({kind:kind,cue:Number(select.value),text:text.value.trim()}));
                status.textContent='Adicionado à fila. Você pode fechar esta janela e acompanhar pela aba Fila.';renderQueue();
                var timer=setInterval(async function(){
                    if(!dialog.open){clearInterval(timer);return;}
                    try{var state=await toolFetch('/api/jobs'),job=state.jobs.find(function(j){return j.session_id===task.session_id});
                        if(!job||job.status!=='done')return;clearInterval(timer);
                        if(job.result!=='ok')throw new Error(job.result==='cancelled'?'Operação cancelada':job.error||'A geração falhou');
                        if(kind==='preview'){audio.src=job.preview_url;audio.hidden=false;status.textContent='Prévia pronta. Ouça antes de aplicar a correção.';}
                        else{status.textContent='Fala corrigida e vídeo remontado.';lastDownloadsKey='';renderDownloads();}
                        preview.disabled=false;apply.disabled=!data.editable;
                    }catch(error){clearInterval(timer);status.textContent=error.message;preview.disabled=false;apply.disabled=!data.editable;}
                },1500);
            }catch(error){status.textContent=error.message;preview.disabled=false;apply.disabled=!data.editable;}
        }
    }catch(error){status.textContent=error.message;}
}
var editButton=managementButton('Corrigir fala',function(){if(currentPid)openStudio(currentPid)});editButton.id='editLesson';document.getElementById('completeLesson').before(editButton);
var previewButton=managementButton('Gerar prévia de voz',function(){
    if(uploadControl){toast('Aguarde o envio atual.','info');return;}
    if(!videoFiles.length){toast('Selecione um vídeo ou uma pasta primeiro.','info');return;}
    window.requestVoicePreview=true;document.getElementById('startBtn').click();
});previewButton.id='voicePreview';document.getElementById('startBtn').after(previewButton);
var cardBeforeStudio=jobCard;
jobCard=function(job){
    var kind=(job.config_overrides||{})._studio_task;
    if(kind&&kind.kind.startsWith('preview')&&job.status==='done'&&job.result==='ok'){
        var card=toolElement('div',undefined,'queue-item card');card.append(toolElement('p',job.filename,'card-title'),toolElement('p','Prévia pronta. A dublagem completa ainda não foi iniciada.','card-sub'),managementButton('Ouvir prévia',function(){listenPreview(job.preview_url)}));return card;
    }
    return cardBeforeStudio(job);
};
var finishBeforeStudio=sessionFinished;
sessionFinished=function(sid,pid,ok,error){
    var job=lastJobs.find(function(j){return j.session_id===sid}),task=job&&(job.config_overrides||{})._studio_task;
    if(ok&&((activeSessions[sid]||{}).preview||(task&&task.kind.startsWith('preview')))){if(!handledSessions[sid])toast('Prévia pronta: ouça pela fila.','ok');handledSessions[sid]=true;return;}
    finishBeforeStudio(sid,pid,ok,error);
};
async function openStorage(){
    var dialog=toolDialog('Limpeza de temporários'),text=toolElement('p','Calculando espaço recuperável…');dialog.append(text);
    try{var data=await toolFetch('/api/storage');if(!dialog.open)return;
        text.textContent=fmtSize(data.reclaimable_bytes/1048576)+' estimados em áudios temporários de '+data.projects+' aulas concluídas. Aulas na fila são ignoradas. Resultados, modelos e materiais para corrigir falas ficam.';
        var button=managementButton('Limpar temporários',async function(){button.disabled=true;try{var result=await toolFetch('/api/storage',toolPost({confirm:true}));text.textContent=fmtSize(result.removed_bytes/1048576)+' removidos.'+(result.errors.length?' Alguns arquivos estavam em uso; tente novamente depois.':'');}catch(error){text.textContent=error.message}finally{button.disabled=false;}});button.disabled=!data.reclaimable_bytes;dialog.append(button);
        if(data.input_reclaimable_bytes>0){
            var note=toolElement('p','Mais '+fmtSize(data.input_reclaimable_bytes/1048576)+' em cópias dos vídeos de entrada de '+data.input_projects+' aulas cujo original ainda está no disco.');
            var free=managementButton('Liberar cópias de entrada',async function(){free.disabled=true;try{var result=await toolFetch('/api/storage',toolPost({confirm:true,inputs:true}));note.textContent=fmtSize(result.removed_bytes/1048576)+' liberados em '+result.projects+' aulas.'+(result.errors.length?' Alguns arquivos estavam em uso.':'');}catch(error){note.textContent=error.message}finally{free.disabled=false;}});
            dialog.append(note,free);
        }
        if(data.archive_projects>0){
            var oldNote=toolElement('p','Mais '+fmtSize(data.archive_bytes/1048576)+' em '+data.archive_projects+' projetos cancelados ou com erro, antigos e sem resultado. O vídeo original é preservado.');
            var purge=managementButton('Arquivar projetos antigos',async function(){purge.disabled=true;try{var result=await toolFetch('/api/storage',toolPost({confirm:true,archive:true}));oldNote.textContent=fmtSize(result.removed_bytes/1048576)+' liberados de '+result.projects+' projetos.'+(result.errors.length?' Alguns estavam em uso.':'');}catch(error){oldNote.textContent=error.message}finally{purge.disabled=false;}});
            dialog.append(oldNote,purge);
        }
    }catch(error){text.textContent=error.message;}
}
var storageButton=managementButton('Limpar temporários',openStorage);storageButton.id='storageTools';document.getElementById('processingSettings').after(storageButton);
var podDialog=null;
async function openPodMonitor(){
    if(podDialog&&podDialog.open){podDialog.focus();return;}
    var dialog=toolDialog('RunPod · processamento remoto');podDialog=dialog;var status=toolElement('p','Consultando conexão…'),account=toolElement('p'),jobs=toolElement('p'),note=toolElement('p','Estimativa da execução ativa desde a inicialização do Pod, pela tarifa atual. Não é a fatura e não inclui armazenamento. Fechar o app ou pausar a fila não desliga o Pod.');dialog.append(status,account,jobs,note);
    async function refresh(){
        try{var values=await Promise.all([toolFetch('/api/config'),toolFetch('/api/gpu'),toolFetch('/api/jobs')]);if(!dialog.open)return;
            var mode=values[0].processing_mode;status.textContent=(mode==='runpod'?'RunPod conectado':mode==='runpod-gpu'?'Dublando na GPU do RunPod · biblioteca neste PC':'Processamento neste PC')+(values[1].name?' · '+values[1].name:'');
            jobs.textContent=values[2].jobs.filter(function(j){return j.status==='running'}).length+' em processamento · '+values[2].jobs.filter(function(j){return j.status==='queued'}).length+' aguardando'+(values[2].pause&&values[2].pause.paused?' · fila pausada':'');
        }catch{status.textContent='Serviço de dublagem indisponível. Confira a conexão.';}
        if(window.luminadub&&window.luminadub.getPodMonitor)try{var data=await window.luminadub.getPodMonitor();account.textContent=data.configured?data.name+' · '+data.status+' · US$ '+(data.rate_usd_hour===null?'indisponível':data.rate_usd_hour.toFixed(3))+'/h · estimativa: US$ '+(data.estimate_usd===null?'indisponível':data.estimate_usd.toFixed(2)):'Vincule uma chave de leitura nas configurações de conexão para consultar status e tarifa do Pod.';}catch(error){account.textContent=error.message;}
    }
    var settings=managementButton('Configurar conexão e monitor',function(){dialog.close();window.luminadub?.openConnectionSettings()});dialog.append(settings);refresh();var timer=setInterval(refresh,15000);dialog.addEventListener('close',function(){clearInterval(timer);podDialog=null},{once:true});
}
var podButton=managementButton('Painel RunPod',openPodMonitor);podButton.id='podMonitor';storageButton.after(podButton);
var toolsMenu=toolElement('details',undefined,'studio-tools-menu'),toolsTitle=toolElement('summary','Ferramentas'),toolsOptions=toolElement('div');
toolsOptions.append(storageButton,podButton);toolsMenu.append(toolsTitle,toolsOptions);document.getElementById('processingSettings').after(toolsMenu);
[storageButton,podButton].forEach(function(button){button.addEventListener('click',function(){toolsMenu.open=false})});
lastQueueKey='';drawQueue();
