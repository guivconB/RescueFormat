export const MIN_PASSWORD_LENGTH = 8;

const FRIENDLY_NAMES = {
  antigravity: 'Config. Antigravity',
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
  antigravity: 'Abra o Explorador de Arquivos, navegue até %USERPROFILE%\\.gemini\\antigravity e cole a pasta do backup por cima da existente.',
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

export const friendlyName = (gemId) => FRIENDLY_NAMES[gemId] || gemId.toUpperCase();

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
