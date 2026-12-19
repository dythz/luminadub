'use strict';
const $ = id => document.getElementById(id);
const bridge = window.luminadub;
document.getElementById('use-cloud').addEventListener('click',()=>bridge?.openConnectionSettings());
let selectedRoot = '';
let state = 'checking';
let busy = false;
let canInstall = false;
let quality = null;
let installedQuality = null;
let setupReady = false;
function minutes(option) { return `${option.low}–${option.high} min`; }
function showQualities(qualities, gpu) {
  if (!qualities?.length) { $('quality').hidden = true; return; }
  $('quality').hidden = false;
  document.querySelector('.configuration').classList.add('with-quality');
  $('quality-gpu').textContent = gpu ? gpu.name.replace(/^NVIDIA\s+/i, '') : 'CPU';
  const usable = qualities.filter(option => option.fits);
  if (!quality || !usable.some(option => option.id === quality)) {
    const keep = installedQuality && usable.some(option => option.id === installedQuality);
    quality = keep ? installedQuality : (usable.find(option => option.recommended) || usable[0])?.id;
  }
  $('quality-options').replaceChildren(...qualities.map(option => {
    const button = document.createElement('button');
    button.type = 'button'; button.className = 'quality-option'; button.setAttribute('role','radio');
    button.setAttribute('aria-checked', String(option.id === quality)); button.disabled = !option.fits;
    const top = document.createElement('span'); top.className = 'quality-top'; top.textContent = option.title;
    if (option.recommended) { const badge = document.createElement('span'); badge.className = 'quality-badge'; badge.textContent = 'RECOMENDADO'; top.append(badge); }
    const detail = document.createElement('span'); detail.className = 'quality-detail'; detail.textContent = option.detail;
    const time = document.createElement('span'); time.className = 'quality-time'; time.textContent = minutes(option);
    const small = document.createElement('small'); small.textContent = 'por vídeo de 5 min'; time.append(small);
    const meta = document.createElement('span'); meta.className = 'quality-meta'; meta.textContent = `Qwen3-TTS ${option.id} · ${option.size}`;
    button.append(top, detail, time, meta);
    if (option.note) { const warn = document.createElement('span'); warn.className = 'quality-warn'; warn.textContent = option.note; button.append(warn); }
    button.addEventListener('click', () => { if (state === 'installing' || busy) return; quality = option.id; showQualities(qualities, gpu); updateAction(); });
    return button;
  }));
  $('quality-note').textContent = gpu
    ? 'Estimativa para a sua placa. O primeiro vídeo leva ~1 min a mais (carrega os modelos). Dá para trocar depois por esta mesma tela.'
    : 'Sem placa NVIDIA a dublagem roda na CPU: funciona, mas cada vídeo pode levar mais de uma hora.';
}
// Depois de atualizar: diz qual modelo de voz serve para esta placa.
function showReview(qualities, gpu) {
  const installed = qualities.find(option => option.id === installedQuality);
  const best = qualities.find(option => option.recommended && option.fits);
  const name = gpu ? gpu.name.replace(/^NVIDIA\s+(GeForce\s+)?/i, '') : 'seu computador';
  let text;
  if (installed && installed.roomy === false && best) text = `A voz instalada usa mais memória do que a ${name} tem folga. O indicado é "${best.title}" (${minutes(best)} por vídeo de 5 min), mas você pode continuar com a atual.`;
  else if (best && best.id !== installedQuality) text = `Para a ${name}, o indicado é "${best.title}" (${minutes(best)} por vídeo de 5 min). Você pode baixar agora ou continuar com a voz atual.`;
  else text = `Sua voz atual já é a indicada para a ${name} (${installed ? minutes(installed) : ''} por vídeo de 5 min). É só abrir o LuminaDub.`;
  $('review-text').textContent = text;
  $('review-banner').hidden = false;
}
function updateAction() {
  if (state === 'installing' || busy) return;
  const changing = setupReady && installedQuality && quality && quality !== installedQuality;
  state = setupReady && !changing ? 'ready' : 'idle';
  $('action-label').textContent = state === 'ready' ? 'Abrir o LuminaDub' : changing ? 'Baixar esta qualidade de voz' : 'Preparar este ambiente';
  $('shortcut-option').hidden = state !== 'ready';
}
const formatGb = value => `${Math.round(value).toLocaleString('pt-BR')} GB`;
function showSystem(system) {
  $('gpu-name').textContent = system.gpu ? system.gpu.name : 'Sem GPU NVIDIA — a dublagem usará a CPU';
  $('gpu-memory').textContent = system.gpu ? `${(system.gpu.memoryMb / 1024).toFixed(0)} GB` : 'Mais lento';
  $('gpu-symbol').textContent = system.gpu ? '✓' : '!';
  $('disk-space').textContent = system.freeGb === null ? 'Espaço livre não identificado' : `${formatGb(system.freeGb)} livres no disco escolhido`;
  $('disk-symbol').textContent = system.freeGb !== null && system.freeGb < 15 ? '!' : '✓';
  const warnings = [];
  if (!system.gpu) warnings.push('Sem placa NVIDIA, o processamento funciona na CPU, mas pode ser bem lento.');
  if (system.freeGb !== null && system.freeGb < 15) warnings.push('Escolha um disco com pelo menos 15 GB livres.');
  if (system.diskType === 'HDD') warnings.push('Este disco é um HD: abrir o app e carregar os modelos fica bem mais lento. Se puder, escolha um SSD.');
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
    state = 'ready'; setupReady = true; if (quality) installedQuality = quality;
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
    setupReady = choice.ready; installedQuality = choice.installedQuality; quality = null;
    showQualities(choice.qualities, choice.system.gpu); state = 'idle'; updateAction();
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
      const result = await bridge.install(selectedRoot, quality);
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
    const gpu = {name:'NVIDIA GeForce RTX 2060',memoryMb:6144};
    showSystem({platform:'win32',arch:'x64',gpu,freeGb:null});
    showQualities([
      {id:'1.7B',title:'Voz melhor',detail:'Mais natural e parecida com o narrador.',size:'4,5 GB na placa',low:6,high:9,recommended:false,fits:true,roomy:false,note:'Pouca memória nesta placa: pode ficar lenta ou travar.'},
      {id:'0.6B',title:'Mais leve',detail:'Um pouco mais rápida, voz um pouco menos natural.',size:'2,6 GB na placa',low:6,high:8,recommended:true,fits:true,note:''}], gpu);
    $('disk-space').textContent = 'A verificação acontece dentro do aplicativo';
    $('primary-action').disabled = true; $('choose-folder').disabled = true;
    $('action-label').textContent = 'Prévia do instalador';
    return;
  }
  bridge.onProgress(onProgress);
  try {
    const setup = await bridge.getSetup();
    setRoot(setup.root); showSystem(setup.system); showSteps(setup.steps);
    setupReady = setup.ready; installedQuality = setup.installedQuality;
    showQualities(setup.qualities, setup.system.gpu); state = 'idle'; updateAction();
    if (setup.reviewVoice) showReview(setup.qualities, setup.system.gpu);
    if (setup.progress) onProgress(setup.progress);
  } catch (error) { onProgress({state:'error',message:error.message}); }
}
init();
