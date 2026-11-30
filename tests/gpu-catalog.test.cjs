'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const {gpuSpeed, qualityOptions, validQuality, recommendedQuality} = require('../app/gpu-catalog.cjs');

const g = (name, memoryMb) => ({name, memoryMb});

test('variantes Ti/Super nao caem no modelo base', () => {
  assert.equal(gpuSpeed(g('NVIDIA GeForce RTX 3060 Ti', 8192)), 1.15);
  assert.equal(gpuSpeed(g('NVIDIA GeForce RTX 3060', 12288)), 1);
  assert.equal(gpuSpeed(g('NVIDIA GeForce RTX 2060 SUPER', 8192)), 0.8);
  assert.equal(gpuSpeed(g('NVIDIA GeForce RTX 2060', 6144)), 0.7);
  assert.equal(gpuSpeed(g('NVIDIA GeForce RTX 4060 Laptop GPU', 8188)), 1.05 * 0.75);
  assert.equal(gpuSpeed(g('Placa desconhecida', 16384)), 1.5);
  assert.equal(gpuSpeed(null), 0);
});

test('RTX 3060: voz melhor recomendada, ~5 min por video de 5 min', () => {
  const [big, small] = qualityOptions(g('NVIDIA GeForce RTX 3060', 12288));
  assert.ok(big.recommended && big.fits && !big.note);
  assert.deepEqual([big.low, big.high], [4, 6]);
  assert.ok(small.fits && !small.recommended);
});

test('RTX 2060 6 GB: leve recomendada, voz melhor liberada com aviso', () => {
  const [big, small] = qualityOptions(g('NVIDIA GeForce RTX 2060', 6144));
  assert.ok(big.fits && big.roomy === false && big.note);
  assert.ok(small.fits && small.recommended);
  assert.equal(validQuality('1.7B', g('NVIDIA GeForce RTX 2060', 6144)), '1.7B');
  assert.equal(validQuality('???', g('NVIDIA GeForce RTX 2060', 6144)), '0.6B');
});

test('placa de 8 GB pode escolher a voz melhor, com aviso', () => {
  const gpu = g('NVIDIA GeForce RTX 3070', 8192);
  const [big] = qualityOptions(gpu);
  assert.ok(big.fits && big.note);
  assert.equal(validQuality('1.7B', gpu), '1.7B');
  assert.equal(recommendedQuality(gpu), '0.6B');
});

test('placas maiores sao mais rapidas; CPU leva mais de uma hora', () => {
  const [big4090] = qualityOptions(g('NVIDIA GeForce RTX 4090', 24564));
  assert.ok(big4090.high <= 3);
  const [cpu] = qualityOptions(null);
  assert.ok(cpu.low >= 60);
  assert.equal(validQuality('qualquer', null), '1.7B');
});
