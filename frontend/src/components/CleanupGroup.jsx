import { useState } from 'react';
import { Search } from 'lucide-react';
import { formatSize } from '../lib/format';
import { isRunnable, itemDescription, itemTitle, RISKS } from '../lib/cleanup';
import { PathLine } from './PathLine';

const SEARCH_FROM = 8; // listas maiores ganham campo de busca

function blockedText(item) {
  if (item.running) return `Feche o ${item.close_first.replace(/\.exe$/i, '')} para limpar`;
  if (item.available === false) return 'Ferramenta não instalada';
  return null;
}

// Uma lista de itens de mesmo risco, com caixa de seleção, tamanho e caminho.
export function CleanupGroup({ risk, items, selected, onToggle, onToggleAll }) {
  const [query, setQuery] = useState('');
  const meta = RISKS[risk];
  const q = query.trim().toLowerCase();
  const visible = q ? items.filter((i) => itemTitle(i).toLowerCase().includes(q)) : items;
  const runnable = items.filter(isRunnable);
  const allSelected = runnable.length > 0 && runnable.every((i) => selected.has(i.id));
  const total = items.reduce((sum, i) => sum + i.size, 0);

  return (
    <section className="section cleanup-group" style={{ '--group-color': meta.color, '--group-glow': meta.glow }}>
      <div className="group-head">
        <h2>{meta.title}</h2>
        <span className="group-total">{formatSize(total)}</span>
      </div>
      <p>{meta.hint}</p>

      <div className="group-tools">
        {runnable.length > 1 && (
          <label className="check-row select-all">
            <input type="checkbox" checked={allSelected} onChange={() => onToggleAll(runnable, !allSelected)} />
            Marcar todos
          </label>
        )}
        {items.length >= SEARCH_FROM && (
          <label className="search-box">
            <Search size={16} aria-hidden="true" />
            <input type="search" placeholder="Filtrar" aria-label={`Filtrar ${meta.title}`} value={query}
              onChange={(e) => setQuery(e.target.value)} />
          </label>
        )}
      </div>

      <ul className="file-list cleanup-list">
        {visible.map((item) => {
          const blocked = blockedText(item);
          const checked = selected.has(item.id);
          return (
            <li key={item.id} className={`selectable ${checked ? '' : 'unchecked'}`}>
              <label className="check-row">
                <input type="checkbox" checked={checked} disabled={Boolean(blocked)} onChange={() => onToggle(item.id)} />
                <strong className="friendly-title">{itemTitle(item)}</strong>
                <span className="badge size-badge">{formatSize(item.size)}</span>
              </label>
              <p className="item-desc">{itemDescription(item)}</p>
              {blocked && <p className="warning-msg item-blocked">{blocked}</p>}
              {item.paths.length > 0 && <PathLine path={item.paths.join('\n')} />}
            </li>
          );
        })}
        {visible.length === 0 && <li className="list-heading">Nada encontrado para "{query}".</li>}
      </ul>
    </section>
  );
}
