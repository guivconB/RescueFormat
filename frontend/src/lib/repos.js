// Textos e comandos dos projetos Git com trabalho que só existe neste PC (backend/repos.py).

const plural = (n, one, many) => `${n} ${n === 1 ? one : many}`;

const REPO_ERRORS = {
  no_git: 'O Git não está instalado neste PC.',
  owner: 'A pasta pertence a outro usuário do Windows, e o Git se recusa a ler.',
  timeout: 'O Git demorou demais para responder.',
  failed: 'O Git não conseguiu ler este projeto.',
};

export const repoError = (repo) => (repo.error ? REPO_ERRORS[repo.error] || REPO_ERRORS.failed : '');

// O que falta enviar, em uma lista de frases curtas
export function pendingParts(repo) {
  const parts = [];
  if (repo.changed) parts.push(plural(repo.changed, 'arquivo alterado', 'arquivos alterados'));
  if (repo.untracked) parts.push(plural(repo.untracked, 'arquivo novo', 'arquivos novos'));
  if (repo.unpushed) {
    const where = repo.branches && repo.branches.length > 0 ? ` (${repo.branches.join(', ')})` : '';
    parts.push(plural(repo.unpushed, 'commit sem push', 'commits sem push') + where);
  }
  if (repo.stashes) parts.push(plural(repo.stashes, 'stash guardado', 'stashes guardados'));
  return parts;
}

// Texto literal no PowerShell. Nomes de pastas e branches podem ter $, ; ou aspas, inclusive as curvas,
// que o PowerShell também aceita como fim de texto.
const quote = (text) => `'${text.replace(/['\u2018-\u201b]/g, '$&$&')}'`;

const SAFE_BRANCH = 'trabalho-salvo';

// Comandos para a pessoa conferir e rodar no PowerShell. O app nunca executa nenhum deles.
export function repoCommands(repo) {
  const lines = [`Set-Location -LiteralPath ${quote(repo.path)}`, 'git status'];
  const detached = !repo.branch;
  if (detached) lines.push('# Fora de uma branch: cria uma para não perder os commits', `git switch -c ${SAFE_BRANCH}`);
  if (repo.changed || repo.untracked) {
    lines.push('# Confira a lista acima antes de continuar', 'git add -A', 'git commit -m "Descreva o que mudou"');
  }
  const branches = [...new Set([
    ...(repo.changed || repo.untracked || detached ? [repo.branch || SAFE_BRANCH] : []),
    ...(repo.branches || []),
  ])];
  if (!repo.remote) {
    lines.push('# Sem servidor: crie um repositório vazio no GitHub e troque o endereço abaixo',
      'git remote add origin ENDERECO_DO_REPOSITORIO');
  }
  const remote = repo.remote ? quote(repo.remote) : 'origin';
  if (branches.length > 0) lines.push(`git push -u ${remote} ${branches.map(quote).join(' ')}`);
  if (repo.stashes) {
    lines.push('# Repita para cada stash, trocando o nome da branch', 'git stash branch stash-1', 'git add -A',
      'git commit -m "Descreva o que estava guardado"', `git push -u ${remote} stash-1`);
  }
  return `${lines.join('\n')}\n`;
}

// Projetos separados pelo que a pessoa precisa fazer
export function groupRepos(repos) {
  return {
    pending: repos.filter((r) => r.pending),
    unverified: repos.filter((r) => !r.pending && r.error),
    ignored: repos.filter((r) => !r.pending && !r.error && r.ignored.length > 0),
    clean: repos.filter((r) => !r.pending && !r.error),
  };
}
