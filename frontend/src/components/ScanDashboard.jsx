import { useState } from 'react';
import { Archive, Box, CheckCircle, Code2, DownloadCloud, FileText, Film, KeyRound, Search, Sparkles, Trash2 } from 'lucide-react';
import { CREDENTIAL_GEMS, formatSize, friendlyName } from '../lib/format';
import { PathLine } from './PathLine';

const SEARCH_FROM = 6;

const FILE_CATEGORIES = [
  { key: 'media', label: 'Mídia', color: 'var(--accent-blue)', Icon: Film },
  { key: 'archives', label: 'Compactados', color: 'var(--accent-amber)', Icon: Archive },
  { key: 'documents', label: 'Documentos', color: 'var(--accent-emerald)', Icon: FileText },
  { key: 'code', label: 'Código', color: 'var(--accent-red)', Icon: Code2 },
];

function CategorySummary({ categories }) {
  if (!categories) return null;
  const rows = FILE_CATEGORIES.map((cat) => {
    const info = categories[cat.key] || { count: 0, size: 0 };
    return { ...cat, count: info.count || 0, size: info.size || 0 };
  });
  const totalSize = rows.reduce((sum, r) => sum + r.size, 0);
  const totalCount = rows.reduce((sum, r) => sum + r.count, 0);
  if (totalCount === 0) return null;

  return (
    <section className="category-summary" aria-label="Resumo dos arquivos por categoria">
      <div className="category-summary-head">
        <strong>Raio-X do perfil por categoria</strong>
        <span>{totalCount.toLocaleString('pt-BR')} arquivos · {formatSize(totalSize) || '0 KB'}</span>
      </div>
      <div className="category-bar" aria-hidden="true">
        {rows.map((r) => {
          if (r.size <= 0 || totalSize <= 0) return null;
          const pct = Math.max(2, (r.size / totalSize) * 100);
          return <span key={r.key} style={{ width: `${pct}%`, background: r.color }} title={`${r.label}: ${formatSize(r.size)}`} />;
        })}
      </div>
      <div className="category-legend">
        {rows.map(({ key, label, color, Icon, count, size }) => (
          <div key={key} className="category-chip">
            <span className="category-dot" style={{ background: color }} aria-hidden="true" />
            <Icon size={15} style={{ color }} aria-hidden="true" />
            <span className="category-name">{label}</span>
            <strong>{formatSize(size) || '0 KB'}</strong>
            <span className="category-count">({count.toLocaleString('pt-BR')})</span>
          </div>
        ))}
      </div>
    </section>
  );
}

const COLUMNS = [
  { key: 'gems', className: 'gems', Icon: CheckCircle, color: 'var(--accent-emerald)', title: 'Ouro Puro' },
  { key: 'apps', className: 'apps', Icon: Box, color: 'var(--accent-amber)', title: 'Programas Instalados' },
  { key: 'junk', className: 'junk', Icon: Trash2, color: 'var(--accent-red)', title: 'Para o Lixo' },
  { key: 'large', className: 'web', Icon: DownloadCloud, color: 'var(--accent-blue)', title: 'Arquivos Gigantes' },
];

function FilterInput({ value, onChange, label, color }) {
  return (
    <label className="search-box" style={{ '--group-color': color }}>
      <Search size={15} aria-hidden="true" />
      <input
        type="search"
        placeholder="Filtrar..."
        aria-label={label}
        value={value}
        onChange={(e) => onChange(e.target.value)}
      />
    </label>
  );
}

// Mesmas quatro seções em grid 2x2, com linhas pulsando enquanto o motor trabalha.
export function ScanSkeleton() {
  return (
    <div className="dashboard format-dashboard" aria-hidden="true">
      {COLUMNS.map(({ key, className, Icon, color, title }) => (
        <section key={key} className={`section ${className}`}>
          <h2><Icon size={22} color={color} /> {title}</h2>
          {[0, 1, 2, 3, 4].map((i) => (
            <div key={i} className={`skeleton-line ${i % 2 ? 'short' : ''}`} />
          ))}
        </section>
      ))}
    </div>
  );
}

export function ScanDashboard({
  scanData,
  excludedGems,
  excludedPackages,
  onToggleGem,
  onTogglePackage,
  onToggleAllGems,
  onToggleAllPackages,
  selectedSize,
  onOpenCleanup,
}) {
  const [gemQuery, setGemQuery] = useState('');
  const [appQuery, setAppQuery] = useState('');
  const [junkQuery, setJunkQuery] = useState('');
  const [largeQuery, setLargeQuery] = useState('');

  // 1. Ouro Puro (Gems)
  const gq = gemQuery.trim().toLowerCase();
  const visibleGems = gq
    ? scanData.gems.filter((g) => friendlyName(g).toLowerCase().includes(gq) || g.path.toLowerCase().includes(gq))
    : scanData.gems;
  const allGemsSelected = scanData.gems.length > 0 && excludedGems.length === 0;

  // 2. Programas (winget + manuais)
  const autoApps = (scanData.apps && scanData.apps.auto) || [];
  const manualApps = (scanData.apps && scanData.apps.manual) || [];
  const totalAppsCount = autoApps.length + manualApps.length;
  const aq = appQuery.trim().toLowerCase();
  const visibleAuto = aq
    ? autoApps.filter((p) => p.name.toLowerCase().includes(aq) || p.id.toLowerCase().includes(aq))
    : autoApps;
  const visibleManual = aq
    ? manualApps.filter((name) => name.toLowerCase().includes(aq))
    : manualApps;
  const allAutoSelected = autoApps.length > 0 && excludedPackages.length === 0;

  // 3. Lixo
  const jq = junkQuery.trim().toLowerCase();
  const visibleJunk = jq
    ? scanData.junk.filter((j) => (j.name || j.path).toLowerCase().includes(jq) || j.path.toLowerCase().includes(jq))
    : scanData.junk;

  // 4. Arquivos Gigantes (até 25 maiores)
  const largeSlice = scanData.large_files.slice(0, 25);
  const largeTotal = largeSlice.reduce((sum, f) => sum + (f.size || 0), 0);
  const lq = largeQuery.trim().toLowerCase();
  const visibleLarge = lq
    ? largeSlice.filter((f) => f.path.toLowerCase().includes(lq))
    : largeSlice;

  return (
    <>
      <CategorySummary categories={scanData.files_by_category} />
      <div className="dashboard format-dashboard">
      {/* 1. Ouro Puro */}
      <section className="section gems">
        <div className="group-head">
          <h2><CheckCircle size={22} color="var(--accent-emerald)" aria-hidden="true" /> Ouro Puro</h2>
          <span className="group-total" style={{ '--group-color': 'var(--accent-emerald)' }}>
            {formatSize(selectedSize) || '0 KB'}
          </span>
        </div>
        <p>Pastas vitais e configurações que irão para o seu backup.</p>

        <div className="group-tools">
          {scanData.gems.length > 1 && onToggleAllGems && (
            <label className="check-row select-all">
              <input
                type="checkbox"
                checked={allGemsSelected}
                onChange={() => onToggleAllGems(!allGemsSelected)}
              />
              Marcar todas
            </label>
          )}
          {scanData.gems.length >= SEARCH_FROM && (
            <FilterInput value={gemQuery} onChange={setGemQuery} label="Filtrar pastas de backup" color="var(--accent-emerald)" />
          )}
        </div>

        <ul className="file-list">
          {visibleGems.map((g) => {
            const checked = !excludedGems.includes(g.gem_id);
            return (
              <li key={g.gem_id} className={`gem-item selectable ${checked ? '' : 'unchecked'}`}>
                <label className="check-row">
                  <input type="checkbox" checked={checked} onChange={() => onToggleGem(g.gem_id)} />
                  <strong className="friendly-title-gem">{friendlyName(g)}</strong>
                  {g.optional && <span className="badge badge-muted" title="Grande e pode ser baixado de novo">opcional</span>}
                  <span className="badge badge-emerald">{formatSize(g.size)}</span>
                </label>
                {checked && CREDENTIAL_GEMS.includes(g.gem_id) && (
                  <p className="credential-note">
                    <KeyRound size={14} aria-hidden="true" />
                    Pode levar credenciais de login sem criptografia para o destino. Guarde o backup em local seguro.
                  </p>
                )}
                <PathLine path={g.path} />
              </li>
            );
          })}
          {visibleGems.length === 0 && <li className="list-heading">Nenhuma pasta encontrada para "{gemQuery}".</li>}
        </ul>
      </section>

      {/* 2. Programas Instalados */}
      {scanData.apps && (
        <section className="section apps">
          <div className="group-head">
            <h2><Box size={22} color="var(--accent-amber)" aria-hidden="true" /> Programas Instalados</h2>
            <span className="group-total" style={{ '--group-color': 'var(--accent-amber)' }}>
              {autoApps.length - excludedPackages.length} auto · {manualApps.length} manuais
            </span>
          </div>
          <p>Desmarque o que não quiser reinstalar no Windows novo.</p>

          <div className="group-tools">
            {autoApps.length > 1 && onToggleAllPackages && (
              <label className="check-row select-all">
                <input
                  type="checkbox"
                  checked={allAutoSelected}
                  onChange={() => onToggleAllPackages(!allAutoSelected)}
                />
                Marcar todos (winget)
              </label>
            )}
            {totalAppsCount >= SEARCH_FROM && (
              <FilterInput value={appQuery} onChange={setAppQuery} label="Filtrar programas instalados" color="var(--accent-amber)" />
            )}
          </div>

          <ul className="file-list">
            {visibleAuto.length > 0 && (
              <li className="list-heading">Reinstala sozinho via winget ({visibleAuto.length})</li>
            )}
            {visibleAuto.map((p) => {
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

            {visibleManual.length > 0 && (
              <li className="list-heading">Baixar manualmente após formatar ({visibleManual.length})</li>
            )}
            {visibleManual.map((name) => (
              <li key={name}>
                <strong className="friendly-title">{name}</strong>
              </li>
            ))}

            {visibleAuto.length === 0 && visibleManual.length === 0 && (
              <li className="list-heading">Nenhum programa encontrado para "{appQuery}".</li>
            )}
          </ul>
        </section>
      )}

      {/* 3. Para o Lixo */}
      <section className="section junk">
        <div className="group-head">
          <h2><Trash2 size={22} color="var(--accent-red)" aria-hidden="true" /> Para o Lixo</h2>
          <span className="group-total" style={{ '--group-color': 'var(--accent-red)' }}>
            {scanData.junk.length} {scanData.junk.length === 1 ? 'item' : 'itens'}
          </span>
        </div>
        <p>Caches e temporários que ficam fora do backup. Limpe antes para agilizar a cópia.</p>

        <div className="group-tools">
          {onOpenCleanup && (
            <button type="button" className="btn-secondary btn-compact" onClick={onOpenCleanup}>
              <Sparkles size={16} aria-hidden="true" /> Limpar antes do backup
            </button>
          )}
          {scanData.junk.length >= SEARCH_FROM && (
            <FilterInput value={junkQuery} onChange={setJunkQuery} label="Filtrar itens de lixo" color="var(--accent-red)" />
          )}
        </div>

        <ul className="file-list">
          {visibleJunk.map((j) => {
            const name = j.name || j.path.split('\\').pop();
            const review = name === 'node_modules';
            return (
              <li key={j.path}>
                <div className="item-top-row">
                  <strong className="friendly-title">{name}</strong>
                  {review
                    ? <span className="badge badge-amber">Fora do backup · revise</span>
                    : <span className="badge badge-red">Pode apagar</span>}
                </div>
                <PathLine path={j.path} />
              </li>
            );
          })}
          {visibleJunk.length === 0 && (
            <li className="list-heading">
              {jq ? `Nenhum item encontrado para "${junkQuery}".` : 'Nenhum cache pesado encontrado.'}
            </li>
          )}
        </ul>
      </section>

      {/* 4. Arquivos Gigantes */}
      <section className="section web">
        <div className="group-head">
          <h2><DownloadCloud size={22} color="var(--accent-blue)" aria-hidden="true" /> Arquivos Gigantes</h2>
          {largeTotal > 0 && (
            <span className="group-total" style={{ '--group-color': 'var(--accent-blue)' }}>
              {formatSize(largeTotal)}
            </span>
          )}
        </div>
        <p>Maiores arquivos acima de 100 MB no seu perfil (verifique se realmente precisa levá-los).</p>

        {largeSlice.length >= SEARCH_FROM && (
          <div className="group-tools">
            <FilterInput value={largeQuery} onChange={setLargeQuery} label="Filtrar arquivos gigantes" color="var(--accent-blue)" />
          </div>
        )}

        <ul className="file-list">
          {visibleLarge.map((f) => (
            <li key={f.path}>
              <div className="item-top-row">
                <strong className="friendly-title">{f.path.split('\\').pop()}</strong>
                <span className="badge badge-blue">{formatSize(f.size)}</span>
              </div>
              <PathLine path={f.path} />
            </li>
          ))}
          {visibleLarge.length === 0 && (
            <li className="list-heading">
              {lq ? `Nenhum arquivo encontrado para "${largeQuery}".` : 'Nenhum arquivo acima de 100 MB encontrado.'}
            </li>
          )}
        </ul>
      </section>
    </div>
    </>
  );
}
