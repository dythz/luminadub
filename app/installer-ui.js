'use strict';
const $ = id => document.getElementById(id);
const bridge = window.luminadub;
document.getElementById('use-cloud').addEventListener('click',()=>bridge?.openConnectionSettings());
let selectedRoot = '';
let state = 'checking';
let busy = false;
let canInstall = false;
const formatGb = value => `${Math.round(value).toLocaleString('pt-BR')} GB`;
function showSystem(system) {
  $('gpu-name').textContent = system.gpu ? system.gpu.name : 'Sem GPU NVIDIA — a dublagem usará a CPU';
  $('gpu-memory').textContent = system.gpu ? `${(system.gpu.memoryMb / 1024).toFixed(0)} GB` : 'Mais lento';
  $('gpu-symbol').textContent = system.gpu ? '✓' : '!';
  $('disk-space').textContent = system.freeGb === null ? 'Espaço livre não identificado' : `${formatGb(system.freeGb)} livres no disco escolhido`;
  $('disk-symbol').textContent = system.freeGb !== null && system.freeGb < 15 ? '!' : '✓';
  const warnings = [];
  if (!system.gpu) warnings.push('Sem placa NVIDIA, o processamento funciona na CPU, mas pode ser bem lento.');
  else if (system.gpu.memoryMb < 8000) warnings.push('A placa tem menos de 8 GB de VRAM. Vídeos maiores podem exigir a CPU.');
  if (system.freeGb !== null && system.freeGb < 15) warnings.push('Escolha um disco com pelo menos 15 GB livres.');
  if (system.platform !== 'win32' || system.arch !== 'x64') warnings.push('Esta versão precisa de Windows 64 bits.');
  $('machine-warning').textContent = warnings.join(' ');
  $('machine-warning').hidden = warnings.length === 0;
  canInstall = system.platform === 'win32' && system.arch === 'x64' && (system.freeGb === null || system.freeGb >= 15);
  $('primary-action').disabled = !canInstall;
}
function setRoot(root) {
  selectedRoot = root;
  $('folder-path').textContent = root;
  $('folder-path').title = root;
}
function showSteps(steps) {
  $('step-list').replaceChildren();
  for (const step of steps) {
    const row = document.createElement('div');
    row.className = 'step'; row.dataset.status = step.status || 'pending';
    const symbol = document.createElement('span'); symbol.className = 'step-symbol'; symbol.textContent = step.status === 'ready' ? '✓' : '·'; symbol.setAttribute('aria-hidden','true');
    const label = document.createElement('span'); label.textContent = step.label;
    row.append(symbol,label); $('step-list').append(row);
  }
}
function onProgress(update) {
  if (update.steps) showSteps(update.steps);
  if (update.state === 'installing') {
    state = 'installing';
    $('step-list').hidden = false; $('progress-area').hidden = false; $('error-area').hidden = true;
    $('primary-action').disabled = true; $('choose-folder').disabled = true;
    $('use-cloud').disabled = true;
    $('action-label').textContent = 'Preparando seu ambiente…';
    const percent = Math.max(0, Math.min(100, Number(update.percent) || 0));
    $('percent').textContent = `${percent}%`;
    $('progress-bar').setAttribute('aria-valuenow',String(percent));
    $('progress-bar').firstElementChild.style.transform = `scaleX(${percent / 100})`;
    const current = update.steps?.find(step => step.status === 'installing');
    if (current) $('progress-title').textContent = current.label;
    if (update.total) $('progress-detail').textContent = `${Math.round(update.received / 1024 ** 2)} / ${Math.round(update.total / 1024 ** 2)} MB baixados`;
    else if (update.message) $('progress-detail').textContent = update.message;
  } else if (update.state === 'ready') {
    state = 'ready';
    $('progress-area').hidden = true; $('step-list').hidden = true; $('error-area').hidden = true;
    $('complete-area').hidden = false; $('shortcut-option').hidden = false;
    $('primary-action').disabled = false; $('choose-folder').disabled = false;
    $('use-cloud').disabled = false;
    $('action-label').textContent = 'Abrir o LuminaDub';
    $('install-note').textContent = 'Na próxima abertura, você já entra direto no aplicativo.';
  } else if (update.state === 'error') {
    state = update.phase === 'startup' ? 'open-error' : 'error';
    $('error-area').hidden = false; $('error-message').textContent = update.message || 'Não foi possível concluir esta etapa.';
    $('primary-action').disabled = !canInstall; $('choose-folder').disabled = false;
    $('use-cloud').disabled = false;
    $('action-label').textContent = state === 'open-error' ? 'Abrir novamente' : 'Tentar novamente';
    $('progress-area').hidden = true;
  }
}
$('choose-folder').addEventListener('click',async () => {
  if (!bridge || busy) return;
  try {
    const choice = await bridge.chooseFolder();
    if (!choice) return;
    setRoot(choice.root); showSystem(choice.system);
    $('complete-area').hidden = true; $('error-area').hidden = true; $('step-list').hidden = true;
    state = choice.ready ? 'ready' : 'idle';
    $('action-label').textContent = choice.ready ? 'Abrir o LuminaDub' : 'Preparar este ambiente';
    $('shortcut-option').hidden = !choice.ready;
  } catch (error) { onProgress({state:'error',message:error.message}); }
});
$('primary-action').addEventListener('click',async () => {
  if (!bridge || busy) return;
  busy = true;
  $('primary-action').disabled = true;
  try {
    if (state === 'ready' || state === 'open-error') {
      $('action-label').textContent = 'Abrindo seu estúdio…';
      if ($('create-shortcut').checked && !$('shortcut-option').hidden) await bridge.createShortcut();
      const result = await bridge.openApp();
      if (!result.ok) throw new Error(result.error);
    } else {
      $('choose-folder').disabled = true;
      const result = await bridge.install(selectedRoot);
      if (!result.ok) throw new Error(result.error);
    }
  } catch (error) { onProgress({state:'error',message:error.message}); }
  finally { busy = false; }
});
$('open-logs').addEventListener('click', () => bridge?.openLogs());
async function init() {
  if (!bridge) {
    $('preview-banner').hidden = false;
    setRoot('D:\\LuminaDub');
    showSystem({platform:'win32',arch:'x64',gpu:{name:'Placa NVIDIA · exemplo',memoryMb:12288},freeGb:null});
    $('disk-space').textContent = 'A verificação acontece dentro do aplicativo';
    $('primary-action').disabled = true; $('choose-folder').disabled = true;
    $('action-label').textContent = 'Prévia do instalador';
    return;
  }
  bridge.onProgress(onProgress);
  try {
    const setup = await bridge.getSetup();
    setRoot(setup.root); showSystem(setup.system); showSteps(setup.steps);
    state = setup.ready ? 'ready' : 'idle'; $('action-label').textContent = setup.ready ? 'Abrir o LuminaDub' : 'Preparar este ambiente';
    if (setup.progress) onProgress(setup.progress);
  } catch (error) { onProgress({state:'error',message:error.message}); }
}
init();
