import { useState } from 'react';
import { ArrowLeft, BookOpen, Box, CheckCircle, IdCard, KeyRound, Lock, MapPin, RotateCcw, Shield, Wifi, Zap } from 'lucide-react';
import { DEFAULT_TUTORIAL, friendlyName, licenseText, RESTORE_TUTORIALS, restoreTarget } from '../lib/format';
import { unlockSecrets } from '../services/api';

const NO_KEY = 'Não encontrada ou não autorizada';

// === MODO RECUPERAÇÃO (SOBREVIVÊNCIA) ===
export function RecoveryView({ scanData, onUnlocked, onHome, onBackToFormat }) {
  const [unlockPassword, setUnlockPassword] = useState('');
  const [unlockError, setUnlockError] = useState('');
  const [isUnlocking, setIsUnlocking] = useState(false);

  const unlock = async (e) => {
    e.preventDefault();
    setUnlockError('');
    setIsUnlocking(true);
    try {
      const payload = await unlockSecrets(unlockPassword);
      onUnlocked(payload.data);
      setUnlockPassword('');
    } catch (err) {
      setUnlockError(err.message);
    }
    setIsUnlocking(false);
  };

  const license = licenseText(scanData.windows_license);

  return (
    <div className="container">
      {onHome && (
        <button type="button" className="back-link" onClick={onHome}>
          <ArrowLeft size={18} aria-hidden="true" /> Início
        </button>
      )}
      <header className="header recovery">
        <h1><Shield size={48} aria-hidden="true" /> Modo Sobrevivência</h1>
        <p>O Windows está formatado e novo! Recupere seus dados agora.</p>

        {scanData.has_secrets && (
          <form className="asset-box secure-box" onSubmit={unlock}>
            <h3 style={{ color: 'var(--accent-amber)' }}><Lock size={20} className="icon-inline" aria-hidden="true" />Senhas protegidas</h3>
            <p>As senhas de Wi-Fi e a chave do Windows foram salvas criptografadas. Digite a senha que você escolheu na exportação.</p>
            <div className="password-row">
              <input
                type="password"
                className="password-input"
                placeholder="Senha do backup"
                aria-label="Senha do backup"
                value={unlockPassword}
                onChange={(e) => setUnlockPassword(e.target.value)}
                autoComplete="current-password"
              />
              <button type="submit" className="btn-secondary" disabled={!unlockPassword || isUnlocking}>
                {isUnlocking ? 'Abrindo...' : 'Desbloquear'}
              </button>
            </div>
            {unlockError && <p className="error-msg" role="alert">{unlockError}</p>}
          </form>
        )}

        <div className="asset-box auto-restore-box">
          <h3 style={{ color: 'var(--accent-emerald)' }}><Zap size={20} className="icon-inline" aria-hidden="true" />Restauração automática</h3>
          <p>
            Na pasta do backup{scanData.backup_dir ? <> (<code className="inline-code">{scanData.backup_dir}</code>)</> : ''}, dê
            duplo-clique em <strong>Restaurar_Tudo.bat</strong>. Ele instala os drivers, reconecta as redes Wi-Fi
            (pede a senha do backup), devolve as pastas para o lugar certo e reinstala os programas pelo winget.
            Não precisa de Python nem de internet para começar.
          </p>
        </div>

        <div className="recovery-assets">
          {license && (
            <div className="asset-box" style={{ borderColor: 'var(--accent-amber)', maxWidth: 420 }}>
              <h3 style={{ color: 'var(--accent-amber)' }}><IdCard size={20} className="icon-inline" aria-hidden="true" />Licença do Windows</h3>
              <p style={{ color: 'var(--text-secondary)' }}>{license}</p>
            </div>
          )}

          {scanData.windows_key && scanData.windows_key !== NO_KEY && (
            <div className="asset-box" style={{ borderColor: 'var(--accent-amber)' }}>
              <h3 style={{ color: 'var(--accent-amber)' }}><KeyRound size={20} className="icon-inline" aria-hidden="true" />Chave do Windows</h3>
              <code>{scanData.windows_key}</code>
            </div>
          )}

          {scanData.wifi_passwords && scanData.wifi_passwords.length > 0 && (
            <div className="asset-box" style={{ borderColor: 'var(--accent-blue)' }}>
              <h3 style={{ color: 'var(--accent-blue)' }}><Wifi size={20} className="icon-inline" aria-hidden="true" />Senhas de Wi-Fi</h3>
              <ul className="wifi-list">
                {scanData.wifi_passwords.map((w, i) => (
                  <li key={i}>
                    <strong>{w.ssid}</strong>
                    <code style={{ padding: '4px 8px', fontSize: '0.9rem' }}>{w.password}</code>
                  </li>
                ))}
              </ul>
            </div>
          )}
        </div>

        {onBackToFormat && (
          <div className="top-actions">
            <button type="button" onClick={onBackToFormat} className="btn-secondary">
              <RotateCcw size={20} aria-hidden="true" /> Voltar ao Mapeamento
            </button>
          </div>
        )}
      </header>

      <div className="dashboard" style={{ gridTemplateColumns: '1fr' }}>
        <section className="section gems" style={{ height: 'auto', minHeight: '500px' }}>
          <h2><CheckCircle color="var(--accent-emerald)" aria-hidden="true" /> Guia de Sobrevivência: Restaurando Gems</h2>
          <p>O Restaurar_Tudo.bat faz isso sozinho. Se preferir fazer à mão, cada item está em <code className="inline-code">Pastas\&lt;nome&gt;</code> dentro do backup.</p>

          <div className="recovery-assets">
            {scanData.gems.map((g, i) => {
              const name = friendlyName(g.gem_id);
              const query = encodeURIComponent(`como restaurar ${name} no Windows`);
              return (
                <div key={g.gem_id || i} className="asset-box" style={{ flex: '1 1 350px', display: 'flex', flexDirection: 'column' }}>
                  <h3 style={{ color: 'var(--accent-emerald)' }}>{name}</h3>
                  <p style={{ color: 'var(--text-muted)', fontSize: '0.85rem', marginBottom: 12 }}>
                    Backup em <code className="inline-code">Pastas\{g.gem_id}</code>
                  </p>

                  <div style={{ marginBottom: '16px', color: 'var(--text-secondary)' }}>
                    <strong><BookOpen size={16} className="icon-inline" aria-hidden="true" />Tutorial Offline:</strong>
                    <p style={{ marginTop: '4px', fontSize: '0.95rem' }}>{RESTORE_TUTORIALS[g.gem_id] || DEFAULT_TUTORIAL}</p>
                  </div>

                  <div style={{ marginBottom: '24px' }}>
                    <strong><MapPin size={16} className="icon-inline" aria-hidden="true" />Caminho Alvo no PC Novo:</strong> <br />
                    <code style={{ marginTop: '8px', wordBreak: 'break-all' }}>{restoreTarget(g)}</code>
                  </div>

                  <div className="top-actions" style={{ marginTop: 'auto', display: 'flex', gap: '8px' }}>
                    <a href={`https://www.google.com/search?q=${query}`} target="_blank" rel="noreferrer" className="btn-secondary" style={{ flex: 1, textDecoration: 'none', padding: '10px' }}>
                      Buscar no Google
                    </a>
                    <a href={`https://www.youtube.com/results?search_query=${query}`} target="_blank" rel="noreferrer" className="btn-secondary" style={{ flex: 1, textDecoration: 'none', padding: '10px', color: '#f87171', borderColor: 'rgba(248, 113, 113, 0.2)' }}>
                      Ver no YouTube
                    </a>
                  </div>
                </div>
              );
            })}
          </div>
        </section>

        {scanData.apps && scanData.apps.manual && scanData.apps.manual.length > 0 && (
          <section className="section apps" style={{ height: 'auto' }}>
            <h2><Box color="var(--accent-amber)" aria-hidden="true" /> Baixe manualmente</h2>
            <p>Estes programas não estão no winget. Procure o instalador no site de cada um.</p>
            <ul className="file-list">
              {scanData.apps.manual.map((name) => (
                <li key={name}>
                  <strong className="friendly-title">{name}</strong>
                  <a className="badge" href={`https://www.google.com/search?q=${encodeURIComponent(name + ' download')}`} target="_blank" rel="noreferrer">
                    Buscar
                  </a>
                </li>
              ))}
            </ul>
          </section>
        )}
      </div>
    </div>
  );
}
