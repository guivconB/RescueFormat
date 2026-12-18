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
function App() {
  const notify = useToast();
  const [mode, setMode] = useState('home');
  const [recoveryOrigin, setRecoveryOrigin] = useState('home');
  const [scanData, setScanData] = useState(null);

  const openSavedPlan = async () => {
    try {
      const payload = await loadSavedPlan();
      if (payload.status === 'success' && payload.data) {
        setScanData(payload.data);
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

  return (
    <div className="app-shell">
      <TopBar mode={mode} onSelect={select} hasScanData={Boolean(scanData)} />

      {mode === 'recovery' && scanData ? (
        <RecoveryView
          scanData={scanData}
          onUnlocked={(secrets) => setScanData((prev) => ({ ...prev, ...secrets, has_secrets: false }))}
          onBackToFormat={recoveryOrigin === 'format' ? () => setMode('format') : null}
        />
      ) : mode === 'cleanup' ? (
        <CleanupView />
      ) : mode === 'format' ? (
        <FormatView
          scanData={scanData}
          onScanData={setScanData}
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
