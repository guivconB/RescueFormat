import { useState } from 'react';
import { AlertTriangle, HardDrive, HelpCircle, IdCard, RotateCcw, Shield, Stethoscope } from 'lucide-react';
import './App.css';
import { ExportPanel } from './components/ExportPanel';
import { RecoveryView } from './components/RecoveryView';
import { ScanDashboard, ScanSkeleton } from './components/ScanDashboard';
import { useToast } from './components/Toast';
import { licenseText } from './lib/format';
import { listDrives, loadSavedPlan, scanSystem } from './services/api';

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

function App() {
  const notify = useToast();
  const [scanData, setScanData] = useState(null);
  const [isScanning, setIsScanning] = useState(false);
  const [recoveryMode, setRecoveryMode] = useState(false);
  const [excludedGems, setExcludedGems] = useState([]);
  const [excludedPackages, setExcludedPackages] = useState([]);
  const [drives, setDrives] = useState([]);
  const [driversReserve, setDriversReserve] = useState(0);
  const [destination, setDestination] = useState('project');

  const loadDrives = async () => {
    try {
      const payload = await listDrives();
      setDrives(payload.drives);
      setDriversReserve(payload.drivers_reserve || 0);
      // Prefere pen drive/HD externo; senão outro disco; por último a pasta do projeto
      const preferred = payload.drives.find((d) => d.removable)
        || payload.drives.find((d) => d.id !== 'project')
        || payload.drives[0];
      if (preferred) setDestination(preferred.id);
    } catch (err) {
      console.error(err);
      notify('Não foi possível listar os discos: ' + err.message, 'error');
    }
  };

  const startScan = async () => {
    setIsScanning(true);
    setRecoveryMode(false);
    try {
      const payload = await scanSystem();
      if (!payload.data || !payload.data.junk) throw new Error('Retorno da API não possui os dados esperados.');
      setScanData(payload.data);
      // Itens opcionais (grandes e que podem ser baixados de novo) começam desmarcados
      setExcludedGems(payload.data.gems.filter((g) => g.optional).map((g) => g.gem_id));
      setExcludedPackages([]);
      loadDrives();
    } catch (err) {
      console.error(err);
      notify('Erro ao comunicar com o Motor Python: ' + err.message, 'error');
    }
    setIsScanning(false);
  };

  const openSavedPlan = async () => {
    try {
      const payload = await loadSavedPlan();
      if (payload.status === 'success' && payload.data) {
        setScanData(payload.data);
        setRecoveryMode(true);
      } else {
        notify('Nenhum "Format_Master_Plan.json" encontrado. Faça a varredura primeiro!', 'info');
      }
    } catch (err) {
      console.error(err);
      notify('Erro ao carregar o plano salvo: ' + err.message, 'error');
    }
  };

  const toggle = (setList) => (id) => {
    setList((list) => (list.includes(id) ? list.filter((x) => x !== id) : [...list, id]));
  };

  if (recoveryMode && scanData) {
    return (
      <RecoveryView
        scanData={scanData}
        onUnlocked={(secrets) => setScanData((prev) => ({ ...prev, ...secrets, has_secrets: false }))}
        onBack={() => setRecoveryMode(false)}
      />
    );
  }

  const selectedGems = scanData ? scanData.gems.filter((g) => !excludedGems.includes(g.gem_id)) : [];
  const selectedSize = selectedGems.reduce((sum, g) => sum + (g.size || 0), 0);
  const license = scanData && licenseText(scanData.windows_license);

  // === MODO MAPEAMENTO (PRÉ-FORMATAÇÃO) ===
  return (
    <div className="container">
      <header className="header">
        <h1>RescueFormat <Shield size={56} style={{ color: 'var(--accent-blue)' }} aria-hidden="true" /></h1>
        <p>Mapeie, salve e restaure seu PC com segurança antes e depois de formatar.</p>

        {scanData && scanData.disk_health && !isScanning && <HealthIndicator health={scanData.disk_health} />}

        {license && !isScanning && (
          <p className="license-line"><IdCard size={16} className="icon-inline" aria-hidden="true" />{license}</p>
        )}

        <div className="top-actions">
          <button onClick={startScan} className="btn-primary" disabled={isScanning} aria-busy={isScanning}>
            <HardDrive size={24} aria-hidden="true" /> {isScanning ? 'Mapeando...' : scanData ? 'Refazer Varredura' : 'Mapear Sistema Agora'}
          </button>

          {!scanData && !isScanning && (
            <button onClick={openSavedPlan} className="btn-secondary">
              <RotateCcw size={24} aria-hidden="true" /> Carregar Plano Salvo (Pós-Formatação)
            </button>
          )}

          {scanData && !isScanning && (
            <button onClick={() => setRecoveryMode(true)} className="btn-secondary">
              <Shield size={24} aria-hidden="true" /> Entrar no Modo Pós-Formatação
            </button>
          )}
        </div>
      </header>

      {isScanning && (
        <main>
          <p className="scan-status" role="status">
            <HardDrive size={24} className="spinner" aria-hidden="true" />
            Vasculhando o disco, o Registro do Windows e as pastas ocultas...
          </p>
          <ScanSkeleton />
        </main>
      )}

      {scanData && !isScanning && (
        <main>
          <ScanDashboard
            scanData={scanData}
            excludedGems={excludedGems}
            excludedPackages={excludedPackages}
            onToggleGem={toggle(setExcludedGems)}
            onTogglePackage={toggle(setExcludedPackages)}
            selectedSize={selectedSize}
          />
          <ExportPanel
            drives={drives}
            destination={destination}
            onDestinationChange={setDestination}
            selectedSize={selectedSize}
            neededSpace={selectedSize + driversReserve}
            excludedGems={excludedGems}
            excludedPackages={excludedPackages}
          />
        </main>
      )}
    </div>
  );
}

export default App;
