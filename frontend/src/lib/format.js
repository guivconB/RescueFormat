export const MIN_PASSWORD_LENGTH = 8;

const FRIENDLY_NAMES = {
  claude_code: 'Claude Code: configurações e skills',
  claude_memory: 'Claude Code: memória dos projetos',
  claude_history: 'Claude Code: conversas',
  antigravity_config: 'Antigravity: skills, regras e projetos',
  antigravity_rules: 'Antigravity: regras globais (GEMINI.md)',
  agents_rules: 'Antigravity: regras globais (AGENTS.md)',
  antigravity: 'Antigravity: conversas',
  antigravity_ide: 'Antigravity IDE: conversas',
  antigravity_cli: 'Antigravity CLI: conversas',
  agent_skills: 'Skills compartilhadas entre agentes',
  ssh: 'Chaves SSH',
  gitconfig: 'Configuração do Git',
  android_emulator: 'Máquina Virtual Android',
  android_sdk: 'Bibliotecas Android SDK',
  vscode: 'Extensões VSCode',
  vscode_roaming: 'Preferências VSCode',
  chrome_bookmarks: 'Favoritos do Chrome',
  chrome_sessions: 'Sessão do Chrome (Abas)',
  edge_bookmarks: 'Favoritos do Edge',
  edge_sessions: 'Sessão do Edge (Abas)',
  firefox_profiles: 'Perfis do Firefox',
  windows_terminal: 'Config. do Windows Terminal',
  obs_studio: 'Cenas e Config. do OBS',
  saved_games: 'Jogos Salvos',
  start_menu: 'Atalhos do Menu Iniciar',
  pasta_documents: 'Sua Pasta de Documentos',
  pasta_desktop: 'Sua Área de Trabalho',
  pasta_pictures: 'Sua Pasta de Imagens',
  pasta_videos: 'Sua Pasta de Vídeos',
  pasta_music: 'Sua Pasta de Músicas',
  pasta_downloads: 'Downloads',
};

const KNOWN_FOLDER_TARGETS = {
  pasta_documents: 'Documentos',
  pasta_desktop: 'Área de Trabalho',
  pasta_pictures: 'Imagens',
  pasta_videos: 'Vídeos',
  pasta_music: 'Músicas',
  pasta_downloads: 'Downloads',
};

// Passo a passo offline mostrado no Modo Pós-Formatação.
export const RESTORE_TUTORIALS = {
  claude_code: 'Instale o Claude Code e cole a pasta .claude em %USERPROFILE%. O login não é copiado: entre na sua conta de novo.',
  claude_memory: 'Cole as pastas em %USERPROFILE%\\.claude\\projects. Se o seu nome de usuário mudou, use o Restaurar_Tudo.bat: ele ajusta o nome das pastas. O mesmo conteúdo está em Memoria_dos_Agentes, em texto simples.',
  claude_history: 'Cole as pastas em %USERPROFILE%\\.claude\\projects. Antes de abrir o Claude Code, aumente cleanupPeriodDays no settings.json: por padrão, ele apaga conversas com mais de 30 dias.',
  antigravity_config: 'Com o Antigravity fechado, cole a pasta em %USERPROFILE%\\.gemini\\config. Os servidores MCP estão no cofre de senhas.',
  antigravity_rules: 'Cole o arquivo GEMINI.md em %USERPROFILE%\\.gemini.',
  agents_rules: 'Cole o arquivo AGENTS.md em %USERPROFILE%\\.gemini.',
  antigravity: 'Com o Antigravity fechado, cole a pasta em %USERPROFILE%\\.gemini\\antigravity. Depois, entre na sua conta de novo.',
  antigravity_ide: 'Com o Antigravity fechado, cole a pasta em %USERPROFILE%\\.gemini\\antigravity-ide.',
  antigravity_cli: 'Cole a pasta em %USERPROFILE%\\.gemini\\antigravity-cli. Depois, entre na sua conta de novo.',
  agent_skills: 'Cole a pasta .agents em %USERPROFILE%.',
  android_emulator: 'Copie a pasta do Pen Drive e cole exatamente no mesmo caminho indicado abaixo. O Android Studio reconhecerá automaticamente.',
  android_sdk: 'Instale o Android Studio e cole o conteúdo em %LOCALAPPDATA%\\Android (ou baixe os pacotes de novo pelo SDK Manager).',
  start_menu: 'Cole os atalhos em %APPDATA%\\Microsoft\\Windows\\Start Menu se quiser recuperar a organização antiga do Menu Iniciar.',
  vscode_roaming: 'Aperte as teclas [Win + R], digite "%appdata%" e dê Enter. Ache a pasta "Code" e substitua pelo seu backup.',
  vscode: 'Aperte as teclas [Win + R], digite "%userprofile%" e dê Enter. Entre na pasta ".vscode" e cole o backup lá.',
  chrome_sessions: 'Aperte as teclas [Win + R], digite "%localappdata%" e navegue até Google\\Chrome\\User Data\\Default. Cole a pasta Sessions.',
  edge_sessions: 'Aperte as teclas [Win + R], digite "%localappdata%" e navegue até Microsoft\\Edge\\User Data\\Default. Cole a pasta Sessions.',
  pasta_documents: 'Simplesmente abra sua nova pasta Documentos do Windows e cole tudo.',
  pasta_desktop: 'Simplesmente abra sua nova Área de Trabalho e cole os arquivos.',
  pasta_pictures: 'Abra a pasta Imagens do Windows novo e cole o conteúdo do backup.',
  pasta_videos: 'Abra a pasta Vídeos do Windows novo e cole o conteúdo do backup.',
  pasta_music: 'Abra a pasta Músicas do Windows novo e cole o conteúdo do backup.',
  pasta_downloads: 'Abra a pasta Downloads do Windows novo e cole o conteúdo do backup.',
  ssh: 'Cole a pasta .ssh em %USERPROFILE%. Suas chaves voltam a funcionar no Git e em servidores.',
  gitconfig: 'Cole o arquivo .gitconfig em %USERPROFILE% (nome, e-mail e preferências do Git).',
  chrome_bookmarks: 'Com o Chrome fechado, cole o arquivo Bookmarks em %LOCALAPPDATA%\\Google\\Chrome\\User Data\\Default.',
  edge_bookmarks: 'Com o Edge fechado, cole o arquivo Bookmarks em %LOCALAPPDATA%\\Microsoft\\Edge\\User Data\\Default.',
  firefox_profiles: 'Instale o Firefox, abra e feche uma vez, e cole as pastas em %APPDATA%\\Mozilla\\Firefox\\Profiles.',
  windows_terminal: 'Instale o Windows Terminal e cole o conteúdo na pasta LocalState indicada abaixo.',
  obs_studio: 'Instale o OBS e, antes de abrir, cole a pasta obs-studio em %APPDATA%.',
  saved_games: 'Cole o conteúdo em %USERPROFILE%\\Saved Games antes de abrir os jogos.',
};

export const DEFAULT_TUTORIAL = 'Copie a pasta do seu backup e cole no caminho exato indicado abaixo no novo computador.';

const FILE_TUTORIAL = 'Copie o arquivo que está na pasta do backup indicada acima e cole no caminho abaixo.';
// Itens de "O que ficou de fora" que o usuário escolheu levar
const GROUP_TUTORIALS = {
  cloud: 'Entre primeiro na conta do serviço de nuvem e espere sincronizar. Depois copie do backup só o que faltar, para não trocar arquivos novos por versões antigas.',
  system_root: 'Esta pasta ficava na raiz do disco e não volta sozinha. Copie à mão para o caminho abaixo. Se for um programa ou jogo, talvez seja preciso instalar de novo.',
};

export function tutorialFor(gem) {
  return RESTORE_TUTORIALS[gem.gem_id]
    || GROUP_TUTORIALS[gem.group]
    || (gem.kind === 'file' ? FILE_TUTORIAL : DEFAULT_TUTORIAL);
}

// Aceita o item inteiro (usa gem.name quando houver) ou só o ID
export function friendlyName(gem) {
  const id = typeof gem === 'string' ? gem : gem.gem_id || '';
  return (typeof gem === 'object' && gem.name) || FRIENDLY_NAMES[id] || id.toUpperCase();
}

// Pastas que podem levar dados sensíveis sem criptografia para o destino do backup, com o motivo.
// O login dos agentes de IA nunca é copiado (CREDENTIAL_FILES em backend/agents.py).
const CONVERSATIONS_NOTE = 'O login não é copiado, mas as conversas vão sem criptografia. Guarde o backup em local seguro.';
export const SENSITIVE_GEMS = {
  ssh: 'Leva suas chaves de acesso sem criptografia. Guarde o backup em local seguro.',
  claude_code: 'O login não é copiado. Se você colocou chaves no settings.json, elas vão sem criptografia.',
  claude_history: CONVERSATIONS_NOTE,
  antigravity: CONVERSATIONS_NOTE,
};

// Grupos de "O que ficou de fora", na ordem da tela. `rebuildable` só informa.
// Bancos e WSL (`database`) e outras partições (`partition`) têm blocos próprios: DatabaseGroup.jsx e PartitionGroup.jsx.
export const UNCOVERED_GROUPS = [
  {
    key: 'personal',
    title: 'Pastas suas',
    hint: 'O app não conhece estas pastas e arquivos. Já vêm marcados: na dúvida, é melhor copiar.',
  },
  {
    key: 'partial',
    title: 'Salvas em parte',
    hint: 'Só o que o app reconhece dentro delas já vai para o backup. Marque para levar o resto.',
  },
  {
    key: 'config',
    title: 'Configurações de programas',
    hint: 'Úteis se você ainda usa o programa. Podem conter logins e chaves, que iriam sem criptografia para o destino.',
  },
  {
    key: 'cloud',
    title: 'Nuvem e celular',
    hint: 'Confira se tudo já está na nuvem ou no aparelho. Se marcar, o Windows baixa para este PC os arquivos que só existem lá, e a restauração é manual.',
  },
  {
    key: 'system_root',
    title: 'Na raiz do disco do Windows',
    hint: 'Costumam ser programas e jogos, que é melhor instalar de novo. Se marcar, a restauração é manual.',
  },
  {
    key: 'rebuildable',
    title: 'Caches que se recriam sozinhos',
    hint: 'Não precisam de backup: os programas criam de novo quando forem usados.',
  },
];

// Mesma regra de _checklist em backend/offline_guide.py
export function exportTitle(items) {
  return [
    items.some((i) => i.engine !== 'wsl') && 'Bancos de dados',
    items.some((i) => i.engine === 'wsl') && 'Linux (WSL)',
  ].filter(Boolean).join(' e ');
}

// Como exportar cada banco de dados. BANCO, VOLUME e PASTA são para o usuário trocar; DISTRO, a tela preenche.
export const DATABASE_EXPORT = {
  mysql: {
    text: 'No MySQL Workbench, abra Server > Data Export, marque seus bancos e exporte para um arquivo .sql. Pelo terminal, abra a pasta bin do MySQL e rode o comando, trocando BANCO e PASTA:',
    command: '.\\mysqldump.exe -u root -p --routines --events --databases BANCO --result-file=PASTA\\mysql.sql',
  },
  mariadb: {
    text: 'Pelo terminal, abra a pasta bin do MariaDB e rode o comando, trocando BANCO e PASTA:',
    command: '.\\mariadb-dump.exe -u root -p --routines --events --databases BANCO --result-file=PASTA\\mariadb.sql',
  },
  mongodb: {
    text: 'No MongoDB Compass, abra cada coleção e use Export Data. Para exportar tudo de uma vez, instale o MongoDB Database Tools e rode o comando, trocando PASTA:',
    command: 'mongodump --out=PASTA\\mongodb',
  },
  postgresql: {
    text: 'No pgAdmin, clique com o botão direito no banco e escolha Backup. Para exportar tudo pelo terminal, abra a pasta bin do PostgreSQL e rode o comando, trocando PASTA:',
    command: '.\\pg_dumpall.exe -U postgres -f PASTA\\postgres.sql',
  },
  sqlserver: {
    text: 'No SQL Server Management Studio, clique com o botão direito no banco, escolha Tasks > Back Up e copie o arquivo .bak para a pasta do backup.',
  },
  docker: {
    text: 'Os bancos que rodam em contêineres ficam nos volumes. Pare os contêineres, veja os volumes com "docker volume ls" e rode o comando para cada um, trocando VOLUME e PASTA:',
    command: 'docker run --rm -v VOLUME:/dados -v PASTA:/saida alpine tar czf /saida/VOLUME.tar.gz -C /dados .',
  },
  wsl: {
    text: 'O winget reinstala o Linux vazio: seus arquivos ficam num disco virtual que o backup não copia. Feche o que estiver aberto nele e rode o comando no PowerShell, trocando PASTA:',
    command: 'wsl --export DISTRO PASTA\\DISTRO.tar',
  },
};

// Mesma regra do backend: o caminho está dentro da pasta (sem diferenciar maiúsculas)
export function isInside(path, folder) {
  return path.toLowerCase().startsWith(`${folder.toLowerCase().replace(/\\+$/, '')}\\`);
}

export function formatSize(bytes) {
  if (bytes === undefined || bytes === null) return '';
  if (bytes >= 1024 ** 3) return `${(bytes / 1024 ** 3).toFixed(1)} GB`;
  if (bytes >= 1024 ** 2) return `${(bytes / 1024 ** 2).toFixed(0)} MB`;
  return `${Math.max(1, Math.round(bytes / 1024))} KB`;
}

// Onde a pasta vai parar no PC novo (o script de restauração usa o perfil do usuário novo)
export function restoreTarget(gem) {
  if (KNOWN_FOLDER_TARGETS[gem.gem_id]) return `Pasta "${KNOWN_FOLDER_TARGETS[gem.gem_id]}" do Windows novo`;
  if (gem.relative) return `%USERPROFILE%\\${gem.relative}`;
  return gem.path;
}

export function licenseText(lic) {
  if (!lic || !lic.edition) return null;
  const activated = lic.activated ? 'ativado' : 'não ativado';
  if (lic.key_source === 'firmware') {
    return `${lic.edition}: ${activated}. A chave está gravada na placa-mãe (OEM): o Windows reinstalado se ativa sozinho neste mesmo PC.`;
  }
  if (lic.activated) {
    return `${lic.edition}: ativado. Se for licença digital (ligada à sua conta Microsoft ou a este hardware), a ativação volta sozinha após formatar.`;
  }
  return `${lic.edition}: ${activated}. Guarde a chave abaixo, se houver.`;
}
