'use strict';
const http=require('node:http');
const fs=require('node:fs');
const path=require('node:path');
async function smokeInterface(window,backend,setOrigin){
  const responses={'/api/jobs':{jobs:[],pause:{paused:false,active_paused:false}},'/api/downloads':{videos:[]},'/api/playback':{lessons:{}},'/api/storage':{reclaimable_bytes:1048576,projects:1,busy_projects:0},'/api/studio/smoke':{editable:true,cues:[{index:1,start:0,end:2,text:'Fala de teste'}]},'/api/config':{},'/api/warmup':{state:'ready',steps:[]},'/api/gpu':{}};
  const server=http.createServer((request,response)=>{
    const url=new URL(request.url,'http://127.0.0.1');
    if(url.pathname in responses){response.setHeader('Content-Type','application/json');response.end(JSON.stringify(responses[url.pathname]));return;}
    let file;
    try{file=url.pathname==='/'?path.join(backend,'static','index.html'):path.resolve(backend,'.'+decodeURIComponent(url.pathname));}catch{response.writeHead(400).end();return;}
    const root=path.join(backend,'static');
    if((file!==path.join(root,'index.html')&&!file.startsWith(root+path.sep))||!fs.existsSync(file)||!fs.statSync(file).isFile()){response.writeHead(404).end();return;}
    response.setHeader('Content-Type',{'.html':'text/html','.js':'text/javascript','.css':'text/css','.svg':'image/svg+xml','.woff2':'font/woff2'}[path.extname(file)]||'application/octet-stream');
    fs.createReadStream(file).pipe(response);
  });
  await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve));
  const origin='http://127.0.0.1:'+server.address().port;setOrigin(origin);
  try{
    await window.loadURL(origin);
    const result=await window.webContents.executeJavaScript(`(async function(){
      if(getComputedStyle(document.getElementById('playerSection')).display!=='none')throw new Error('O player fechado cobre a interface.');
      allDownloads=[{project_id:'smoke',filename:'Aula_dublado_pt.mp4',rel_path:'Curso de teste/Módulo/Aula.mp4',size_mb:1,modified:Date.now()/1000,duration:125,url:'/api/file/smoke/output/aula.mp4',download_url:'/api/file/smoke/output/aula.mp4?download=1'}];
      lastJobs=[{id:1,project_id:'smoke',session_id:'smoke-session',filename:'Aula.mp4',rel_path:'Curso de teste/Módulo/Aula.mp4',status:'queued',progress:0}];
      lastDownloadsKey='';drawDownloads();lastQueueKey='';applyQueuePause({paused:false,active_paused:false});drawQueue();
      const names=Array.from(document.querySelectorAll('button')).map(button=>button.textContent.trim());
      for(const label of ['Excluir pasta','Cancelar pasta','Cancelar toda a fila','Pausar fila','Atualizações'])if(!names.includes(label))throw new Error('Controle ausente: '+label);
      applyQueuePause({paused:true,active_paused:true});drawQueue();
      if(document.getElementById('pauseQueue').textContent!=='Retomar fila'||document.getElementById('queuePauseNotice').hidden)throw new Error('Estado de pausa não foi exibido.');
      applyQueuePause({paused:false,active_paused:false});drawQueue();
      for(const id of ['voicePreview','editLesson','storageTools','podMonitor'])if(!document.getElementById(id))throw new Error('Ferramenta ausente: '+id);
      async function closeTool(tool){const closed=new Promise(resolve=>tool.addEventListener('close',resolve,{once:true}));tool.close();await closed;}
      await openStudio('smoke');
      let tool=document.querySelector('.studio-dialog');
      if(!tool||tool.querySelector('textarea')?.value!=='Fala de teste')throw new Error('Editor de fala não abriu.');
      await closeTool(tool);
      await openStorage();tool=document.querySelector('.studio-dialog');
      if(!tool||!tool.textContent.includes('estimados'))throw new Error('Limpeza não mostrou a estimativa.');await closeTool(tool);
      await openPodMonitor();tool=document.querySelector('.studio-dialog');if(!tool)throw new Error('Painel RunPod não abriu.');await closeTool(tool);
      // Pastas da Biblioteca: barra, filtro e os dois diálogos.
      libraryFolders={folders:[{id:'abcd1234',name:'NK',color:'#7FB6FF'}],courses:{'Curso de teste':'abcd1234'}};
      drawLibraryFolders();
      const chip=document.querySelector('[data-folder="abcd1234"]');
      if(!chip)throw new Error('Chip da pasta não apareceu.');
      chip.click();
      if(!document.getElementById('libraryFolders').textContent.includes('NK'))throw new Error('Filtro da pasta não foi aplicado.');
      if(!document.querySelector('.course-card')?.draggable)throw new Error('Cartão do curso não pode ser arrastado.');
      document.querySelector('[data-folder=""]').click();
      newLibraryFolder();tool=document.querySelector('dialog.folder-dialog');
      if(!tool||!tool.querySelector('input'))throw new Error('Diálogo de nova pasta não abriu.');await closeTool(tool);
      chooseLibraryFolder('Curso de teste');tool=document.querySelector('dialog.folder-dialog');
      if(!tool||!tool.textContent.includes('Sem pasta'))throw new Error('Diálogo de mover curso não abriu.');await closeTool(tool);
      // Duração por curso e reordenação manual.
      allDownloads.push({project_id:'smoke2',filename:'Outra_dublado_pt.mp4',rel_path:'Segundo curso/Modulo/B.mp4',size_mb:1,modified:Date.now()/1000,duration:3725,url:'#',download_url:'#'});
      lastDownloadsKey='';drawDownloads();
      if(!document.querySelector('.course-card')?.textContent.includes('2min'))throw new Error('Duração do curso não apareceu.');
      if(!Array.from(document.querySelectorAll('.course-card')).some(card=>card.textContent.includes('1h 02min')))throw new Error('Duração longa não apareceu.');
      reorderLibrary('Curso de teste','Segundo curso',true);
      if((loadPrefs().libOrder||[])[0]!=='Segundo curso')throw new Error('Ordem manual não foi salva.');
      // Arrasto: a imagem nativa é escondida e um cartão opaco segue o mouse.
      const dragCard=document.querySelector('.course-card');
      const transfer=new DataTransfer();let hiddenImage=null;
      const realSetDragImage=transfer.setDragImage.bind(transfer);
      transfer.setDragImage=(element,x,y)=>{hiddenImage=element;realSetDragImage(element,x,y)};
      dragCard.dispatchEvent(new DragEvent('dragstart',{dataTransfer:transfer,bubbles:true,cancelable:true,clientX:40,clientY:60}));
      const floating=document.querySelector('.drag-floating');
      if(!floating)throw new Error('Cartão flutuante do arrasto não apareceu.');
      if(Number(getComputedStyle(floating).opacity)<0.95)throw new Error('Cartão flutuante translúcido.');
      if(!(hiddenImage instanceof HTMLCanvasElement))throw new Error('A imagem nativa do arrasto não foi escondida.');
      document.dispatchEvent(new DragEvent('dragover',{dataTransfer:transfer,bubbles:true,cancelable:true,clientX:200,clientY:160}));
      if(floating.style.left!=='172px')throw new Error('Cartão flutuante não seguiu o mouse: '+floating.style.left);
      dragCard.dispatchEvent(new DragEvent('dragend',{dataTransfer:transfer,bubbles:true}));
      if(document.querySelector('.drag-floating'))throw new Error('Cartão flutuante ficou preso depois do arrasto.');
      libraryFolders={folders:[],courses:{}};activeLibraryFolder='';drawLibraryFolders();
      window.confirm=function(){throw new Error('Confirmação nativa inesperada.');};
      for(const action of [()=>removeLibraryFolder('Curso de teste'),()=>deleteDownload(allDownloads[0]),()=>cancelJobs(lastJobs,null,true)]){
        const pending=action();
        const dialog=document.querySelector('dialog.management-dialog');
        if(!dialog?.open||!dialog.matches(':modal'))throw new Error('Confirmação visual não abriu como modal.');
        if(document.activeElement!==dialog.querySelector('.management-dialog-cancel'))throw new Error('Foco inicial não está em Voltar.');
        if(getComputedStyle(dialog).backgroundColor!=='rgb(16, 21, 28)')throw new Error('Estilo da confirmação ausente.');
        if(await confirmManagement({title:'Duplicada'})!==false)throw new Error('Confirmação duplicada permitida.');
        dialog.querySelector('.management-dialog-cancel').click();await pending;
        if(document.querySelector('dialog.management-dialog'))throw new Error('Confirmação não foi removida.');
      }
      return true;
    })()`);
    if(!result)throw new Error('A interface não passou pela verificação.');
  }finally{server.closeAllConnections();await new Promise(resolve=>server.close(resolve));}
}

async function smokeUpdateDialogs(parent){
  const {createUpdateDialog}=require('./update-dialog.cjs');
  const samples=[
    {title:'Nova build do LuminaDub',message:'Uma atualização está disponível: 0.3.0-beta.3',detail:'Escolha quando instalar.',buttons:['Baixar atualização','Depois'],cancelId:1},
    {title:'Instalar atualização',message:'A atualização está pronta para instalar.',buttons:['Instalar agora','Depois'],cancelId:1},
    {type:'error',title:'Atualização não concluída',message:'Falha de teste <b>literal</b>'},
  ];
  for(let index=0;index<samples.length;index++){
    const sample=samples[index],test=createUpdateDialog(parent,sample);
    try{
      await test.ready;
      await test.window.webContents.executeJavaScript('window.updateDialogReady');
      const valid=await test.window.webContents.executeJavaScript(`Boolean(
        getComputedStyle(document.body).backgroundColor==='rgb(16, 21, 28)' &&
        document.activeElement.dataset.response===${JSON.stringify(String(sample.cancelId??0))} &&
        document.getElementById('message').textContent===${JSON.stringify(sample.message)} &&
        !document.querySelector('#message b') &&
        document.body.classList.contains('error')===${sample.type==='error'}
      )`);
      if(!valid)throw new Error('Janela de atualização sem estilo, conteúdo ou foco esperado.');
      if(index===1){
        test.window.webContents.sendInputEvent({type:'keyDown',keyCode:'Escape'});
        test.window.webContents.sendInputEvent({type:'keyUp',keyCode:'Escape'});
      }else await test.window.webContents.executeJavaScript("document.querySelector('[data-response=\"0\"]').click()").catch(error=>{if(!test.window.isDestroyed())throw error;});
      const result=await test.result;
      if(result.response!==(index===1?1:0))throw new Error('Resposta da atualização não foi propagada.');
    }finally{if(!test.window.isDestroyed())test.window.destroy();}
  }
}
module.exports={smokeInterface,smokeUpdateDialogs};
