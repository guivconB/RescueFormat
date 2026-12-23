import { useCallback, useEffect, useRef, useState } from 'react';
import { isActive } from '../lib/backup';
import { backupStatus, dismissAutoBackup, knownBackups, setAutoBackup, startBackup } from '../services/api';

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
  const poll = useRef(async () => {}); // pergunta agora e recomeça a contagem do intervalo

  const accept = useCallback((next) => {
    active.current = isActive(next);
    setJob(next);
  }, []);

  const refresh = useCallback(async () => {
    try {
      const next = await backupStatus();
      const list = isActive(next) ? null : (await knownBackups()).backups;
      // Juntos: um aviso de backup automático já respondido não pode piscar na tela quando a cópia acaba
      accept(next);
      setKnown((prev) => list || prev.map((b) => ({ ...b, offer: false })));
    } catch {
      // Sem resposta: só importa se havia um backup em andamento
      setJob((prev) => (isActive(prev) ? { ...prev, offline: true } : prev));
    }
  }, [accept]);

  useEffect(() => {
    let timer;
    let cancelled = false;
    const tick = async () => {
      clearTimeout(timer);
      await refresh();
      clearTimeout(timer); // duas consultas ao mesmo tempo deixariam dois intervalos correndo
      if (!cancelled) timer = setTimeout(tick, active.current ? BUSY_MS : IDLE_MS);
    };
    poll.current = tick;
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
    await poll.current();
  }, []);

  const cancelStart = useCallback(() => setBlocked(null), []);

  const setAuto = useCallback(async (destination, enabled) => {
    await setAutoBackup(destination, enabled);
    await poll.current();
  }, []);

  // "Agora não": some na hora, e o servidor só volta a oferecer quando o disco for reconectado
  const dismissOffer = useCallback(async (destination) => {
    setKnown((prev) => prev.map((b) => (b.destination === destination ? { ...b, offer: false } : b)));
    await dismissAutoBackup(destination);
  }, []);

  return { job, known, blocked, accept, start, cancelStart, setAuto, dismissOffer };
}
