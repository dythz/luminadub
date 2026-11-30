'use strict';
// Velocidade aproximada de cada placa em relação a uma RTX 3060 12 GB (= 1),
// onde um vídeo de 5 minutos leva ~5 minutos com a voz 1.7B (medido).
// A geração de voz roda em CUDA graphs e depende mais do clock/memória que
// do tamanho da placa; RTX 20/GTX 16 perdem mais por não acelerar bfloat16.
// Ordem importa: "3060 Ti" antes de "3060", "2060 Super" antes de "2060".
const SPEED = [
  [/RTX\s*PRO\s*6000|H200|H100/i, 3.0],
  [/A100|L40S?\b/i, 2.4],
  [/RTX\s*6000\s*Ada|RTX\s*5000\s*Ada/i, 2.2],
  [/A6000/i, 1.7], [/A5000/i, 1.4], [/A4000|\bL4\b/i, 1.1], [/\bT4\b/i, 0.6],
  [/5090/, 2.6], [/5080/, 2.0], [/5070\s*Ti/i, 1.8], [/5070/, 1.6], [/5060\s*Ti/i, 1.25], [/5060/, 1.15], [/5050/, 0.95],
  [/4090/, 2.3], [/4080/, 1.9], [/4070\s*Ti/i, 1.6], [/4070/, 1.45], [/4060\s*Ti/i, 1.2], [/4060/, 1.05], [/4050/, 0.9],
  [/3090/, 1.6], [/3080\s*Ti/i, 1.55], [/3080/, 1.45], [/3070\s*Ti/i, 1.3], [/3070/, 1.2], [/3060\s*Ti/i, 1.15], [/3060/, 1.0], [/3050/, 0.65],
  [/2080\s*Ti/i, 1.1], [/2080/, 0.95], [/2070\s*Super/i, 0.9], [/2070/, 0.85], [/2060\s*Super/i, 0.8], [/2060/, 0.7],
  [/GTX\s*16/i, 0.5], [/GTX\s*10/i, 0.4],
];
// Minutos para dublar um vídeo de 5 minutos numa RTX 3060, por modelo de voz.
const BASE_MINUTES = {'1.7B':5, '0.6B':4.6};
const CPU_MINUTES = {'1.7B':90, '0.6B':60};
// Pico de VRAM medido do Qwen (1.7B 4,5 GB; 0.6B 2,6 GB) + Whisper/Demucs/tradutor.
const MIN_VRAM = {'1.7B':7500, '0.6B':5000};

function gpuSpeed(gpu) {
  if (!gpu) return 0;
  const name = String(gpu.name || '');
  let speed = null;
  for (const [pattern, value] of SPEED) if (pattern.test(name)) { speed = value; break; }
  if (speed === null) {
    const mb = Number(gpu.memoryMb) || 0;
    speed = mb <= 8500 ? 0.8 : mb <= 12500 ? 1 : mb <= 24500 ? 1.5 : 2;
  }
  // Versões de notebook rodam com menos energia.
  if (/laptop|mobile|max-q/i.test(name)) speed *= 0.75;
  return speed;
}

function recommendedQuality(gpu) {
  const mb = Number(gpu?.memoryMb) || 0;
  return mb > 0 && mb < 10500 ? '0.6B' : '1.7B';
}

function estimateRange(gpu, quality) {
  const speed = gpuSpeed(gpu);
  const minutes = speed ? BASE_MINUTES[quality] / speed : CPU_MINUTES[quality];
  const low = Math.max(1, Math.round(minutes * 0.85));
  const high = Math.max(low + 1, Math.round(minutes * 1.25));
  return {low, high};
}

function qualityOptions(gpu) {
  const mb = Number(gpu?.memoryMb) || 0;
  const recommended = recommendedQuality(gpu);
  return [
    {id:'1.7B', title:'Voz melhor', detail:'Mais natural e parecida com o narrador.', size:'4,5 GB na placa'},
    {id:'0.6B', title:'Mais leve', detail:'Um pouco mais rápida, voz um pouco menos natural.', size:'2,6 GB na placa'},
  ].map(option => {
    // Nada fica bloqueado: a pessoa escolhe, e o aviso diz o risco.
    const roomy = !gpu || mb >= MIN_VRAM[option.id];
    const tight = gpu && roomy && option.id === '1.7B' && mb < 10500;
    return {...option, ...estimateRange(gpu, option.id), recommended:option.id === recommended, fits:true, roomy,
      note:!roomy ? 'Pouca memória nesta placa: pode ficar lenta ou travar.' : tight ? 'Cabe, mas no limite: feche jogos e outros programas.' : ''};
  });
}

function validQuality(value, gpu) {
  const option = qualityOptions(gpu).find(item => item.id === value);
  return option ? option.id : recommendedQuality(gpu);
}

module.exports = {gpuSpeed, recommendedQuality, estimateRange, qualityOptions, validQuality};
