import { useMemo, useState } from 'react';
import { Gauge, Sparkles, Trash2 } from 'lucide-react';
import { isRunnable } from '../lib/cleanup';
import { formatSize } from '../lib/format';
import { previewCleanup, runCleanup, scanCleanup } from '../services/api';
import { AdminPanel } from './AdminPanel';
import { CleanupGroup } from './CleanupGroup';
import { CleanupReport } from './CleanupReport';
import { ConfirmDialog } from './ConfirmDialog';
import { MoveGuides } from './MoveGuides';
import { SystemHealthPanel } from './SystemHealthPanel';
import { useToast } from './Toast';

const STATUS_TEXT = { critical: 'Crítico', warning: 'Pouco espaço', ok: 'OK' };

function VolumeBars({ volumes }) {
  return (
    <div className="volume-list">
      {volumes.map((v) => {
        const usedPct = Math.max(0, Math.min(100, 100 - v.free_pct));
        return (
          <div key={v.drive} className={`volume status-${v.status}`}>
            <div className="volume-head">
              <strong>{v.drive} {v.label}{v.system ? ' (Windows)' : ''}</strong>
              <span>{formatSize(v.free)} livres de {formatSize(v.size)} · {STATUS_TEXT[v.status]}</span>
            </div>
            <div className="volume-bar" role="meter" aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(usedPct)}
              aria-label={`Disco ${v.drive}: ${Math.round(usedPct)}% usado`}>
              <span style={{ width: `${usedPct}%` }} />
            </div>
          </div>
        );
      })}
    </div>
  );
}

function CleanupSkeleton() {
  return (
    <div className="dashboard" aria-hidden="true">
      {[0, 1, 2].map((k) => (
        <section key={k} className="section cleanup-group">
          {[0, 1, 2, 3, 4].map((i) => <div key={i} className={`skeleton-line ${i % 2 ? 'short' : ''}`} />)}
        </section>
      ))}
    </div>
  );
}

// Modo Limpeza: analisar (só leitura) → escolher → simular → confirmar → limpar → relatório.
export function CleanupView() {
  const notify = useToast();
  const [data, setData] = useState(null);
  const [selected, setSelected] = useState(new Set());
  const [isScanning, setIsScanning] = useState(false);
  const [scanProgress, setScanProgress] = useState(null);
  const [preview, setPreview] = useState(null);
  const [isRunning, setIsRunning] = useState(false);
  const [report, setReport] = useState(null);

  const itemsById = useMemo(() => Object.fromEntries((data ? data.items : []).map((i) => [i.id, i])), [data]);
  const byRisk = (risk) => (data ? data.items.filter((i) => i.risk === risk) : []);
  const selectedSize = data ? data.items.filter((i) => selected.has(i.id)).reduce((s, i) => s + i.size, 0) : 0;

  const analyze = async () => {
    setIsScanning(true);
    setScanProgress({ done: 0, total: 15, pct: 0, step: 'Iniciando análise do PC...' });
    setReport(null);
    try {
      const payload = await scanCleanup(setScanProgress);
      setData(payload.data);
      // Só os itens seguros e prontos começam marcados
      setSelected(new Set(payload.data.items.filter((i) => i.risk === 'safe' && i.action !== 'guide' && isRunnable(i)).map((i) => i.id)));
    } catch (err) {
      console.error(err);
      notify('Erro ao analisar o PC: ' + err.message, 'error');
    }
    setIsScanning(false);
  };

  const toggle = (id) => setSelected((prev) => {
    const next = new Set(prev);
    if (next.has(id)) next.delete(id); else next.add(id);
    return next;
  });

  const toggleAll = (items, value) => setSelected((prev) => {
    const next = new Set(prev);
    items.forEach((i) => (value ? next.add(i.id) : next.delete(i.id)));
    return next;
  });

  const simulate = async () => {
    try {
      const payload = await previewCleanup([...selected]);
      setPreview(payload.data);
    } catch (err) {
      notify('Erro na simulação: ' + err.message, 'error');
    }
  };

  const confirm = async () => {
    setIsRunning(true);
    try {
      const payload = await runCleanup(preview.preview_id);
      setReport(payload.data);
      setPreview(null);
      setSelected(new Set());
      notify(`Limpeza concluída: ${formatSize(payload.data.freed) || '0 KB'} liberados.`, 'success');
    } catch (err) {
      notify('Erro na limpeza: ' + err.message, 'error');
      setPreview(null);
    }
    setIsRunning(false);
  };

  const safe = byRisk('safe').filter((i) => i.action !== 'guide');
  const review = byRisk('review');
  const move = byRisk('move');
  const admin = byRisk('admin');
  const health = data && data.system_health;
  const systemVolume = health && health.volumes.find((v) => v.system);

  return (
    <div className="container">
      <header className="header cleanup">
        <h1>Só limpar o PC <Sparkles size={52} aria-hidden="true" /></h1>
        <p>Veja o que ocupa espaço e o que deixa o Windows lento. Nada é apagado sem a sua confirmação.</p>

        {systemVolume && systemVolume.status !== 'ok' && !isScanning && (
          <div className="health-indicator warning">
            <Gauge size={18} className="icon-inline" aria-hidden="true" />
            O disco do Windows ({systemVolume.drive}) está com só {systemVolume.free_pct}% livre. Abaixo de 10%, ele fica lento e falha atualizações.
          </div>
        )}

        <div className="top-actions">
          <button type="button" onClick={analyze} className="btn-primary" disabled={isScanning} aria-busy={isScanning}>
            <Gauge size={24} aria-hidden="true" /> {isScanning ? 'Analisando...' : data ? 'Analisar de novo' : 'Analisar o PC'}
          </button>
        </div>
      </header>

      {isScanning && (
        <main>
          <div className="progress-box" role="status" aria-live="polite">
            <div className="progress-head">
              <span>
                <Gauge size={18} className="spinner icon-inline" aria-hidden="true" />
                {scanProgress ? scanProgress.step : 'Medindo caches, pastas grandes, jogos e logs do Windows...'}
              </span>
              {scanProgress && (
                <strong>{scanProgress.done}/{scanProgress.total} · {scanProgress.pct}%</strong>
              )}
            </div>
            <div className="volume-bar" style={{ '--bar': 'var(--accent-emerald)' }}>
              <span style={{ width: `${Math.max(4, scanProgress ? scanProgress.pct : 10)}%` }} />
            </div>
          </div>
          <CleanupSkeleton />
        </main>
      )}

      {report && !isScanning && <CleanupReport report={report} itemsById={itemsById} onRescan={analyze} />}

      {data && !isScanning && !report && (
        <main className="cleanup-main">
          <VolumeBars volumes={health.volumes} />

          <div className="summary-tiles">
            <div className="tile" style={{ '--tile-color': 'var(--accent-emerald)' }}>
              <span>Seguro para limpar</span><strong>{formatSize(data.totals.safe) || '0 KB'}</strong>
            </div>
            <div className="tile" style={{ '--tile-color': 'var(--accent-amber)' }}>
              <span>Para revisar</span><strong>{formatSize(data.totals.review) || '0 KB'}</strong>
            </div>
            <div className="tile" style={{ '--tile-color': 'var(--accent-blue)' }}>
              <span>Pode mudar de disco</span><strong>{formatSize(data.totals.move) || '0 KB'}</strong>
            </div>
          </div>

          <div className="dashboard cleanup-dashboard">
            {safe.length > 0 && <CleanupGroup risk="safe" items={safe} selected={selected} onToggle={toggle} onToggleAll={toggleAll} />}
            {review.length > 0 && <CleanupGroup risk="review" items={review} selected={selected} onToggle={toggle} onToggleAll={toggleAll} />}
          </div>

          <div className="run-bar">
            <p>Selecionado: <strong>{formatSize(selectedSize) || '0 KB'}</strong> em {selected.size} {selected.size === 1 ? 'item' : 'itens'}</p>
            <button type="button" className="btn-success" onClick={simulate} disabled={selected.size === 0}>
              <Trash2 size={22} aria-hidden="true" /> Simular limpeza
            </button>
          </div>

          {move.length > 0 && <MoveGuides items={move} targets={data.move_targets} />}
          <AdminPanel adminItems={admin} />
          <SystemHealthPanel health={health} />
        </main>
      )}

      {preview && (
        <ConfirmDialog preview={preview} itemsById={itemsById} onConfirm={confirm} onCancel={() => setPreview(null)} isRunning={isRunning} />
      )}
    </div>
  );
}
