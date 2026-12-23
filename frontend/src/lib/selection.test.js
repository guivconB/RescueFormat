import assert from 'node:assert/strict';
import { test } from 'node:test';
import { currentSelection, isCovered, missingFromPackage, shortList } from './selection.js';

const scan = {
  gems: [{ gem_id: 'pasta_documents' }, { gem_id: 'ssh' }],
  uncovered: [{ gem_id: 'extra_1', name: '.gemini' }, { gem_id: 'extra_2', name: '.docker' }],
  apps: { auto: [{ id: 'Git.Git', name: 'Git' }] },
  bookmarks: [{ id: 'chrome/Default', browser: 'Chrome', profile: 'Pessoal' }],
};
const state = { excludedGems: ['ssh'], includedExtras: ['extra_1'], excludedPackages: [], excludedBookmarks: [] };
const saved = { gems: ['pasta_documents'], extras: ['extra_1'], packages: ['Git.Git'], bookmarks: ['chrome/Default'] };
const missing = (changes, pack = saved) => missingFromPackage(currentSelection(scan, { ...state, ...changes }), pack);

test('nada falta quando o pacote tem tudo o que está marcado', () => {
  assert.deepEqual(missing({}), []);
});

test('marcar algo depois de gerar o pacote aparece como faltando', () => {
  assert.deepEqual(missing({ includedExtras: ['extra_1', 'extra_2'] }), ['.docker']);
  assert.deepEqual(missing({ excludedGems: [] }), ['Chaves SSH']);
});

test('programas e favoritos também contam', () => {
  assert.deepEqual(missing({}, { ...saved, packages: [], bookmarks: [] }), ['Git', 'Favoritos: Chrome Pessoal']);
});

test('desmarcar algo depois não invalida o pacote', () => {
  assert.deepEqual(missing({ includedExtras: [], excludedGems: ['ssh', 'pasta_documents'] }), []);
});

test('item novo de outra varredura falta no pacote antigo', () => {
  const novo = { ...scan, uncovered: [...scan.uncovered, { gem_id: 'extra_3', name: 'Projeto novo' }] };
  const atual = currentSelection(novo, { ...state, includedExtras: ['extra_1', 'extra_3'] });
  assert.deepEqual(missingFromPackage(atual, saved), ['Projeto novo']);
});

test('sem pacote não há o que comparar, e varredura mínima não quebra', () => {
  assert.deepEqual(missing({}, null), []);
  assert.deepEqual(missingFromPackage(currentSelection({ gems: [] }, state), saved), []);
});

test('lista curta', () => {
  assert.equal(shortList(['A', 'B', 'C']), 'A, B, C');
  assert.equal(shortList(['A', 'B', 'C', 'D', 'E']), 'A, B, C e mais 2');
});

test('sabe se uma pasta vai para o backup com a seleção atual', () => {
  const data = {
    gems: [{ gem_id: 'pasta_documents', kind: 'dir', path: 'C:\\U\\OneDrive\\Documentos' },
      { gem_id: 'claude_memory', kind: 'dir', path: 'C:\\U\\.claude\\projects', projects: 'memory' }],
    uncovered: [{ gem_id: 'extra_1', kind: 'dir', path: 'C:\\U\\OneDrive' }],
  };
  const covered = (path, excludedGems = [], includedExtras = []) => isCovered(path, data, { excludedGems, includedExtras });
  assert.equal(covered('c:\\u\\onedrive\\documentos\\app'), true);
  assert.equal(covered('C:\\U\\OneDrive\\Documentos2'), false);
  assert.equal(covered('C:\\U\\OneDrive\\app'), false);
  assert.equal(covered('C:\\U\\OneDrive\\app', [], ['extra_1']), true);
  assert.equal(covered('C:\\U\\OneDrive\\Documentos\\app', ['pasta_documents'], ['extra_1']), false);
  assert.equal(covered('C:\\U\\.claude\\projects\\x'), false);
});
