import { useState } from 'react';
import { ChevronDown, FolderSearch, Search } from 'lucide-react';
import '../uncovered.css';
import { formatSize, friendlyName, UNCOVERED_GROUPS } from '../lib/format';
import { DatabaseGroup } from './DatabaseGroup';
import { PartitionGroup } from './PartitionGroup';
import { PathLine } from './PathLine';

const SEARCH_FROM = 8;

const sizeOf = (items) => items.reduce((sum, i) => sum + (i.size || 0), 0);

// Tamanho 0 pode ser pasta sem permissão de leitura: não afirmar que está vazia
const sizeText = (item) => (item.size > 0 ? formatSize(item.size) : 'vazia ou sem acesso');

function UncoveredGroup({ group, items, included, onSetIncluded }) {
  const [query, setQuery] = useState('');
  const [open, setOpen] = useState(false);
  const selectable = group.key !== 'rebuildable';
  const q = query.trim().toLowerCase();
  const visible = q ? items.filter((i) => i.path.toLowerCase().includes(q)) : items;
  const ids = items.map((i) => i.gem_id);
  const chosen = items.filter((i) => included.includes(i.gem_id));
  const allSelected = chosen.length === items.length;
  const headingId = `uncovered-${group.key}`;
  const bodyId = `${headingId}-lista`;
  const showBody = selectable || open;

  return (
    <section className={`uncovered-group ${group.key}`} aria-labelledby={headingId}>
      <div className="uncovered-group-head">
        <h3 id={headingId}>{group.title}</h3>
        <span className="uncovered-count">
          {selectable ? `${chosen.length} de ${items.length} no backup` : `${items.length} ${items.length === 1 ? 'item' : 'itens'}`}
          {' · '}{formatSize(sizeOf(items))}
        </span>
      </div>
      <p className="uncovered-hint">{group.hint}</p>

      {!selectable && (
        <button
          type="button"
          className="link-btn uncovered-toggle"
          aria-expanded={open}
          aria-controls={bodyId}
          onClick={() => setOpen((v) => !v)}
        >
          <ChevronDown size={16} aria-hidden="true" /> {open ? 'Ocultar lista' : 'Mostrar lista'}
        </button>
      )}

      <div id={bodyId} hidden={!showBody}>
        {selectable && items.length > 1 && (
          <div className="group-tools">
            <label className="check-row select-all">
              <input type="checkbox" checked={allSelected} onChange={() => onSetIncluded(ids, !allSelected)} />
              Marcar todos
            </label>
            {items.length >= SEARCH_FROM && (
              <label className="search-box">
                <Search size={15} aria-hidden="true" />
                <input
                  type="search"
                  placeholder="Filtrar..."
                  aria-label={`Filtrar ${group.title}`}
                  value={query}
                  onChange={(e) => setQuery(e.target.value)}
                />
              </label>
            )}
          </div>
        )}
        <ul className="file-list uncovered-list">
          {visible.map((item) => {
            const checked = included.includes(item.gem_id);
            const title = (
              <>
                <strong className="friendly-title">{item.name}</strong>
                {item.kind === 'file' && <span className="badge badge-muted">arquivo</span>}
                <span className="badge badge-blue">{sizeText(item)}</span>
              </>
            );
            return (
              <li key={item.gem_id} className={checked || !selectable ? '' : 'uncovered-off'}>
                {selectable ? (
                  <label className="check-row">
                    <input type="checkbox" checked={checked} onChange={() => onSetIncluded([item.gem_id], !checked)} />
                    {title}
                  </label>
                ) : <div className="check-row uncovered-static">{title}</div>}
                <PathLine path={item.path} />
              </li>
            );
          })}
          {visible.length === 0 && <li className="list-heading">Nada encontrado para "{query}".</li>}
        </ul>
      </div>
    </section>
  );
}

// Tudo o que existe no perfil e na raiz do disco e que o backup não levaria sozinho.
export function UncoveredPanel({ items, included, onSetIncluded, unselectedGems }) {
  const groups = UNCOVERED_GROUPS
    .map((group) => ({ group, items: items.filter((i) => i.group === group.key) }))
    .filter((g) => g.items.length > 0);
  const databases = items.filter((i) => i.group === 'database');
  const partitions = items.filter((i) => i.group === 'partition');
  const chosenSize = sizeOf(items.filter((i) => included.includes(i.gem_id)));

  return (
    <section id="uncovered-panel" className="section web uncovered-panel" tabIndex={-1} aria-labelledby="uncovered-title">
      <div className="group-head">
        <h2 id="uncovered-title"><FolderSearch size={22} aria-hidden="true" /> O que ficou de fora</h2>
        <span className="group-total" style={{ '--group-color': 'var(--accent-blue)' }}>
          {chosenSize > 0 ? `+${formatSize(chosenSize)}` : 'nada incluído'}
        </span>
      </div>
      <p>
        O backup não leva estes itens sozinho. Marque o que quiser salvar; o que ficar desmarcado se perde na formatação.
      </p>

      {databases.length > 0 && <DatabaseGroup items={databases} />}
      {partitions.length > 0 && <PartitionGroup items={partitions} />}
      {groups.length === 0 && <p className="uncovered-hint">Nada fora do backup no seu perfil nem na raiz do disco.</p>}
      {groups.map((g) => (
        <UncoveredGroup key={g.group.key} {...g} included={included} onSetIncluded={onSetIncluded} />
      ))}

      {unselectedGems.length > 0 && (
        <section className="uncovered-group" aria-labelledby="uncovered-unselected">
          <div className="uncovered-group-head">
            <h3 id="uncovered-unselected">Desmarcados em Ouro Puro</h3>
            <span className="uncovered-count">
              {unselectedGems.length} {unselectedGems.length === 1 ? 'item' : 'itens'} · {formatSize(sizeOf(unselectedGems))}
            </span>
          </div>
          <p className="uncovered-hint">Para salvar algum, marque-o na lista Ouro Puro, acima.</p>
          <ul className="uncovered-names">
            {unselectedGems.map((g) => (
              <li key={g.gem_id}>
                <strong>{friendlyName(g)}</strong> ({formatSize(g.size)})
                {g.inside && ` — fica de fora mesmo com "${g.inside.name}" marcada`}
              </li>
            ))}
          </ul>
        </section>
      )}

      <p className="uncovered-foot">
        <strong>Não listamos tudo:</strong> da pasta <code className="inline-code">AppData</code>, só os programas reconhecidos são
        salvos. Em <code className="inline-code">ProgramData</code> e <code className="inline-code">Program Files</code>, o app só procura
        bancos de dados conhecidos. Outras contas deste Windows e a pasta <code className="inline-code">Windows.old</code> não são verificadas. Dentro das pastas copiadas, caches,{' '}
        <code className="inline-code">node_modules</code> e ambientes virtuais do Python ficam de fora.
      </p>
    </section>
  );
}
