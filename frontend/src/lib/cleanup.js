// Textos do Modo Limpeza: nomes amigáveis, efeitos e tutoriais de cada item da análise.

export const RISKS = {
  safe: {
    title: 'Seguro: recriado sozinho',
    hint: 'Os programas recriam estes arquivos quando precisarem. Vêm marcados.',
    color: 'var(--accent-emerald)',
    glow: 'var(--accent-emerald-glow)',
  },
  review: {
    title: 'Revise antes',
    hint: 'Podem ter utilidade para você. Vêm desmarcados e vão para a Lixeira.',
    color: 'var(--accent-amber)',
    glow: 'var(--accent-amber-glow)',
  },
  move: {
    title: 'Mover para outro disco',
    hint: 'Não é lixo: são seus arquivos e jogos. O app só mostra como mudar de lugar.',
    color: 'var(--accent-blue)',
    glow: 'var(--accent-blue-glow)',
  },
};

const ITEMS = {
  user_temp: ['Arquivos temporários', 'Restos de instaladores e programas. Só sai o que tem mais de 24 horas.'],
  crash_dumps: ['Relatórios de travamento', 'Cópias da memória de programas que fecharam com erro.'],
  error_reports: ['Relatórios de erro do Windows', 'Registros enviados (ou não) para a Microsoft.'],
  amd_shaders: ['Shaders da placa de vídeo (AMD)', 'Recriados quando cada jogo abrir. Pode haver alguns travamentos rápidos na primeira vez.'],
  nvidia_shaders: ['Shaders da placa de vídeo (NVIDIA)', 'Recriados quando cada jogo abrir. Pode haver alguns travamentos rápidos na primeira vez.'],
  directx_shaders: ['Shaders do DirectX', 'Recriados quando cada jogo ou app abrir.'],
  edge_cache: ['Cache do Edge', 'Imagens e scripts de sites. Você continua conectado nas contas.'],
  chrome_cache: ['Cache do Chrome', 'Imagens e scripts de sites. Você continua conectado nas contas.'],
  brave_cache: ['Cache do Brave', 'Imagens e scripts de sites. Você continua conectado nas contas.'],
  firefox_cache: ['Cache do Firefox', 'Imagens e scripts de sites. Você continua conectado nas contas.'],
  npm_cache: ['Pacotes baixados pelo npm', 'Limpo com o próprio npm. O próximo npm install baixa de novo.'],
  yarn_cache: ['Pacotes baixados pelo Yarn', 'Limpo com o próprio Yarn. O próximo yarn install baixa de novo.'],
  pip_cache: ['Pacotes baixados pelo pip', 'Limpo com o próprio pip. O próximo pip install baixa de novo.'],
  gradle_caches: ['Cache do Gradle (Android/Java)', 'O próximo build baixa as bibliotecas de novo e demora mais uma vez.'],
  android_downloads: ['Downloads temporários do Android SDK', 'Sobras de instalações do SDK Manager.'],
  arduino_staging: ['Instaladores de placas do Arduino', 'Pacotes já instalados. São baixados de novo se você reinstalar uma placa.'],
  windows_temp: ['Temp do Windows', 'Precisa de administrador.'],
  windows_update: ['Downloads do Windows Update', 'Precisa de administrador.'],
  recycle_bin: ['Lixeira', 'Esvaziar apaga os arquivos de vez. Confira a Lixeira antes de marcar.'],
  downloads_installers: ['Instaladores e compactados em Downloads', 'Arquivos .exe, .msi, .iso e .zip soltos na pasta Downloads. Vão para a Lixeira.'],
};

const FOLDERS = {
  pasta_documents: 'Documentos',
  pasta_videos: 'Vídeos',
  pasta_downloads: 'Downloads',
  pasta_pictures: 'Imagens',
  pasta_desktop: 'Área de Trabalho',
  pasta_crossdevice: 'Arquivos do celular (CrossDevice)',
};

const prefixOf = (id) => id.split(':')[0];

export function itemTitle(item) {
  const d = item.details || {};
  switch (prefixOf(item.id)) {
    case 'android_image': return d.api ? `Emulador Android ${d.api} (${d.tag})` : 'Emulador Android';
    case 'node_modules': return d.project ? `node_modules de "${d.project}"` : 'node_modules de um projeto parado';
    case 'steam_game': return `${d.name} (Steam)`;
    case 'move_folder': return `Pasta ${FOLDERS[item.id.split(':')[1]] || item.id.split(':')[1]}`;
    default: return (ITEMS[item.id] || [item.id])[0];
  }
}

export function itemDescription(item) {
  const d = item.details || {};
  switch (prefixOf(item.id)) {
    case 'android_image': return 'Imagem de sistema de um emulador. Se ainda usa esse emulador, mantenha. Vai para a Lixeira.';
    case 'node_modules': return `Projeto parado há ${d.age_days} dias. "npm install" traz as dependências de volta. Vai para a Lixeira.`;
    case 'steam_game': return 'Instalado no disco do Windows. Dá para mover sem baixar de novo.';
    case 'move_folder': return 'Pasta grande no disco do Windows.';
    case 'downloads_installers': return ITEMS.downloads_installers[1]
      + (d.more > 0 ? ` Esta limpeza leva os ${d.files.length} maiores; para os outros ${d.more}, analise de novo depois.` : '');
    default: return (ITEMS[item.id] || [null, ''])[1];
  }
}

export function moveTutorial(item) {
  if (item.id.startsWith('steam_game:')) {
    return 'Abra o Steam, clique com o botão direito no jogo → Propriedades → Arquivos instalados → '
      + '"Mover pasta de instalação" e escolha a biblioteca no outro disco. O Steam move e confere tudo sozinho.';
  }
  if (item.id === 'move_folder:pasta_crossdevice') {
    return 'Esta pasta guarda cópias de arquivos do celular (recurso "Dispositivos móveis" do Windows). '
      + 'Em Configurações → Bluetooth e dispositivos → Dispositivos móveis dá para desligar o acesso aos arquivos. '
      + 'Depois, abra a pasta e apague ou mova as cópias que não quer mais no PC.';
  }
  return 'No Explorador, clique com o botão direito na pasta → Propriedades → aba "Local" → "Mover..." e escolha uma '
    + 'pasta no outro disco. O Windows move os arquivos e atualiza o atalho, e os programas continuam encontrando a pasta. '
    + 'Se a pasta tiver um projeto de edição aberto, termine a edição antes: o editor guarda o caminho dos vídeos.';
}

export const ADMIN_TASKS = [
  { id: 'restore_point', label: 'Criar ponto de restauração', description: 'Recomendado antes de tudo. O Windows permite um a cada 24 h.', checked: true },
  { id: 'windows_temp', label: 'Limpar o Temp do Windows', description: 'Só arquivos com mais de 24 h.', checked: true },
  { id: 'update_download', label: 'Limpar downloads do Windows Update', description: 'Atualizações já instaladas. O serviço é parado e religado.', checked: true },
  { id: 'component_cleanup', label: 'Remover versões antigas de componentes (DISM)', description: 'Pode levar de 5 a 20 minutos.', checked: false },
  { id: 'system_check', label: 'Verificar arquivos do sistema (SFC + DISM)', description: 'Só verifica, não altera nada. Leva alguns minutos.', checked: false },
];

// Explicação dos eventos mais comuns do log do Sistema (chave vem do backend)
export const EVENTS = {
  unexpected_shutdown: ['Desligamento inesperado', 'O PC reiniciou sem desligar direito: travamento, falta de energia ou botão segurado. Se for frequente, verifique superaquecimento e drivers.'],
  bluetooth_driver: ['Driver de Bluetooth instável', 'Atualize o driver de Bluetooth pelo app do fabricante do notebook (ex.: Lenovo Vantage) ou pelo site dele.'],
  bitlocker_fast_startup: ['BitLocker no reinício', 'Costuma estar ligado à Inicialização Rápida. Desativá-la geralmente resolve.'],
  fast_startup_failed: ['Inicialização Rápida falhou', 'O Windows não conseguiu retomar a sessão salva. Desativar a Inicialização Rápida deixa o boot mais estável.'],
  restore_points_lost: ['Pontos de restauração apagados', 'O Windows apagou pontos de restauração por falta de espaço no disco.'],
  untrusted_certificate: ['Certificado não confiável', 'Um programa tentou uma conexão segura e o certificado foi recusado. Pode ser rede, proxy ou antivírus interceptando.'],
  dcom_timeout: ['Componente demorou para iniciar (DCOM)', 'Muito comum e quase sempre inofensivo.'],
  update_failed: ['Atualização falhou', 'Geralmente se resolve sozinha na próxima tentativa. Com disco cheio, falha sempre.'],
  service_crashed: ['Serviço fechou sozinho', 'Algum serviço parou com erro. Veja o nome na mensagem.'],
};

export const HELP = {
  startup: 'Para desativar: abra o Gerenciador de Tarefas (Ctrl+Shift+Esc) → "Aplicativos de inicialização", clique no programa → Desabilitar. Entradas quebradas podem ser apagadas com Autoruns (Microsoft Sysinternals).',
  services: 'Aperte Win+R, digite services.msc, dê duplo-clique no serviço → "Tipo de inicialização: Manual". Ele continua funcionando quando você abrir o programa que usa.',
  fastStartup: 'Painel de Controle → Opções de Energia → "Escolher a função dos botões de energia" → "Alterar configurações não disponíveis" → desmarque "Ligar inicialização rápida".',
};

export const searchLinks = (query) => {
  const q = encodeURIComponent(query);
  return {
    google: `https://www.google.com/search?q=${q}`,
    youtube: `https://www.youtube.com/results?search_query=${q}`,
  };
};

// Pronto para limpar: o backend marca o que não dá para executar agora
export const isRunnable = (item) => item.running !== true && item.available !== false;
