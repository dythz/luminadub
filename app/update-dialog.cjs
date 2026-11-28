'use strict';
const {BrowserWindow,ipcMain,screen}=require('electron');
const path=require('node:path');
const {pathToFileURL}=require('node:url');
let active=null;
function createUpdateDialog(parent,options){
  if(active)throw new Error('Uma confirmação de atualização já está aberta.');
  const area=screen.getDisplayMatching(parent.getBounds()).workArea;
  const child=new BrowserWindow({parent,modal:true,width:Math.min(500,area.width-32),height:Math.min(430,area.height-32),frame:false,resizable:false,show:false,backgroundColor:'#10151c',title:'LuminaDub — Atualização',icon:path.join(__dirname,'icon.png'),webPreferences:{preload:path.join(__dirname,'update-dialog-preload.cjs'),contextIsolation:true,nodeIntegration:false,sandbox:true}});
  active=child;child.removeMenu();
  const url=pathToFileURL(path.join(__dirname,'update-dialog.html')).href;
  const buttons=options.buttons||['Entendi'];
  const cancelId=options.cancelId??(buttons.length-1);
  const valid=event=>event.sender===child.webContents&&event.senderFrame===child.webContents.mainFrame&&event.senderFrame.url===url;
  const ready=new Promise((resolve,reject)=>{
    child.webContents.once('did-finish-load',resolve);
    child.webContents.once('did-fail-load',(_event,code,description)=>reject(new Error(description+' ('+code+')')));
  });
  let settled=false;
  const result=new Promise(resolve=>{
    const finish=response=>{
      if(settled)return;settled=true;
      ipcMain.removeHandler('update-dialog:get');ipcMain.removeListener('update-dialog:answer',answer);
      active=null;resolve({response});if(!child.isDestroyed())child.close();
    };
    const answer=(event,index)=>{if(valid(event)&&Number.isInteger(index)&&index>=0&&index<buttons.length)finish(index);};
    ipcMain.handle('update-dialog:get',event=>{if(!valid(event))throw new Error('Janela inválida.');return {title:options.title,message:options.message,detail:options.detail||'',type:options.type||'info',buttons,cancelId};});
    ipcMain.on('update-dialog:answer',answer);
    child.once('closed',()=>finish(cancelId));
  });
  child.webContents.setWindowOpenHandler(()=>({action:'deny'}));
  child.webContents.on('will-navigate',event=>event.preventDefault());
  child.once('ready-to-show',()=>{if(!child.isDestroyed()){child.show();child.focus();}});
  child.loadURL(url).catch(()=>{if(!child.isDestroyed())child.close();});
  return {window:child,ready,result};
}
async function showUpdateDialog(parent,options){return createUpdateDialog(parent,options).result;}
module.exports={showUpdateDialog,createUpdateDialog};
