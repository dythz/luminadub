'use strict';
const https = require('node:https');

function validateRemote(input) {
  let url;
  try { url = new URL(input?.url); } catch { throw new Error('Informe a URL HTTPS do seu Pod.'); }
  const match = url.hostname.match(/^[a-z0-9]+-([1-9][0-9]{0,4})\.proxy\.runpod\.net$/);
  if (url.protocol !== 'https:' || !match || Number(match[1]) > 65535 || url.port || url.username || url.password || url.search || url.hash || !['','/'].includes(url.pathname)) {
    throw new Error('Use a URL HTTPS do serviço no RunPod, no formato https://ID-5000.proxy.runpod.net.');
  }
  if (typeof input.token !== 'string' || !/^[A-Za-z0-9_-]{32,256}$/.test(input.token)) throw new Error('Informe o token de conexão do LuminaDub com pelo menos 32 caracteres.');
  return {origin:url.origin, token:input.token};
}

function probeRemote(connection, transport = https) {
  return new Promise((resolve,reject) => {
    const req = transport.get(connection.origin+'/api/remote/health', {
      headers:{Authorization:'Bearer '+connection.token,Accept:'application/json'}, timeout:15000
    }, response => {
      if (response.statusCode !== 200) {
        response.resume();
        reject(new Error(response.statusCode === 401 ? 'Token inválido. Confira o token configurado no Pod.' : 'O serviço do Pod ainda não está disponível. Confira a porta e o terminal do Pod.'));
        return;
      }
      let body='';
      response.on('data', chunk => {body+=chunk;if(body.length>16384)req.destroy(new Error('Resposta inválida do Pod.'));});
      response.on('end', () => {
        try {
          const value=JSON.parse(body);
          if(value.service!=='luminadub'||value.protocol!==1||value.authenticated!==true) throw new Error();
          resolve(value);
        } catch {reject(new Error('Esta URL não aponta para um servidor LuminaDub compatível.'));}
      });
      response.on('error',()=>reject(new Error('A conexão com o Pod foi interrompida.')));
    });
    req.on('timeout',()=>req.destroy(new Error('O Pod demorou para responder. Confira se está ligado.')));
    req.on('error',()=>reject(new Error('Não foi possível conectar ao Pod. Confira a URL, a conexão e se ele está ligado.')));
  });
}
function remoteHeaders(url, original, connection) {
  const headers={...original};
  if (!connection) return headers;
  const value='Bearer '+connection.token;
  for (const key of Object.keys(headers)) if (key.toLowerCase()==='authorization' && headers[key]===value) delete headers[key];
  if (new URL(url).origin===connection.origin) headers.Authorization=value;
  return headers;
}
module.exports={validateRemote,probeRemote,remoteHeaders};
