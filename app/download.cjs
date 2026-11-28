'use strict';
const https = require('node:https');
const fs = require('node:fs');
const path = require('node:path');
const crypto = require('node:crypto');
const {Transform} = require('node:stream');
const {pipeline} = require('node:stream/promises');

const DOWNLOAD_HOSTS = ['api.github.com', 'github.com', 'objects.githubusercontent.com', 'release-assets.githubusercontent.com', 'www.gyan.dev'];
function checkUrl(raw) {
  const url = new URL(raw);
  if (url.protocol !== 'https:' || url.username || url.password || !DOWNLOAD_HOSTS.includes(url.hostname)) {
    throw new Error('O download apontou para uma origem não reconhecida.');
  }
  return url;
}
function request(url, redirects = 0) {
  checkUrl(url);
  return new Promise((resolve, reject) => {
    const req = https.get(url, {headers:{'User-Agent':'LuminaDub/0.1', 'Accept':'application/vnd.github+json'}}, response => {
      if ([301, 302, 303, 307, 308].includes(response.statusCode)) {
        response.resume();
        if (redirects >= 8 || !response.headers.location) return reject(new Error('Redirecionamentos demais no download.'));
        request(new URL(response.headers.location, url).href, redirects + 1).then(resolve, reject);
      } else if (response.statusCode !== 200) {
        response.resume();
        reject(new Error(`O servidor de download respondeu HTTP ${response.statusCode}. Tente novamente em alguns minutos.`));
      } else resolve(response);
    });
    req.setTimeout(60000, () => req.destroy(new Error('A conexão de download ficou sem responder.')));
    req.on('error', reject);
  });
}
async function getText(url, limit = 4 * 1024 * 1024) {
  const response = await request(url);
  let result = '';
  for await (const chunk of response) {
    result += chunk.toString();
    if (Buffer.byteLength(result) > limit) { response.destroy(); throw new Error('A resposta de download foi maior que o esperado.'); }
  }
  return result;
}
async function getJson(url) { return JSON.parse(await getText(url)); }
async function digest(filename) {
  const hash = crypto.createHash('sha256');
  for await (const chunk of fs.createReadStream(filename)) hash.update(chunk);
  return hash.digest('hex');
}
async function download(url, filename, sha256, onProgress = () => {}) {
  if (!/^[a-f0-9]{64}$/i.test(sha256 || '')) throw new Error('Não foi possível verificar a assinatura SHA-256 do download.');
  if (fs.existsSync(filename) && await digest(filename) === sha256.toLowerCase()) return filename;
  fs.mkdirSync(path.dirname(filename), {recursive:true});
  const partial = `${filename}.part`;
  const response = await request(url);
  const total = Number(response.headers['content-length']) || 0;
  let received = 0;
  let lastUpdate = 0;
  const counter = new Transform({transform(chunk, encoding, callback) {
    received += chunk.length;
    if (Date.now() - lastUpdate > 180) { onProgress({received, total}); lastUpdate = Date.now(); }
    callback(null, chunk);
  }});
  await pipeline(response, counter, fs.createWriteStream(partial));
  if (await digest(partial) !== sha256.toLowerCase()) throw new Error('O download não passou pela verificação SHA-256. Tente novamente.');
  fs.renameSync(partial, filename);
  onProgress({received, total:total || received});
  return filename;
}
module.exports = {checkUrl, getText, getJson, download, digest};
