'use strict';
const {contextBridge, ipcRenderer, webUtils} = require('electron');
contextBridge.exposeInMainWorld('luminadub', Object.freeze({
  getSetup:() => ipcRenderer.invoke('setup:get'),
  chooseFolder:() => ipcRenderer.invoke('setup:choose-folder'),
  install:(root, quality) => ipcRenderer.invoke('setup:install', root, quality),
  openApp:() => ipcRenderer.invoke('setup:open-app'),
  createShortcut:() => ipcRenderer.invoke('setup:shortcut'),
  openLogs:() => ipcRenderer.invoke('setup:logs'),
  openConnectionSettings:() => ipcRenderer.invoke('connection:settings'),
  getPodMonitor:() => ipcRenderer.invoke('runpod:monitor'),
  savePodMonitor:value => ipcRenderer.invoke('runpod:monitor-save',value),
  removePodMonitor:() => ipcRenderer.invoke('runpod:monitor-remove'),
  saveMonitorLimit:value => ipcRenderer.invoke('runpod:monitor-limit',value),
  getConnection:() => ipcRenderer.invoke('connection:get'),
  connectRemote:value => ipcRenderer.invoke('connection:connect', value),
  reconnectRemote:() => ipcRenderer.invoke('connection:reconnect'),
  useLocal:() => ipcRenderer.invoke('connection:local'),
  openRemoteGuide:() => ipcRenderer.invoke('connection:guide'),
  checkUpdates:() => ipcRenderer.invoke('updates:check'),
  getUpdateState:() => ipcRenderer.invoke('updates:state'),
  getAutoUpdates:() => ipcRenderer.invoke('updates:auto-get'),
  setAutoUpdates:enabled => ipcRenderer.invoke('updates:auto-set', enabled),
  setUploadState:busy => ipcRenderer.send('uploads:state',busy===true),
  notify:data => ipcRenderer.invoke('app:notify', data),
  // Caminho do vídeo no PC, para "Só assistir" tocar o arquivo sem copiar.
  filePath:file => { try { return webUtils.getPathForFile(file) || ''; } catch { return ''; } },
  onUpdateState:listener => {
    const handler=(_event,value)=>listener(value);
    ipcRenderer.on('updates:state',handler);
    return ()=>ipcRenderer.removeListener('updates:state',handler);
  },
  minimize:() => ipcRenderer.send('window:minimize'),
  close:() => ipcRenderer.send('window:close'),
  onProgress:listener => {
    const handler = (_event, value) => listener(value);
    ipcRenderer.on('setup:progress', handler);
    return () => ipcRenderer.removeListener('setup:progress', handler);
  },
}));
