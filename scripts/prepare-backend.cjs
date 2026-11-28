'use strict';
const fs = require('node:fs');
const path = require('node:path');
const {spawnSync} = require('node:child_process');
const vm = require('node:vm');
const root = path.resolve(__dirname,'..');
const destination = path.join(root,'build','backend');

async function main() {
  const version=JSON.parse(fs.readFileSync(path.join(root,'package.json'),'utf8')).version;
  fs.writeFileSync(path.join(root,'app','build-info.json'),JSON.stringify({version,buildId:process.env.GITHUB_SHA||'local',buildTime:new Date().toISOString()},null,2));
  fs.mkdirSync(path.dirname(destination),{recursive:true});
  // Keep source untouched; only the packaged copy is transformed.
  fs.cpSync(path.join(root,'backend'), destination, {recursive:true,filter:source => !source.split(path.sep).includes('__pycache__') && !source.endsWith('.pyc')});
  const htmlPath = path.join(destination,'static','index.html');
  let html = fs.readFileSync(htmlPath,'utf8');
  const configScript = html.match(/<script>\s*tailwind\.config=([\s\S]*?)<\/script>/);
  if (!configScript) throw new Error('Configuração do Tailwind não encontrada.');
  const config = vm.runInNewContext(`(${configScript[1].trim().replace(/;$/, '')})`,{}, {timeout:1000});
  config.content = [htmlPath.replaceAll('\\','/')];
  const configFile = path.join(root,'build','tailwind.config.cjs');
  fs.writeFileSync(configFile,`module.exports = ${JSON.stringify(config)};`);
  const vendor = path.join(destination,'static','vendor');
  fs.mkdirSync(vendor,{recursive:true});
  const input = path.join(root,'build','tailwind-input.css');
  fs.writeFileSync(input,'@tailwind base;\n@tailwind components;\n@tailwind utilities;');
  const cli = require.resolve('tailwindcss/lib/cli.js');
  const result = spawnSync(process.execPath,[cli,'-c',configFile,'-i',input,'-o',path.join(vendor,'tailwind.css'),'--minify'],{stdio:'inherit',windowsHide:true});
  if (result.status !== 0) throw new Error('Falha ao compilar o CSS do aplicativo.');
  html = html.replace('<script src="https://cdn.tailwindcss.com"></script>', '<link rel="stylesheet" href="/static/vendor/tailwind.css">').replace(configScript[0],'');
  html = html.replace(/<link[^>]+href="https:\/\/fonts\.googleapis\.com[^>]+>/g,'');
  html = html.replace('</head>','<link rel="stylesheet" href="/static/vendor/fonts.css">\n</head>');
  html = html.replace(/(<body[^>]*>)/,'$1\n<div style="height:34px;min-height:34px;flex-shrink:0;-webkit-app-region:drag;background:#08090b;user-select:none;padding:9px 16px;font-size:10px;color:#8492a3">LuminaDub</div>');
  fs.writeFileSync(htmlPath,html);
  const response = await fetch('https://fonts.googleapis.com/css2?family=Geist:wght@100..900&family=Material+Symbols+Outlined:wght@100..700&display=swap', {headers:{'User-Agent':'Mozilla/5.0 Chrome/130.0.0.0 Safari/537.36'},signal:AbortSignal.timeout(60000)});
  if (!response.ok) throw new Error(`Não foi possível baixar as fontes: HTTP ${response.status}`);
  let css = await response.text();
  const urls = [...new Set([...css.matchAll(/url\((https:\/\/fonts\.gstatic\.com\/[^)]+)\)/g)].map(match => match[1]))];
  if (!urls.length) throw new Error('As fontes locais não foram encontradas.');
  for (let index=0;index<urls.length;index++) {
    const font = await fetch(urls[index],{signal:AbortSignal.timeout(60000)});
    if (!font.ok) throw new Error('Falha no download da fonte.');
    const filename = `font-${index}.woff2`;
    fs.writeFileSync(path.join(vendor,filename),Buffer.from(await font.arrayBuffer()));
    css = css.replaceAll(urls[index],`/static/vendor/${filename}`);
  }
  fs.writeFileSync(path.join(vendor,'fonts.css'),css);
  const installerFonts = path.join(root,'app','vendor');
  fs.mkdirSync(installerFonts,{recursive:true});
  for (let index=0;index<urls.length;index++) fs.copyFileSync(path.join(vendor,`font-${index}.woff2`),path.join(installerFonts,`font-${index}.woff2`));
  fs.writeFileSync(path.join(installerFonts,'fonts.css'),css.replaceAll('/static/vendor/','./'));
  fs.writeFileSync(path.join(vendor,'FONT-SOURCES.txt'),'Geist: https://github.com/vercel/geist-font (SIL Open Font License)\nMaterial Symbols: https://github.com/google/material-design-icons (Apache 2.0)\n');
  console.log('Backend preparado com estilos e fontes locais.');
}
main().catch(error => {console.error(error);process.exitCode=1;});
