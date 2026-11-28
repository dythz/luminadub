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
    const response = await fetch('https://api.github.com/repos/dythz/luminadub/releases/latest', {signal:AbortSignal.timeout(7000)});
    if (response.status === 404) {
      label.textContent = 'Acompanhar o lançamento';
      document.getElementById('release-link').href = 'https://github.com/dythz/luminadub';
      status.textContent = 'O instalador para Windows ainda não foi publicado.';
      return;
    }
    if (!response.ok) return;
    const release = await response.json();
    const asset = release.assets?.find(item => item.name === 'LuminaDub-Setup.exe' && item.state === 'uploaded');
    if (!asset) { status.textContent = 'Consulte os arquivos disponíveis na página de releases.'; return; }
    const url = new URL(asset.browser_download_url);
    if (url.origin !== 'https://github.com' || !url.pathname.startsWith('/dythz/luminadub/releases/download/')) return;
    document.getElementById('release-link').href = url.href;
    label.textContent = 'Baixar para Windows';
    status.textContent = `${release.tag_name} · ${Math.round(asset.size / 1024 / 1024)} MB · O ambiente de IA é baixado na primeira abertura.`;
  } catch { /* The GitHub link remains useful when the API is offline or rate limited. */ }
}
updateRelease();
