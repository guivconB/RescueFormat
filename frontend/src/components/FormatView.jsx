import { useEffect, useEffectEvent, useRef, useState } from 'react';
import { AlertTriangle, ArrowDown, Check, HardDrive, HelpCircle, IdCard, Shield, Stethoscope } from 'lucide-react';
import { isActive, progressPct, runKey } from '../lib/backup';
import { formatSize, friendlyName, isInside, licenseText } from '../lib/format';
import { applyProfile, undoProfile } from '../lib/profiles';
import { currentSelection, isCovered, missingFromPackage } from '../lib/selection';
import { checkRepos, listDrives, scanSystem, verifyBackup } from '../services/api';
import { AgentsPanel } from './AgentsPanel';
import { BackupProgress } from './BackupProgress';
import { ExportPanel } from './ExportPanel';
import { KnownBackups } from './KnownBackups';
import { ProfilePicker } from './ProfilePicker';
import { ReposPanel } from './ReposPanel';
import { ScanDashboard, ScanSkeleton } from './ScanDashboard';
import { useToast } from './Toast';
import { UncoveredPanel } from './UncoveredPanel';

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

function FormatStepper({ hasScan, isCopying, isStale, isVerified, copyComplete, hasRepoRisk }) {
  const steps = [
    {
      num: 1,
      title: 'Mapear e selecionar',
      desc: 'Revise pastas, programas do winget e limpe caches',
      state: hasScan ? 'done' : 'active',
    },
    {
      num: 2,
      title: 'Fazer o backup',
      desc: isCopying
        ? 'Copiando. Você pode usar o PC enquanto isso'
        : isStale
          ? 'A seleção mudou: faça o backup de novo'
          : 'Escolha o destino, defina a senha do cofre e copie',
      state: copyComplete ? 'done' : hasScan || isCopying ? 'active' : 'pending',
    },
    {
      num: 3,
      title: 'Conferir antes de formatar',
      desc: isVerified
        ? 'Backup verificado — pronto para formatar!'
        : hasRepoRisk
          ? 'Há projetos com trabalho que só existe neste PC'
          : copyComplete
            ? 'A cópia terminou, mas falta guardá-la fora do disco do Windows'
            : 'O app verifica a cópia e diz se já dá para formatar',
      state: isVerified ? 'done' : copyComplete ? 'active' : 'pending',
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
export function FormatView({ scanData, onScanData, state, onStateChange, backup, onRecovery, onCleanup }) {
  const notify = useToast();
  const [isScanning, setIsScanning] = useState(false);
  const [scanProgress, setScanProgress] = useState(null);
  const {
    exported,
    verifiedRun,
    excludedGems,
    excludedPackages,
    excludedBookmarks,
    includedExtras,
    drives,
    driversReserve,
    destination,
  } = state;

  const { job } = backup;
  const isCopying = isActive(job);
  // O resultado de uma verificação só vale para a cópia que ela conferiu: com outro backup em andamento,
  // ou depois dele, o selo cai sozinho até verificar de novo.
  const run = runKey(job, destination);
  const verification = verifiedRun === run ? state.verification : null;

  const patch = (updater) => onStateChange((prev) => ({
    ...prev,
    ...(typeof updater === 'function' ? updater(prev) : updater),
  }));

  const loadDrives = async (keepChoice = false) => {
    try {
      const payload = await listDrives();
      // Prefere o disco que já tem um backup deste PC; senão pen drive; depois outro disco físico, outra partição
      // e, por último, a pasta do projeto
      const preferred = payload.drives.find((d) => d.id !== 'project' && backup.known.some((b) => b.destination === d.id))
        || payload.drives.find((d) => d.removable)
        || payload.drives.find((d) => d.id !== 'project' && d.windows_disk === false)
        || payload.drives.find((d) => d.id !== 'project')
        || payload.drives[0];
      patch({
        drives: payload.drives,
        driversReserve: payload.drivers_reserve || 0,
        ...(preferred && !keepChoice ? { destination: preferred.id } : {}),
      });
    } catch (err) {
      console.error(err);
      notify('Não foi possível listar os discos: ' + err.message, 'error');
    }
  };

  const startScan = async () => {
    setIsScanning(true);
    setScanProgress({ done: 0, total: 9, pct: 0, step: 'Iniciando varredura do sistema...' });
    patch({ exported: null, verification: null, verifiedRun: null });
    try {
      const payload = await scanSystem(setScanProgress);
      if (!payload.data || !payload.data.junk) throw new Error('Retorno da API não possui os dados esperados.');
      onScanData(payload.data);
      // Itens opcionais (grandes e que podem ser baixados de novo) começam desmarcados
      patch({
        excludedGems: payload.data.gems.filter((g) => g.optional).map((g) => g.gem_id),
        excludedPackages: [],
        excludedBookmarks: [],
        profile: null,
        // Pastas suas que o app não reconhece começam marcadas: esquecer custa o dado
        includedExtras: (payload.data.uncovered || []).filter((e) => e.group === 'personal').map((e) => e.gem_id),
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

  const chooseProfile = (profile) => patch((prev) => {
    const { change, ...selection } = applyProfile(profile, scanData, prev);
    return { ...selection, profile: change };
  });

  const undoChosenProfile = () => patch((prev) => ({ ...undoProfile(prev.profile, prev), profile: null }));

  const setExtras = (ids, include) => {
    patch((prev) => ({
      includedExtras: include
        ? [...new Set([...prev.includedExtras, ...ids])]
        : prev.includedExtras.filter((id) => !ids.includes(id)),
    }));
  };

  // A verificação confere de novo os projetos de fora do pacote e devolve a lista atualizada
  const verify = async () => {
    let data;
    try {
      data = await verifyBackup(destination);
    } catch (err) {
      data = { error: err.message };
    }
    patch((prev) => (prev.destination === destination ? { verification: data, verifiedRun: run } : {}));
    if (data.repos) onScanData((prev) => ({ ...prev, repos: data.repos }));
  };

  const recheckRepos = async () => {
    const { repos } = await checkRepos();
    onScanData((prev) => ({ ...prev, repos }));
    if (verification && verification.exists) await verify();
  };

  // Acabou uma cópia neste destino: confere na hora, sem esperar um clique
  const toVerify = scanData && !isCopying && run !== verifiedRun ? run : null;
  const onFinished = useEffectEvent(() => {
    verify();
    loadDrives(true);
  });
  useEffect(() => {
    if (toVerify) onFinished();
  }, [toVerify]);

  // O HD pode voltar com outra letra no meio do backup
  const onNewLetter = useEffectEvent((from, to) => {
    patch((prev) => (prev.destination === from ? { destination: to } : {}));
    loadDrives(true);
  });
  const jobPlace = useRef(null);
  const jobRun = job && job.started_at;
  const jobDestination = job && job.destination;
  useEffect(() => {
    const before = jobPlace.current;
    jobPlace.current = { run: jobRun, destination: jobDestination };
    if (before && before.run === jobRun && before.destination !== jobDestination) onNewLetter(before.destination, jobDestination);
  }, [jobRun, jobDestination]);

  // Mesmo pacote, de onde parou: não gera nada de novo
  const continueBackup = async () => {
    try {
      await backup.start({ destination: job.destination });
    } catch (err) {
      notify(err.message, 'error');
    }
  };

  const showUncovered = () => {
    const el = document.getElementById('uncovered-panel');
    if (!el) return;
    el.scrollIntoView({ behavior: 'smooth', block: 'start' });
    el.focus({ preventScroll: true });
  };

  const scrollToExport = () => {
    const el = document.getElementById('export-panel');
    if (el) el.scrollIntoView({ behavior: 'smooth', block: 'start' });
  };

  const selectedGems = scanData ? scanData.gems.filter((g) => !excludedGems.includes(g.gem_id)) : [];
  const uncovered = (scanData && scanData.uncovered) || [];
  const selectedExtras = uncovered.filter((e) => includedExtras.includes(e.gem_id));
  const sumSize = (items) => items.reduce((sum, i) => sum + (i.size || 0), 0);
  // O tamanho de um extra não inclui as pastas reconhecidas dentro dele, então a soma não conta nada duas vezes
  const gemsSize = sumSize(selectedGems);
  const selectedSize = gemsSize + sumSize(selectedExtras);
  const selectedCount = selectedGems.length + selectedExtras.length;
  const unselectedGems = scanData
    ? scanData.gems.filter((g) => excludedGems.includes(g.gem_id)).map((g) => ({
      ...g,
      inside: selectedExtras.find((e) => e.kind === 'dir' && isInside(g.path, e.path)),
    }))
    : [];
  // Caches que se recriam e outras partições aparecem na lista, mas não entram na contagem do aviso
  const skippedItems = [
    ...uncovered.filter((e) => !['rebuildable', 'partition'].includes(e.group) && !includedExtras.includes(e.gem_id)),
    ...unselectedGems,
  ];
  // O selo compara o que está marcado agora com o que entrou no pacote, em vez de lembrar que "já verificou":
  // assim ele não sobrevive a uma mudança na seleção nem a uma nova varredura.
  const packed = (state.verification && state.verification.selection) || exported || null;
  const missing = scanData ? missingFromPackage(currentSelection(scanData, state), packed) : [];
  const hasExported = Boolean(packed) && missing.length === 0;
  // Projetos com trabalho pendente que não estão no pacote também derrubam o selo
  const reposAtRisk = (verification && verification.repos_at_risk) || [];
  const repos = (scanData && scanData.repos) || [];
  const covered = (item) => isCovered(item.path, scanData, state);
  const neededSpace = selectedSize + driversReserve;
  const autoCount = scanData && scanData.apps ? scanData.apps.auto.length - excludedPackages.length : 0;
  const selectedDrive = drives.find((d) => d.id === destination);
  const oversized = selectedDrive && selectedDrive.max_file
    ? [...selectedGems, ...selectedExtras].filter((i) => i.largest > selectedDrive.max_file).map(friendlyName)
    : [];
  // Com um backup já no destino só entra o que mudou, e quem sabe quanto falta é o servidor
  const fitsInDrive = !selectedDrive || selectedDrive.has_backup || neededSpace <= selectedDrive.free;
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

      <FormatStepper
        hasScan={Boolean(scanData)}
        isCopying={isCopying}
        isStale={missing.length > 0}
        isVerified={hasExported && reposAtRisk.length === 0 && Boolean(verification && verification.ready)}
        hasRepoRisk={hasExported && reposAtRisk.length > 0}
        copyComplete={hasExported && Boolean(verification && verification.copy_complete)}
      />

      {!scanData && !isScanning && (
        <main className="format-main">
          {job && job.status !== 'idle' && (
            <BackupProgress job={job} onChange={backup.accept} onContinue={continueBackup} />
          )}
          {!isCopying && backup.known.length > 0 && <KnownBackups backups={backup.known} onStart={backup.start} onSetAuto={backup.setAuto} />}
        </main>
      )}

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
          <ProfilePicker change={state.profile} onApply={chooseProfile} onUndo={undoChosenProfile} />

          <ScanDashboard
            scanData={scanData}
            excludedGems={excludedGems}
            excludedPackages={excludedPackages}
            onToggleGem={toggleKey('excludedGems')}
            onTogglePackage={toggleKey('excludedPackages')}
            onToggleAllGems={toggleAllGems}
            onToggleAllPackages={toggleAllPackages}
            selectedSize={gemsSize}
            onOpenCleanup={onCleanup}
          />

          {scanData.uncovered && (
            <UncoveredPanel
              items={uncovered}
              included={includedExtras}
              onSetIncluded={setExtras}
              unselectedGems={unselectedGems}
            />
          )}

          {repos.length > 0 && <ReposPanel repos={repos} isCovered={covered} onRecheck={recheckRepos} />}

          <AgentsPanel gems={scanData.gems} excludedGems={excludedGems} agents={scanData.agents} isCovered={covered} />

          <div className="run-bar">
            <p>
              Backup selecionado: <strong>{formatSize(selectedSize) || '0 KB'}</strong> ({selectedCount} {selectedCount === 1 ? 'item' : 'itens'})
              {' · '}
              <strong>{autoCount}</strong> {autoCount === 1 ? 'programa' : 'programas'} via winget
              {selectedDrive && (
                <>
                  {' · '}
                  <span className={fitsInDrive ? 'status-ok' : 'status-error'}>
                    {fitsInDrive ? `${selectedDrive.has_backup ? 'Só copia o que mudou' : 'Cabe no destino'} (${formatSize(selectedDrive.free)} livres)` : 'Espaço insuficiente no destino'}
                  </span>
                </>
              )}
            </p>
            <button type="button" className="btn-primary" onClick={scrollToExport}>
              {isCopying ? `Ver backup${progressPct(job) === null ? '' : ` (${progressPct(job)}%)`}` : 'Ir para o backup'} <ArrowDown size={18} aria-hidden="true" />
            </button>
          </div>

          <ExportPanel
            drives={drives}
            destination={destination}
            onDestinationChange={(value) => patch({
              destination: value, exported: null, verification: null, verifiedRun: null,
            })}
            onReloadDrives={() => loadDrives(true)}
            backup={backup}
            onContinueBackup={continueBackup}
            hasExported={hasExported}
            selectedSize={selectedSize}
            neededSpace={neededSpace}
            excludedGems={excludedGems}
            excludedPackages={excludedPackages}
            includedExtras={includedExtras}
            databases={uncovered.filter((e) => e.group === 'database')}
            partitions={uncovered.filter((e) => e.group === 'partition')}
            pendingRepos={repos.filter((r) => r.pending)}
            reposAtRisk={reposAtRisk}
            hasMcp={((scanData.agents && scanData.agents.mcp) || []).some((m) => !excludedGems.includes(m.gem_id))}
            oversized={oversized}
            missing={missing}
            skipped={scanData.uncovered ? { count: skippedItems.length, size: sumSize(skippedItems) } : null}
            onShowSkipped={showUncovered}
            bookmarks={scanData.bookmarks || []}
            excludedBookmarks={excludedBookmarks}
            onToggleBookmark={toggleKey('excludedBookmarks')}
            verification={verification}
            onVerify={verify}
            onExported={(selection) => {
              patch({ exported: selection, verification: null, verifiedRun: run });
              loadDrives(true);
            }}
          />
        </main>
      )}
    </div>
  );
}
