import { formatSize } from './format.js';

const ACTIVE = ['running', 'paused', 'disconnected'];

export const isActive = (job) => Boolean(job) && ACTIVE.includes(job.status);

// "1 arquivo", "1.240 arquivos"
export function countFiles(count) {
  return `${count.toLocaleString('pt-BR')} ${count === 1 ? 'arquivo' : 'arquivos'}`;
}

export function formatDuration(seconds) {
  if (seconds === null || seconds === undefined) return '';
  if (seconds < 60) return 'menos de 1 min';
  const minutes = Math.round(seconds / 60);
  if (minutes < 60) return `${minutes} min`;
  const rest = minutes % 60;
  return `${Math.floor(minutes / 60)} h${rest ? ` ${rest} min` : ''}`;
}

// null = ainda não dá para dizer (comparando), e a barra fica sem valor
export function progressPct(job) {
  if (job.phase === 'checking') return job.to_check ? Math.floor((100 * job.checked) / job.to_check) : null;
  if (['drivers', 'finished'].includes(job.phase) || job.status === 'done') return 100;
  if (job.phase !== 'copying') return null;
  // Só 100% quando a cópia acabou de verdade
  return job.total_bytes ? Math.min(99, Math.floor((100 * job.done_bytes) / job.total_bytes)) : null;
}

const PHASE_TITLE = {
  starting: 'Preparando o backup',
  comparing: 'Procurando o que mudou',
  copying: 'Copiando seus arquivos',
  checking: 'Conferindo o conteúdo copiado',
  drivers: 'Esperando os drivers',
  finished: 'Finalizando',
};

const hasProblem = (item) => ['failed', 'corrupted', 'source_missing'].includes(item.status);
export const problemItems = (job) => job.items.filter(hasProblem);

// Título, explicação e cor do cartão de andamento
export function describeJob(job) {
  const where = job.label ? `${job.label} (${job.destination})` : 'destino';
  if (job.offline) {
    return {
      tone: 'warn',
      title: 'Sem contato com o app',
      text: 'Se a janela do RescueFormat foi fechada, abra de novo e clique em "Fazer backup agora": ele continua de onde parou.',
    };
  }
  switch (job.status) {
    case 'disconnected':
      return {
        tone: 'warn',
        title: 'O disco de destino foi desconectado',
        text: `Conecte ${job.label || 'o disco'} de novo e o backup continua sozinho, de onde parou.`,
      };
    case 'paused':
      return {
        tone: 'warn',
        title: 'Backup pausado',
        text: 'Para tirar o disco do PC, clique em Parar antes. Ao voltar, o backup continua de onde parou.',
      };
    case 'stopped':
      return {
        tone: 'warn',
        title: 'Backup parado antes do fim',
        text: 'O que já foi copiado está guardado, mas o backup está incompleto. Continue quando quiser.',
      };
    case 'error':
      return { tone: 'bad', title: 'O backup não terminou', text: job.error };
    case 'done': {
      const problems = problemItems(job).length;
      if (problems > 0) {
        return {
          tone: 'bad',
          title: 'O backup terminou com falhas',
          text: `${problems === 1 ? '1 item não ficou completo' : `${problems} itens não ficaram completos`}. Veja abaixo o que houve e faça o backup de novo.`,
        };
      }
      return {
        tone: 'good',
        title: 'Cópia concluída',
        text: job.copied_files
          ? `${countFiles(job.copied_files)} (${formatSize(job.done_bytes)}) ${job.copied_files === 1 ? 'copiado' : 'copiados'} para ${where}.`
          : `Nada mudou desde o último backup em ${where}.`,
      };
    }
    default:
      return { tone: 'busy', title: PHASE_TITLE[job.phase] || PHASE_TITLE.starting, text: `Destino: ${where}` };
  }
}

const PROBLEM_LABEL = {
  failed: 'falhou',
  corrupted: 'conteúdo diferente do original',
  source_missing: 'a pasta não existe mais no PC',
};

export function itemSummary(item) {
  if (PROBLEM_LABEL[item.status]) return PROBLEM_LABEL[item.status];
  if (item.status === 'copying') return `${formatSize(item.done_bytes)} de ${formatSize(item.copy_bytes)}`;
  if (item.status === 'ok') return item.to_copy ? `${countFiles(item.to_copy)} em dia` : 'nada mudou';
  return item.to_copy ? `${countFiles(item.to_copy)} · ${formatSize(item.copy_bytes)}` : 'na fila';
}

const DRIVERS_TEXT = {
  asking: 'Confirme no aviso do Windows para exportar os drivers.',
  running: 'Exportando os drivers do Windows.',
  ok: 'Drivers exportados.',
  refused: 'Drivers não exportados: a permissão de administrador foi recusada. O resto do backup não depende disso.',
  failed: 'A exportação dos drivers falhou. O resto do backup não depende disso.',
};

// Linhas curtas abaixo da barra: drivers, versões anteriores e amostragem
export function jobNotes(job) {
  const { sample, versions } = job;
  return [
    DRIVERS_TEXT[job.drivers],
    versions > 0 && `${countFiles(versions)} ${versions === 1 ? 'trocado foi guardado' : 'trocados foram guardados'} em Versoes_Anteriores.`,
    sample && sample.files > 0 && !sample.different
      && `${countFiles(sample.files)} ${sample.files === 1 ? 'conferido' : 'conferidos'} por amostragem, sem diferença do original.`,
    sample && sample.different > 0
      && `${countFiles(sample.different)} com conteúdo diferente do original. Se acontecer de novo, troque o disco de destino.`,
  ].filter(Boolean);
}

// "2026-10-12T14:30:00" -> "12/10/2026, 14:30"
export function formatMoment(iso) {
  return new Date(iso).toLocaleString('pt-BR', { dateStyle: 'short', timeStyle: 'short' });
}

// Identifica a cópia a que uma verificação se refere. Muda quando um backup começa e quando ele acaba, então uma
// verificação antiga deixa de valer sozinha. null = nenhum backup do app neste destino.
export function runKey(job, destination) {
  if (!job || job.destination !== destination || !job.started_at) return null;
  return `${job.started_at} ${isActive(job) ? 'active' : job.status}`;
}
