'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const os = require('node:os');
const crypto = require('node:crypto');
const {checkUrl,download,digest} = require('../app/download.cjs');
const {run} = require('../app/system.cjs');
const {Installer,assetHash} = require('../app/installer.cjs');

test('download redirects are limited to trusted HTTPS vendor hosts', () => {
  assert.equal(checkUrl('https://release-assets.githubusercontent.com/file').hostname,'release-assets.githubusercontent.com');
  for (const url of ['http://github.com/file','file:///C:/Windows/file','https://github.com.evil.example/file','https://user:secret@github.com/file']) {
    assert.throws(() => checkUrl(url));
  }
});
test('verified completed downloads are reused without contacting the network', async t => {
  const folder = fs.mkdtempSync(path.join(os.tmpdir(),'luminadub-download-'));
  t.after(() => fs.rmSync(folder,{recursive:true,force:true}));
  const filename = path.join(folder,'cached.zip');
  fs.writeFileSync(filename,'verified fixture');
  const sha = crypto.createHash('sha256').update('verified fixture').digest('hex');
  assert.equal(await digest(filename),sha);
  assert.equal(await download('https://github.com/unreachable/fixture',filename,sha),filename);
  await assert.rejects(download('https://github.com/fixture',filename,'not-a-checksum'),/SHA-256/);
});
test('vendor release SHA-256 is extracted and missing verification fails closed', async () => {
  const hash = 'a'.repeat(64);
  assert.equal(await assetHash({digest:`sha256:${hash}`},{assets:[]}),hash);
  await assert.rejects(assetHash({name:'python.tar.gz'},{assets:[]}),/SHA-256/);
});
test('paths and shell metacharacters pass to child processes literally', async () => {
  const values = ['D:\\My environment\\LuminaDub','$(do-not-run)','a&b','hello;world'];
  const output = await run(process.execPath,['-e','process.stdout.write(JSON.stringify(process.argv.slice(1)))',...values],{timeout:15000});
  assert.deepEqual(JSON.parse(output),values);
});
test('nonzero subprocess exit is reported and the installer refuses overlapping operations', async () => {
  await assert.rejects(run(process.execPath,['-e','console.error("fixture error");process.exit(7)'],{timeout:15000}),/código 7/);
  const installer = new Installer(__dirname,() => {});
  installer.running = true;
  await assert.rejects(installer.install('unused'),/andamento/);
});
