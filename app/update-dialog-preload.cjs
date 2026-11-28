'use strict';
const {contextBridge,ipcRenderer}=require('electron');
contextBridge.exposeInMainWorld('updateDialog',Object.freeze({get:()=>ipcRenderer.invoke('update-dialog:get'),answer:index=>ipcRenderer.send('update-dialog:answer',index)}));
