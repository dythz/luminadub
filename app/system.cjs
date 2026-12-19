'use strict';
const {spawn} = require('node:child_process');
const fs = require('node:fs');
const path = require('node:path');

function run(command, args, options = {}) {
  return new Promise((resolve, reject) => {
    const child = spawn(command, args, {cwd:options.cwd, env:options.env || process.env, windowsHide:true, shell:false, stdio:['ignore', 'pipe', 'pipe']});
    options.onSpawn?.(child);
    let tail = '';
    let output = '';
    let timedOut = false;
    const timer = options.timeout ? setTimeout(() => { timedOut = true; child.kill(); }, options.timeout) : null;
    const collect = data => {
      const text = data.toString();
      tail = (tail + text).slice(-6000);
      output = (output + text).slice(-100000);
      options.onOutput?.(text);
    };
    child.stdout.on('data', collect);
    child.stderr.on('data', collect);
    child.once('error', error => { clearTimeout(timer); options.onExit?.(child); reject(error); });
    child.once('close', code => {
      clearTimeout(timer);
      options.onExit?.(child);
      if (code === 0 && !timedOut) resolve(output);
      else reject(new Error(timedOut ? 'A operação excedeu o tempo limite.' : `A etapa terminou com código ${code}.\n${tail}`));
    });
  });
}

const diskTypes = new Map();
async function diskMediaType(folder) {
  // Só informativo (o aviso de HD): qualquer falha vira "não sei".
  if (process.platform !== 'win32') return null;
  const letter = path.parse(path.resolve(folder)).root.replace(/[\\/:]/g, '');
  if (!/^[A-Za-z]$/.test(letter)) return null;
  if (diskTypes.has(letter)) return diskTypes.get(letter);
  let type = null;
  try {
    const script = `(Get-Partition -DriveLetter ${letter} | Get-Disk | Get-PhysicalDisk).MediaType`;
    const output = await run('powershell.exe', ['-NoProfile', '-NonInteractive', '-Command', script], {timeout:15000});
    const value = output.trim().toLowerCase();
    type = value.includes('ssd') ? 'SSD' : value.includes('hdd') ? 'HDD' : null;
  } catch { /* disco de rede, USB ou PowerShell indisponível */ }
  diskTypes.set(letter, type);
  return type;
}

async function inspectSystem(root) {
  let gpu = null;
  try {
    const output = await run('nvidia-smi', ['--query-gpu=name,memory.total', '--format=csv,noheader,nounits'], {timeout:15000});
    const line = output.trim().split(/\r?\n/)[0];
    const comma = line.lastIndexOf(',');
    const memory = Number(line.slice(comma + 1).trim());
    if (comma > 0 && Number.isFinite(memory)) gpu = {name:line.slice(0, comma).trim(), memoryMb:memory};
  } catch { /* CPU remains a usable, slower option. */ }
  let probe = root;
  while (!fs.existsSync(probe) && path.dirname(probe) !== probe) probe = path.dirname(probe);
  let freeGb = null;
  try { const disk = fs.statfsSync(probe); freeGb = Number((disk.bavail * disk.bsize / 1024 ** 3).toFixed(1)); } catch { /* explain unknown instead of blocking a valid destination */ }
  const diskType = await diskMediaType(probe);
  return {platform:process.platform, arch:process.arch, gpu, freeGb, diskType};
}

module.exports = {run, inspectSystem};
