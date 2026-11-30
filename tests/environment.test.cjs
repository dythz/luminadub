'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const os = require('node:os');
const {validateRoot,destinationRoot,layout,runtimeEnvironment,writeJsonAtomic,readJson,inspectInstallation} = require('../app/environment.cjs');

test('selecting a whole drive creates a named environment without installing in the drive root', () => {
  assert.equal(destinationRoot('G:\\',false,'win32'),'G:\\LuminaDub');
  assert.equal(destinationRoot('D:\\Apps',false,'win32'),'D:\\Apps\\LuminaDub');
  assert.equal(destinationRoot('D:\\Custom environment',true,'win32'),'D:\\Custom environment');
  assert.throws(() => destinationRoot('\\\\server\\share',false,'win32'));
});

test('Windows environments accept other drives and paths with spaces', () => {
  assert.equal(validateRoot('G:\\Meus programas\\LuminaDub','win32'),'G:\\Meus programas\\LuminaDub');
  assert.equal(validateRoot('D:\\LuminaDub','win32'),'D:\\LuminaDub');
  assert.equal(validateRoot('E:\\Apps\\..\\LuminaDub','win32'),'E:\\LuminaDub');
});
test('drive roots, network shares and ambiguous paths cannot become install destinations', () => {
  for (const value of ['C:\\','G:\\one\\..','C:relative','..\\outside','\\\\server\\share\\folder','D:\\bad?folder']) {
    assert.throws(() => validateRoot(value,'win32'),undefined,value);
  }
});
test('a parent virtualenv or pip configuration cannot redirect the isolated runtime', () => {
  const root = path.join(os.tmpdir(),'LuminaDub tests','chosen-drive');
  const parent = {PATH:'system-path',PYTHONHOME:'wrong-home',PYTHONPATH:'wrong-packages',VIRTUAL_ENV:'wrong-env',PIP_TARGET:'wrong-disk',PIP_PREFIX:'wrong-prefix',PIP_REQUIRE_VIRTUALENV:'1',HF_HOME:'wrong-cache'};
  const env = runtimeEnvironment(root,parent);
  for (const key of ['PYTHONHOME','PYTHONPATH','VIRTUAL_ENV','PIP_TARGET','PIP_PREFIX','PIP_REQUIRE_VIRTUALENV']) assert.equal(env[key],undefined,key);
  for (const key of ['APP_BASE_DIR','HF_HOME','HF_HUB_CACHE','HF_XET_CACHE','TRANSFORMERS_CACHE','TORCH_HOME','CUDA_CACHE_PATH','PIP_CACHE_DIR','TEMP','TMP','TMPDIR']) {
    assert.equal(env[key] === root || env[key].startsWith(root + path.sep),true,key);
  }
  assert.equal(parent.HF_HOME,'wrong-cache');
  assert.equal(env.PYTHONNOUSERSITE,'1');
});
test('installation state detects interruption, changed requirements, and a moved complete environment', t => {
  const scratch = fs.mkdtempSync(path.join(os.tmpdir(),'luminadub-env-'));
  t.after(() => fs.rmSync(scratch,{recursive:true,force:true}));
  const root = path.join(scratch,'first-disk');
  const locations = layout(root);
  const files = [locations.python,locations.ffmpeg,path.join(locations.ffmpegBin,'ffprobe.exe'),path.join(locations.model,'model.safetensors'),path.join(locations.model,'speech_tokenizer','config.json'),path.join(locations.model,'speech_tokenizer','model.safetensors')];
  for (const file of files) { fs.mkdirSync(path.dirname(file),{recursive:true}); fs.writeFileSync(file,'fixture'); }
  writeJsonAtomic(locations.manifest,{complete:false,requirementsHash:'version-a'});
  assert.equal(inspectInstallation(root,'version-a').ready,false);
  writeJsonAtomic(locations.manifest,{complete:true,requirementsHash:'version-a'});
  assert.equal(inspectInstallation(root,'version-a').ready,true);
  assert.deepEqual(inspectInstallation(root,'version-b').missing,['libraries']);
  const moved = path.join(scratch,'other-disk');
  fs.renameSync(root,moved);
  assert.equal(inspectInstallation(moved,'version-a').ready,true);
  fs.truncateSync(layout(moved).python,0);
  assert.deepEqual(inspectInstallation(moved,'version-a').missing,['python']);
  assert.equal(readJson(path.join(scratch,'nonexistent')),null);
});

test('placas de ate ~10 GB recebem o modelo de voz menor', () => {
  const {qwenSizeFor} = require('../app/environment.cjs');
  assert.equal(qwenSizeFor(6144), '0.6B');   // RTX 2060
  assert.equal(qwenSizeFor(8192), '0.6B');   // RTX 2060 Super / 3070 / 4060
  assert.equal(qwenSizeFor(12288), '1.7B');  // RTX 3060 12 GB
  assert.equal(qwenSizeFor(undefined), '1.7B');
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'lumina-qwen-'));
  const small = layout(root, '0.6B');
  assert.match(small.model, /Qwen3-TTS-12Hz-0\.6B-Base$/);
  writeJsonAtomic(small.manifest, {complete:true, requirementsHash:'h', qwenModel:'0.6B'});
  fs.mkdirSync(path.join(small.model, 'speech_tokenizer'), {recursive:true});
  for (const f of ['model.safetensors', 'speech_tokenizer/config.json', 'speech_tokenizer/model.safetensors']) fs.writeFileSync(path.join(small.model, f), 'x');
  assert.ok(!inspectInstallation(root, 'h').missing.includes('model'));
});
