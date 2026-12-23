import { useState } from 'react';
import { BookOpen, Bot, Box, CheckCircle, Copy, Eye, EyeOff, FolderOpen, IdCard, KeyRound, Lock, MapPin, RotateCcw, Search, Shield, Wifi, Zap } from 'lucide-react';
import { mcpEntries } from '../lib/agents';
import { friendlyName, licenseText, restoreTarget, tutorialFor } from '../lib/format';
import { openBackupFolder, unlockSecrets } from '../services/api';
import { BookmarksRestore } from './BookmarksPanel';
import { useToast } from './Toast';

const NO_KEY = 'Não encontrada ou não autorizada';
const SEARCH_FROM = 6;

// === MODO RECUPERAÇÃO (SOBREVIVÊNCIA) ===
export function RecoveryView({ scanData, onUnlocked, onBackToFormat }) {
  const notify = useToast();
  const [unlockPassword, setUnlockPassword] = useState('');
  const [unlockError, setUnlockError] = useState('');
  const [isUnlocking, setIsUnlocking] = useState(false);
  const [manualQuery, setManualQuery] = useState('');
  const [revealedWifi, setRevealedWifi] = useState(() => new Set());

  const copySecret = async (text, label) => {
    try {
      await navigator.clipboard.writeText(text);
      notify(`${label} copiada para a área de transferência.`, 'success');
    } catch {
      notify('Não foi possível copiar automaticamente.', 'error');
    }
  };

  const toggleWifiVisibility = (ssid) => {
    setRevealedWifi((prev) => {
      const next = new Set(prev);
      if (next.has(ssid)) next.delete(ssid); else next.add(ssid);
      return next;
    });
  };

  const openFolder = async () => {
    try {
      await openBackupFolder(null);
    } catch (err) {
      notify(err.message, 'error');
    }
  };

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

  const mcp = mcpEntries(scanData);
  const license = licenseText(scanData.windows_license);
  const manualApps = (scanData.apps && scanData.apps.manual) || [];
  const mq = manualQuery.trim().toLowerCase();
  const visibleManual = mq ? manualApps.filter((name) => name.toLowerCase().includes(mq)) : manualApps;

  return (
    <div className="container">
      <header className="header recovery">
        <h1><Shield size={40} aria-hidden="true" /> Modo Sobrevivência</h1>
        <p>O Windows está formatado e limpo! Siga o plano abaixo para devolver tudo ao lugar.</p>

        {scanData.has_secrets && (
          <form className="asset-box secure-box" style={{ marginTop: 24 }} onSubmit={unlock}>
            <h3 style={{ color: 'var(--accent-amber)' }}>
              <Lock size={20} className="icon-inline" aria-hidden="true" />
              Senhas protegidas
            </h3>
            <p>As senhas de Wi-Fi, a chave do Windows e os servidores MCP dos agentes foram criptografados. Digite a senha escolhida na exportação.</p>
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
          <div className="auto-restore-head">
            <h3 style={{ color: 'var(--accent-emerald)' }}>
              <Zap size={20} className="icon-inline" aria-hidden="true" />
              Restauração automática em um clique
            </h3>
            {scanData.backup_dir && (
              <button type="button" className="btn-secondary btn-compact" onClick={openFolder}>
                <FolderOpen size={16} aria-hidden="true" /> Abrir pasta do backup
              </button>
            )}
          </div>
          <p>
            Na pasta do backup{scanData.backup_dir ? <> (<code className="inline-code">{scanData.backup_dir}</code>)</> : ''}, dê
            duplo-clique em <strong>Restaurar_Tudo.bat</strong>. Ele instala os drivers, reconecta as redes Wi-Fi
            (pede a senha do backup), devolve as pastas para o lugar certo e reinstala os programas pelo winget.
            Não precisa de Python nem de internet para começar.
          </p>
        </div>

        <div className="recovery-assets">
          {license && (
            <div className="asset-box" style={{ borderColor: 'rgba(251, 191, 36, 0.35)', maxWidth: 420 }}>
              <h3 style={{ color: 'var(--accent-amber)' }}>
                <IdCard size={20} className="icon-inline" aria-hidden="true" />
                Licença do Windows
              </h3>
              <p className="recovery-block" style={{ margin: 0 }}>{license}</p>
            </div>
          )}

          {scanData.windows_key && scanData.windows_key !== NO_KEY && (
            <div className="asset-box" style={{ borderColor: 'rgba(251, 191, 36, 0.35)' }}>
              <div className="secret-head">
                <h3 style={{ color: 'var(--accent-amber)' }}>
                  <KeyRound size={20} className="icon-inline" aria-hidden="true" />
                  Chave do Windows
                </h3>
                <button
                  type="button"
                  className="copy-btn"
                  onClick={() => copySecret(scanData.windows_key, 'Chave do Windows')}
                >
                  <Copy size={14} aria-hidden="true" /> Copiar
                </button>
              </div>
              <code>{scanData.windows_key}</code>
            </div>
          )}

          {scanData.wifi_passwords && scanData.wifi_passwords.length > 0 && (
            <div className="asset-box" style={{ borderColor: 'rgba(96, 165, 250, 0.35)' }}>
              <h3 style={{ color: 'var(--accent-blue)' }}>
                <Wifi size={20} className="icon-inline" aria-hidden="true" />
                Senhas de Wi-Fi
              </h3>
              <ul className="wifi-list">
                {scanData.wifi_passwords.map((w) => {
                  const visible = revealedWifi.has(w.ssid);
                  return (
                    <li key={w.ssid}>
                      <strong>{w.ssid}</strong>
                      <div className="secret-actions">
                        <code className="inline-code">{visible ? w.password : '••••••••'}</code>
                        <button
                          type="button"
                          className="copy-btn"
                          aria-label={visible ? `Ocultar senha de ${w.ssid}` : `Mostrar senha de ${w.ssid}`}
                          onClick={() => toggleWifiVisibility(w.ssid)}
                        >
                          {visible ? <EyeOff size={14} aria-hidden="true" /> : <Eye size={14} aria-hidden="true" />}
                        </button>
                        <button
                          type="button"
                          className="copy-btn"
                          aria-label={`Copiar senha de ${w.ssid}`}
                          onClick={() => copySecret(w.password, `Senha de ${w.ssid}`)}
                        >
                          <Copy size={14} aria-hidden="true" />
                        </button>
                      </div>
                    </li>
                  );
                })}
              </ul>
            </div>
          )}

          {mcp.length > 0 && (
            <div className="asset-box" style={{ borderColor: 'rgba(96, 165, 250, 0.35)' }}>
              <h3 style={{ color: 'var(--accent-blue)' }}>
                <Bot size={20} className="icon-inline" aria-hidden="true" />
                Servidores MCP dos agentes
              </h3>
              <p className="recovery-meta">
                O <code className="inline-code">Restaurar_Tudo.bat</code> devolve os do Antigravity. Os do Claude Code você cola à
                mão, com ele fechado.
              </p>
              <ul className="wifi-list">
                {mcp.map((m) => (
                  <li key={m.key}>
                    <div>
                      <strong>{m.title}</strong>
                      <p className="recovery-meta" style={{ margin: 0 }}>{m.where}</p>
                    </div>
                    <div className="secret-actions">
                      <button
                        type="button"
                        className="copy-btn"
                        aria-label={`Copiar configuração de ${m.title}`}
                        onClick={() => copySecret(m.text, 'Configuração')}
                      >
                        <Copy size={14} aria-hidden="true" /> Copiar
                      </button>
                    </div>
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

      <main className="format-main">
        <section className="section gems" style={{ maxHeight: 'none' }}>
          <div className="group-head">
            <h2><CheckCircle size={22} color="var(--accent-emerald)" aria-hidden="true" /> Guia de Sobrevivência: Pastas Salvas</h2>
            <span className="group-total" style={{ '--group-color': 'var(--accent-emerald)' }}>
              {scanData.gems.length} {scanData.gems.length === 1 ? 'pasta' : 'pastas'}
            </span>
          </div>
          <p>
            O <code className="inline-code">Restaurar_Tudo.bat</code> copia tudo sozinho. Se preferir restaurar à mão, cada item está em{' '}
            <code className="inline-code">Pastas\&lt;id&gt;</code> dentro do backup.
          </p>

          <div className="recovery-gem-grid">
            {scanData.gems.map((g, i) => {
              const name = friendlyName(g);
              const query = encodeURIComponent(`como restaurar ${name} no Windows`);
              return (
                <div key={g.gem_id || i} className="asset-box recovery-gem-card">
                  <h3>{name}</h3>
                  <p className="recovery-meta">
                    Backup em <code className="inline-code">Pastas\{g.gem_id}</code>
                  </p>

                  <div className="recovery-block">
                    <strong><BookOpen size={15} className="icon-inline" aria-hidden="true" />Tutorial Offline:</strong>
                    <p>{tutorialFor(g)}</p>
                  </div>

                  <div className="recovery-block">
                    <strong><MapPin size={15} className="icon-inline" aria-hidden="true" />Destino no PC Novo:</strong>
                    <code>{restoreTarget(g)}</code>
                  </div>

                  <div className="recovery-links">
                    <a href={`https://www.google.com/search?q=${query}`} target="_blank" rel="noreferrer" className="btn-secondary">
                      Buscar no Google
                    </a>
                    <a href={`https://www.youtube.com/results?search_query=${query}`} target="_blank" rel="noreferrer" className="btn-secondary link-youtube">
                      Ver no YouTube
                    </a>
                  </div>
                </div>
              );
            })}
          </div>
        </section>

        <BookmarksRestore bookmarks={scanData.bookmarks || []} />

        {manualApps.length > 0 && (
          <section className="section apps" style={{ maxHeight: 540 }}>
            <div className="group-head">
              <h2><Box size={22} color="var(--accent-amber)" aria-hidden="true" /> Baixe manualmente</h2>
              <span className="group-total" style={{ '--group-color': 'var(--accent-amber)' }}>
                {manualApps.length} {manualApps.length === 1 ? 'programa' : 'programas'}
              </span>
            </div>
            <p>Estes programas não estão no winget. Clique em Buscar para localizar o instalador oficial.</p>

            {manualApps.length >= SEARCH_FROM && (
              <div className="group-tools">
                <label className="search-box" style={{ '--group-color': 'var(--accent-amber)' }}>
                  <Search size={15} aria-hidden="true" />
                  <input
                    type="search"
                    placeholder="Filtrar programas..."
                    aria-label="Filtrar programas manuais"
                    value={manualQuery}
                    onChange={(e) => setManualQuery(e.target.value)}
                  />
                </label>
              </div>
            )}

            <ul className="file-list">
              {visibleManual.map((name) => (
                <li key={name} className="manual-app-row">
                  <strong className="friendly-title">{name}</strong>
                  <a
                    className="badge"
                    href={`https://www.google.com/search?q=${encodeURIComponent(name + ' download oficial')}`}
                    target="_blank"
                    rel="noreferrer"
                  >
                    Buscar instalador
                  </a>
                </li>
              ))}
              {visibleManual.length === 0 && (
                <li className="list-heading">Nenhum programa encontrado para "{manualQuery}".</li>
              )}
            </ul>
          </section>
        )}
      </main>
    </div>
  );
}
