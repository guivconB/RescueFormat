import { useState } from 'react';
import { AlertTriangle, CheckCircle2, FolderOpen, HardDriveDownload, Lock, Package, RefreshCw, ShieldCheck, XCircle } from 'lucide-react';
import { isActive } from '../lib/backup';
import { formatSize, friendlyName, MIN_PASSWORD_LENGTH } from '../lib/format';
import { shortList } from '../lib/selection';
import { exportPlan, openBackupFolder } from '../services/api';
import { AutoBackupToggle } from './AutoBackup';
import { BackupProgress } from './BackupProgress';
import { BeforeFormatChecklist } from './BeforeFormatChecklist';
import { BookmarksPanel } from './BookmarksPanel';
import { useToast } from './Toast';

const PROBLEM_TEXT = {
  failed: 'a cópia falhou; feche os programas que usam a pasta e faça o backup de novo',
  corrupted: 'o conteúdo copiado ficou diferente do original; faça o backup de novo e, se repetir, troque o disco de destino',
  source_missing: 'a pasta não existe mais no PC; mapeie o sistema e faça o backup de novo',
  not_found: 'foi copiada, mas sumiu do destino; faça o backup de novo',
  not_run: 'ainda não foi copiada',
  too_big: 'tem arquivo de 4 GB ou mais, e esta unidade em FAT32 não aceita; use uma unidade em exFAT ou NTFS',
};

// Por que o backup completo ainda não está seguro, conforme o lugar em que ele foi gravado
const LOCATION_WARNING = {
  system: {
    title: 'Não formate ainda: o backup seria apagado',
    text: 'A cópia terminou, mas está no disco que será formatado. Gere o backup em outro disco ou copie a pasta inteira para um pen drive.',
  },
  same_disk: {
    title: 'Falta tirar o backup do disco do Windows',
    text: 'A cópia terminou, mas esta unidade é outra partição do mesmo disco físico do Windows. Se você apagar as partições durante a instalação, o backup vai junto. Copie a pasta inteira para um pen drive ou HD externo.',
  },
  unknown: {
    title: 'Confira onde o backup está',
    text: 'A cópia terminou, mas o Windows não informou em que disco físico esta unidade fica. Para garantir, copie a pasta inteira para um pen drive ou HD externo.',
  },
};

export function ExportPanel({
  drives,
  destination,
  onDestinationChange,
  selectedSize,
  neededSpace,
  excludedGems,
  excludedPackages,
  bookmarks,
  excludedBookmarks,
  onToggleBookmark,
  includedExtras,
  databases,
  partitions,
  pendingRepos,
  reposAtRisk,
  hasMcp,
  oversized,
  missing,
  skipped,
  onShowSkipped,
  backup,
  onContinueBackup,
  onReloadDrives,
  hasExported,
  verification,
  onVerify,
  onExported,
}) {
  const notify = useToast();
  const [password, setPassword] = useState('');
  const [passwordConfirm, setPasswordConfirm] = useState('');
  const [result, setResult] = useState(null);
  const [isExporting, setIsExporting] = useState(false);
  const [isStarting, setIsStarting] = useState(false);
  const [isVerifying, setIsVerifying] = useState(false);
  const [driversChoice, setDriversChoice] = useState(null); // null = a sugestão do app
  const { job } = backup;
  const isCopying = isActive(job);
  const known = backup.known.find((b) => b.destination === destination && b.can_auto);
  const showsJob = isCopying || (job && job.status !== 'idle' && job.destination === destination);

  const passwordError = password && password.length < MIN_PASSWORD_LENGTH
    ? `A senha precisa ter pelo menos ${MIN_PASSWORD_LENGTH} caracteres.`
    : password && password !== passwordConfirm
      ? 'As senhas não conferem.'
      : '';

  const selectedDrive = drives.find((d) => d.id === destination);
  // Com um backup já no destino só entra o que mudou, e quem confere o espaço é o servidor
  const hasBackup = Boolean(selectedDrive && selectedDrive.has_backup);
  const withDrivers = driversChoice === null ? !(selectedDrive && selectedDrive.has_drivers) : driversChoice;
  const needsPackage = !hasExported || Boolean(password) || Boolean(verification && !verification.can_copy);
  const spaceError = selectedDrive && !hasBackup && neededSpace > selectedDrive.free
    ? `Espaço insuficiente: precisa de ${formatSize(neededSpace)} e há ${formatSize(selectedDrive.free)} livres. Desmarque pastas ou escolha outro destino.`
    : '';

  const usageRatio = selectedDrive && selectedDrive.free > 0
    ? Math.min(100, Math.round((neededSpace / selectedDrive.free) * 100))
    : 0;
  const barColor = spaceError
    ? 'var(--accent-red)'
    : usageRatio > 80
      ? 'var(--accent-amber)'
      : 'var(--accent-emerald)';

  // Grava no destino o plano, o cofre, o guia offline e os scripts. Devolve se deu certo.
  const generate = async () => {
    let done = false;
    setResult(null);
    setIsExporting(true);
    try {
      const payload = await exportPlan({
        password: password || null,
        destination,
        excluded_gems: excludedGems,
        excluded_packages: excludedPackages,
        excluded_bookmarks: excludedBookmarks,
        included_extras: includedExtras,
      });
      setResult({ ok: true, message: payload.message });
      onExported(payload.selection);
      setPassword('');
      setPasswordConfirm('');
      done = true;
    } catch (err) {
      console.error(err);
      setResult({ ok: false, message: 'Erro ao gerar o pacote: ' + err.message });
    }
    setIsExporting(false);
    return done;
  };

  const isBlocked = Boolean(passwordError || spaceError) || isExporting || isStarting || isCopying;

  const backupNow = async (e) => {
    e.preventDefault();
    if (isBlocked) return;
    if (needsPackage && !(await generate())) return;
    setIsStarting(true);
    try {
      await backup.start({ destination, drivers: withDrivers });
      setDriversChoice(null);
      setResult(null); // "agora falta copiar" já não vale: o cartão mostra o andamento
    } catch (err) {
      setResult({ ok: false, message: 'O backup não começou: ' + err.message });
    }
    setIsStarting(false);
  };

  const checkBackup = async () => {
    setIsVerifying(true);
    await onVerify();
    setIsVerifying(false);
  };

  const openFolder = async () => {
    try {
      await openBackupFolder(destination);
    } catch (err) {
      notify(err.message, 'error');
    }
  };

  const isStale = missing.length > 0;
  const isReady = Boolean(verification && verification.ready) && !isStale && reposAtRisk.length === 0;
  const riskyNames = (unverified) => reposAtRisk.filter((r) => r.unverified === unverified).map((r) => r.name);
  const locationWarning = !isStale && verification && verification.copy_complete && !verification.ready
    ? LOCATION_WARNING[verification.location] || LOCATION_WARNING.unknown
    : null;
  const pendingTitle = isStale
    ? 'Não formate ainda: falta salvar o que você marcou'
    : locationWarning ? locationWarning.title
      : verification && verification.ready ? 'Não formate ainda: há trabalho que só existe neste PC'
        : 'Falta concluir a cópia no destino';

  return (
    <form id="export-panel" className="export-container" onSubmit={backupNow}>
      <div className="export-grid">
        <div className="asset-box secure-box">
          <h3 style={{ color: 'var(--accent-amber)' }}>
            <Lock size={20} className="icon-inline" aria-hidden="true" />
            1. Proteger Wi-Fi{hasMcp ? ', chave do Windows e servidores MCP' : ' e chave do Windows'}
          </h3>
          <p>
            Senhas de Wi-Fi{hasMcp ? ', chave de ativação e servidores MCP dos agentes' : ' e chave de ativação'} vão criptografados para <code className="inline-code">Segredos.enc</code>.
            Deixe em branco se <strong>não quiser salvar</strong> esses dados.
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
          {passwordError && <p className="error-msg" role="alert">{passwordError}</p>}
          {!password && needsPackage && selectedDrive && selectedDrive.has_vault && (
            <p className="warning-msg">
              <AlertTriangle size={16} className="icon-inline" aria-hidden="true" />
              Já existe um cofre neste destino. O próximo pacote vai trocar o cofre: sem uma senha aqui, ele é apagado.
            </p>
          )}
        </div>

        <div className="asset-box secure-box destination-box">
          <h3 style={{ color: 'var(--accent-blue)' }}>
            <HardDriveDownload size={20} className="icon-inline" aria-hidden="true" />
            2. Onde gravar o backup
          </h3>
          <p>
            Escolha um pen drive ou HD externo. Conectou agora?{' '}
            <button type="button" className="link-btn" onClick={onReloadDrives} disabled={isCopying}>
              <RefreshCw size={14} aria-hidden="true" /> Atualizar a lista
            </button>
          </p>
          <select
            className="password-input destination-select"
            aria-label="Destino do backup"
            value={destination}
            disabled={isVerifying || isExporting || isCopying}
            onChange={(e) => {
              onDestinationChange(e.target.value);
              setDriversChoice(null);
              setResult(null);
            }}
          >
            {drives.map((d) => (
              <option key={d.id} value={d.id}>
                {d.id === 'project' ? `Pasta do projeto (${d.path})` : `${d.id} ${d.label}${d.removable ? ' (removível)' : ''}`}
                {d.windows_disk && !d.system_disk ? ' (mesmo disco do Windows)' : ''}
                {` — ${formatSize(d.free)} livres`}
              </option>
            ))}
          </select>

          <div className="space-meter">
            <div className="space-meter-head">
              <span>
                {hasBackup ? 'Tamanho total' : 'Necessário'}: <strong>{formatSize(neededSpace) || '0 KB'}</strong> ({formatSize(selectedSize) || '0 KB'} + drivers)
              </span>
              {selectedDrive && <span>Disponível: <strong>{formatSize(selectedDrive.free)}</strong></span>}
            </div>
            {hasBackup && <p>Já há um backup aqui: só entra o que mudou desde a última cópia.</p>}
            {selectedDrive && !hasBackup && (
              <div
                className="volume-bar"
                style={{ '--bar': barColor }}
                role="meter"
                aria-valuemin={0}
                aria-valuemax={100}
                aria-valuenow={usageRatio}
                aria-label="Proporção do espaço livre ocupada pelo backup"
              >
                <span style={{ width: `${Math.max(2, usageRatio)}%` }} />
              </div>
            )}
          </div>

          {selectedDrive && selectedDrive.system_disk && (
            <p className="warning-msg">
              <AlertTriangle size={16} className="icon-inline" aria-hidden="true" />
              Este local fica no disco do Windows e será apagado na formatação. Copie a pasta para um pen drive depois.
            </p>
          )}
          {selectedDrive && selectedDrive.windows_disk && !selectedDrive.system_disk && (
            <p className="warning-msg">
              <AlertTriangle size={16} className="icon-inline" aria-hidden="true" />
              Esta unidade é outra partição do disco físico do Windows. Se você apagar as partições durante a instalação, o backup
              vai junto. Prefira um pen drive ou HD externo.
            </p>
          )}
          {selectedDrive && !selectedDrive.removable && !selectedDrive.windows_disk && (
            <p className="warning-msg">
              <AlertTriangle size={16} className="icon-inline" aria-hidden="true" />
              Disco interno: confirme que ele não será formatado junto com o Windows.
            </p>
          )}
          {oversized.length > 0 && (
            <p className="warning-msg">
              <AlertTriangle size={16} className="icon-inline" aria-hidden="true" />
              Esta unidade está em FAT32, que não aceita arquivos de 4 GB ou mais. Há arquivos assim em: {shortList(oversized)}.
              Escolha outro destino ou formate a unidade em exFAT ou NTFS, o que apaga tudo o que está nela.
            </p>
          )}
          {spaceError && <p className="error-msg" role="alert">{spaceError}</p>}
        </div>
      </div>

      <BookmarksPanel bookmarks={bookmarks} excluded={excludedBookmarks} onToggle={onToggleBookmark} />

      {skipped && skipped.count > 0 && (
        <p className="skipped-line">
          <AlertTriangle size={16} aria-hidden="true" />
          <span>
            <strong>{skipped.count} {skipped.count === 1 ? 'item' : 'itens'} ({formatSize(skipped.size)})</strong>
            {skipped.count === 1 ? ' não será salvo.' : ' não serão salvos.'}
          </span>
          <button type="button" className="link-btn" onClick={onShowSkipped}>Ver lista</button>
        </p>
      )}

      {isStale && (
        <p className="skipped-line" role="status">
          <AlertTriangle size={16} aria-hidden="true" />
          <span>
            <strong>O pacote está desatualizado.</strong> Você marcou e ele não tem: {shortList(missing)}. Faça o backup
            de novo para incluir.
          </span>
        </p>
      )}

      {showsJob && <BackupProgress job={job} onChange={backup.accept} onContinue={onContinueBackup} />}

      {!isCopying && (
        <>
          <div className="backup-options">
            <label className="backup-option">
              <input type="checkbox" checked={withDrivers} onChange={(e) => setDriversChoice(e.target.checked)} />
              <span>
                <strong>Incluir os drivers do Windows</strong>
                {selectedDrive && selectedDrive.has_drivers
                  ? 'Já estão neste destino. Marque só se você trocou alguma peça ou atualizou drivers.'
                  : 'Ajudam se a internet ou o vídeo não funcionarem depois de formatar. O Windows pede permissão de administrador só para isso.'}
              </span>
            </label>

            {known && <AutoBackupToggle backup={known} onSetAuto={backup.setAuto} />}
          </div>

          <button type="submit" className="btn-success" disabled={isBlocked} aria-busy={isExporting || isStarting}>
            <HardDriveDownload size={22} aria-hidden="true" />
            {isExporting ? 'Preparando (o winget leva alguns segundos)...' : 'Fazer backup agora'}
          </button>
        </>
      )}

      {result && !isCopying && (
        <p className={result.ok ? 'success-msg' : 'error-msg'} role={result.ok ? 'status' : 'alert'}>
          {result.message}
          {result.ok && ' O arquivo Guia_de_Sobrevivencia.html (funciona sem Python) também foi criado na mesma pasta.'}
        </p>
      )}

      <div className="verify-actions">
        <button type="button" className="btn-secondary" onClick={openFolder} disabled={isExporting}>
          <FolderOpen size={20} aria-hidden="true" />
          Abrir pasta no Explorer
        </button>
        <button type="button" className="btn-secondary" onClick={checkBackup} disabled={isVerifying || isExporting || isCopying}>
          <ShieldCheck size={20} aria-hidden="true" />
          {isVerifying ? 'Verificando pasta...' : 'Verificar o backup'}
        </button>
        <button type="button" className="btn-secondary" onClick={generate} disabled={isBlocked}>
          <Package size={20} aria-hidden="true" />
          Só gerar o pacote
        </button>
      </div>
      <p className="backup-hint">
        Prefere copiar sem o app? Gere só o pacote e abra o <code className="inline-code">Realizar_Backup.bat</code> na pasta de destino.
      </p>

      {verification && (
        <div className={`asset-box verify-box ${isReady ? 'ready' : ''}`} role="status">
          {verification.error ? (
            <p className="error-msg">{verification.error}</p>
          ) : !verification.exists ? (
            <p className="warning-msg" style={{ marginTop: 0 }}>
              Nenhum plano encontrado ainda em <code className="inline-code">{verification.export_dir}</code>. Clique em &quot;Fazer backup agora&quot;.
            </p>
          ) : (
            <>
              <h3>
                {isReady
                  ? <><CheckCircle2 size={20} className="icon-inline status-ok" aria-hidden="true" />Backup verificado — pronto para formatar!</>
                  : <><AlertTriangle size={20} className="icon-inline status-partial" aria-hidden="true" />{pendingTitle}</>}
              </h3>
              {locationWarning && <p className="warning-msg">{locationWarning.text}</p>}
              {riskyNames(false).length > 0 && (
                <p className="warning-msg">
                  Fora do backup e com trabalho que não está em nenhum servidor: {shortList(riskyNames(false), 5)}. Faça commit e push
                  e verifique outra vez, ou inclua a pasta e faça o backup de novo.
                </p>
              )}
              {riskyNames(true).length > 0 && (
                <p className="warning-msg">
                  Fora do backup, e o Git não conseguiu verificar: {shortList(riskyNames(true), 5)}. Inclua a pasta e faça o
                  backup de novo, ou confira o projeto e verifique outra vez.
                </p>
              )}
              {isStale && (
                <p className="warning-msg">
                  Este backup não tem: {shortList(missing)}. Faça o backup de novo para incluir.
                </p>
              )}
              {verification.copy_complete && verification.databases.length > 0 && (
                <p className="warning-msg">
                  O backup não inclui: {verification.databases.join(', ')}. Confirme que você exportou os que usa.
                </p>
              )}
              {verification.copy_complete && (verification.partitions || []).length > 0 && (
                <p className="warning-msg">
                  No mesmo disco do Windows: {verification.partitions.join(', ')}. Na instalação, não apague essas partições, ou copie
                  os arquivos delas para outro disco antes.
                </p>
              )}
              <ul className="verify-list">
                {verification.checks.map((c) => (
                  <li key={c.id}>
                    <span className="verify-label">
                      {c.ok
                        ? <CheckCircle2 size={16} className="status-ok" aria-hidden="true" />
                        : <XCircle size={16} className={c.optional ? 'status-partial' : 'status-error'} aria-hidden="true" />}
                      {c.label}
                    </span>
                    <span className="verify-detail">{c.detail}</span>
                  </li>
                ))}
              </ul>
              {verification.copy_started && verification.problems.length > 0 && (
                <>
                  <p className="warning-msg">Não formate ainda. Estas pastas não estão completas no backup:</p>
                  <ul className="verify-list">
                    {verification.problems.map((p) => (
                      <li key={p.gem_id}>
                        <span className="verify-label">{friendlyName(p)}</span>
                        <span className="verify-detail">{PROBLEM_TEXT[p.reason] || PROBLEM_TEXT.failed}</span>
                      </li>
                    ))}
                  </ul>
                </>
              )}
            </>
          )}
        </div>
      )}

      <BeforeFormatChecklist repos={pendingRepos} databases={databases} partitions={partitions} />
    </form>
  );
}
