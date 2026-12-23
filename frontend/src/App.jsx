import { useEffect, useRef, useState } from 'react';
import './App.css';
import './cleanup.css';
import { AutoBackupNotice } from './components/AutoBackup';
import { BackupStrip } from './components/BackupProgress';
import { CleanupView } from './components/CleanupView';
import { FormatView } from './components/FormatView';
import { HomeView } from './components/HomeView';
import { OpenAppsDialog } from './components/OpenAppsDialog';
import { RecoveryView } from './components/RecoveryView';
import { useToast } from './components/Toast';
import { TopBar } from './components/TopBar';
import { useBackupJob } from './hooks/useBackupJob';
import { describeJob, isActive } from './lib/backup';
import { loadSavedPlan } from './services/api';

// Só orquestra as telas: início, limpeza, preparar formatação e restauração.
// Mantém o estado das análises aqui para que trocar de aba na TopBar não apague o trabalho feito.
function App() {
  const notify = useToast();
  const [mode, setMode] = useState('home');
  const [recoveryOrigin, setRecoveryOrigin] = useState('home');
  const [scanData, setScanData] = useState(null);
  // Plano lido do backup. Fica separado da varredura: abrir "Restaurar" não pode trocar
  // o que a tela de formatação mostra, porque a exportação usa a varredura do servidor.
  const [savedPlan, setSavedPlan] = useState(null);
  const [formatState, setFormatState] = useState({
    exported: null, // seleção que entrou no último pacote gerado para este destino
    verification: null, // resposta da última verificação do destino
    verifiedRun: null, // cópia a que ela se refere (runKey)
    includedExtras: [],
    excludedGems: [],
    excludedPackages: [],
    excludedBookmarks: [],
    profile: null, // o que o último perfil aplicado mudou na seleção
    drives: [],
    driversReserve: 0,
    destination: 'project',
  });
  const [cleanupState, setCleanupState] = useState({
    data: null,
    selected: new Set(),
    report: null,
    activeTab: 'clean',
  });

  const backup = useBackupJob();
  const { job } = backup;
  const isCopying = isActive(job);

  // Quem está em outra tela também fica sabendo que o backup acabou
  const wasCopying = useRef(false);
  useEffect(() => {
    if (wasCopying.current && !isCopying) {
      const { title, tone } = describeJob(job);
      notify(title, tone === 'good' ? 'success' : tone === 'bad' ? 'error' : 'info');
    }
    wasCopying.current = isCopying;
  }, [isCopying, job, notify]);

  const offer = !isCopying && !backup.blocked && backup.known.find((b) => b.offer);

  // Vale para o clique e para o fim da contagem. Com programas abertos copia assim mesmo: o aviso já disse quais.
  const startOffer = async () => {
    try {
      await backup.start({ destination: offer.destination, ignoreOpenApps: true });
    } catch (err) {
      notify('O backup automático não começou: ' + err.message, 'error');
      dismissOffer();
    }
  };

  const dismissOffer = async () => {
    try {
      await backup.dismissOffer(offer.destination);
    } catch {
      // O disco já saiu: não há mais o que recusar
    }
  };

  const retryStart = (options) => async () => {
    try {
      await backup.start(options, true);
    } catch (err) {
      backup.cancelStart();
      notify(err.message, 'error');
    }
  };

  const showBackup = () => {
    setMode('format');
    requestAnimationFrame(() => {
      const card = document.getElementById('backup-card');
      if (card) card.scrollIntoView({ behavior: 'smooth', block: 'start' });
    });
  };

  const openSavedPlan = async () => {
    try {
      const payload = await loadSavedPlan();
      if (payload.status === 'success' && payload.data) {
        setSavedPlan(payload.data);
        setRecoveryOrigin('home');
        setMode('recovery');
      } else {
        notify('Nenhum "Format_Master_Plan.json" encontrado. Faça a varredura primeiro!', 'info');
      }
    } catch (err) {
      console.error(err);
      notify('Erro ao carregar o plano salvo: ' + err.message, 'error');
    }
  };

  const select = (next) => {
    if (next === 'recovery') {
      openSavedPlan();
      return;
    }
    setMode(next);
  };

  const recoveryData = recoveryOrigin === 'format' ? scanData : savedPlan;

  return (
    <div className="app-shell">
      <TopBar
        mode={mode}
        onSelect={select}
        hasScanData={Boolean(scanData)}
        hasCleanupData={Boolean(cleanupState.data)}
      >
        {isCopying && mode !== 'format' && <BackupStrip job={job} onOpen={showBackup} />}
        {offer && (
          <AutoBackupNotice key={offer.destination} offer={offer} onStart={startOffer} onDismiss={dismissOffer} />
        )}
      </TopBar>

      {backup.blocked && (
        <OpenAppsDialog
          apps={backup.blocked.apps}
          retried={backup.blocked.retried}
          onRetry={retryStart(backup.blocked.options)}
          onIgnore={retryStart({ ...backup.blocked.options, ignoreOpenApps: true })}
          onCancel={backup.cancelStart}
        />
      )}

      {mode === 'recovery' && recoveryData ? (
        <RecoveryView
          scanData={recoveryData}
          onUnlocked={(secrets) => setSavedPlan((prev) => ({ ...prev, ...secrets, has_secrets: false }))}
          onBackToFormat={recoveryOrigin === 'format' ? () => setMode('format') : null}
        />
      ) : mode === 'cleanup' ? (
        <CleanupView state={cleanupState} onStateChange={setCleanupState} />
      ) : mode === 'format' ? (
        <FormatView
          scanData={scanData}
          onScanData={setScanData}
          state={formatState}
          onStateChange={setFormatState}
          backup={backup}
          onRecovery={() => {
            setRecoveryOrigin('format');
            setMode('recovery');
          }}
          onCleanup={() => setMode('cleanup')}
        />
      ) : (
        <HomeView onSelect={select} />
      )}
    </div>
  );
}

export default App;
