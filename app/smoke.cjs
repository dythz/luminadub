'use strict';
const http=require('node:http');
const fs=require('node:fs');
const path=require('node:path');
async function smokeInterface(window,backend,setOrigin){
  const responses={'/api/jobs':{jobs:[]},'/api/downloads':{videos:[]},'/api/playback':{lessons:{}},'/api/config':{},'/api/warmup':{state:'ready',steps:[]},'/api/gpu':{}};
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
      allDownloads=[{project_id:'smoke',filename:'Aula_dublado_pt.mp4',rel_path:'Curso de teste/Módulo/Aula.mp4',size_mb:1,modified:Date.now()/1000,url:'/api/file/smoke/output/aula.mp4',download_url:'/api/file/smoke/output/aula.mp4?download=1'}];
      lastJobs=[{id:1,project_id:'smoke',session_id:'smoke-session',filename:'Aula.mp4',rel_path:'Curso de teste/Módulo/Aula.mp4',status:'queued',progress:0}];
      lastDownloadsKey='';drawDownloads();lastQueueKey='';drawQueue();
      const names=Array.from(document.querySelectorAll('button')).map(button=>button.textContent.trim());
      for(const label of ['Excluir pasta','Cancelar pasta','Cancelar toda a fila','Atualizações'])if(!names.includes(label))throw new Error('Controle ausente: '+label);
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
module.exports={smokeInterface};
