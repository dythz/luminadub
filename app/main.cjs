'use strict';
const {app, BrowserWindow, ipcMain, dialog, shell} = require('electron');
const fs = require('node:fs');
const path = require('node:path');
const http = require('node:http');
const net = require('node:net');
const {spawn} = require('node:child_process');
const {pathToFileURL} = require('node:url');
const {Installer, STEPS, requirementsHash} = require('./installer.cjs');
const {layout, validateRoot, destinationRoot, prepareDirectories, runtimeEnvironment, inspectInstallation, readJson, writeJsonAtomic} = require('./environment.cjs');
const {inspectSystem, run} = require('./system.cjs');

let window;
let backendProcess;
let activeRoot;
let installer;
let opening = false;
let stopping = false;
let lastProgress = null;
const backend = app.isPackaged ? path.join(process.resourcesPath, 'backend') : path.join(__dirname, '..', 'backend');
const installerPath = path.join(__dirname, 'installer.html');
const installerUrl = pathToFileURL(installerPath).href;
const bootUrl = pathToFileURL(path.join(__dirname, 'boot.html')).href;
const settingsPath = path.join(app.getPath('userData'), 'environment-location.json');

app.commandLine.appendSwitch('disable-http-cache');
if (!app.requestSingleInstanceLock()) app.quit();
else {
  app.on('second-instance', () => { if (window) { if (window.isMinimized()) window.restore(); window.focus(); } });
  app.whenReady().then(start).catch(error => { dialog.showErrorBox('Não foi possível abrir o LuminaDub', error.message); app.quit(); });
}

function trusted(event) {
  if (!window || event.sender !== window.webContents || event.senderFrame !== window.webContents.mainFrame || event.senderFrame.url !== installerUrl) {
    throw new Error('Esta operação só está disponível na tela de instalação.');
  }
}
function progress(value) {
  lastProgress = value;
  if (window && !window.isDestroyed()) {
    window.webContents.send('setup:progress', value);
    window.setProgressBar(value.state === 'installing' ? value.percent / 100 : -1);
  }
}
function remember(root) {
  activeRoot = validateRoot(root);
  // Only this small location pointer lives in the Windows profile. Runtime/data do not.
  writeJsonAtomic(settingsPath, {root:activeRoot});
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
  window.once('ready-to-show', () => window.show());
  window.webContents.setWindowOpenHandler(({url}) => {
    if (url.startsWith('https://github.com/dythz/luminadub')) shell.openExternal(url);
    return {action:'deny'};
  });
  window.webContents.on('will-navigate', (event, url) => {
    const current = window.webContents.getURL();
    if (url !== installerUrl && url !== bootUrl && !(current.startsWith('http://127.0.0.1:') && new URL(url).origin === new URL(current).origin)) event.preventDefault();
  });
  installer = new Installer(backend, progress);
  registerIpc();
  window.on('close', event => {
    if (installer.running && !stopping) {
      const answer = dialog.showMessageBoxSync(window, {type:'question',buttons:['Continuar instalando','Sair'],defaultId:0,cancelId:0,title:'Instalação em andamento',message:'O ambiente ainda está sendo preparado.',detail:'Ao sair, você poderá tentar novamente. Etapas concluídas serão reaproveitadas.'});
      if (answer === 0) { event.preventDefault(); return; }
    }
  });
  if (process.argv.includes('--smoke-test')) {
    await window.loadFile(installerPath);
    const valid = await window.webContents.executeJavaScript('Boolean(document.querySelector("h1") && document.querySelector("#choose-folder") && document.querySelector("#primary-action") && window.luminadub)');
    if (!valid) throw new Error('A interface do instalador não passou pela verificação.');
    await window.loadFile(path.join(backend, 'static', 'index.html'));
    const playerHidden = await window.webContents.executeJavaScript('getComputedStyle(document.getElementById("playerSection")).display === "none"');
    if (!playerHidden) throw new Error('O player fechado está cobrindo os controles da interface.');
    console.log('LuminaDub installer smoke test OK');
    app.exit(0);
  }
  else if (inspectInstallation(activeRoot, requirementsHash(backend)).ready) {
    try { await openBackend(); } catch { /* installer screen already displays the recoverable startup error */ }
  }
  else await window.loadFile(installerPath);
}

function registerIpc() {
  ipcMain.handle('setup:get', async event => {
    trusted(event);
    return {root:activeRoot,system:await inspectSystem(activeRoot),steps:STEPS,progress:lastProgress,ready:inspectInstallation(activeRoot,requirementsHash(backend)).ready};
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
    return {root,system:await inspectSystem(root),ready:inspectInstallation(root, requirementsHash(backend)).ready};
  });
  ipcMain.handle('setup:install', async (event, root) => {
    trusted(event);
    if (opening) return {ok:false,error:'O aplicativo já está iniciando.'};
    try {
      // Accept only the path selected through the trusted dialog, never arbitrary renderer input.
      if (root !== activeRoot) throw new Error('Escolha a pasta pelo botão Alterar.');
      remember(root);
      await installer.install(root);
      return {ok:true};
    } catch (error) { return {ok:false,error:error.message}; }
  });
  ipcMain.handle('setup:open-app', async event => {
    trusted(event);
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
    const env = {...runtimeEnvironment(activeRoot),DUB_PORT:String(port),DUB_DESKTOP:'1'};
    const log = fs.createWriteStream(path.join(activeRoot,'logs','backend.log'),{flags:'a'});
    backendProcess = spawn(locations.python,[path.join(backend,'server.py')],{cwd:backend,env,windowsHide:true,shell:false,stdio:['ignore','pipe','pipe']});
    let error = null;
    backendProcess.stdout.pipe(log, {end:false});
    backendProcess.stderr.pipe(log, {end:false});
    backendProcess.once('error', value => { error = value; });
    backendProcess.once('close', code => {
      log.end();
      backendProcess = null;
      if (!stopping && !opening) {
        progress({state:'error',phase:'startup',message:`O motor de dublagem encerrou (código ${code}). Seus vídeos continuam salvos. Consulte os registros e tente abrir de novo.`});
        window.setSize(1000,720); window.setResizable(false); window.loadFile(installerPath);
      }
    });
    const url = `http://127.0.0.1:${port}`;
    const deadline = Date.now() + 180000;
    while (!await health(`${url}/api/config`)) {
      if (error) throw error;
      if (!backendProcess || backendProcess.exitCode !== null) throw new Error('O motor não conseguiu iniciar. Consulte os registros.');
      if (Date.now() > deadline) throw new Error('O motor demorou demais para iniciar. Consulte os registros.');
      await new Promise(resolve => setTimeout(resolve, 300));
    }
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
