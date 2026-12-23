import assert from 'node:assert/strict';
import { test } from 'node:test';
import { groupRepos, pendingParts, repoCommands, repoError } from './repos.js';

const base = {
  path: 'C:\\app', branch: 'main', changed: 0, untracked: 0, unpushed: 0, branches: [], stashes: 0,
  remote: 'origin', ignored: [], pending: true, error: null,
};
const commands = (changes) => repoCommands({ ...base, ...changes }).trimEnd().split('\n');

test('descreve cada tipo de pendência', () => {
  assert.deepEqual(pendingParts({ ...base, changed: 1, untracked: 2, unpushed: 3, branches: ['a', 'b'], stashes: 1 }),
    ['1 arquivo alterado', '2 arquivos novos', '3 commits sem push (a, b)', '1 stash guardado']);
  assert.deepEqual(pendingParts(base), []);
});

test('só push quando os commits já existem', () => {
  assert.deepEqual(commands({ unpushed: 1, branches: ['tela'] }),
    ["Set-Location -LiteralPath 'C:\\app'", 'git status', "git push -u 'origin' 'tela'"]);
});

test('alterações na branch atual entram no push junto com as outras branches', () => {
  assert.equal(commands({ changed: 1, unpushed: 1, branches: ['tela'] }).at(-1), "git push -u 'origin' 'main' 'tela'");
});

test('sem servidor pede para criar um', () => {
  const lines = commands({ remote: null, unpushed: 2, branches: ['main'] });
  assert.ok(lines.includes('git remote add origin ENDERECO_DO_REPOSITORIO'));
  assert.equal(lines.at(-1), "git push -u origin 'main'");
});

test('commit fora de uma branch ganha uma antes do push', () => {
  const lines = commands({ branch: null, unpushed: 1 });
  assert.ok(lines.includes('git switch -c trabalho-salvo'));
  assert.equal(lines.at(-1), "git push -u 'origin' 'trabalho-salvo'");
});

test('nomes estranhos não viram comando', () => {
  const lines = commands({ path: "C:\\d'água $(calc)", unpushed: 1, branches: ['x\u2019;calc;\u2018', '$(calc)'] });
  assert.equal(lines[0], "Set-Location -LiteralPath 'C:\\d''água $(calc)'");
  assert.equal(lines.at(-1), "git push -u 'origin' 'x\u2019\u2019;calc;\u2018\u2018' '$(calc)'");
});

test('separa os projetos pelo que falta fazer', () => {
  const repos = [base, { ...base, pending: false, error: 'owner' }, { ...base, pending: false, ignored: ['.env'] },
    { ...base, pending: false }];
  const groups = groupRepos(repos);
  assert.deepEqual([groups.pending.length, groups.unverified.length, groups.ignored.length, groups.clean.length], [1, 1, 1, 2]);
  assert.match(repoError(repos[1]), /outro usuário/);
  assert.equal(repoError(base), '');
});
