import { HardDrive, RefreshCw } from 'lucide-react';
import '../backup.css';
import { formatMoment } from '../lib/backup';
import { AutoBackupToggle } from './AutoBackup';
import { useToast } from './Toast';

// Backups já feitos por este PC em discos conectados agora. Atualiza a cópia sem mapear o sistema de novo.
export function KnownBackups({ backups, onStart, onSetAuto }) {
  const notify = useToast();

  const update = (backup) => async () => {
    try {
      await onStart({ destination: backup.destination });
    } catch (err) {
      notify(err.message, 'error');
    }
  };

  return (
    <section className="known-backups" aria-labelledby="known-title">
      <h2 id="known-title">Continuar um backup deste PC</h2>
      <p>
        Copia só o que mudou nas pastas que você já tinha escolhido. Antes de formatar, mapeie o sistema de novo: é assim que
        pastas e programas novos entram no backup.
      </p>
      <ul>
        {backups.map((b) => (
          <li key={b.destination}>
            <HardDrive size={24} aria-hidden="true" />
            <div>
              <strong>{b.destination === 'project' ? b.label : `${b.label} (${b.destination})`}</strong>
              <span>{b.finished ? `Último backup: ${formatMoment(b.last_finished)}` : 'A cópia ainda não terminou'}</span>
            </div>
            <button type="button" className="btn-secondary" onClick={update(b)}>
              <RefreshCw size={18} aria-hidden="true" /> {b.finished ? 'Atualizar backup' : 'Continuar backup'}
            </button>
            {b.can_auto && <AutoBackupToggle backup={b} onSetAuto={onSetAuto} />}
          </li>
        ))}
      </ul>
    </section>
  );
}
