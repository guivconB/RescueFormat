import assert from 'node:assert/strict';
import { test } from 'node:test';
import { applyProfile, changeSummary, DOWNLOADABLE, PROFILES, undoProfile } from './profiles.js';

const profile = (id) => PROFILES.find((p) => p.id === id);
const HOME = 'C:\\Users\\teste';
const extra = (gem_id, name, group, path = `${HOME}\\${name}`) => ({ gem_id, name, group, path, kind: 'dir', size: 1 });
const repo = (path, changes) => ({ path, pending: true, ignored: [], partition: false, ...changes });
const scan = {
  gems: ['pasta_documents', 'ssh', 'vscode', 'android_sdk', 'saved_games', 'antigravity']
    .map((gem_id) => ({ gem_id, path: `${HOME}\\${gem_id}`, kind: 'dir' })),
  uncovered: [
    extra('e_docker', '.docker', 'config'), extra('e_outro', '.programa', 'config'), extra('e_receitas', 'Receitas', 'personal'),
    extra('e_projetos', 'projetos', 'system_root', 'C:\\projetos'), extra('e_jogos', 'jogos', 'system_root', 'C:\\jogos'),
    extra('e_cache', '.gradle', 'rebuildable'), extra('e_banco', 'MySQL', 'database'),
  ],
  repos: [repo('C:\\projetos\\exemplo'), repo('C:\\jogos\\mod', { pending: false }), repo('D:\\outro', { partition: true }),
    repo(`${HOME}\\pasta_documents\\site`)],
};
const start = { excludedGems: ['android_sdk'], includedExtras: ['e_receitas'] };

test('nenhum perfil desmarca algo que não dá para baixar de novo', () => {
  assert.deepEqual([...DOWNLOADABLE].sort(), ['android_emulator', 'android_sdk', 'vscode']);
  const all = { excludedGems: [], includedExtras: scan.uncovered.map((e) => e.gem_id) };
  for (const p of PROFILES) {
    const next = applyProfile(p, scan, all);
    assert.deepEqual(next.excludedGems.filter((id) => !DOWNLOADABLE.includes(id)), []);
    assert.deepEqual(next.includedExtras, all.includedExtras);
  }
});

test('Dev leva as configurações conhecidas e a pasta com projeto pendente', () => {
  const next = applyProfile(profile('dev'), scan, { ...start, excludedGems: ['android_sdk', 'vscode', 'ssh'] });
  assert.deepEqual(next.includedExtras, ['e_receitas', 'e_docker', 'e_projetos']);
  assert.deepEqual(next.excludedGems, ['android_sdk']);
  assert.deepEqual(changeSummary(next.change), {
    added: ['Chaves SSH', 'Extensões VSCode', '.docker', 'projetos'], removed: [], hasConfig: true,
  });
});

test('um projeto com .env ignorado pelo Git também conta', () => {
  const repos = [repo('C:\\jogos\\mod', { pending: false, ignored: ['.env'] })];
  assert.deepEqual(applyProfile(profile('dev'), { ...scan, repos }, start).includedExtras, ['e_receitas', 'e_docker', 'e_jogos']);
});

test('caches e bancos nunca entram, porque não são copiáveis', () => {
  const next = applyProfile(profile('dev'), scan, start);
  assert.ok(!next.includedExtras.includes('e_cache') && !next.includedExtras.includes('e_banco'));
});

test('desfazer volta só o que o perfil mudou', () => {
  const next = applyProfile(profile('gamer'), scan, { ...start, excludedGems: ['android_sdk', 'saved_games'] });
  assert.deepEqual(next.excludedGems, ['android_sdk', 'vscode']);
  const edited = { excludedGems: [...next.excludedGems, 'ssh'], includedExtras: [...next.includedExtras, 'e_outro'] };
  assert.deepEqual(undoProfile(next.change, edited), {
    excludedGems: ['android_sdk', 'ssh', 'saved_games'], includedExtras: ['e_receitas', 'e_outro'],
  });
});

test('aplicar o mesmo perfil de novo não muda nada', () => {
  const once = applyProfile(profile('student'), scan, start);
  const twice = applyProfile(profile('student'), scan, once);
  assert.deepEqual(changeSummary(twice.change), { added: [], removed: [], hasConfig: false });
});
