/* "Só assistir" e "Dublar e assistir".
   Só assistir: o curso entra na Biblioteca com o áudio original, sem dublar.
   Dublar e assistir: dubla como sempre, mas as aulas já podem ser vistas em
   inglês enquanto esperam; quando a dublagem fica pronta, a mesma aula passa a
   tocar dublada (o progresso continua o mesmo). No app do PC nada é copiado
   para assistir: o player lê o arquivo direto da pasta do curso. */
var WATCH_MODES={
    dub:{label:'Iniciar dublagem',icon:'bolt',review:'Dublar',hint:'Dubla as aulas. Elas aparecem na Biblioteca quando ficam prontas.'},
    both:{label:'Dublar e assistir',icon:'bolt',review:'Dublar e assistir',hint:'Já dá para assistir em inglês. Cada aula troca para a versão dublada quando fica pronta.'},
    watch:{label:'Adicionar à Biblioteca',icon:'play_circle',review:'Assistir',hint:'Só para assistir com o áudio original, com a placa de vídeo em descanso. Dá para dublar depois.'}
};
var watchMode=WATCH_MODES[loadPrefs().mode]?loadPrefs().mode:'dub';
var watchBusy=false;

(function buildModePicker(){
    var anchor=document.querySelector('#view-dub details.adv');
    if(!anchor)return;
    var box=document.createElement('div');box.className='mode-pick mx-5 sm:mx-6 mb-4';
    box.innerHTML='<label class="field-label">O que fazer com as aulas</label>'+
        '<div class="seg-ctl" role="radiogroup" aria-label="O que fazer com as aulas">'+
        '<button type="button" data-mode="dub" role="radio"><span class="material-symbols-outlined">record_voice_over</span>Dublar</button>'+
        '<button type="button" data-mode="both" role="radio"><span class="material-symbols-outlined">queue_play_next</span>Dublar e assistir</button>'+
        '<button type="button" data-mode="watch" role="radio"><span class="material-symbols-outlined">play_circle</span>Só assistir</button>'+
        '</div><p id="modeHint" class="opt-hint"></p>';
    anchor.before(box);
    box.querySelectorAll('[data-mode]').forEach(function(b){b.onclick=function(){setWatchMode(b.getAttribute('data-mode'))}});
})();

function startLabelHtml(){
    var m=WATCH_MODES[watchMode];
    return '<span class="btn-tile"><span class="material-symbols-outlined">'+m.icon+'</span></span>'+m.label;
}
function setWatchMode(mode){
    if(!WATCH_MODES[mode])return;
    watchMode=mode;savePref('mode',mode);
    document.querySelectorAll('.mode-pick [data-mode]').forEach(function(b){
        var on=b.getAttribute('data-mode')===mode;
        b.className=on?OPT_ON:OPT_OFF;b.setAttribute('aria-checked',String(on));
    });
    setHint('modeHint',WATCH_MODES[mode].hint);
    // Só assistir não usa tradutor nem voz.
    var adv=document.querySelector('#view-dub details.adv');if(adv)adv.hidden=mode==='watch';
    var btn=document.getElementById('startBtn');
    if(!uploadControl&&!watchBusy)btn.innerHTML=startLabelHtml();
    var sub=document.getElementById('uploadSubtitle');
    if(videoFiles.length&&sub)sub.textContent=mode==='watch'?'Pronto para assistir':'Pronto para dublar';
    if(review)drawReview();
}

// Rótulos que o resto do app reescreve.
var renderFileListBeforeWatch=renderFileList;
renderFileList=function(){
    renderFileListBeforeWatch();
    if(videoFiles.length&&watchMode==='watch')document.getElementById('uploadSubtitle').textContent='Pronto para assistir';
};
var drawReviewBeforeWatch=drawReview;
drawReview=function(){
    drawReviewBeforeWatch();
    if(!review)return;
    var n=review.items.filter(function(i){return i.include}).length;
    document.getElementById('fmStartLabel').textContent=WATCH_MODES[watchMode].review+' '+n+' aula'+(n!==1?'s':'')+' agora';
    document.querySelector('#fmStart .material-symbols-outlined').textContent=WATCH_MODES[watchMode].icon;
};
// O botão volta para "Iniciar dublagem" no fim do envio: devolve o rótulo do modo.
new MutationObserver(function(){
    var btn=document.getElementById('startBtn');
    if(!uploadControl&&!watchBusy&&watchMode!=='dub'&&/Iniciar dublagem/.test(btn.textContent))btn.innerHTML=startLabelHtml();
}).observe(document.getElementById('startBtn'),{childList:true,subtree:true,characterData:true});

async function refreshDownloads(){
    try{
        var data=await(await fetch('/api/downloads')).json();
        allDownloads=data.videos||[];
        document.getElementById('downloadsCount').textContent=allDownloads.length;
    }catch(e){}
    lastDownloadsKey='';drawDownloads();
}
function libraryOriginal(rel){
    return (allDownloads||[]).filter(function(v){return v.original&&v.rel_path===rel})[0]||null;
}
function dubSettings(){
    return {
        tts_engine:ttsEngine,translation_engine:translationEngine,
        ollama_model:document.getElementById('ollamaModel').value,
        edge_voice:document.getElementById('edgeVoice').value,vocal_separation:vocalSeparation,
        voice_id:ttsEngine==='qwen'?document.getElementById('qwenVoice').value:''
    };
}
// Põe na fila aulas que já estão na Biblioteca (sem enviar o vídeo de novo).
async function queueLibraryLessons(lessons){
    var queued=0;
    for(var i=0;i<lessons.length;i++){
        var l=lessons[i],sid=l.project_id+'-'+Date.now()+'-w'+i;
        try{
            var res=await fetch('/api/start',{method:'POST',headers:{'Content-Type':'application/json'},
                body:JSON.stringify(Object.assign({project_id:l.project_id,session_id:sid,filename:l.filename,rel_path:l.rel_path||''},dubSettings()))});
            var data=await res.json();
            if(!res.ok||data.error)throw new Error(data.error||'falha');
            activeSessions[sid]={projectId:l.project_id,filename:l.filename,preview:false};queued++;
        }catch(e){toast((l.filename||'Aula')+': '+(e.message||'não entrou na fila'),'err')}
    }
    if(queued){lastQueueKey='';renderQueue()}
    return queued;
}
// No app do PC: registra pelo caminho, sem copiar. Devolve null se não der (navegador).
async function addByPath(files){
    var api=window.luminadub;
    if(!api||!api.filePath)return null;
    var items=files.map(function(f){return{path:api.filePath(f),rel_path:relPathOf(f)!==f.name?relPathOf(f):''}});
    if(items.some(function(it){return !it.path}))return null;
    var added=[],errors=[];
    for(var i=0;i<items.length;i+=500){
        var res=await fetch('/api/library/add-local',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({files:items.slice(i,i+500)})});
        if(res.status===403)return null;
        var data=await res.json();
        if(!res.ok)throw new Error(data.error||'Não deu para adicionar');
        added=added.concat(data.added||[]);errors=errors.concat(data.errors||[]);
    }
    if(errors.length)toast(errors[0]+(errors.length>1?' (+'+(errors.length-1)+')':''),'err');
    return added;
}
// Sem o caminho (navegador): envia o vídeo marcado para a Biblioteca.
async function addByUpload(files,btn){
    var added=[];
    uploadControl={stop:false,skipFolders:new Set(),controller:null,currentRel:''};
    try{
        for(var i=0;i<files.length&&!uploadControl.stop;i++){
            uploadControl.controller=new AbortController();uploadControl.currentRel=relPathOf(files[i]);
            try{
                var up=await uploadInChunks(files[i],i,files.length,uploadControl.controller.signal,true);
                if(!up||up.error)throw new Error((up&&up.error)||'falha no envio');
                added.push({project_id:up.project_id,filename:files[i].name,rel_path:relPathOf(files[i])});
            }catch(e){if(e.name!=='AbortError')toast(files[i].name+': '+(e.message||'erro ao enviar'),'err')}
        }
    }finally{uploadControl=null}
    return added;
}
var uploadInChunksBeforeWatch=uploadInChunks;
uploadInChunks=function(file,fileIdx,totalFiles,signal,toLibrary){
    // "Dublar e assistir" pelo navegador: a aula enviada já aparece na Biblioteca.
    return uploadInChunksBeforeWatch(file,fileIdx,totalFiles,signal,!!toLibrary||watchMode==='both');
};

document.addEventListener('click',async function(e){
    var btn=e.target.closest&&e.target.closest('#startBtn');
    if(!btn||window.requestVoicePreview)return;
    if(!uploadControl&&!watchBusy)restOnStart();
    // Aulas que já estão na Biblioteca (originais) entram na fila sem reenviar.
    var reuse=[];
    if(watchMode!=='watch'&&!uploadControl&&!watchBusy){
        videoFiles=videoFiles.filter(function(f){var o=libraryOriginal(relPathOf(f));if(o){reuse.push(o);return false}return true});
    }
    if(watchMode==='dub'||(watchMode==='both'&&!(window.luminadub&&window.luminadub.filePath))){
        if(reuse.length){
            var hadOthers=videoFiles.length>0;
            if(!hadOthers){e.stopImmediatePropagation();e.preventDefault();renderFileList()}
            var n=await queueLibraryLessons(reuse);
            if(n)toast(n+' aula'+(n!==1?'s':'')+' da Biblioteca na fila','info');
            if(!hadOthers)setSidebarTab('queue');
        }
        return; // o envio normal cuida do resto
    }
    e.stopImmediatePropagation();e.preventDefault();
    if(uploadControl||watchBusy){toast('Aguarde ou cancele o envio atual.','info');return}
    var files=videoFiles.slice();
    if(!files.length&&!reuse.length){toast('Selecione pelo menos um video','err');return}
    watchBusy=true;btn.disabled=true;
    btn.innerHTML='<span class="btn-tile"><span class="material-symbols-outlined animate-spin">progress_activity</span></span>Adicionando...';
    videoFiles=[];renderFileList();
    try{
        var added=files.length?await addByPath(files):[];
        if(added===null)added=await addByUpload(files,btn);
        await refreshDownloads();
        if(watchMode==='both'){
            var n=await queueLibraryLessons(added.concat(reuse));
            toast(n+' aula'+(n!==1?'s':'')+' na fila · já dá para assistir na Biblioteca','ok');
        }else{
            toast(added.length+' aula'+(added.length!==1?'s':'')+' na Biblioteca','ok');
        }
        var first=added.concat(reuse)[0];
        if(first&&first.rel_path){var root=splitRel(first.rel_path).root;if(root)dlOpen[root]=true}
        lastDownloadsKey='';drawDownloads();showView('library');
    }catch(err){toast(err.message||'Não deu para adicionar','err')}
    finally{watchBusy=false;btn.disabled=!videoFiles.length;btn.innerHTML=startLabelHtml()}
},true);

// ── Biblioteca: marca as aulas ainda sem dublagem ──
function queuedRel(){
    var s={};(lastJobs||[]).forEach(function(j){if(j.rel_path&&(j.status==='queued'||j.status==='running'))s[j.rel_path]=j.status});return s;
}
var folderCardBeforeWatch=folderDownloadCard;
folderDownloadCard=function(root,vids,searching){
    var card=folderCardBeforeWatch(root,vids,searching);
    var orig=vids.filter(function(v){return v.original});
    if(!orig.length)return card;
    var q=queuedRel(),waiting=orig.filter(function(v){return !q[v.rel_path]});
    var sub=card.querySelector('.card-sub');
    if(sub)sub.textContent+=' · '+(orig.length===vids.length?'áudio original':(vids.length-orig.length)+' dublada'+(vids.length-orig.length!==1?'s':''));
    if(waiting.length){
        var b=document.createElement('button');b.type='button';b.className='glaze dub-these h-10 px-4 text-[13px] font-medium flex items-center justify-center gap-1.5 mt-3 w-full';
        b.innerHTML='<span class="material-symbols-outlined" style="font-size:17px">record_voice_over</span>Dublar '+(waiting.length===vids.length?'o curso':waiting.length+' aula'+(waiting.length!==1?'s':''));
        b.onclick=async function(){
            b.disabled=true;
            var n=await queueLibraryLessons(waiting.slice().sort(function(a,c){return natCmp(a.rel_path,c.rel_path)}));
            if(n)toast(n+' aula'+(n!==1?'s':'')+' de '+root+' na fila','ok');
            lastDownloadsKey='';drawDownloads();
        };
        var actions=card.querySelector('.p-4 .flex.items-center.gap-2');
        if(actions)actions.after(b);
    }
    // Linhas das aulas: mesma ordem que o card desenhou (por módulo, depois por nome).
    var sorted=vids.slice().sort(function(a,c){return natCmp(a.rel_path,c.rel_path)}),mods={},order=[];
    sorted.forEach(function(v){var m=splitRel(v.rel_path).module;if(!mods[m]){mods[m]=[];order.push(m)}mods[m].push(v)});
    var rowsData=[];order.forEach(function(m){rowsData=rowsData.concat(mods[m])});
    card.querySelectorAll('.lesson-row').forEach(function(row,i){
        var v=rowsData[i];if(!v||!v.original)return;
        var tag=document.createElement('span');tag.className='orig-tag'+(q[v.rel_path]?' dubbing':'');
        tag.textContent=q[v.rel_path]==='running'?'dublando':q[v.rel_path]?'na fila':'original';
        tag.title=q[v.rel_path]?'Tocando o original até a dublagem ficar pronta':'Áudio original, sem dublagem';
        var name=row.querySelector('.name');if(name)name.after(tag);
        var dl=row.querySelector('a[href*="/api/original/"]');if(dl)dl.remove();
    });
    return card;
};
var downloadCardBeforeWatch=downloadCard;
downloadCard=function(v){
    var card=downloadCardBeforeWatch(v);
    if(v.original){
        var sub=card.querySelector('.card-sub');if(sub)sub.textContent+=' · áudio original';
        var dl=card.querySelector('a[href*="/api/original/"]');if(dl)dl.remove();
    }
    return card;
};
// Baixar (.zip) só faz sentido para o que já foi dublado.
function dubbedOnly(list){return list.filter(function(v){return !v.original})}
var drawDownloadsBeforeWatch=drawDownloads;
drawDownloads=function(){
    drawDownloadsBeforeWatch.apply(this,arguments);
    var vids=dubbedOnly(shownDownloads||[]),q=document.getElementById('downloadsSearch').value.trim();
    var mb=vids.reduce(function(a,v){return a+v.size_mb},0);
    document.getElementById('downloadAllLabel').textContent=q?('Baixar '+vids.length+' encontrados · '+fmtSize(mb)):('Baixar dublados ('+vids.length+') · '+fmtSize(mb));
    document.getElementById('downloadAllBtn').disabled=!vids.length;
};
var downloadAllBeforeWatch=downloadAll;
downloadAll=function(){
    var keep=shownDownloads;shownDownloads=dubbedOnly(keep||[]);
    try{downloadAllBeforeWatch()}finally{shownDownloads=keep}
};
var zipLinkBeforeWatch=zipLink;
zipLink=function(name,vids){
    var d=dubbedOnly(vids);
    if(!d.length){toast('Nenhuma aula dublada aqui ainda para baixar','info');return}
    zipLinkBeforeWatch(name,d);
};

// Excluir uma aula que só está para assistir: tira da Biblioteca, o arquivo fica.
var deleteDownloadBeforeWatch=deleteDownload;
deleteDownload=async function(v){
    if(!v.original)return deleteDownloadBeforeWatch(v);
    if(!await confirmManagement({kind:'delete',title:'Tirar da Biblioteca?',description:v.rel_path||v.filename,detail:'A aula sai da Biblioteca e o progresso dela é apagado. O vídeo original continua na sua pasta.',accept:'Tirar da Biblioteca'}))return;
    try{
        await releasePlayer([v.project_id]);
        var res=await fetch('/api/downloads/'+v.project_id,{method:'DELETE'}),data=await res.json();
        if(!res.ok)throw new Error(data.error);
        delete playbackState[v.project_id];lastDownloadsKey='';renderDownloads();toast('Aula tirada da Biblioteca','ok');
    }catch(err){toast(err.message||'Não foi possível tirar.','err')}
};
// Quando uma aula termina de dublar, a Biblioteca troca original → dublada sozinha.
var drawQueueBeforeWatch=drawQueue;
var watchLastDone=-1;
drawQueue=function(){
    drawQueueBeforeWatch.apply(this,arguments);
    var done=(lastJobs||[]).filter(function(j){return j.status==='done'}).length;
    if(watchLastDone>=0&&done!==watchLastDone&&(allDownloads||[]).some(function(v){return v.original})){lastDownloadsKey='';renderDownloads()}
    watchLastDone=done;
};

// Player com o original: sem "Corrigir fala" e sem legendas PT/EN para baixar.
var loadResultsBeforeWatch=loadResults;
loadResults=async function(pid){
    var r=await loadResultsBeforeWatch.apply(this,arguments);
    var orig=/\/api\/original\//.test(document.getElementById('resultVideo').getAttribute('src')||'');
    ['editLesson','dlPtSrt','dlEnSrt'].forEach(function(id){var el=document.getElementById(id);if(el)el.style.display=orig?'none':''});
    return r;
};

// ── Placa em descanso: assistir sem a dublagem ocupar a placa de vídeo ──
var gpuRest={resting:false,finishing:false},podMode=false;
var restBtn=document.createElement('button');
restBtn.type='button';restBtn.id='gpuRest';restBtn.className='glaze gpu-rest';restBtn.setAttribute('aria-label','Placa de vídeo');
document.getElementById('processingSettings').before(restBtn);
var restNotice=document.createElement('div');restNotice.id='gpuRestNotice';restNotice.className='rest-notice';restNotice.hidden=true;
document.getElementById('queueList').before(restNotice);
fetch('/api/config').then(function(r){return r.json()}).then(function(c){podMode=/^runpod/.test(c.processing_mode||'');drawGpuRest()}).catch(function(){});
function drawGpuRest(){
    var r=gpuRest.resting,f=gpuRest.finishing;
    restBtn.innerHTML='<span class="material-symbols-outlined">'+(r?'bedtime':'memory')+'</span>'+(r?(f?'Terminando a aula…':'Placa em descanso'):'Placa ligada');
    restBtn.classList.toggle('resting',r);restBtn.setAttribute('aria-pressed',String(r));
    restBtn.title=r?'Clique para ligar a placa e voltar a dublar':(podMode?'Descansar: a fila para de mandar aulas ao Pod (para parar de pagar, dê Stop no Pod no RunPod)':'Descansar: tira os modelos da placa para você só assistir');
    restNotice.hidden=!r;
    if(r){
        restNotice.innerHTML='<span class="material-symbols-outlined">bedtime</span><span class="flex-1">'+
            (f?'A aula atual termina de dublar e depois a placa descansa. As próximas ficam esperando.':
            (podMode?'Placa em descanso: nenhuma aula nova vai para o Pod. Se não for dublar tão cedo, dê Stop no Pod no RunPod para parar de pagar.':'Placa em descanso: os modelos saíram da placa de vídeo. As aulas da fila ficam esperando.'))+
            '</span><button type="button" class="glaze h-9 px-4 text-[12.5px] font-medium">Ligar a placa</button>';
        restNotice.querySelector('button').onclick=function(){setGpuRest(false)};
        document.getElementById('heroStatus').textContent='Placa em descanso';
    }else if(document.getElementById('heroStatus').textContent==='Placa em descanso'){
        document.getElementById('heroStatus').textContent='Pronto para dublar';
    }
}
async function pollGpuRest(){
    try{var st=await(await fetch('/api/gpu/rest')).json();if(typeof st.resting==='boolean'){gpuRest=st;drawGpuRest()}}catch(e){}
}
async function setGpuRest(on,quiet){
    if(gpuRest.resting===on&&!quiet)return;
    restBtn.disabled=true;
    try{
        var res=await fetch('/api/gpu/rest',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({resting:on})});
        var st=await res.json();if(!res.ok)throw new Error(st.error);
        gpuRest=st;drawGpuRest();
        if(!quiet)toast(on?(st.finishing?'A placa descansa assim que a aula atual terminar':'Placa em descanso · pode assistir à vontade'):'Placa ligada · a fila continua','info');
        lastQueueKey='';renderQueue();
    }catch(e){toast(e.message||'Não deu para mudar a placa','err')}
    finally{restBtn.disabled=false}
}
restBtn.onclick=function(){setGpuRest(!gpuRest.resting)};
pollGpuRest();setInterval(pollGpuRest,4000);
// Dublar acorda a placa; "Só assistir" com a fila vazia põe ela para descansar.
var queueLibraryLessonsBeforeRest=queueLibraryLessons;
queueLibraryLessons=async function(lessons){
    if(gpuRest.resting&&lessons.length)await setGpuRest(false);
    return queueLibraryLessonsBeforeRest(lessons);
};
function restOnStart(){
    if(!videoFiles.length)return;
    if(watchMode==='watch'){
        var busy=(lastJobs||[]).some(function(j){return j.status==='queued'||j.status==='running'});
        if(!busy&&!gpuRest.resting)setTimeout(function(){setGpuRest(true,true).then(function(){toast('Placa em descanso enquanto você assiste','info')})},1500);
    }else if(gpuRest.resting)setGpuRest(false);
}

// ── Abertura: escolher antes de tocar na placa de vídeo ──
window.startChoiceShown=true;
var START_CHOICES=[
    {mode:'dub',icon:'record_voice_over',title:'Dublar',sub:'Liga a IA na placa de vídeo e prepara a fila'},
    {mode:'watch',icon:'play_circle',title:'Assistir',sub:'Abre a Biblioteca com a placa de vídeo desligada'},
    {mode:'both',icon:'queue_play_next',title:'Os dois',sub:'A fila dubla enquanto você assiste'}
];
async function applyStartChoice(mode){
    try{sessionStorage.setItem('dubStartChoice',mode)}catch(e){}
    var box=document.getElementById('startChoice');if(box)box.hidden=true;
    document.querySelectorAll('#introSplash .splash-steps,#introSplash .splash-hair,#warmupTime,#warmupSkip').forEach(function(el){el.style.visibility=''});
    setWatchMode(mode);
    if(mode==='watch'){
        await setGpuRest(true,true);
        finishSplash();showView('library');
        return;
    }
    await setGpuRest(false,true); // também libera a fila que esperava a escolha
    document.getElementById('warmupTitle').textContent=podMode?'Conectando ao RunPod':'Preparando os modelos de IA na placa de vídeo';
    if(mode==='both')setTimeout(function(){showView('library')},50);
    beginWarmup();
}
(async function startChooser(){
    var saved='';try{saved=sessionStorage.getItem('dubStartChoice')||''}catch(e){}
    if(START_CHOICES.some(function(c){return c.mode===saved})){applyStartChoice(saved);return}
    var box=document.getElementById('startChoice');
    if(!box){beginWarmup();return}
    var pending=0;
    try{var j=await(await fetch('/api/jobs')).json();pending=(j.jobs||[]).filter(function(x){return x.status==='queued'||x.status==='running'}).length}catch(e){}
    document.querySelectorAll('#introSplash .splash-steps,#introSplash .splash-hair,#warmupTime,#warmupSkip').forEach(function(el){el.style.visibility='hidden'});
    document.getElementById('warmupTitle').textContent='O que vamos fazer hoje?';
    box.hidden=false;
    box.innerHTML=START_CHOICES.map(function(c,i){
        return '<button type="button" class="start-opt '+(i===0?'glaze-cta':'glaze')+'" data-start="'+c.mode+'">'+
            '<span class="btn-tile sm"><span class="material-symbols-outlined">'+c.icon+'</span></span>'+
            '<span class="start-txt"><b>'+c.title+'</b><small>'+c.sub+'</small></span></button>';
    }).join('')+'<p class="start-note" id="startNote"></p>';
    var note=document.getElementById('startNote'),left=30,timer=null;
    if(pending){
        // Reinício sem ninguém olhando: a fila não fica parada para sempre.
        var tick=function(){note.textContent=pending+' aula'+(pending!==1?'s':'')+' na fila · continua dublando em '+left+'s se você não escolher';if(left--<=0){clearInterval(timer);pick('dub')}};
        tick();timer=setInterval(tick,1000);
    }
    function pick(mode){clearInterval(timer);box.querySelectorAll('button').forEach(function(b){b.disabled=true});applyStartChoice(mode)}
    box.querySelectorAll('[data-start]').forEach(function(b){b.onclick=function(){pick(b.getAttribute('data-start'))}});
    box.querySelector('button').focus({preventScroll:true});
})();

setWatchMode(watchMode);
