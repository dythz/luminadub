'use strict';
const tabs = Array.from(document.querySelectorAll('[data-tab]'));
function selectTab(id, focus = false) {
  for (const tab of tabs) {
    const active = tab.dataset.tab === id;
    tab.setAttribute('aria-selected', String(active));
    tab.tabIndex = active ? 0 : -1;
    document.getElementById(tab.getAttribute('aria-controls')).hidden = !active;
    if (active && focus) tab.focus();
  }
}
for (const tab of tabs) {
  tab.addEventListener('click', () => selectTab(tab.dataset.tab));
  tab.addEventListener('keydown', event => {
    const index = tabs.indexOf(tab);
    const next = {ArrowRight:(index+1)%tabs.length,ArrowLeft:(index+tabs.length-1)%tabs.length,Home:0,End:tabs.length-1}[event.key];
    if (next !== undefined) { event.preventDefault(); selectTab(tabs[next].dataset.tab, true); }
  });
}
document.querySelectorAll('[data-open-tab]').forEach(button => button.addEventListener('click', () => {
  selectTab(button.dataset.openTab, true);
}));
const expand = document.querySelector('.course-expand');
expand.addEventListener('click', () => {
  const expanded = expand.getAttribute('aria-expanded') !== 'true';
  expand.setAttribute('aria-expanded', String(expanded));
  document.getElementById('sample-lessons').hidden = !expanded;
});
async function updateRelease() {
  const label = document.getElementById('release-label');
  const status = document.getElementById('release-status');
  try {
    const response = await fetch('https://api.github.com/repos/dythz/luminadub/releases?per_page=10', {signal:AbortSignal.timeout(7000)});
    if (!response.ok) return;
    const releases = await response.json();
    const release = releases.find(item => !item.draft && item.assets?.some(asset => asset.name === 'LuminaDub-Setup.exe' && asset.state === 'uploaded'));
    if (!release) {
      label.textContent = 'Acompanhar o lançamento';
      status.textContent = 'O instalador para Windows ainda não foi publicado.';
      return;
    }
    const asset = release.assets?.find(item => item.name === 'LuminaDub-Setup.exe' && item.state === 'uploaded');
    if (!asset) { status.textContent = 'Consulte os arquivos disponíveis na página de releases.'; return; }
    const url = new URL(asset.browser_download_url);
    if (url.origin !== 'https://github.com' || !url.pathname.startsWith('/dythz/luminadub/releases/download/')) return;
    document.getElementById('release-link').href = url.href;
    label.textContent = 'Baixar para Windows';
    status.textContent = `${release.tag_name} · ${Math.round(asset.size / 1024 / 1024)} MB · Modo local: ambiente de IA baixado na primeira abertura. GPU do RunPod: opcional, com a imagem pronta.`;
  } catch { /* The GitHub link remains useful when the API is offline or rate limited. */ }
}
updateRelease();

const sampleState = [true, false];
let sampleIndex = 0;
function updateSampleCourse() {
  document.querySelectorAll('[data-lesson]').forEach((button,index) => {
    button.setAttribute('aria-current', String(index === sampleIndex));
    button.children[0].textContent = sampleState[index] ? '✓' : '○';
    button.querySelector('small').textContent = sampleState[index] ? 'Concluída' : 'Não iniciada';
  });
  document.getElementById('sample-title').textContent = ['Introdução ao curso','Primeiros passos'][sampleIndex];
  document.querySelector('.demo-progress').textContent = `${sampleState.filter(Boolean).length * 50}% concluído · ${sampleState.filter(Boolean).length} de 2 aulas`;
  document.getElementById('sample-complete').textContent = sampleState[sampleIndex] ? 'Marcar como não concluída' : 'Concluir aula de exemplo';
}
document.querySelectorAll('[data-lesson]').forEach(button => button.addEventListener('click', () => { sampleIndex = Number(button.dataset.lesson); updateSampleCourse(); }));
document.getElementById('sample-complete').addEventListener('click', () => { sampleState[sampleIndex] = !sampleState[sampleIndex]; updateSampleCourse(); });
