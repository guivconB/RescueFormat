import { friendlyName, isInside } from './format.js';
import { isCovered } from './selection.js';

// O único que um perfil pode desmarcar: tudo aqui dá para baixar de novo. Nunca incluir pasta pessoal,
// jogo salvo, conversa ou configuração feita à mão.
export const DOWNLOADABLE = ['vscode', 'android_sdk', 'android_emulator'];

// Configurações de ferramentas de programação no primeiro nível do perfil do usuário
const DEV_CONFIG = new Set([
  '.aws', '.azure', '.bash_profile', '.bashrc', '.condarc', '.config', '.docker', '.gitignore_global', '.gradle', '.kube',
  '.m2', '.npmrc', '.nuget', '.profile', '.pypirc', '.terraform.d', '.vimrc', '.wslconfig', '.yarnrc', '.yarnrc.yml', '.zshrc',
]);

const isSelectable = (extra) => !['rebuildable', 'database', 'partition'].includes(extra.group);

// Pastas de fora do backup que guardam projetos com trabalho ou arquivos que o Git não traz de volta
function repoFolders(scanData, state) {
  const lost = (scanData.repos || []).filter((r) => !r.partition && (r.pending || r.ignored.length > 0)
    && !isCovered(r.path, scanData, state));
  return (e) => e.kind === 'dir' && lost.some((r) => r.path.toLowerCase() === e.path.toLowerCase() || isInside(r.path, e.path));
}

const isDevConfig = (e) => ['config', 'partial'].includes(e.group) && DEV_CONFIG.has(e.name.toLowerCase());

export const PROFILES = [
  {
    id: 'dev',
    name: 'Dev',
    text: 'Configurações de Docker, AWS, npm e outras ferramentas, mais as pastas com projetos Git que só existem neste PC.',
    keep: ['ssh', 'gitconfig', 'vscode', 'vscode_roaming', 'windows_terminal', 'claude_code', 'claude_memory', 'claude_history',
      'antigravity_config', 'antigravity', 'agent_skills'],
    drop: [],
    extras: (scanData, state) => {
      const hasRepo = repoFolders(scanData, state);
      return (e) => isDevConfig(e) || hasRepo(e);
    },
  },
  {
    id: 'gamer',
    name: 'Gamer',
    text: 'Jogos salvos, vídeos e cenas do OBS. Deixa de fora ferramentas de programação que dá para baixar de novo.',
    keep: ['saved_games', 'obs_studio', 'pasta_videos', 'pasta_documents'],
    drop: ['vscode', 'android_sdk', 'android_emulator'],
    extras: () => () => false,
  },
  {
    id: 'student',
    name: 'Estudante',
    text: 'Documentos, Área de Trabalho, Downloads e imagens. Deixa de fora ferramentas que dá para baixar de novo.',
    keep: ['pasta_documents', 'pasta_desktop', 'pasta_downloads', 'pasta_pictures', 'chrome_bookmarks', 'edge_bookmarks'],
    drop: ['vscode', 'android_sdk', 'android_emulator'],
    extras: () => () => false,
  },
];

// Parte do que está marcado agora: acrescenta o que o perfil pede e tira só o que dá para baixar de novo.
// `change` guarda o que mudou, para mostrar na tela e para desfazer.
export function applyProfile(profile, scanData, state) {
  const { excludedGems, includedExtras } = state;
  const wanted = profile.extras(scanData, state);
  const change = {
    id: profile.id,
    gemsIn: scanData.gems.filter((g) => profile.keep.includes(g.gem_id) && excludedGems.includes(g.gem_id)),
    gemsOut: scanData.gems.filter((g) => profile.drop.includes(g.gem_id) && DOWNLOADABLE.includes(g.gem_id)
      && !excludedGems.includes(g.gem_id)),
    extrasIn: (scanData.uncovered || []).filter((e) => isSelectable(e) && wanted(e) && !includedExtras.includes(e.gem_id)),
  };
  const ids = (items) => items.map((i) => i.gem_id);
  return {
    excludedGems: [...excludedGems.filter((id) => !ids(change.gemsIn).includes(id)), ...ids(change.gemsOut)],
    includedExtras: [...includedExtras, ...ids(change.extrasIn)],
    change,
  };
}

// Desfaz só o que o perfil mudou: o que a pessoa marcou depois continua como está
export function undoProfile(change, { excludedGems, includedExtras }) {
  const ids = (items) => items.map((i) => i.gem_id);
  return {
    excludedGems: [...new Set([...excludedGems.filter((id) => !ids(change.gemsOut).includes(id)), ...ids(change.gemsIn)])],
    includedExtras: includedExtras.filter((id) => !ids(change.extrasIn).includes(id)),
  };
}

export function changeSummary(change) {
  const added = [...change.gemsIn, ...change.extrasIn];
  return {
    added: added.map(friendlyName),
    removed: change.gemsOut.map(friendlyName),
    // Pastas de configuração costumam guardar chaves de acesso
    hasConfig: change.extrasIn.some((e) => e.group === 'config' || e.group === 'partial'),
  };
}
