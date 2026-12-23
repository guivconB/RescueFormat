import { useState } from 'react';
import { AlertTriangle, CheckCircle2, CircleDashed, HardDrive, Loader2, Pause, Play, RotateCcw, Square, Unplug, XCircle } from 'lucide-react';
import '../backup.css';
import { describeJob, formatDuration, isActive, itemSummary, jobNotes, progressPct } from '../lib/backup';
import { formatSize, friendlyName } from '../lib/format';
import { pauseBackup, resumeBackup, stopBackup } from '../services/api';
import { useToast } from './Toast';

const HEAD_ICON = { warn: AlertTriangle, bad: XCircle, good: CheckCircle2, busy: HardDrive };

function ItemIcon({ status }) {
  if (status === 'copying') return <Loader2 size={16} className="spinner" aria-hidden="true" />;
  if (status === 'ok') return <CheckCircle2 size={16} className="status-ok" aria-hidden="true" />;
  if (status === 'pending') return <CircleDashed size={16} className="backup-waiting" aria-hidden="true" />;
  return <XCircle size={16} className="status-error" aria-hidden="true" />;
}

function BackupItem({ item }) {
  const pct = item.status === 'copying' && item.copy_bytes ? Math.min(100, (100 * item.done_bytes) / item.copy_bytes) : null;
  return (
    <li className={item.status}>
      <div className="backup-item-row">
        <ItemIcon status={item.status} />
        <span className="backup-item-name">{friendlyName(item)}</span>
        <span className="backup-item-detail">{itemSummary(item)}</span>
      </div>
      {pct !== null && <div className="volume-bar"><span style={{ width: `${pct}%` }} /></div>}
      {item.error_count > 0 && (
        <details className="backup-errors">
          <summary>{item.error_count === 1 ? 'Ver o que houve' : `Ver ${item.error_count} problemas`}</summary>
          <ul>
            {item.errors.map((e) => (
              <li key={e.path}><code>{e.path}</code><span>{e.reason}</span></li>
            ))}
          </ul>
          {item.error_count > item.errors.length && <p>E mais {item.error_count - item.errors.length}.</p>}
        </details>
      )}
    </li>
  );
}

// Andamento do backup que roda no servidor, com pausa, retomada e o estado de cada item
export function BackupProgress({ job, onChange, onContinue }) {
  const notify = useToast();
  const [isWaiting, setIsWaiting] = useState(false);
  const { tone, title, text } = describeJob(job);
  const running = isActive(job) && !job.offline;
  const pct = progressPct(job);
  const HeadIcon = job.status === 'disconnected' ? Unplug : job.status === 'paused' ? Pause : HEAD_ICON[tone];

  const act = (action) => async () => {
    setIsWaiting(true);
    try {
      onChange(await action());
    } catch (err) {
      notify(err.message, 'error');
    }
    setIsWaiting(false);
  };

  return (
    <section id="backup-card" className={`backup-card ${tone}`} aria-label="Andamento do backup">
      <div className="backup-head">
        <span className="backup-icon" aria-hidden="true"><HeadIcon size={24} /></span>
        <div className="backup-title" role="status">
          <h3>{title}</h3>
          <p>{text}</p>
        </div>
        {isActive(job) && pct !== null && <strong className="backup-pct">{pct}%</strong>}
      </div>

      {isActive(job) && (
        <>
          <div
            className={`volume-bar backup-bar ${pct === null && job.status === 'running' ? 'unknown' : ''}`}
            role="progressbar"
            aria-label="Andamento do backup"
            aria-valuemin={0}
            aria-valuemax={100}
            aria-valuenow={pct === null ? undefined : pct}
          >
            <span style={pct === null ? undefined : { width: `${Math.max(1, pct)}%` }} />
          </div>
          {job.phase === 'copying' && (
            <dl className="backup-stats">
              <div>
                <dt>Copiado</dt>
                <dd>{formatSize(job.done_bytes)} de {formatSize(job.total_bytes)}</dd>
              </div>
              <div>
                <dt>Velocidade</dt>
                <dd>{job.speed ? `${formatSize(job.speed)}/s` : '—'}</dd>
              </div>
              <div>
                <dt>Faltam</dt>
                <dd>{job.speed ? formatDuration(job.seconds_left) : '—'}</dd>
              </div>
            </dl>
          )}
          {job.phase === 'checking' && (
            <p className="backup-note">{job.checked} de {job.to_check} arquivos da amostra</p>
          )}
          {job.current && job.status === 'running' && <p className="backup-current" title={job.current}><bdi>{job.current}</bdi></p>}
        </>
      )}

      {jobNotes(job).map((note) => <p key={note} className="backup-note">{note}</p>)}

      <div className="backup-actions">
        {running && job.status !== 'disconnected' && (job.status === 'paused' ? (
          <button type="button" className="btn-primary" onClick={act(resumeBackup)} disabled={isWaiting}>
            <Play size={18} aria-hidden="true" /> Continuar
          </button>
        ) : (
          <button type="button" className="btn-secondary" onClick={act(pauseBackup)} disabled={isWaiting}>
            <Pause size={18} aria-hidden="true" /> Pausar
          </button>
        ))}
        {running && (
          <button type="button" className="btn-secondary" onClick={act(stopBackup)} disabled={isWaiting}>
            <Square size={16} aria-hidden="true" /> Parar
          </button>
        )}
        {['stopped', 'error'].includes(job.status) && onContinue && (
          <button type="button" className="btn-primary" onClick={() => onContinue(job)}>
            <RotateCcw size={18} aria-hidden="true" /> {job.status === 'stopped' ? 'Continuar backup' : 'Tentar de novo'}
          </button>
        )}
      </div>

      {job.items.length > 0 && (
        <details className="backup-items" open={isActive(job) || tone === 'bad'}>
          <summary>{job.items.length === 1 ? '1 item' : `${job.items.length} itens`} do backup</summary>
          <ul>{job.items.map((item) => <BackupItem key={item.gem_id} item={item} />)}</ul>
        </details>
      )}
    </section>
  );
}

// Lembrete nas outras telas enquanto o backup roda
export function BackupStrip({ job, onOpen }) {
  const { tone, title } = describeJob(job);
  const pct = progressPct(job);
  return (
    <button type="button" className={`backup-strip ${tone}`} onClick={onOpen}>
      <HardDrive size={18} aria-hidden="true" />
      <span className="backup-strip-title">{title}</span>
      {pct !== null && <strong>{pct}%</strong>}
      <span className="backup-strip-go">Ver backup</span>
    </button>
  );
}
