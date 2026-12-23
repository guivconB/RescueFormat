function embeddedToken() {
  if (typeof document === 'undefined') return '';
  const meta = document.querySelector('meta[name="rf-token"]');
  return meta ? meta.getAttribute('content') || '' : '';
}

// Em dev as chamadas passam pelo proxy do Vite (que injeta o token); no .exe o FastAPI
// injeta o token na <meta name="rf-token"> do index.html (Cache-Control: no-store).
async function request(path, body) {
  const headers = {};
  const token = embeddedToken();
  if (token) headers['X-RescueFormat-Token'] = token;
  let options = { headers };
  if (body !== undefined) {
    headers['Content-Type'] = 'application/json';
    options = { method: 'POST', headers, body: JSON.stringify(body) };
  }
  const res = await fetch(`/api${path}`, options);
  let payload = null;
  try {
    payload = await res.json();
  } catch {
    // resposta sem JSON (ex.: backend desligado)
  }
  if (!res.ok) {
    const detail = payload && payload.detail;
    const message = typeof detail === 'string' ? detail : `Erro HTTP ${res.status}`;
    throw new Error(res.status === 502 || res.status === 504 ? 'O Motor Python não está rodando.' : message);
  }
  return payload;
}

const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

async function runWithProgress(startPath, statusPath, onProgress) {
  await request(startPath, {});
  while (true) {
    const snap = await request(statusPath);
    if (onProgress && snap.total) {
      onProgress({ done: snap.done, total: snap.total, pct: snap.pct, step: snap.step });
    }
    if (snap.status === 'done') return { status: 'success', data: snap.data };
    if (snap.status === 'error') throw new Error(snap.error || 'Erro durante a varredura.');
    if (snap.status === 'idle') throw new Error('A varredura foi interrompida.');
    await sleep(450);
  }
}

export const scanSystem = (onProgress) => (onProgress
  ? runWithProgress('/scan/start', '/scan/status', onProgress)
  : request('/scan', {}));
export const listDrives = () => request('/drives');
export const loadSavedPlan = () => request('/load');
export const unlockSecrets = (password) => request('/unlock', { password });
export const exportPlan = (options) => request('/export', options);
export const verifyBackup = (destination) => request(`/backup/verify?destination=${encodeURIComponent(destination)}`);
// O backup roda no servidor: estas rotas devolvem o andamento (backup_job.py)
export const startBackup = ({ destination, drivers = false, ignoreOpenApps = false }) => request('/backup/start', {
  destination, drivers, ignore_open_apps: ignoreOpenApps,
});
export const backupStatus = () => request('/backup/status');
export const pauseBackup = () => request('/backup/pause', {});
export const resumeBackup = () => request('/backup/resume', {});
export const stopBackup = () => request('/backup/stop', {});
export const knownBackups = () => request('/backup/known');
export const setAutoBackup = (destination, enabled) => request('/backup/auto', { destination, enabled });
export const dismissAutoBackup = (destination) => request('/backup/auto/dismiss', { destination });
export const openBackupFolder = (destination = null) => request('/backup/open', { destination });
export const checkRepos = () => request('/repos/check', {});
export const openRepo = (repoId) => request('/repos/open', { repo_id: repoId });

// Modo Limpeza: o navegador só manda IDs; os caminhos ficam no backend.
export const scanCleanup = (onProgress) => (onProgress
  ? runWithProgress('/cleanup/scan/start', '/cleanup/scan/status', onProgress)
  : request('/cleanup/scan', {}));
export const previewCleanup = (itemIds) => request('/cleanup/preview', { item_ids: itemIds });
export const runCleanup = (previewId) => request('/cleanup/run', { preview_id: previewId });
export const cleanupHistory = () => request('/cleanup/history');
export const runAdminCleanup = (tasks) => request('/cleanup/admin', { tasks });
export const openCleanupItem = (itemId) => request('/cleanup/open', { item_id: itemId });
