import { Box, CheckCircle, DownloadCloud, Sparkles, Trash2 } from 'lucide-react';
import { formatSize, friendlyName } from '../lib/format';
import { PathLine } from './PathLine';

const COLUMNS = [
  { key: 'junk', className: 'junk', Icon: Trash2, color: 'var(--accent-red)', title: 'Para o Lixo' },
  { key: 'gems', className: 'gems', Icon: CheckCircle, color: 'var(--accent-emerald)', title: 'Ouro Puro' },
  { key: 'large', className: 'web', Icon: DownloadCloud, color: 'var(--accent-blue)', title: 'Arquivos Gigantes' },
  { key: 'apps', className: 'apps', Icon: Box, color: 'var(--accent-amber)', title: 'Programas Instalados' },
];

// Mesmas quatro colunas, com linhas pulsando enquanto o motor trabalha (a página não some mais).
export function ScanSkeleton() {
  return (
    <div className="dashboard" aria-hidden="true">
      {COLUMNS.map(({ key, className, Icon, color, title }) => (
        <section key={key} className={`section ${className}`}>
          <h2><Icon color={color} /> {title}</h2>
          {[0, 1, 2, 3, 4].map((i) => (
            <div key={i} className={`skeleton-line ${i % 2 ? 'short' : ''}`} />
          ))}
        </section>
      ))}
    </div>
  );
}

export function ScanDashboard({ scanData, excludedGems, excludedPackages, onToggleGem, onTogglePackage, selectedSize, onOpenCleanup }) {
  return (
    <div className="dashboard">
      {/* Lixo */}
      <section className="section junk">
        <h2><Trash2 color="var(--accent-red)" aria-hidden="true" /> Para o Lixo</h2>
        <p>Caches pesados que você NUNCA deve levar no backup. Limpe antes para o backup ficar menor.</p>
        {onOpenCleanup && (
          <button type="button" className="btn-secondary btn-compact" onClick={onOpenCleanup}>
            <Sparkles size={18} aria-hidden="true" /> Limpar antes do backup
          </button>
        )}
        <ul className="file-list">
          {scanData.junk.map((j) => {
            const name = j.name || j.path.split('\\').pop();
            // node_modules de projeto ativo não é lixo: apagar quebra o projeto até o próximo npm install
            const review = name === 'node_modules';
            return (
              <li key={j.path}>
                <strong className="friendly-title">{name}</strong>
                <PathLine path={j.path} />
                {review
                  ? <span className="badge" style={{ color: 'var(--accent-amber)', background: 'var(--accent-amber-glow)' }}>Fora do backup (revise antes de apagar)</span>
                  : <span className="badge" style={{ color: 'var(--accent-red)', background: 'var(--accent-red-glow)' }}>Pode Apagar</span>}
              </li>
            );
          })}
        </ul>
      </section>

      {/* Ouro */}
      <section className="section gems">
        <h2><CheckCircle color="var(--accent-emerald)" aria-hidden="true" /> Ouro Puro</h2>
        <p>Marque o que vai para o backup. Total selecionado: <strong>{formatSize(selectedSize)}</strong></p>
        <ul className="file-list">
          {scanData.gems.map((g) => {
            const checked = !excludedGems.includes(g.gem_id);
            return (
              <li key={g.gem_id} className={`gem-item selectable ${checked ? '' : 'unchecked'}`}>
                <label className="check-row">
                  <input type="checkbox" checked={checked} onChange={() => onToggleGem(g.gem_id)} />
                  <strong className="friendly-title-gem">{friendlyName(g.gem_id)}</strong>
                  {g.optional && <span className="badge badge-muted" title="Grande e pode ser baixado de novo">opcional</span>}
                  <span className="badge" style={{ color: 'var(--accent-emerald)', background: 'var(--accent-emerald-glow)' }}>{formatSize(g.size)}</span>
                </label>
                <PathLine path={g.path} />
              </li>
            );
          })}
        </ul>
      </section>

      {/* Pesados */}
      <section className="section web">
        <h2><DownloadCloud color="var(--accent-blue)" aria-hidden="true" /> Arquivos Gigantes</h2>
        <p>Maioria são instaladores velhos. Re-baixe da internet.</p>
        <ul className="file-list">
          {scanData.large_files.slice(0, 10).map((f) => (
            <li key={f.path}>
              <strong className="friendly-title">{f.path.split('\\').pop()}</strong>
              <PathLine path={f.path} />
              <span className="badge" style={{ color: 'var(--accent-blue)', background: 'var(--accent-blue-glow)' }}>
                {formatSize(f.size)}
              </span>
            </li>
          ))}
        </ul>
      </section>

      {/* Programas */}
      {scanData.apps && (
        <section className="section apps">
          <h2><Box color="var(--accent-amber)" aria-hidden="true" /> Programas Instalados</h2>
          <p>
            <strong>{scanData.apps.auto.length - excludedPackages.length}</strong> serão reinstalados sozinhos
            pelo winget; {scanData.apps.manual.length} precisam ser baixados à mão.
          </p>
          <ul className="file-list">
            <li className="list-heading">Reinstala sozinho (winget)</li>
            {scanData.apps.auto.map((p) => {
              const checked = !excludedPackages.includes(p.id);
              return (
                <li key={p.id} className={`selectable ${checked ? '' : 'unchecked'}`}>
                  <label className="check-row">
                    <input type="checkbox" checked={checked} onChange={() => onTogglePackage(p.id)} />
                    <strong className="friendly-title">{p.name}</strong>
                  </label>
                  <PathLine path={p.id} label="ID do winget" />
                </li>
              );
            })}
            <li className="list-heading">Baixar manualmente</li>
            {scanData.apps.manual.map((name) => (
              <li key={name}>
                <strong className="friendly-title">{name}</strong>
              </li>
            ))}
          </ul>
        </section>
      )}
    </div>
  );
}
