'use strict';
const fs = require('node:fs');
const path = require('node:path');

function validateRoot(value, platform = process.platform) {
  const paths = platform === 'win32' ? path.win32 : path.posix;
  if (typeof value !== 'string' || !paths.isAbsolute(value) || /[\x00-\x1f]/.test(value)) {
    throw new Error('Escolha uma pasta com caminho absoluto.');
  }
  const resolved = paths.resolve(value);
  if (resolved === paths.parse(resolved).root) throw new Error('Escolha uma pasta dentro do disco, como D:\\LuminaDub.');
  if (platform === 'win32' && (resolved.startsWith('\\\\') || /[<>"|?*]/.test(resolved.slice(3)))) {
    throw new Error('Escolha uma pasta em um disco local, sem caracteres inválidos.');
  }
  return resolved;
}

// Placas de até ~10 GB (RTX 2060, 3050, 3070, 4060...) usam o modelo de voz
// menor (~2,6 GB em vez de ~4,5 GB), que cabe na memória. O motor escolhe o mesmo.
function qwenSizeFor(memoryMb) {
  return Number.isFinite(memoryMb) && memoryMb > 0 && memoryMb < 10500 ? '0.6B' : '1.7B';
}

function layout(root, qwenSize = '1.7B') {
  root = validateRoot(root);
  return {
    root,
    python: path.join(root, 'runtime', 'python', 'python.exe'),
    runtime: path.join(root, 'runtime'),
    ffmpeg: path.join(root, 'runtime', 'ffmpeg', 'bin', 'ffmpeg.exe'),
    ffmpegBin: path.join(root, 'runtime', 'ffmpeg', 'bin'),
    downloads: path.join(root, 'downloads'),
    cache: path.join(root, 'cache'),
    temp: path.join(root, 'temp'),
    model: path.join(root, 'data', 'models', 'qwen3-tts', `Qwen3-TTS-12Hz-${qwenSize === '0.6B' ? '0.6B' : '1.7B'}-Base`),
    manifest: path.join(root, 'install.json'),
    log: path.join(root, 'logs', 'installation.log'),
  };
}

function destinationRoot(selected, hasManifest = false, platform = process.platform) {
  const paths = platform === 'win32' ? path.win32 : path.posix;
  if (typeof selected !== 'string' || !paths.isAbsolute(selected)) throw new Error('Escolha uma pasta com caminho absoluto.');
  const folder = paths.resolve(selected);
  const destination = paths.basename(folder).toLowerCase() === 'luminadub' || hasManifest ? folder : paths.join(folder, 'LuminaDub');
  return validateRoot(destination, platform);
}

function runtimeEnvironment(root, parent = process.env) {
  const locations = layout(root);
  const portableEnv = {...parent};
  // A system virtualenv or custom Python path must never leak into this runtime.
  for (const key of ['PYTHONHOME', 'PYTHONPATH', 'PYTHONSTARTUP', 'VIRTUAL_ENV', 'CONDA_PREFIX', 'PIP_TARGET', 'PIP_PREFIX', 'PIP_USER', 'PIP_REQUIRE_VIRTUALENV']) delete portableEnv[key];
  const pathKey = Object.keys(portableEnv).find(key => key.toLowerCase() === 'path') || 'PATH';
  portableEnv[pathKey] = [locations.ffmpegBin, path.dirname(locations.python), path.join(path.dirname(locations.python), 'Scripts'), portableEnv[pathKey] || ''].join(path.delimiter);
  // A qualidade de voz escolhida na instalação vale para o motor também.
  const installed = readJson(locations.manifest)?.qwenModel;
  if (installed === '0.6B' || installed === '1.7B') portableEnv.DUB_QWEN_MODEL = installed;
  return Object.assign(portableEnv, {
    APP_BASE_DIR: locations.root,
    HF_HOME: path.join(locations.cache, 'huggingface'),
    HUGGINGFACE_HUB_CACHE: path.join(locations.cache, 'huggingface', 'hub'),
    HF_HUB_CACHE: path.join(locations.cache, 'huggingface', 'hub'),
    HF_ASSETS_CACHE: path.join(locations.cache, 'huggingface', 'assets'),
    HF_XET_CACHE: path.join(locations.cache, 'huggingface', 'xet'),
    HF_DATASETS_CACHE: path.join(locations.cache, 'huggingface', 'datasets'),
    TRANSFORMERS_CACHE: path.join(locations.cache, 'huggingface', 'transformers'),
    HF_HUB_DISABLE_SYMLINKS_WARNING: '1',
    TORCH_HOME: path.join(locations.cache, 'torch'),
    TORCH_EXTENSIONS_DIR: path.join(locations.cache, 'torch', 'extensions'),
    CUDA_CACHE_PATH: path.join(locations.cache, 'cuda'),
    TRITON_CACHE_DIR: path.join(locations.cache, 'triton'),
    XDG_CACHE_HOME: locations.cache,
    NUMBA_CACHE_DIR: path.join(locations.cache, 'numba'),
    MPLCONFIGDIR: path.join(locations.cache, 'matplotlib'),
    PIP_CACHE_DIR: path.join(locations.cache, 'pip'),
    PIP_DISABLE_PIP_VERSION_CHECK: '1',
    PIP_CONFIG_FILE: process.platform === 'win32' ? 'NUL' : '/dev/null',
    PYTHONNOUSERSITE: '1',
    PYTHONUTF8: '1',
    PYTHONUNBUFFERED: '1',
    TEMP: locations.temp,
    TMP: locations.temp,
    TMPDIR: locations.temp,
    DUB_HOST: '127.0.0.1',
  });
}

function prepareDirectories(root) {
  const locations = layout(root);
  for (const dir of [locations.root, locations.runtime, locations.downloads, locations.cache, locations.temp, path.dirname(locations.log)]) {
    fs.mkdirSync(dir, {recursive:true});
  }
  return locations;
}

function writeJsonAtomic(filename, value) {
  fs.mkdirSync(path.dirname(filename), {recursive:true});
  const temp = `${filename}.${process.pid}.tmp`;
  fs.writeFileSync(temp, JSON.stringify(value, null, 2), 'utf8');
  fs.renameSync(temp, filename);
}

function readJson(filename) {
  try { return JSON.parse(fs.readFileSync(filename, 'utf8')); } catch { return null; }
}

function inspectInstallation(root, expectedRequirements) {
  const manifest = readJson(layout(root).manifest);
  const locations = layout(root, manifest?.qwenModel);
  const missing = [];
  const present = filename => { try { return fs.statSync(filename).size > 0; } catch { return false; } };
  if (!present(locations.python)) missing.push('python');
  if (!present(locations.ffmpeg) || !present(path.join(locations.ffmpegBin, 'ffprobe.exe'))) missing.push('ffmpeg');
  if (!present(path.join(locations.model, 'model.safetensors')) || !present(path.join(locations.model, 'speech_tokenizer', 'config.json')) || !present(path.join(locations.model, 'speech_tokenizer', 'model.safetensors'))) missing.push('model');
  if (!manifest?.complete || (expectedRequirements && manifest.requirementsHash !== expectedRequirements)) missing.push('libraries');
  return {ready:missing.length === 0, missing, manifest};
}

module.exports = {qwenSizeFor, validateRoot, destinationRoot, layout, runtimeEnvironment, prepareDirectories, writeJsonAtomic, readJson, inspectInstallation};
