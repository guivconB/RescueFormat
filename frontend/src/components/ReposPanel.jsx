import { useState } from 'react';
import { AlertTriangle, Copy, FolderOpen, GitBranch, KeyRound, RefreshCw } from 'lucide-react';
import '../projects.css';
import { groupRepos, pendingParts, repoCommands, repoError } from '../lib/repos';
import { openRepo } from '../services/api';
import { PathLine } from './PathLine';
import { useToast } from './Toast';

function Coverage({ repo, covered }) {
  if (covered) return <span className="badge badge-emerald">no backup</span>;
  if (repo.partition) return <span className="badge badge-muted">em outra partição</span>;
  return <span className="badge badge-red">fora do backup</span>;
}

function IgnoredNote({ repo, covered }) {
  if (repo.ignored.length === 0) return null;
  return (
    <p className="credential-note">
      <KeyRound size={14} aria-hidden="true" />
      <span>
        O Git ignora <strong>{repo.ignored.join(', ')}</strong>, então <code>git clone</code> não traz de volta.{' '}
        {covered ? 'A cópia vai sem criptografia no backup.' : 'Este projeto está fora do backup: guarde esses arquivos.'}
      </span>
    </p>
  );
}

function RepoItem({ repo, covered }) {
  const notify = useToast();

  const copyCommands = async () => {
    try {
      await navigator.clipboard.writeText(repoCommands(repo));
      notify('Comandos copiados. Cole no PowerShell, confira a lista e troque a mensagem do commit.', 'success');
    } catch {
      notify('Não foi possível copiar os comandos.', 'error');
    }
  };

  const openFolder = async () => {
    try {
      await openRepo(repo.id);
    } catch (err) {
      notify(err.message, 'error');
    }
  };

  return (
    <li>
      <div className="check-row uncovered-static">
        <strong className="friendly-title">{repo.name}</strong>
        <Coverage repo={repo} covered={covered} />
      </div>
      {repo.pending && <p className="repo-pending">{pendingParts(repo).join(' · ')}</p>}
      {repo.pending && !repo.remote && <p className="database-guide">Sem servidor configurado: a única cópia é a deste PC.</p>}
      {repo.error && <p className="database-guide">{repoError(repo)}</p>}
      <IgnoredNote repo={repo} covered={covered} />
      <PathLine path={repo.path} />
      <div className="repo-actions">
        <button type="button" className="copy-btn" onClick={openFolder} aria-label={`Abrir pasta de ${repo.name}`}>
          <FolderOpen size={14} aria-hidden="true" /> Abrir pasta
        </button>
        {repo.pending && (
          <button type="button" className="copy-btn" onClick={copyCommands} aria-label={`Copiar comandos de ${repo.name}`}>
            <Copy size={14} aria-hidden="true" /> Copiar comandos
          </button>
        )}
      </div>
    </li>
  );
}

function RepoGroup({ id, title, hint, repos, isCovered }) {
  if (repos.length === 0) return null;
  return (
    <section className="uncovered-group" aria-labelledby={id}>
      <div className="uncovered-group-head">
        <h3 id={id}>{title}</h3>
        <span className="uncovered-count">{repos.length} {repos.length === 1 ? 'projeto' : 'projetos'}</span>
      </div>
      <p className="uncovered-hint">{hint}</p>
      <ul className="file-list repo-list">
        {repos.map((repo) => <RepoItem key={repo.id} repo={repo} covered={isCovered(repo)} />)}
      </ul>
    </section>
  );
}

// Projetos Git e o que falta enviar para o servidor. O app só mostra: commit e push são da pessoa.
export function ReposPanel({ repos, isCovered, onRecheck }) {
  const notify = useToast();
  const [isChecking, setIsChecking] = useState(false);
  const { pending, unverified, ignored, clean } = groupRepos(repos);
  const noGit = unverified.length > 0 && unverified.every((r) => r.error === 'no_git');

  const recheck = async () => {
    setIsChecking(true);
    try {
      await onRecheck();
    } catch (err) {
      notify('Não foi possível conferir os projetos: ' + err.message, 'error');
    }
    setIsChecking(false);
  };

  return (
    <section className="section web repos-panel" aria-labelledby="repos-title">
      <div className="group-head">
        <h2 id="repos-title"><GitBranch size={22} aria-hidden="true" /> Projetos Git</h2>
        <span className="group-total" style={{ '--group-color': pending.length > 0 ? 'var(--accent-amber)' : 'var(--accent-emerald)' }}>
          {pending.length > 0 ? `${pending.length} com trabalho só neste PC` : 'nada pendente'}
        </span>
      </div>
      <p>
        A comparação usa o último contato de cada projeto com o servidor. O app só lê: quem faz commit e push é você.
      </p>
      <button type="button" className="btn-secondary btn-compact repos-recheck" onClick={recheck} disabled={isChecking} aria-busy={isChecking}>
        <RefreshCw size={16} className={isChecking ? 'spinner' : ''} aria-hidden="true" />
        {isChecking ? 'Conferindo...' : 'Conferir de novo'}
      </button>

      <RepoGroup
        id="repos-pending"
        title="Falta enviar para o servidor"
        hint="Um projeto que está fora do backup e não foi enviado se perde na formatação, então o selo de pronto não aparece."
        repos={pending}
        isCovered={isCovered}
      />
      {noGit ? (
        <p className="uncovered-hint">
          <AlertTriangle size={16} className="icon-inline" aria-hidden="true" />
          Há {unverified.length} {unverified.length === 1 ? 'projeto' : 'projetos'} neste PC, mas o Git não está instalado.
          Instale o Git e confira de novo, ou inclua as pastas no backup.
        </p>
      ) : (
        <RepoGroup
          id="repos-unverified"
          title="Não deu para verificar"
          hint="Confira você mesmo, ou inclua a pasta no backup."
          repos={unverified}
          isCovered={isCovered}
        />
      )}
      <RepoGroup
        id="repos-ignored"
        title="Em dia, com arquivos que só existem aqui"
        hint="O código está no servidor, mas estes arquivos não."
        repos={ignored}
        isCovered={isCovered}
      />
      {clean.length > ignored.length && (
        <p className="uncovered-foot">
          {clean.length - ignored.length === 1 ? '1 projeto está em dia' : `${clean.length - ignored.length} projetos estão em dia`} com o servidor.
        </p>
      )}
    </section>
  );
}
