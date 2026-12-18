// Chamadas vão para /api no próprio Vite, que repassa ao backend com o token de acesso.
async function request(path, body) {
  const options = body === undefined
    ? {}
    : { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) };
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

// Modo Limpeza: o navegador só manda IDs; os caminhos ficam no backend.
export const scanCleanup = (onProgress) => (onProgress
  ? runWithProgress('/cleanup/scan/start', '/cleanup/scan/status', onProgress)
  : request('/cleanup/scan', {}));
export const previewCleanup = (itemIds) => request('/cleanup/preview', { item_ids: itemIds });
export const runCleanup = (previewId) => request('/cleanup/run', { preview_id: previewId });
export const runAdminCleanup = (tasks) => request('/cleanup/admin', { tasks });
export const openCleanupItem = (itemId) => request('/cleanup/open', { item_id: itemId });
