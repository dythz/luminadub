/* Course navigation and durable watch progress. No video leaves the local app. */
var playbackState = {}, playbackWrites = {}, playbackLoaded = false;
async function readPlayback() {
    try {
        var response = await fetch('/api/playback');
        if (!response.ok) throw new Error('playback');
        playbackState = (await response.json()).lessons || {};
        playbackLoaded = true;
    } catch (error) { toast('Não foi possível carregar o progresso das aulas.','err'); }
}
function savedPos(pid) { return Number((playbackState[pid] || {}).position || 0); }
function lessonComplete(pid) { return !!(playbackState[pid] || {}).completed; }
function persistPlayback(pid, patch) {
    if (!pid) return Promise.resolve();
    playbackState[pid] = Object.assign({}, playbackState[pid] || {}, patch, {updated:Date.now()/1000});
    playbackWrites[pid] = (playbackWrites[pid] || Promise.resolve()).catch(function(){}).then(async function(){
        var response = await fetch('/api/playback/'+encodeURIComponent(pid), {
            method:'PUT', headers:{'Content-Type':'application/json'}, body:JSON.stringify(patch), keepalive:true
        });
        if (!response.ok) throw new Error('save');
    }).catch(function(){toast('Não foi possível salvar o progresso. Tente novamente.','err')});
    return playbackWrites[pid];
}
function saveCurrentPlayback() {
    var video = document.getElementById('resultVideo');
    if (currentPid && Number.isFinite(video.duration)) return persistPlayback(currentPid,{position:video.currentTime,duration:video.duration});
    return Promise.resolve();
}
function setLessonComplete(pid, completed) {
    persistPlayback(pid,{completed:completed});
    renderCurriculum(); lastDownloadsKey=''; drawDownloads();
}
function renderCurriculum() {
    var aside = document.getElementById('courseCurriculum');
    if (!aside) return;
    // Marcar uma aula concluída redesenha a lista inteira: sem guardar a rolagem,
    // ela voltava para o topo do nada.
    var oldList = aside.querySelector('.curriculum-list');
    var keepList = oldList ? oldList.scrollTop : 0;
    var keepAside = aside.scrollTop;
    var selected = playlist[playlistIdx], root = selected && selected.rel_path ? splitRel(selected.rel_path).root : 'Minha biblioteca';
    var done = playlist.filter(function(v){return lessonComplete(v.project_id)}).length;
    var percent = playlist.length ? Math.round(done/playlist.length*100) : 0;
    aside.replaceChildren();
    var head=document.createElement('div');head.className='curriculum-head';
    var back=document.createElement('button');back.className='curriculum-back';back.textContent='← Biblioteca';back.onclick=closePlayer;
    var title=document.createElement('h2');title.textContent=root;
    var progress=document.createElement('p');progress.textContent=percent+'% concluído · '+done+' de '+playlist.length+' aulas';
    var meter=document.createElement('progress');meter.max=100;meter.value=percent;meter.setAttribute('aria-label','Progresso do curso');
    head.append(back,title,progress,meter);aside.append(head);
    var list=document.createElement('nav');list.className='curriculum-list';list.setAttribute('aria-label','Aulas do curso');
    var lastModule=null;
    playlist.forEach(function(lesson,index){
        var rel=lesson.rel_path ? splitRel(lesson.rel_path) : {module:'Vídeos',lesson:lesson.filename.replace('_dublado_pt.mp4','')};
        var module=rel.module || 'Aulas';
        if(module!==lastModule){var heading=document.createElement('h3');heading.textContent=module;heading.title=module;list.append(heading);lastModule=module;}
        var row=document.createElement('div');row.className='curriculum-lesson'+(index===playlistIdx?' selected':'');
        var check=document.createElement('button');check.className='lesson-check';
        check.textContent=lessonComplete(lesson.project_id)?'✓':'';
        check.setAttribute('aria-pressed',String(lessonComplete(lesson.project_id)));
        check.setAttribute('aria-label',(lessonComplete(lesson.project_id)?'Marcar como não concluída: ':'Concluir aula: ')+rel.lesson);
        check.onclick=function(){setLessonComplete(lesson.project_id,!lessonComplete(lesson.project_id))};
        var play=document.createElement('button');play.className='curriculum-play';
        play.setAttribute('aria-current',index===playlistIdx?'true':'false');play.title=lesson.rel_path||lesson.filename;
        var name=document.createElement('span');name.textContent=rel.lesson;
        var status=document.createElement('small');status.textContent=lessonComplete(lesson.project_id)?'Concluída':savedPos(lesson.project_id)>5?'Continuar de '+fmtTime(savedPos(lesson.project_id)):'Não iniciada';
        play.append(name,status);play.onclick=function(){loadResults(lesson.project_id)};
        row.append(check,play);list.append(row);
    });
    aside.append(list);
    list.scrollTop = keepList;
    aside.scrollTop = keepAside;
    var current=document.getElementById('completeLesson');
    current.textContent=lessonComplete(currentPid)?'✓ Aula concluída':'Marcar como concluída';
    current.setAttribute('aria-pressed',String(lessonComplete(currentPid)));
}
var originalOpenPlayer=openPlayer;
openPlayer=function(pid){originalOpenPlayer(pid);renderCurriculum()};
var originalLoadResults=loadResults;
loadResults=async function(pid){
    await saveCurrentPlayback();
    if(!playbackLoaded) await readPlayback();
    return originalLoadResults(pid);
};
var originalFolderCard=folderDownloadCard;
folderDownloadCard=function(root,vids,searching){
    var card=originalFolderCard(root,vids,searching),done=vids.filter(function(v){return lessonComplete(v.project_id)}).length;
    var summary=document.createElement('div');summary.className='course-progress';
    var label=document.createElement('span');label.textContent=done+' de '+vids.length+' aulas concluídas';
    var meter=document.createElement('progress');meter.max=vids.length;meter.value=done;meter.setAttribute('aria-label','Progresso de '+root);
    summary.append(label,meter);card.querySelector('.p-4').append(summary);
    var next=vids.slice().sort(function(a,b){return natCmp(a.rel_path,b.rel_path)}).filter(function(v){return !lessonComplete(v.project_id)});
    var recent=next.slice().sort(function(a,b){return ((playbackState[b.project_id]||{}).updated||0)-((playbackState[a.project_id]||{}).updated||0)})[0];
    card.querySelector('[data-f="resume"]').onclick=function(){loadResults((recent||vids[0]).project_id)};
    return card;
};
document.getElementById('completeLesson').onclick=function(){setLessonComplete(currentPid,!lessonComplete(currentPid))};
document.getElementById('resultVideo').addEventListener('pause',saveCurrentPlayback);
document.getElementById('resultVideo').addEventListener('ended',function(){
    if(currentPid){persistPlayback(currentPid,{completed:true,position:0});renderCurriculum();lastDownloadsKey='';drawDownloads();}
});
window.addEventListener('pagehide',saveCurrentPlayback);
readPlayback().then(function(){lastDownloadsKey='';drawDownloads()});

var processingButton=document.getElementById('processingSettings');
if(window.luminadub&&window.luminadub.openConnectionSettings){
    processingButton.onclick=function(){window.luminadub.openConnectionSettings().catch(function(){toast('Não foi possível abrir as conexões.','err')})};
}else processingButton.hidden=true;
fetch('/api/config').then(function(r){return r.json()}).then(function(config){
    if(config.processing_mode==='runpod'){
        processingButton.textContent='RunPod ▾';
        var notice=document.createElement('div');notice.className='cloud-notice';
        notice.textContent='RunPod conectado · Seus vídeos e progresso ficam no Pod. Baixe os resultados para guardar no PC. Fechar o app não desliga o Pod.';
        document.getElementById('views').before(notice);
    }else if(config.processing_mode==='runpod-gpu'){
        processingButton.textContent='GPU RunPod ▾';
        var gpuNotice=document.createElement('div');gpuNotice.className='cloud-notice';
        gpuNotice.textContent='Dublando na placa do RunPod · Fila, biblioteca e progresso ficam neste PC. Cada aula pronta volta sozinha para a pasta do curso. Fechar o app não desliga o Pod.';
        document.getElementById('views').before(gpuNotice);
    }
}).catch(function(){});
