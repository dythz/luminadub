'use strict';
const {getJson,getText,download,digest}=require('./download.cjs');
const fs=require('node:fs');
const path=require('node:path');
const REPOSITORY='https://github.com/dythz/luminadub';

function parseVersion(value){
  const match=/^(\d+)\.(\d+)\.(\d+)(?:-([0-9A-Za-z.-]+))?$/.exec(value||'');
  if(!match)throw new Error('Versão de atualização inválida.');
  return {parts:match.slice(1,4).map(Number),pre:match[4]?match[4].split('.'):[]};
}
function compareVersions(a,b){
  const left=parseVersion(a),right=parseVersion(b);
  for(let i=0;i<3;i++)if(left.parts[i]!==right.parts[i])return Math.sign(left.parts[i]-right.parts[i]);
  if(!left.pre.length||!right.pre.length)return Math.sign(Number(!left.pre.length)-Number(!right.pre.length));
  for(let i=0;i<Math.max(left.pre.length,right.pre.length);i++){
    if(left.pre[i]===undefined)return -1;if(right.pre[i]===undefined)return 1;
    const x=left.pre[i],y=right.pre[i];if(x===y)continue;
    const nx=/^\d+$/.test(x),ny=/^\d+$/.test(y);
    if(nx&&ny)return Math.sign(Number(x)-Number(y));
    if(nx!==ny)return nx?-1:1;
    return x<y?-1:1;
  }
  return 0;
}
function validateManifest(data,release){
  const asset=(release.assets||[]).find(item=>item.name==='LuminaDub-Setup.exe'&&item.state==='uploaded');
  if(!data||data.schema!==1||!asset||data.version!==release.tag_name.replace(/^v/,''))throw new Error('Manifesto de atualização incompatível.');
  parseVersion(data.version);
  const expected=REPOSITORY+'/releases/download/'+encodeURIComponent(release.tag_name)+'/LuminaDub-Setup.exe';
  if(data.setup?.url!==expected||asset.browser_download_url!==expected||!Number.isSafeInteger(data.setup.size)||data.setup.size!==asset.size||asset.size<1||asset.size>500*1024*1024)throw new Error('Arquivo de atualização inválido.');
  if(!/^[a-f0-9]{40}$/i.test(data.buildId||'')||!Number.isFinite(Date.parse(data.buildTime))||!/^[a-f0-9]{64}$/i.test(data.setup.sha256||''))throw new Error('Identificação ou SHA-256 da atualização inválido.');
  if(asset.digest&&asset.digest!=='sha256:'+data.setup.sha256.toLowerCase())throw new Error('A atualização não corresponde ao arquivo publicado.');
  return {...data,releaseUrl:release.html_url};
}
function isNewerBuild(candidate,current){
  const version=compareVersions(candidate.version,current.version);
  if(version!==0)return version>0;
  return candidate.buildId!==current.buildId&&Date.parse(candidate.buildTime)>Date.parse(current.buildTime||'1970-01-01');
}
class UpdateService{
  constructor(current,{json=getJson,text=getText,save=download,hash=digest,onState=()=>{}}={}){
    this.current=current;this.json=json;this.text=text;this.save=save;this.hash=hash;this.onState=onState;
    this.state={phase:'idle'};this.candidate=null;this.file=null;this.busy=false;
  }
  report(value){this.state={...this.state,...value};this.onState(this.state);return this.state;}
  async check(){
    if(this.busy)return this.state;this.busy=true;this.report({phase:'checking',error:null});
    try{
      let releases=await this.json('https://api.github.com/repos/dythz/luminadub/releases?per_page=10');
      if(!Array.isArray(releases))throw new Error('Não foi possível ler as versões publicadas.');
      releases=[...await this.feedReleases(new Set(releases.map(r=>r.tag_name))),...releases];
      let best=null;
      for(const release of releases.filter(r=>!r.draft).slice(0,5)){
        const asset=(release.assets||[]).find(a=>a.name==='update.json'&&a.state==='uploaded');
        if(!asset)continue;
        const expected=REPOSITORY+'/releases/download/'+encodeURIComponent(release.tag_name)+'/update.json';
        if(asset.browser_download_url!==expected)continue;
        const candidate=validateManifest(await this.json(expected+'?asset_id='+encodeURIComponent(asset.id)),release);
        if(isNewerBuild(candidate,this.current)&&(!best||isNewerBuild(candidate,best)))best=candidate;
      }
      if(best&&this.candidate?.buildId!==best.buildId)this.file=null;
      this.candidate=best;
      return this.report({phase:best?(this.file?'ready':'available'):'current',version:best?.version||this.current.version,buildId:best?.buildId||this.current.buildId});
    }catch(error){this.report({phase:'error',error:error.message});throw error;}
    finally{this.busy=false;}
  }
  // A lista pública da API leva até ~1 hora para mostrar uma versão nova; o feed
  // de releases atualiza na hora. Versões do feed que a lista ainda não tem são
  // lidas uma a uma (o endpoint por tag não tem esse atraso).
  async feedReleases(known){
    const found=[];
    try{
      const feed=String(await this.text('https://github.com/dythz/luminadub/releases.atom'));
      const tags=[...feed.matchAll(/Repository\/\d+\/(v\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?)<\/id>/g)].map(m=>m[1]).slice(0,5);
      for(const tag of tags){
        if(known.has(tag))continue;
        try{
          const release=await this.json('https://api.github.com/repos/dythz/luminadub/releases/tags/'+encodeURIComponent(tag));
          if(release&&release.tag_name===tag&&!release.draft)found.push(release);
        }catch{}
      }
    }catch{}
    return found;
  }
  async fetchInstaller(directory){
    if(this.busy)throw new Error('A atualização já está sendo preparada.');
    if(!this.candidate)throw new Error('Verifique se há uma atualização primeiro.');
    this.busy=true;this.report({phase:'downloading',percent:0});
    try{
      const name='LuminaDub-'+this.candidate.version+'-'+this.candidate.buildId.slice(0,12)+'-Setup.exe';
      const filename=path.join(directory,name);
      await this.save(this.candidate.setup.url,filename,this.candidate.setup.sha256,progress=>this.report({phase:'downloading',percent:progress.total?Math.round(progress.received/progress.total*100):0}));
      this.file=filename;return this.report({phase:'ready',percent:100});
    }catch(error){this.report({phase:'error',error:error.message});throw error;}
    finally{this.busy=false;}
  }
  async verifiedInstaller(){
    if(!this.file||!this.candidate||!fs.existsSync(this.file)||await this.hash(this.file)!==this.candidate.setup.sha256.toLowerCase())throw new Error('O instalador precisa ser baixado e verificado novamente.');
    return this.file;
  }
}
module.exports={compareVersions,validateManifest,isNewerBuild,UpdateService};
