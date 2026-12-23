import { useEffect, useEffectEvent, useState } from 'react';
import { HardDrive } from 'lucide-react';
import '../backup.css';
import { formatMoment } from '../lib/backup';
import { useToast } from './Toast';

const COUNTDOWN = 30;

// Aviso do backup automático. A contagem só anda com a aba à vista: ninguém deve descobrir depois que uma cópia começou.
export function AutoBackupNotice({ offer, onStart, onDismiss }) {
  const [left, setLeft] = useState(COUNTDOWN);
  const start = useEffectEvent(onStart);

  useEffect(() => {
    const timer = setInterval(() => {
      if (document.visibilityState === 'visible') setLeft((s) => Math.max(0, s - 1));
    }, 1000);
    return () => clearInterval(timer);
  }, []);

  useEffect(() => {
    if (left === 0) start();
  }, [left]);

  return (
    <section className="auto-notice" aria-label="Backup automático">
      <div className="auto-notice-text" role="status">
        <strong><HardDrive size={18} aria-hidden="true" /> {offer.label} ({offer.destination}) conectado</strong>
        <p>
          O app vai copiar só o que mudou{offer.last_finished ? ` desde ${formatMoment(offer.last_finished)}` : ''}.
          {offer.apps.length > 0 && ` Aberto agora: ${offer.apps.join(', ')}. Alguns arquivos em uso podem ficar de fora.`}
        </p>
      </div>
      <div className="auto-notice-actions">
        <button type="button" className="btn-secondary" onClick={onDismiss}>Agora não</button>
        <button type="button" className="btn-primary" onClick={onStart}>
          Começar <span className="auto-notice-left" aria-hidden="true">{left} s</span>
        </button>
      </div>
      <div className="volume-bar" aria-hidden="true"><span style={{ width: `${(100 * left) / COUNTDOWN}%` }} /></div>
    </section>
  );
}

// Liga e desliga o backup automático de um disco. Só aparece depois do primeiro pacote gerado para ele.
export function AutoBackupToggle({ backup, onSetAuto }) {
  const notify = useToast();
  const [isSaving, setIsSaving] = useState(false);

  const change = async (e) => {
    const enabled = e.target.checked;
    setIsSaving(true);
    try {
      await onSetAuto(backup.destination, enabled);
    } catch (err) {
      notify(err.message, 'error');
    }
    setIsSaving(false);
  };

  return (
    <label className="backup-option auto-option">
      <input type="checkbox" checked={backup.auto} disabled={isSaving} onChange={change} />
      <span>
        <strong>Fazer backup ao conectar este disco</strong>
        Com o app aberto, ele avisa e espera {COUNTDOWN} segundos antes de copiar.
      </span>
    </label>
  );
}
