import { useState } from 'react';
import { AlertTriangle, ArrowDown, Check, HardDrive, HelpCircle, IdCard, Shield, Stethoscope } from 'lucide-react';
import { formatSize, licenseText } from '../lib/format';
import { listDrives, scanSystem } from '../services/api';
import { ExportPanel } from './ExportPanel';
import { ScanDashboard, ScanSkeleton } from './ScanDashboard';
import { useToast } from './Toast';

function HealthIndicator({ health }) {
  const status = ['ok', 'warning'].includes(health.status) ? health.status : 'unknown';
  const Icon = status === 'ok' ? Stethoscope : status === 'warning' ? AlertTriangle : HelpCircle;
  const text = status === 'ok'
    ? 'HD/SSD saudável segundo o Windows'
    : status === 'warning'
      ? `${health.message} Formatar não vai resolver problema de hardware.`
      : health.message || 'Saúde do disco desconhecida.';

  return (
    <div
      className={`health-indicator ${status}`}
      title={(health.disks || []).map((d) => `${d.name} (${d.media}): ${d.health}`).join('\n')}
    >
      <Icon size={18} className="icon-inline" aria-hidden="true" />{text}
    </div>
  );
}

function FormatStepper({ hasScan, hasExported, isVerified, copyComplete }) {
  const steps = [
    {
      num: 1,
      title: 'Mapear e selecionar',
      desc: 'Revise pastas, programas do winget e limpe caches',
      state: hasScan ? 'done' : 'active',
    },
    {
      num: 2,
      title: 'Gerar pacote no destino',
      desc: 'Defina a senha do cofre e grave os scripts e o guia offline',
      state: hasExported ? 'done' : hasScan ? 'active' : 'pending',
    },
    {
      num: 3,
      title: 'Executar Realizar_Backup.bat',
      desc: isVerified
        ? 'Backup verificado — pronto para formatar!'
        : copyComplete
          ? 'A cópia terminou, mas está no disco que será formatado'
          : 'Rode o script gerado e clique em verificar',
      state: isVerified ? 'done' : hasExported || copyComplete ? 'active' : 'pending',
    },
  ];

  return (
    <ol className="stepper" aria-label="Etapas para preparar a formatação">
      {steps.map(({ num, title, desc, state }) => (
        <li key={num} className={`step-card ${state}`}>
          <span className="step-num" aria-hidden="true">
            {state === 'done' ? <Check size={16} /> : num}
          </span>
          <div className="step-text">
            <strong>{title}</strong>
            <span>{desc}</span>
          </div>
        </li>
      ))}
    </ol>
  );
}

// === MODO MAPEAMENTO (PRÉ-FORMATAÇÃO) ===
export function FormatView({ scanData, onScanData, state, onStateChange, onRecovery, onCleanup }) {
  const notify = useToast();
  const [isScanning, setIsScanning] = useState(false);
  const [scanProgress, setScanProgress] = useState(null);
  const {
    hasExported,
    isVerified,
    copyComplete,
    excludedGems,
    excludedPackages,
    excludedBookmarks,
    drives,
    driversReserve,
    destination,
  } = state;

  const patch = (updater) => onStateChange((prev) => ({
    ...prev,
    ...(typeof updater === 'function' ? updater(prev) : updater),
  }));

  const loadDrives = async () => {
    try {
      const payload = await listDrives();
      // Prefere pen drive/HD externo; senão outro disco; por último a pasta do projeto
      const preferred = payload.drives.find((d) => d.removable)
        || payload.drives.find((d) => d.id !== 'project')
        || payload.drives[0];
      patch({
        drives: payload.drives,
        driversReserve: payload.drivers_reserve || 0,
        ...(preferred ? { destination: preferred.id } : {}),
      });
    } catch (err) {
      console.error(err);
      notify('Não foi possível listar os discos: ' + err.message, 'error');
    }
  };

  const startScan = async () => {
    setIsScanning(true);
    setScanProgress({ done: 0, total: 7, pct: 0, step: 'Iniciando varredura do sistema...' });
    patch({ hasExported: false, isVerified: false, copyComplete: false });
    try {
      const payload = await scanSystem(setScanProgress);
      if (!payload.data || !payload.data.junk) throw new Error('Retorno da API não possui os dados esperados.');
      onScanData(payload.data);
      // Itens opcionais (grandes e que podem ser baixados de novo) começam desmarcados
      patch({
        excludedGems: payload.data.gems.filter((g) => g.optional).map((g) => g.gem_id),
        excludedPackages: [],
        excludedBookmarks: [],
      });
      loadDrives();
    } catch (err) {
      console.error(err);
      notify('Erro ao comunicar com o Motor Python: ' + err.message, 'error');
    }
    setIsScanning(false);
  };

  const toggleKey = (key) => (id) => {
    patch((prev) => ({
      [key]: prev[key].includes(id) ? prev[key].filter((x) => x !== id) : [...prev[key], id],
    }));
  };

  const toggleAllGems = (selectAll) => {
    if (!scanData) return;
    patch({ excludedGems: selectAll ? [] : scanData.gems.map((g) => g.gem_id) });
  };

  const toggleAllPackages = (selectAll) => {
    if (!scanData || !scanData.apps) return;
    patch({ excludedPackages: selectAll ? [] : scanData.apps.auto.map((p) => p.id) });
  };

  const scrollToExport = () => {
    const el = document.getElementById('export-panel');
    if (el) el.scrollIntoView({ behavior: 'smooth', block: 'start' });
  };

  const selectedGems = scanData ? scanData.gems.filter((g) => !excludedGems.includes(g.gem_id)) : [];
  const selectedSize = selectedGems.reduce((sum, g) => sum + (g.size || 0), 0);
  const neededSpace = selectedSize + driversReserve;
  const autoCount = scanData && scanData.apps ? scanData.apps.auto.length - excludedPackages.length : 0;
  const selectedDrive = drives.find((d) => d.id === destination);
  const fitsInDrive = !selectedDrive || neededSpace <= selectedDrive.free;
  const license = scanData && licenseText(scanData.windows_license);

  return (
    <div className="container">
      <header className="header">
        <h1>Preparar formatação <Shield size={40} style={{ color: 'var(--accent-blue)' }} aria-hidden="true" /></h1>
        <p>Mapeie pastas vitais, programas, Wi-Fi e licença antes de formatar o Windows.</p>

        {scanData && !isScanning && (
          <div className="status-banner-stack">
            {scanData.disk_health && <HealthIndicator health={scanData.disk_health} />}
            {license && (
              <p className="license-line"><IdCard size={16} className="icon-inline" aria-hidden="true" />{license}</p>
            )}
          </div>
        )}

        <div className="top-actions">
          <button type="button" onClick={startScan} className="btn-primary" disabled={isScanning} aria-busy={isScanning}>
            <HardDrive size={22} aria-hidden="true" /> {isScanning ? 'Mapeando...' : scanData ? 'Refazer Varredura' : 'Mapear Sistema Agora'}
          </button>

          {scanData && !isScanning && (
            <button type="button" onClick={onRecovery} className="btn-secondary">
              <Shield size={20} aria-hidden="true" /> Pré-visualizar Guia Pós-Formatação
            </button>
          )}
        </div>
      </header>

      <FormatStepper hasScan={Boolean(scanData)} hasExported={hasExported} isVerified={isVerified} copyComplete={copyComplete} />

      {isScanning && (
        <main>
          <div className="progress-box" role="status" aria-live="polite">
            <div className="progress-head">
              <span>
                <HardDrive size={18} className="spinner icon-inline" aria-hidden="true" />
                {scanProgress ? scanProgress.step : 'Vasculhando o disco, o Registro e as pastas ocultas...'}
              </span>
              {scanProgress && (
                <strong>{scanProgress.done}/{scanProgress.total} · {scanProgress.pct}%</strong>
              )}
            </div>
            <div className="volume-bar" style={{ '--bar': 'var(--accent-blue)' }}>
              <span style={{ width: `${Math.max(4, scanProgress ? scanProgress.pct : 10)}%` }} />
            </div>
          </div>
          <ScanSkeleton />
        </main>
      )}

      {scanData && !isScanning && (
        <main className="format-main">
          <ScanDashboard
            scanData={scanData}
            excludedGems={excludedGems}
            excludedPackages={excludedPackages}
            onToggleGem={toggleKey('excludedGems')}
            onTogglePackage={toggleKey('excludedPackages')}
            onToggleAllGems={toggleAllGems}
            onToggleAllPackages={toggleAllPackages}
            selectedSize={selectedSize}
            onOpenCleanup={onCleanup}
          />

          <div className="run-bar">
            <p>
              Backup selecionado: <strong>{formatSize(selectedSize) || '0 KB'}</strong> ({selectedGems.length} {selectedGems.length === 1 ? 'pasta' : 'pastas'})
              {' · '}
              <strong>{autoCount}</strong> {autoCount === 1 ? 'programa' : 'programas'} via winget
              {selectedDrive && (
                <>
                  {' · '}
                  <span className={fitsInDrive ? 'status-ok' : 'status-error'}>
                    {fitsInDrive ? `Cabe no destino (${formatSize(selectedDrive.free)} livres)` : 'Espaço insuficiente no destino'}
                  </span>
                </>
              )}
            </p>
            <button type="button" className="btn-primary" onClick={scrollToExport}>
              Configurar exportação <ArrowDown size={18} aria-hidden="true" />
            </button>
          </div>

          <ExportPanel
            drives={drives}
            destination={destination}
            onDestinationChange={(value) => patch({ destination: value })}
            selectedSize={selectedSize}
            neededSpace={neededSpace}
            excludedGems={excludedGems}
            excludedPackages={excludedPackages}
            bookmarks={scanData.bookmarks || []}
            excludedBookmarks={excludedBookmarks}
            onToggleBookmark={toggleKey('excludedBookmarks')}
            onExportSuccess={() => patch({ hasExported: true, isVerified: false, copyComplete: false })}
            onVerified={(ready, copied = false) => patch({ isVerified: ready, copyComplete: copied })}
          />
        </main>
      )}
    </div>
  );
}
