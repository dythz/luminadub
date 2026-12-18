'use strict';
const fs = require('node:fs');
const path = require('node:path');
const crypto = require('node:crypto');
const {layout, prepareDirectories, runtimeEnvironment, readJson, writeJsonAtomic} = require('./environment.cjs');
const {run, inspectSystem} = require('./system.cjs');
const {validQuality} = require('./gpu-catalog.cjs');
const {getJson, getText, download} = require('./download.cjs');

const STEPS = [
  {id:'python', label:'Python portátil', detail:'Um ambiente só para o LuminaDub.'},
  {id:'torch', label:'Motor de inteligência artificial', detail:'PyTorch com aceleração NVIDIA.'},
  {id:'libraries', label:'Bibliotecas de áudio e vídeo', detail:'Tudo o que a dublagem precisa.'},
  {id:'ffmpeg', label:'FFmpeg', detail:'Extrair o áudio e montar o vídeo final.'},
  {id:'model', label:'Voz do narrador', detail:'Modelo Qwen3-TTS, baixado uma única vez.'},
];
function requirementsHash(backend) {
  return crypto.createHash('sha256').update(fs.readFileSync(path.join(backend, 'requirements.txt'))).digest('hex');
}
async function assetHash(asset, release) {
  const fromApi = asset.digest?.match(/^sha256:([a-f0-9]{64})$/i)?.[1];
  if (fromApi) return fromApi;
  const checksumAsset = release.assets.find(item => item.name === `${asset.name}.sha256`);
  if (checksumAsset) return (await getText(checksumAsset.browser_download_url)).trim().split(/\s/)[0];
  const sums = release.assets.find(item => /^(SHA256SUMS|SHA256SUMS\.txt)$/i.test(item.name));
  if (sums) {
    const line = (await getText(sums.browser_download_url)).split(/\r?\n/).find(value => value.trim().endsWith(asset.name));
    if (line) return line.trim().split(/\s/)[0];
  }
  throw new Error('O fornecedor não disponibilizou o SHA-256 deste arquivo. Nenhum executável foi instalado.');
}
function findFiles(root, basename) {
  const result = [];
  for (const entry of fs.readdirSync(root, {withFileTypes:true})) {
    const candidate = path.join(root, entry.name);
    if (entry.isDirectory()) result.push(...findFiles(candidate, basename));
    else if (entry.name.toLowerCase() === basename.toLowerCase()) result.push(candidate);
  }
  return result;
}

class Installer {
  constructor(backend, emit) { this.backend = backend; this.emit = emit; this.running = false; this.children = new Set(); this.cancelled = false; }
  async cancel() {
    this.cancelled = true;
    for (const child of this.children) {
      if (child.exitCode !== null) continue;
      if (process.platform === 'win32') await run('taskkill.exe', ['/PID', String(child.pid), '/T', '/F'], {timeout:15000}).catch(() => {});
      else child.kill();
    }
  }
  async install(root, quality) {
    if (this.running) throw new Error('Já existe uma instalação em andamento.');
    this.running = true;
    this.cancelled = false;
    let locations;
    let stepIndex = 0;
    try {
      const system = await inspectSystem(root);
      const qwenSize = validQuality(quality, system.gpu);
      locations = layout(root, qwenSize);
      if (system.platform !== 'win32' || system.arch !== 'x64') throw new Error('Esta versão precisa do Windows 64 bits.');
      if (system.freeGb !== null && system.freeGb < 15) throw new Error('Há menos de 15 GB livres no disco escolhido. Selecione outra pasta.');
      prepareDirectories(root);
      const env = runtimeEnvironment(root);
      const previous = readJson(locations.manifest);
      const hash = requirementsHash(this.backend);
      const steps = STEPS.map(step => ({...step, status:'pending', fraction:0}));
      const report = (extra = {}) => this.emit({state:'installing', root, steps, percent:Math.floor((stepIndex + (steps[stepIndex]?.fraction || 0)) / STEPS.length * 100), ...extra});
      const log = text => {
        fs.appendFileSync(locations.log, text);
        const line = text.replace(/\x1b\[[0-9;]*m/g, '').trim().split(/[\r\n]+/).filter(Boolean).at(-1);
        if (line) report({message:line.slice(-450)});
      };
      const execute = (exe, args, timeout = 60 * 60 * 1000) => {
        if (this.cancelled) throw new Error('Instalação interrompida.');
        return run(exe, args, {env, cwd:root, onOutput:log, timeout,onSpawn:child => this.children.add(child),onExit:child => this.children.delete(child)});
      };
      const downloadProgress = ({received, total}) => {
        steps[stepIndex].fraction = total ? Math.min(.85, received / total * .85) : 0;
        report({received, total});
      };
      const stage = async (index, action) => {
        if (this.cancelled) throw new Error('Instalação interrompida.');
        stepIndex = index;
        steps[index].status = 'installing';
        report({message:steps[index].detail});
        await action();
        steps[index].status = 'ready';
        steps[index].fraction = 1;
        report();
      };
      await stage(0, async () => {
        if (fs.existsSync(locations.python)) {
          try { await execute(locations.python, ['-c', 'import sys, pip; assert sys.version_info[:2] == (3, 11)'], 30000); return; } catch { /* finish or repair a partial extraction */ }
        }
        const release = await getJson('https://api.github.com/repos/astral-sh/python-build-standalone/releases/latest');
        const asset = release.assets.find(item => /^cpython-3\.11\..*x86_64-pc-windows-msvc-install_only\.tar\.gz$/.test(item.name));
        if (!asset) throw new Error('O pacote oficial de Python 3.11 para Windows não foi encontrado.');
        const filename = path.join(locations.downloads, 'python-3.11.tar.gz');
        await download(asset.browser_download_url, filename, await assetHash(asset, release), downloadProgress);
        await execute('tar.exe', ['-xf', filename, '-C', locations.runtime]);
        await execute(locations.python, ['-c', 'import sys, pip; assert sys.version_info[:2] == (3, 11)'], 30000);
      });
      await stage(1, async () => {
        try {
          await execute(locations.python, ['-c', 'import torch, torchaudio; assert torch.__version__.split("+")[0] == "2.7.1"; assert torch.version.cuda == "12.6"'], 120000);
          return;
        } catch { /* install only when the expected CUDA runtime is missing */ }
        await execute(locations.python, ['-m', 'pip', 'install', '--no-cache-dir', 'torch==2.7.1', 'torchaudio==2.7.1', '--index-url', 'https://download.pytorch.org/whl/cu126']);
      });
      await stage(2, async () => {
        const verify = ['-c', 'import flask, waitress, faster_whisper, transformers, soundfile, demucs, faster_qwen3_tts, qwen_tts; assert transformers.__version__ == "5.15.1"'];
        if (previous?.requirementsHash === hash) {
          try { await execute(locations.python, verify, 120000); return; } catch { /* recover missing packages */ }
        }
        await execute(locations.python, ['-m', 'pip', 'install', '--no-warn-script-location', '-r', path.join(this.backend, 'requirements.txt')]);
        await execute(locations.python, verify, 120000);
        writeJsonAtomic(locations.manifest, {schema:1, complete:false, requirementsHash:hash});
      });
      await stage(3, async () => {
        if (fs.existsSync(locations.ffmpeg) && fs.existsSync(path.join(locations.ffmpegBin, 'ffprobe.exe'))) {
          try { await execute(locations.ffmpeg, ['-version'], 30000); return; } catch { /* repair */ }
        }
        const release = await getJson('https://api.github.com/repos/GyanD/codexffmpeg/releases/latest');
        const asset = release.assets.find(item => /essentials_build\.zip$/.test(item.name));
        if (!asset) throw new Error('O pacote oficial FFmpeg Essentials não foi encontrado.');
        let sha;
        try { sha = await assetHash(asset, release); } catch {
          sha = (await getText('https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip.sha256')).trim().split(/\s/)[0];
        }
        const filename = path.join(locations.downloads, 'ffmpeg.zip');
        await download(asset.browser_download_url, filename, sha, downloadProgress);
        const extracted = path.join(locations.temp, 'ffmpeg-extracted');
        fs.mkdirSync(extracted, {recursive:true});
        await execute('tar.exe', ['-xf', filename, '-C', extracted]);
        const candidate = findFiles(extracted, 'ffmpeg.exe')[0];
        if (!candidate) throw new Error('O arquivo do FFmpeg está incompleto.');
        fs.cpSync(path.dirname(path.dirname(candidate)), path.join(locations.runtime, 'ffmpeg'), {recursive:true});
        await execute(locations.ffmpeg, ['-version'], 30000);
      });
      await stage(4, async () => {
        // snapshot_download verifies the complete snapshot and resumes partial blobs.
        const python = [
          'import sys',
          'import huggingface_hub.file_download as fd',
          'fd.are_symlinks_supported = lambda *a, **kw: False',
          'from huggingface_hub import snapshot_download',
          `snapshot_download("Qwen/Qwen3-TTS-12Hz-${qwenSize}-Base", local_dir=sys.argv[1])`,
          // Modelo que conta quantas pessoas falam no vídeo (uma voz por pessoa).
          'snapshot_download("microsoft/wavlm-base-plus-sv")',
        ].join('\n');
        await execute(locations.python, ['-c', python, locations.model]);
      });
      if (this.cancelled) throw new Error('Instalação interrompida.');
      writeJsonAtomic(locations.manifest, {schema:1, complete:true, requirementsHash:hash, installedAt:new Date().toISOString(), qwenModel:qwenSize, qualityReviewed:true, python:'3.11', torch:'2.7.1+cu126'});
      this.emit({state:'ready', root, steps, percent:100});
      return {root};
    } catch (error) {
      if (locations && fs.existsSync(path.dirname(locations.log))) fs.appendFileSync(locations.log, `\nERROR: ${error.stack}\n`);
      this.emit({state:'error', root, step:STEPS[stepIndex].id, message:error.message});
      throw error;
    } finally { this.running = false; }
  }
}
module.exports = {Installer, STEPS, requirementsHash, assetHash};
