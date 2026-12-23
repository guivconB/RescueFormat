import assert from 'node:assert/strict';
import { test } from 'node:test';
import { describeJob, formatDuration, isActive, itemSummary, jobNotes, progressPct, runKey } from './backup.js';

const GB = 1024 ** 3;
const job = (changes) => ({
  status: 'running', phase: 'copying', label: 'HD', destination: 'E:\\', total_bytes: 4 * GB, done_bytes: GB,
  copied_files: 3, checked: 0, to_check: 0, versions: 0, sample: null, drivers: null, items: [], ...changes,
});

test('tempo restante em linguagem comum', () => {
  assert.equal(formatDuration(null), '');
  assert.equal(formatDuration(12), 'menos de 1 min');
  assert.equal(formatDuration(59 * 60 + 40), '1 h');
  assert.equal(formatDuration(80 * 60), '1 h 20 min');
});

test('a porcentagem só chega a 100 quando a cópia acaba', () => {
  assert.equal(progressPct(job()), 25);
  assert.equal(progressPct(job({ done_bytes: 4 * GB })), 99);
  assert.equal(progressPct(job({ phase: 'comparing' })), null);
  assert.equal(progressPct(job({ total_bytes: 0, done_bytes: 0 })), null);
  assert.equal(progressPct(job({ phase: 'checking', checked: 30, to_check: 120 })), 25);
  assert.equal(progressPct(job({ status: 'done', phase: 'finished' })), 100);
});

test('pausado e desconectado ainda são um backup em andamento', () => {
  assert.deepEqual(['running', 'paused', 'disconnected', 'stopped', 'done', 'error', 'idle'].filter((status) => isActive({ status })),
    ['running', 'paused', 'disconnected']);
  assert.equal(isActive(null), false);
});

test('backup com falha ou parado nunca aparece como concluído', () => {
  assert.equal(describeJob(job({ status: 'done' })).tone, 'good');
  for (const status of ['failed', 'corrupted', 'source_missing']) {
    assert.equal(describeJob(job({ status: 'done', items: [{ status }] })).tone, 'bad');
  }
  assert.match(describeJob(job({ status: 'stopped' })).text, /incompleto/);
  assert.equal(describeJob(job({ status: 'error', error: 'Não cabe no destino.' })).text, 'Não cabe no destino.');
  assert.match(describeJob(job({ offline: true })).title, /Sem contato/);
});

test('resumo de cada item', () => {
  assert.equal(itemSummary({ status: 'pending', to_copy: 1240, copy_bytes: 2 * GB }), '1.240 arquivos · 2.0 GB');
  assert.equal(itemSummary({ status: 'copying', to_copy: 2, done_bytes: GB, copy_bytes: 2 * GB }), '1.0 GB de 2.0 GB');
  assert.equal(itemSummary({ status: 'ok', to_copy: 0 }), 'nada mudou');
  assert.equal(itemSummary({ status: 'corrupted' }), 'conteúdo diferente do original');
});

test('notas só aparecem quando há o que dizer', () => {
  assert.deepEqual(jobNotes(job()), []);
  const notes = jobNotes(job({ drivers: 'refused', versions: 1, sample: { files: 300, different: 0 } }));
  assert.equal(notes.length, 3);
  assert.match(notes[1], /1 arquivo trocado foi guardado/);
  assert.match(jobNotes(job({ sample: { files: 300, different: 2 } }))[0], /troque o disco/);
});

test('uma verificação antiga deixa de valer quando outro backup começa ou termina', () => {
  const at = (changes) => runKey({ destination: 'E:\\', started_at: '2026-01-01T10:00:00', status: 'running', ...changes }, 'E:\\');
  const keys = [at({}), at({ status: 'done' }), at({ status: 'stopped' }), at({ status: 'done', started_at: '2026-01-01T11:00:00' })];
  assert.equal(new Set(keys).size, 4);
  assert.equal(at({ status: 'paused' }), at({}));
  assert.equal(at({ destination: 'F:\\' }), null);
  assert.equal(runKey(null, 'E:\\'), null);
});
