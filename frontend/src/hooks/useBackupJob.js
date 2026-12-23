import { useCallback, useEffect, useRef, useState } from 'react';
import { isActive } from '../lib/backup';
import { backupStatus, knownBackups, startBackup } from '../services/api';

const BUSY_MS = 1000;
const IDLE_MS = 5000;

// Acompanha o backup que roda no servidor. Ele continua se a página for recarregada, então a tela
// só pergunta o estado; não guarda nada por conta própria.
export function useBackupJob() {
  const [job, setJob] = useState(null);
  const [known, setKnown] = useState([]);
  // Programas abertos que impediram o início: { apps, options, retried }
  const [blocked, setBlocked] = useState(null);
  const active = useRef(false);

  const accept = useCallback((next) => {
    active.current = isActive(next);
    setJob(next);
  }, []);

  const refresh = useCallback(async () => {
    try {
      accept(await backupStatus());
      if (!active.current) setKnown((await knownBackups()).backups);
    } catch {
      // Sem resposta: só importa se havia um backup em andamento
      setJob((prev) => (isActive(prev) ? { ...prev, offline: true } : prev));
    }
  }, [accept]);

  useEffect(() => {
    let timer;
    let cancelled = false;
    const tick = async () => {
      await refresh();
      if (!cancelled) timer = setTimeout(tick, active.current ? BUSY_MS : IDLE_MS);
    };
    tick();
    return () => {
      cancelled = true;
      clearTimeout(timer);
    };
  }, [refresh]);

  // Quem chama trata o erro. Com programas abertos, o App mostra o OpenAppsDialog.
  const start = useCallback(async (options, retried = false) => {
    const payload = await startBackup(options);
    if (payload.status === 'apps_open') {
      setBlocked({ apps: payload.apps, options, retried });
      return;
    }
    setBlocked(null);
    await refresh();
  }, [refresh]);

  const cancelStart = useCallback(() => setBlocked(null), []);

  return { job, known, blocked, accept, start, cancelStart };
}
