'use strict';
const {test}=require('node:test');const assert=require('node:assert/strict');
const fs=require('node:fs');const os=require('node:os');const path=require('node:path');
const {compareVersions,validateManifest,isNewerBuild,UpdateService}=require('../app/updates.cjs');
const current={version:'0.3.0-beta.1',buildId:'a'.repeat(40),buildTime:'2026-01-01T00:00:00Z'};
function fixture(){const url='https://github.com/dythz/luminadub/releases/download/v0.3.0-beta.1/';return {release:{tag_name:'v0.3.0-beta.1',html_url:'https://github.com/dythz/luminadub/releases/tag/v0.3.0-beta.1',assets:[{id:1,name:'update.json',state:'uploaded',browser_download_url:url+'update.json'},{name:'LuminaDub-Setup.exe',state:'uploaded',browser_download_url:url+'LuminaDub-Setup.exe',size:3}]},manifest:{schema:1,version:current.version,buildId:'b'.repeat(40),buildTime:'2026-01-02T00:00:00Z',setup:{url:url+'LuminaDub-Setup.exe',size:3,sha256:'c'.repeat(64)}}};}
test('updates detect new builds of the same version without downgrading releases',()=>{
 const {manifest}=fixture();assert.ok(isNewerBuild(manifest,current));assert.ok(!isNewerBuild({...manifest,buildId:current.buildId},current));
 assert.ok(!isNewerBuild({...manifest,version:'0.2.0'},current));assert.ok(compareVersions('0.3.0','0.3.0-beta.20')>0);assert.ok(compareVersions('0.3.0-beta.10','0.3.0-beta.2')>0);
});
test('update manifests must name the actual repository asset with its verified digest',()=>{
 const {release,manifest}=fixture();assert.equal(validateManifest(manifest,release).buildId,manifest.buildId);
 assert.throws(()=>validateManifest({...manifest,setup:{...manifest.setup,url:'https://example.com/installer.exe'}},release));
 assert.throws(()=>validateManifest(manifest,{...release,assets:release.assets.map(a=>a.name==='LuminaDub-Setup.exe'?{...a,digest:'sha256:'+'d'.repeat(64)}:a)}));
});
test('checking and downloading use published assets, and installation re-verifies cached bytes',async()=>{
 const {release,manifest}=fixture(),folder=fs.mkdtempSync(path.join(os.tmpdir(),'luminadub-update-'));
 const service=new UpdateService(current,{json:async url=>url.includes('api.github')?[release]:manifest,save:async(url,file,hash,progress)=>{assert.equal(hash,manifest.setup.sha256);fs.writeFileSync(file,'exe');progress({received:3,total:3});},hash:async()=>manifest.setup.sha256});
 try{assert.equal((await service.check()).phase,'available');await service.fetchInstaller(folder);assert.equal(service.state.phase,'ready');assert.ok(await service.verifiedInstaller());service.hash=async()=>'';await assert.rejects(service.verifiedInstaller());}
 finally{fs.rmSync(folder,{recursive:true,force:true});}
});
