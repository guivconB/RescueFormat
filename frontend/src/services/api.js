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

export const scanSystem = () => request('/scan', {});
export const listDrives = () => request('/drives');
export const loadSavedPlan = () => request('/load');
export const unlockSecrets = (password) => request('/unlock', { password });
export const exportPlan = (options) => request('/export', options);

// Modo Limpeza: o navegador só manda IDs; os caminhos ficam no backend.
export const scanCleanup = () => request('/cleanup/scan', {});
export const previewCleanup = (itemIds) => request('/cleanup/preview', { item_ids: itemIds });
export const runCleanup = (previewId) => request('/cleanup/run', { preview_id: previewId });
export const runAdminCleanup = (tasks) => request('/cleanup/admin', { tasks });
export const openCleanupItem = (itemId) => request('/cleanup/open', { item_id: itemId });
