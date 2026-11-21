import { useState } from 'react';
import { AlertTriangle, HardDriveDownload, Lock, Save } from 'lucide-react';
import { formatSize, MIN_PASSWORD_LENGTH } from '../lib/format';
import { exportPlan } from '../services/api';

export function ExportPanel({ drives, destination, onDestinationChange, selectedSize, neededSpace, excludedGems, excludedPackages }) {
  const [password, setPassword] = useState('');
  const [passwordConfirm, setPasswordConfirm] = useState('');
  const [result, setResult] = useState(null);
  const [isExporting, setIsExporting] = useState(false);

  const passwordError = password && password.length < MIN_PASSWORD_LENGTH
    ? `A senha precisa ter pelo menos ${MIN_PASSWORD_LENGTH} caracteres.`
    : password && password !== passwordConfirm
      ? 'As senhas não conferem.'
      : '';

  const selectedDrive = drives.find((d) => d.id === destination);
  const spaceError = selectedDrive && neededSpace > selectedDrive.free
    ? `Espaço insuficiente: precisa de ${formatSize(neededSpace)} e há ${formatSize(selectedDrive.free)} livres. Desmarque pastas ou escolha outro destino.`
    : '';

  const submit = async (e) => {
    e.preventDefault();
    if (passwordError || spaceError) return;
    setResult(null);
    setIsExporting(true);
    try {
      // O backend usa os dados da última varredura; enviamos só a senha, o destino
      // e o que o usuário desmarcou.
      const payload = await exportPlan({
        password: password || null,
        destination,
        excluded_gems: excludedGems,
        excluded_packages: excludedPackages,
      });
      setResult({ ok: true, message: payload.message });
      setPassword('');
      setPasswordConfirm('');
    } catch (err) {
      console.error(err);
      setResult({ ok: false, message: 'Erro ao exportar o plano: ' + err.message });
    }
    setIsExporting(false);
  };

  return (
    <form className="export-container" onSubmit={submit}>
      <div className="asset-box secure-box">
        <h3 style={{ color: 'var(--accent-amber)' }}><Lock size={20} className="icon-inline" aria-hidden="true" />Proteger senhas de Wi-Fi e chave do Windows</h3>
        <p>
          Elas serão salvas criptografadas no backup. Você vai precisar desta senha depois da formatação.
          Deixe em branco para <strong>não salvar</strong> esses dados.
        </p>
        <div className="password-row">
          <input
            type="password"
            className="password-input"
            placeholder={`Senha (mín. ${MIN_PASSWORD_LENGTH} caracteres)`}
            aria-label="Senha do backup"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            autoComplete="new-password"
          />
          <input
            type="password"
            className="password-input"
            placeholder="Repita a senha"
            aria-label="Repita a senha do backup"
            value={passwordConfirm}
            onChange={(e) => setPasswordConfirm(e.target.value)}
            autoComplete="new-password"
          />
        </div>
        {passwordError && <p className="error-msg">{passwordError}</p>}
      </div>

      <div className="asset-box secure-box">
        <h3 style={{ color: 'var(--accent-blue)' }}><HardDriveDownload size={20} className="icon-inline" aria-hidden="true" />Onde gravar o backup</h3>
        <p>Escolha um pen drive ou HD externo. Os scripts e as cópias ficam juntos nessa pasta.</p>
        <select
          className="password-input destination-select"
          aria-label="Destino do backup"
          value={destination}
          onChange={(e) => onDestinationChange(e.target.value)}
        >
          {drives.map((d) => (
            <option key={d.id} value={d.id}>
              {d.id === 'project' ? `Pasta do projeto (${d.path})` : `${d.id} ${d.label}${d.removable ? ' (removível)' : ''}`}
              {` — ${formatSize(d.free)} livres`}
            </option>
          ))}
        </select>
        <p style={{ marginTop: 12, marginBottom: 0 }}>
          Necessário: <strong>{formatSize(neededSpace)}</strong> ({formatSize(selectedSize)} de pastas + reserva para drivers)
        </p>
        {selectedDrive && selectedDrive.system_disk && (
          <p className="warning-msg"><AlertTriangle size={16} className="icon-inline" aria-hidden="true" />Este local fica no disco do Windows e será apagado na formatação. Copie a pasta para um pen drive depois.</p>
        )}
        {selectedDrive && !selectedDrive.removable && !selectedDrive.system_disk && (
          <p className="warning-msg"><AlertTriangle size={16} className="icon-inline" aria-hidden="true" />Disco interno: confirme que ele não é o disco que você vai formatar.</p>
        )}
        {spaceError && <p className="error-msg">{spaceError}</p>}
      </div>

      <button type="submit" className="btn-success" disabled={Boolean(passwordError || spaceError) || isExporting} aria-busy={isExporting}>
        <Save size={24} aria-hidden="true" /> {isExporting ? 'Gerando backup (o winget leva alguns segundos)...' : 'Gerar Scripts de Backup e Restauração'}
      </button>
      {result && (
        <p className={result.ok ? 'success-msg' : 'error-msg'} role={result.ok ? 'status' : 'alert'}>{result.message}</p>
      )}
    </form>
  );
}
