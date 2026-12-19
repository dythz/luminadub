'use strict';
const https = require('node:https');
const net = require('node:net');

// Endereços que nunca podem ser o servidor da GPU: locais ou de rede interna.
const PRIVATE_SUFFIXES = ['.local', '.internal', '.lan', '.localhost', '.home.arpa'];
const DNS_NAME = /^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)+$/;

function isPublicHostname(host) {
  const bare = String(host || '').replace(/^\[|\]$/g, '').toLowerCase();
  if (!bare || bare.length > 253 || bare === 'localhost' || net.isIP(bare)) return false;
  if (PRIVATE_SUFFIXES.some(suffix => bare.endsWith(suffix))) return false;
  return DNS_NAME.test(bare);
}

function validateRemote(input) {
  let url;
  try { url = new URL(input?.url); } catch { throw new Error('Informe a URL HTTPS do servidor de GPU.'); }
  if (url.protocol !== 'https:' || url.port || url.username || url.password || url.search || url.hash || !['','/'].includes(url.pathname)) {
    throw new Error('Use só a URL HTTPS do servidor, sem caminho, porta ou parâmetros.');
  }
  const host = url.hostname.toLowerCase();
  if (host.includes('proxy.runpod.net')) {
    // Parece RunPod: exige o formato exato (impede abc-5000.proxy.runpod.net.outro-site).
    const match = host.match(/^[a-z0-9]+-([1-9][0-9]{0,4})\.proxy\.runpod\.net$/);
    if (!match || Number(match[1]) > 65535) throw new Error('Use a URL HTTPS do serviço no RunPod, no formato https://ID-5000.proxy.runpod.net.');
  } else if (!isPublicHostname(host)) {
    throw new Error('Informe um endereço público HTTPS (a URL do túnel do seu servidor de GPU).');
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
        reject(new Error(response.statusCode === 401 ? 'Token inválido. Confira o token configurado no servidor.' : 'O serviço da GPU ainda não está disponível. Confira o endereço e o terminal do servidor.'));
        return;
      }
      let body='';
      response.on('data', chunk => {body+=chunk;if(body.length>16384)req.destroy(new Error('Resposta inválida do servidor.'));});
      response.on('end', () => {
        try {
          const value=JSON.parse(body);
          if(value.service!=='luminadub'||value.protocol!==1||value.authenticated!==true) throw new Error();
          resolve(value);
        } catch {reject(new Error('Esta URL não aponta para um servidor LuminaDub compatível.'));}
      });
      response.on('error',()=>reject(new Error('A conexão com a GPU foi interrompida.')));
    });
    req.on('timeout',()=>req.destroy(new Error('O servidor demorou para responder. Confira se a GPU está ligada.')));
    req.on('error',()=>reject(new Error('Não foi possível conectar. Confira a URL, a conexão e se a GPU está ligada.')));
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
module.exports={validateRemote,probeRemote,remoteHeaders,isPublicHostname};
