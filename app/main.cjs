'use strict';
const {app, BrowserWindow, ipcMain, dialog, shell, safeStorage, Notification} = require('electron');
const {validateRemote, probeRemote, remoteHeaders} = require('./remote.cjs');
const {UpdateService} = require('./updates.cjs');
const {showUpdateDialog} = require('./update-dialog.cjs');
const {validateAccount,fetchPod} = require('./runpod-monitor.cjs');
const fs = require('node:fs');
const path = require('node:path');
const http = require('node:http');
const net = require('node:net');
const {spawn} = require('node:child_process');
const {pathToFileURL} = require('node:url');
const {Installer, STEPS, requirementsHash} = require('./installer.cjs');
const {qualityOptions} = require('./gpu-catalog.cjs');
const {layout, validateRoot, destinationRoot, prepareDirectories, runtimeEnvironment, inspectInstallation, readJson, writeJsonAtomic} = require('./environment.cjs');
const {inspectSystem, run} = require('./system.cjs');

let window;
let backendProcess;
let activeRoot;
let installer;
let opening = false;
let stopping = false;
let lastProgress = null;
let remoteConnection = null;
let remoteGpu = null;
let localOrigin = null;
let updateService;
let updatePromptOpen = false;
let uploadsInFlight = false;
const notifiedBuilds = new Set();
const backend = app.isPackaged ? path.join(process.resourcesPath, 'backend') : path.join(__dirname, '..', 'backend');
const installerPath = path.join(__dirname, 'installer.html');
const installerUrl = pathToFileURL(installerPath).href;
const bootUrl = pathToFileURL(path.join(__dirname, 'boot.html')).href;
const connectionPath = path.join(app.getPath('userData'), 'runpod-connection.json');
const connectionPage = path.join(__dirname, 'connection.html');
const connectionUrl = pathToFileURL(connectionPage).href;
const settingsPath = path.join(app.getPath('userData'), 'environment-location.json');

app.commandLine.appendSwitch('disable-http-cache');
if (!app.requestSingleInstanceLock()) app.quit();
else {
  app.on('second-instance', () => { if (window) { if (window.isMinimized()) window.restore(); window.focus(); } });
  app.whenReady().then(start).catch(error => { if(process.argv.includes('--smoke-test')){console.error(error.stack||error);app.exit(1);return;} dialog.showErrorBox('Não foi possível abrir o LuminaDub', error.message); app.quit(); });
}

function trusted(event) {
  if (!window || event.sender !== window.webContents || event.senderFrame !== window.webContents.mainFrame || event.senderFrame.url !== installerUrl) {
    throw new Error('Esta operação só está disponível na tela de instalação.');
  }
}
function trustedConnection(event) {
  if (!window || event.sender !== window.webContents || event.senderFrame !== window.webContents.mainFrame || event.senderFrame.url !== connectionUrl) throw new Error('Abra a tela de conexão para alterar o processamento.');
}
function trustedSettings(event) {
  if (!window || event.sender !== window.webContents || event.senderFrame !== window.webContents.mainFrame) throw new Error('Janela inválida.');
  const url=event.senderFrame.url;
  if (![installerUrl,connectionUrl].includes(url) && new URL(url).origin !== localOrigin && new URL(url).origin !== remoteConnection?.origin) throw new Error('Origem inválida.');
}
function savedRemote() {
  const saved=readJson(connectionPath);
  if (!saved?.encryptedToken || !safeStorage.isEncryptionAvailable()) return null;
  try {return validateRemote({url:saved.url,token:safeStorage.decryptString(Buffer.from(saved.encryptedToken,'base64'))});} catch {return null;}
}
const accountPath=path.join(app.getPath('userData'),'runpod-monitor.json');
const monitorHistoryPath=path.join(app.getPath('userData'),'runpod-monitor-history.json');
let podCache=null;
function readPodAccount(){
  const saved=readJson(accountPath);
  if(!saved||!safeStorage.isEncryptionAvailable())return null;
  try{return validateAccount({podId:saved.podId,apiKey:safeStorage.decryptString(Buffer.from(saved.key,'base64'))});}catch{return null;}
}
// Histórico do monitor: guarda amostras de gasto e o limite de aviso.
function readMonitorHistory(){
  const data=readJson(monitorHistoryPath);
  return {limit:Number.isFinite(data?.limit)?data.limit:null,alerted:data?.alerted||null,samples:Array.isArray(data?.samples)?data.samples:[]};
}
function monitorSummary(){
  const data=readMonitorHistory(),cut=Date.now()-24*3600*1000;
  const recent=data.samples.filter(s=>Number(s.t)>=cut);
  const estimates=recent.map(s=>s.estimate).filter(Number.isFinite);
  return {limit:data.limit,samples:data.samples.length,peak_24h:estimates.length?Math.max(...estimates):null,last_24h:estimates.length?estimates[estimates.length-1]:null};
}
function recordPodSample(status){
  try{
    const data=readMonitorHistory(),last=data.samples[data.samples.length-1];
    const sample={t:status.checked_at,podId:status.podId,status:status.status,rate:status.rate_usd_hour,estimate:status.estimate_usd};
    if(!last||sample.t-last.t>=60000||last.status!==sample.status)data.samples.push(sample);
    data.samples=data.samples.filter(s=>sample.t-Number(s.t)<7*24*3600*1000).slice(-500);
    writeJsonAtomic(monitorHistoryPath,data);
    if(Number.isFinite(data.limit)&&Number.isFinite(status.estimate_usd)&&status.status==='RUNNING'&&status.estimate_usd>=data.limit){
      // Um aviso por faixa de gasto: não fica apitando a cada amostra.
      const key=status.podId+':'+Math.floor(status.estimate_usd/data.limit);
      if(data.alerted!==key){
        data.alerted=key;writeJsonAtomic(monitorHistoryPath,data);
        if(Notification.isSupported())new Notification({title:'Gasto do RunPod',body:'O Pod '+status.podId+' passou de US$ '+data.limit.toFixed(2)+' (estimado US$ '+status.estimate_usd.toFixed(2)+').'}).show();
      }
    }
  }catch{/* o monitor nunca pode derrubar o app */}
}
function startMonitorWatch(){
  const tick=async()=>{
    const account=readPodAccount();if(!account)return;
    try{const status=await fetchPod(account);podCache=status;recordPodSample(status);}catch{/* Pod desligado ou sem rede */}
  };
  const first=setTimeout(tick,30000),recurring=setInterval(tick,5*60*1000);
  first.unref?.();recurring.unref?.();
}
async function showConnections() {
  window.setResizable(true); window.setSize(1060,780);
  await window.loadFile(connectionPage);
}
async function openRemote(input, remember=false) {
  if (installer.running || opening) throw new Error('Aguarde a operação atual terminar.');
  const connection=validateRemote(input);
  if (remember && !safeStorage.isEncryptionAvailable()) throw new Error('A proteção de credenciais do Windows não está disponível. Desmarque “Lembrar conexão” para usar somente nesta sessão.');
  await probeRemote(connection);
  // Com o ambiente local instalado: modo misto. A fila e a biblioteca continuam
  // neste PC e só a dublagem vai para a GPU do Pod (backend/remote_gpu.py).
  if (inspectInstallation(activeRoot, requirementsHash(backend)).ready) {
    if (uploadsInFlight) throw new Error('Aguarde o envio dos vídeos terminar antes de trocar o processamento.');
    const previous=remoteGpu;
    remoteGpu=connection; remoteConnection=null;
    await stopBackend(); localOrigin=null;
    try { await openBackend(); }
    catch (error) { remoteGpu=previous; throw error; }
    window.setTitle('LuminaDub — GPU RunPod');
    if (remember) writeJsonAtomic(connectionPath,{mode:'runpod',url:connection.origin,encryptedToken:safeStorage.encryptString(connection.token).toString('base64')});
    return;
  }
  if (backendProcess && localOrigin) {
    const response=await fetch(localOrigin+'/api/jobs',{signal:AbortSignal.timeout(5000)});
    if (!response.ok) throw new Error('Não foi possível conferir sua fila local. Tente novamente.');
    const jobs=(await response.json()).jobs||[];
    if (jobs.some(job=>['queued','running'].includes(job.status))) throw new Error('Conclua a fila local antes de trocar o processamento.');
  }
  await stopBackend(); localOrigin=null;
  remoteConnection=connection;
  try {
    window.setResizable(true); window.setSize(1340,900); window.setTitle('LuminaDub — RunPod');
    await window.loadURL(connection.origin);
    if (remember) writeJsonAtomic(connectionPath,{mode:'runpod',url:connection.origin,encryptedToken:safeStorage.encryptString(connection.token).toString('base64')});
  } catch {
    remoteConnection=null;
    await showConnections();
    throw new Error('O serviço respondeu, mas a interface não abriu. Confira o servidor no Pod.');
  }
}
function progress(value) {
  lastProgress = value;
  if (window && !window.isDestroyed()) {
    window.webContents.send('setup:progress', value);
    window.setProgressBar(value.state === 'installing' ? value.percent / 100 : -1);
  }
}
function readAutoUpdates() { return readJson(settingsPath)?.autoUpdates !== false; }
function remember(root) {
  activeRoot = validateRoot(root);
  // Only this small location pointer lives in the Windows profile. Runtime/data do not.
  writeJsonAtomic(settingsPath, {...(readJson(settingsPath) || {}), root:activeRoot});
}
function sendUpdateState(state) {
  if(window&&!window.isDestroyed())window.webContents.send('updates:state',state);
}
async function queueIsIdle() {
  if(installer.running||opening||uploadsInFlight)return false;
  if(!backendProcess||!localOrigin)return true;
  const response=await fetch(localOrigin+'/api/jobs',{signal:AbortSignal.timeout(5000)});
  if(!response.ok)throw new Error('Não foi possível verificar a fila local.');
  const data=await response.json();
  if(!Array.isArray(data.jobs))throw new Error('Não foi possível verificar a fila local.');
  return !data.jobs.some(job=>['queued','running'].includes(job.status));
}
async function installPreparedUpdate() {
  if(!await queueIsIdle()){
    await showUpdateDialog(window,{type:'info',title:'Atualização pronta',message:'Conclua ou cancele a fila local antes de instalar.',detail:'O instalador já foi baixado. Clique em Atualizações quando a fila estiver parada.'});
    return;
  }
  const choice=await showUpdateDialog(window,{type:'question',title:'Instalar atualização',message:'A atualização está pronta para instalar.',detail:'O LuminaDub será fechado e o instalador será aberto. O ambiente, modelos e vídeos serão preservados. Um Pod conectado continuará ligado no RunPod.',buttons:['Instalar agora','Depois'],defaultId:0,cancelId:1});
  if(choice.response!==0)return;
  const filename=await updateService.verifiedInstaller();
  // Recheck after the dialog: a renderer may have started a job meanwhile.
  if(!await queueIsIdle())throw new Error('A fila local foi iniciada. Conclua ou cancele antes de atualizar.');
  await stopBackend();await installer.cancel();
  await new Promise((resolve,reject)=>{
    const child=spawn(filename,[],{detached:true,stdio:'ignore',windowsHide:false,shell:false});
    child.once('error',reject);child.once('spawn',()=>{child.unref();resolve();});
  });
  stopping=true;app.quit();
}
async function checkForUpdates(manual=false) {
  if(updatePromptOpen)return updateService.state;
  try{
    if(updateService.state.phase==='ready'&&manual){updatePromptOpen=true;await installPreparedUpdate();return updateService.state;}
    const state=await updateService.check();
    if(state.phase==='current'&&manual)await showUpdateDialog(window,{type:'info',title:'LuminaDub atualizado',message:'Você já está na build mais recente disponível.'});
    if(!['available','ready'].includes(state.phase)||(!manual&&notifiedBuilds.has(state.buildId)))return state;
    notifiedBuilds.add(state.buildId);updatePromptOpen=true;
    if(state.phase!=='ready'){
      const choice=await showUpdateDialog(window,{type:'info',title:'Nova build do LuminaDub',message:'Uma atualização está disponível: '+state.version,detail:'Baixe a nova build e escolha quando instalar. A instalação aguarda a fila local ficar parada.',buttons:['Baixar atualização','Depois'],defaultId:0,cancelId:1});
      if(choice.response!==0)return state;
      await updateService.fetchInstaller(path.join(activeRoot,'downloads','updates'));
    }
    await installPreparedUpdate();
    return updateService.state;
  }catch(error){
    if(manual)await showUpdateDialog(window,{type:'error',title:'Atualização não concluída',message:error.message});
    return updateService.report({phase:'error',error:error.message});
  }finally{updatePromptOpen=false;}
}
async function start() {
  if (process.platform === 'win32') app.setAppUserModelId('app.luminadub.desktop');
  const portableDir = process.env.PORTABLE_EXECUTABLE_DIR;
  const nearbyRoot = portableDir && fs.existsSync(path.join(portableDir, 'install.json')) ? portableDir : null;
  activeRoot = nearbyRoot || readJson(settingsPath)?.root || path.join(app.getPath('home'), 'LuminaDub');
  activeRoot = validateRoot(activeRoot);
  if (fs.existsSync(activeRoot)) {
    const sessionDir = path.join(activeRoot,'cache','electron');
    fs.mkdirSync(sessionDir,{recursive:true});
    app.setPath('sessionData', sessionDir);
  }
  window = new BrowserWindow({width:1000,height:720,minWidth:780,minHeight:600,icon:path.join(__dirname,'icon.png'),backgroundColor:'#08090b',titleBarStyle:'hidden',titleBarOverlay:{color:'#08090b',symbolColor:'#c9d1d9',height:34},show:false,
    webPreferences:{preload:path.join(__dirname, 'preload.cjs'),contextIsolation:true,nodeIntegration:false,sandbox:true,webSecurity:true}});
  window.removeMenu();
  window.webContents.on('did-navigate',()=>{uploadsInFlight=false;});
  window.once('ready-to-show', () => window.show());
  window.webContents.session.webRequest.onBeforeSendHeaders((details, callback) => {
    callback({requestHeaders:remoteHeaders(details.url,details.requestHeaders,remoteConnection)});
  });
  window.webContents.setWindowOpenHandler(({url}) => {
    if (url.startsWith('https://github.com/dythz/luminadub')) shell.openExternal(url);
    return {action:'deny'};
  });
  window.webContents.on('will-navigate', (event, url) => {
    const current = window.webContents.getURL();
    if (![installerUrl,bootUrl,connectionUrl].includes(url) && !(current.startsWith('http://127.0.0.1:') && new URL(url).origin === new URL(current).origin) && new URL(url).origin !== remoteConnection?.origin) event.preventDefault();
  });
  installer = new Installer(backend, progress);
  const build=readJson(path.join(__dirname,'build-info.json'))||{version:app.getVersion(),buildId:'local',buildTime:'1970-01-01'};
  updateService=new UpdateService(build,{onState:sendUpdateState});
  registerIpc();
  window.on('close', event => {
    if (installer.running && !stopping) {
      const answer = dialog.showMessageBoxSync(window, {type:'question',buttons:['Continuar instalando','Sair'],defaultId:0,cancelId:0,title:'Instalação em andamento',message:'O ambiente ainda está sendo preparado.',detail:'Ao sair, você poderá tentar novamente. Etapas concluídas serão reaproveitadas.'});
      if (answer === 0) { event.preventDefault(); return; }
    }
  });
  if (process.argv.includes('--smoke-test')) {
    // 3 min: abrir o Electron empacotado num runner do CI às vezes demora.
    const smokeTimeout=setTimeout(()=>{console.error('Smoke test excedeu 180 segundos.');app.exit(1);},180000);smokeTimeout.unref();
    console.log('Smoke: instalador');
    await window.loadFile(installerPath);
    const valid = await window.webContents.executeJavaScript('Boolean(document.querySelector("h1") && document.querySelector("#choose-folder") && document.querySelector("#primary-action") && window.luminadub)');
    if (!valid) throw new Error('A interface do instalador não passou pela verificação.');
    console.log('Smoke: conexão');
    await window.loadFile(connectionPage);
    const remoteValid=await window.webContents.executeJavaScript('Boolean(document.querySelector("#remote-url") && document.querySelector("#remote-token") && window.luminadub.connectRemote)');
    if (!remoteValid) throw new Error('A interface de conexão não passou pela verificação.');
    console.log('Smoke: avisos de atualização');
    await require('./smoke.cjs').smokeUpdateDialogs(window);
    console.log('Smoke: biblioteca, fila e pausa');
    await require('./smoke.cjs').smokeInterface(window,backend,url=>{localOrigin=url;});
    console.log('LuminaDub installer smoke test OK');
    app.exit(0);
  }
  else if (readJson(connectionPath)?.mode === 'runpod') {
    const saved=savedRemote();
    try {if (!saved) throw new Error('Conexão não encontrada.');await openRemote({url:saved.origin,token:saved.token});}
    catch {await showConnections();}
  }
  else if (inspectInstallation(activeRoot, requirementsHash(backend)).ready && inspectInstallation(activeRoot).manifest?.qualityReviewed === true) {
    try { await openBackend(); } catch { /* installer screen already displays the recoverable startup error */ }
  }
  else await window.loadFile(installerPath);
  if(app.isPackaged&&!process.argv.includes('--smoke-test')){
    // A pessoa pode desligar o aviso automático; o botão Atualizações continua.
    const first=setTimeout(()=>{if(readAutoUpdates())checkForUpdates(false)},3000);first.unref();
    const recurring=setInterval(()=>{if(readAutoUpdates())checkForUpdates(false)},6*60*60*1000);recurring.unref();
  }
}

function registerIpc() {
  ipcMain.handle('runpod:monitor-save',async(event,input)=>{
    trustedConnection(event);
    if(!safeStorage.isEncryptionAvailable())throw new Error('A proteção de credenciais do Windows está indisponível.');
    const account=validateAccount(input);const status=await fetchPod(account);
    writeJsonAtomic(accountPath,{podId:account.podId,key:safeStorage.encryptString(account.apiKey).toString('base64')});podCache=status;recordPodSample(status);
    return {...status,monitor:monitorSummary()};
  });
  ipcMain.handle('runpod:monitor-remove',event=>{trustedConnection(event);fs.unlinkSync(accountPath);podCache=null;return {ok:true};});
  ipcMain.handle('runpod:monitor-limit',(event,limit)=>{
    trustedConnection(event);
    const value=limit===''||limit===null?null:Number(limit);
    if(value!==null&&(!Number.isFinite(value)||value<0||value>10000))throw new Error('Informe um limite em dólares válido.');
    const data=readMonitorHistory();data.limit=value;data.alerted=null;writeJsonAtomic(monitorHistoryPath,data);
    return {limit:value};
  });
  ipcMain.handle('runpod:monitor',async event=>{
    trustedSettings(event);const account=readPodAccount();
    if(!account)return {configured:false};
    if(remoteConnection&&!new URL(remoteConnection.origin).hostname.startsWith(account.podId+'-'))return {configured:false,mismatch:true};
    if(podCache&&Date.now()-podCache.checked_at<30000)return {...podCache,monitor:monitorSummary()};
    podCache=await fetchPod(account);recordPodSample(podCache);
    return {...podCache,monitor:monitorSummary()};
  });
  startMonitorWatch();
  ipcMain.handle('app:notify',(event,data)=>{
    trustedSettings(event);
    const title=String(data?.title||'LuminaDub').slice(0,80),body=String(data?.body||'').slice(0,240);
    if(Notification.isSupported())new Notification({title,body}).show();
    return {ok:true};
  });
  ipcMain.on('uploads:state',(event,busy)=>{try{trustedSettings(event);uploadsInFlight=busy===true;}catch{}});
  ipcMain.handle('updates:check',event=>{trustedSettings(event);return checkForUpdates(true);});
  ipcMain.handle('updates:auto-get',event=>{trustedConnection(event);return {enabled:readAutoUpdates()};});
  ipcMain.handle('updates:auto-set',(event,enabled)=>{
    trustedConnection(event);
    if(typeof enabled!=='boolean')throw new Error('Valor inválido.');
    writeJsonAtomic(settingsPath,{...(readJson(settingsPath) || {}),autoUpdates:enabled});
    return {enabled};
  });
  ipcMain.handle('updates:state',event=>{trustedSettings(event);return updateService.state;});
  ipcMain.handle('connection:settings',async event=>{trustedSettings(event);await showConnections();return {ok:true};});
  ipcMain.handle('connection:get',event=>{trustedConnection(event);const saved=readJson(connectionPath);return {url:saved?.url||'',saved:!!savedRemote()};});
  ipcMain.handle('connection:connect',async(event,input)=>{trustedConnection(event);try{await openRemote(input,input?.remember===true);if(input?.remember!==true){const saved=readJson(connectionPath);if(saved)writeJsonAtomic(connectionPath,{...saved,mode:'local'});}return {ok:true};}catch(error){return {ok:false,error:error.message};}});
  ipcMain.handle('connection:reconnect',async event=>{trustedConnection(event);try{const saved=savedRemote();if(!saved)throw new Error('Conexão salva indisponível. Informe o token novamente.');await openRemote({url:saved.origin,token:saved.token});return {ok:true};}catch(error){return {ok:false,error:error.message};}});
  ipcMain.handle('connection:local',async event=>{
    trustedConnection(event);
    remoteConnection=null;
    const saved=readJson(connectionPath);if(saved)writeJsonAtomic(connectionPath,{...saved,mode:'local'});
    try {
      if(remoteGpu){
        if(uploadsInFlight)throw new Error('Aguarde o envio dos vídeos terminar antes de trocar o processamento.');
        remoteGpu=null;await stopBackend();localOrigin=null;await openBackend();
      }
      else if(backendProcess&&localOrigin){window.setSize(1340,900);await window.loadURL(localOrigin);}
      else if(inspectInstallation(activeRoot,requirementsHash(backend)).ready)await openBackend();
      else await window.loadFile(installerPath);
      return {ok:true};
    }catch(error){return {ok:false,error:error.message};}
  });
  ipcMain.handle('connection:guide',event=>{trustedConnection(event);return shell.openExternal('https://github.com/dythz/luminadub/blob/main/runpod/GUIA.md');});
  ipcMain.handle('setup:get', async event => {
    trusted(event);
    const system = await inspectSystem(activeRoot), installation = inspectInstallation(activeRoot,requirementsHash(backend));
    return {root:activeRoot,system,qualities:qualityOptions(system.gpu),installedQuality:installation.manifest?.complete ? (installation.manifest.qwenModel || '1.7B') : null,reviewVoice:installation.ready && installation.manifest?.qualityReviewed !== true,steps:STEPS,progress:lastProgress,ready:installation.ready};
  });
  ipcMain.handle('setup:choose-folder', async event => {
    trusted(event);
    if (installer.running) throw new Error('Aguarde a instalação terminar.');
    const choice = await dialog.showOpenDialog(window, {title:'Escolha onde ficará o ambiente LuminaDub',defaultPath:activeRoot,properties:['openDirectory','createDirectory']});
    if (choice.canceled) return null;
    const selected = choice.filePaths[0];
    const isEnvironment = fs.existsSync(path.join(selected, 'install.json'));
    const root = destinationRoot(selected, isEnvironment);
    remember(root);
    const system = await inspectSystem(root), installation = inspectInstallation(root, requirementsHash(backend));
    return {root,system,qualities:qualityOptions(system.gpu),installedQuality:installation.manifest?.complete ? (installation.manifest.qwenModel || '1.7B') : null,ready:installation.ready};
  });
  ipcMain.handle('setup:install', async (event, root, quality) => {
    trusted(event);
    if (opening) return {ok:false,error:'O aplicativo já está iniciando.'};
    try {
      // Accept only the path selected through the trusted dialog, never arbitrary renderer input.
      if (root !== activeRoot) throw new Error('Escolha a pasta pelo botão Alterar.');
      remember(root);
      await installer.install(root, typeof quality === 'string' ? quality : undefined);
      return {ok:true};
    } catch (error) { return {ok:false,error:error.message}; }
  });
  ipcMain.handle('setup:open-app', async event => {
    trusted(event);
    // Opening the app from this screen means the voice quality was seen.
    const manifestPath = layout(activeRoot).manifest, manifest = readJson(manifestPath);
    if (manifest?.complete && manifest.qualityReviewed !== true) writeJsonAtomic(manifestPath, {...manifest, qualityReviewed:true});
    try { await openBackend(); return {ok:true}; } catch (error) { return {ok:false,error:error.message}; }
  });
  ipcMain.handle('setup:shortcut', event => {
    trusted(event);
    const executable = process.env.PORTABLE_EXECUTABLE_FILE || process.execPath;
    return shell.writeShortcutLink(path.join(app.getPath('desktop'), 'LuminaDub.lnk'), 'create', {target:executable,cwd:path.dirname(executable),description:'Abrir o LuminaDub'});
  });
  ipcMain.handle('setup:logs', event => { trusted(event); return shell.openPath(path.join(activeRoot, 'logs')); });
  ipcMain.on('window:minimize', event => { trusted(event); window.minimize(); });
  ipcMain.on('window:close', event => { trusted(event); window.close(); });
}

function availablePort() {
  return new Promise((resolve,reject) => {
    const server = net.createServer();
    server.once('error', reject);
    server.listen(0,'127.0.0.1', () => { const port = server.address().port; server.close(error => error ? reject(error) : resolve(port)); });
  });
}
function health(url) {
  return new Promise(resolve => {
    const request = http.get(url, response => { response.resume(); resolve(response.statusCode === 200); });
    request.setTimeout(1500, () => request.destroy());
    request.once('error', () => resolve(false));
  });
}
async function openBackend() {
  if (opening) return;
  if (!inspectInstallation(activeRoot, requirementsHash(backend)).ready) throw new Error('Prepare o ambiente antes de abrir o aplicativo.');
  opening = true;
  try {
    const locations = prepareDirectories(activeRoot);
    await window.loadFile(path.join(__dirname, 'boot.html'));
    const port = await availablePort();
    const env = {...runtimeEnvironment(activeRoot),DUB_PORT:String(port),DUB_DESKTOP:'1',
      ...(remoteGpu?{DUB_REMOTE_GPU_URL:remoteGpu.origin,DUB_REMOTE_GPU_TOKEN:remoteGpu.token}:{})};
    const log = fs.createWriteStream(path.join(activeRoot,'logs','backend.log'),{flags:'a'});
    const stamp = () => new Date().toTimeString().slice(0,8);
    log.write(`\n${stamp()} [desktop] Iniciando o motor na porta ${port}...\n`);
    backendProcess = spawn(locations.python,[path.join(backend,'server.py')],{cwd:backend,env,windowsHide:true,shell:false,stdio:['ignore','pipe','pipe']});
    let error = null;
    backendProcess.stdout.pipe(log, {end:false});
    backendProcess.stderr.pipe(log, {end:false});
    backendProcess.once('error', value => { error = value; });
    const runningBackend = backendProcess;
    backendProcess.once('close', code => {
      log.end();
      if (backendProcess !== runningBackend) return;
      backendProcess = null;
      if (!stopping && !opening) {
        progress({state:'error',phase:'startup',message:`O motor de dublagem encerrou (código ${code}). Seus vídeos continuam salvos. Consulte os registros e tente abrir de novo.`});
        window.setSize(1000,720); window.setResizable(false); window.loadFile(installerPath);
      }
    });
    const url = `http://127.0.0.1:${port}`;
    localOrigin = url;
    // Em HD ou disco ocupado (downloads, outro upload), carregar o PyTorch a frio
    // pode passar de 3 minutos. Enquanto o processo estiver vivo, continua esperando.
    const started = Date.now();
    const deadline = started + 10 * 60000;
    while (!await health(`${url}/api/config`)) {
      if (error) throw error;
      if (!backendProcess || backendProcess.exitCode !== null) throw new Error('O motor não conseguiu iniciar. Consulte os registros.');
      if (Date.now() > deadline) {
        log.write(`${stamp()} [desktop] O motor não respondeu em 10 minutos.\n`);
        throw new Error('O motor demorou demais para iniciar (10 min). Feche programas que estejam usando muito o disco e tente de novo.');
      }
      await new Promise(resolve => setTimeout(resolve, 300));
    }
    log.write(`${stamp()} [desktop] Motor pronto em ${Math.round((Date.now()-started)/1000)}s.\n`);
    window.setResizable(true);
    window.setSize(1340,900);
    window.setMinimumSize(800,600);
    // Native title bar is available in app view, where installer IPC is intentionally blocked.
    window.setTitle('LuminaDub');
    await window.loadURL(url);
    // A frameless app must retain a close action without exposing desktop IPC to course content.
    window.setMenuBarVisibility(false);
    window.webContents.on('before-input-event', (_event,input) => {
      if (input.type === 'keyDown' && input.key === 'F11') window.setFullScreen(!window.isFullScreen());
    });
  } catch (error) {
    await stopBackend();
    progress({state:'error',phase:'startup',message:error.message});
    await window.loadFile(installerPath);
    throw error;
  } finally { opening = false; }
}
async function stopBackend() {
  const child = backendProcess;
  backendProcess = null;
  if (!child || child.exitCode !== null) return;
  if (process.platform === 'win32') await run('taskkill.exe',['/PID',String(child.pid),'/T','/F'],{timeout:15000}).catch(() => {});
  else child.kill();
}
app.on('window-all-closed', () => app.quit());
app.on('before-quit', event => {
  if (!stopping) { event.preventDefault(); stopping = true; Promise.all([stopBackend(), installer?.cancel()]).finally(() => app.quit()); }
});
