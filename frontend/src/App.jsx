import { useState } from 'react';
import './App.css';
import './cleanup.css';
import { CleanupView } from './components/CleanupView';
import { FormatView } from './components/FormatView';
import { HomeView } from './components/HomeView';
import { RecoveryView } from './components/RecoveryView';
import { useToast } from './components/Toast';
import { TopBar } from './components/TopBar';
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
    verification: null, // resposta do último "Verificar se o backup terminou"
    includedExtras: [],
    excludedGems: [],
    excludedPackages: [],
    excludedBookmarks: [],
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
      />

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
