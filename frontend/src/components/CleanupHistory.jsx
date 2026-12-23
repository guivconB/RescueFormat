import { ChevronDown, History } from 'lucide-react';
import { formatMoment } from '../lib/backup';
import { itemTitle } from '../lib/cleanup';
import { formatSize } from '../lib/format';

// Limpezas já feitas neste PC, lidas dos relatórios que o app grava em Arquivos_de_Backup_Gerados
export function CleanupHistory({ history }) {
  const { count, freed, runs } = history;
  return (
    <section className="cleanup-history" aria-labelledby="history-title">
      <div className="history-head">
        <h2 id="history-title"><History size={22} aria-hidden="true" /> Limpezas anteriores</h2>
        <p>
          <strong>{formatSize(freed)}</strong> {count === 1 ? 'liberados em 1 limpeza' : `liberados em ${count} limpezas`}
        </p>
      </div>
      <ul>
        {runs.map((run) => (
          <li key={run.started_at}>
            <details>
              <summary>
                <ChevronDown size={16} aria-hidden="true" />
                <span>{formatMoment(run.started_at)}</span>
                <span className="history-count">{run.items.length} {run.items.length === 1 ? 'item' : 'itens'}</span>
                <strong>{formatSize(run.freed)}</strong>
              </summary>
              <ul>
                {run.items.map((item) => (
                  <li key={item.id}>
                    <span>{itemTitle(item)}</span>
                    <span>{item.status === 'error' ? 'erro' : formatSize(item.freed)}</span>
                  </li>
                ))}
              </ul>
            </details>
          </li>
        ))}
      </ul>
      {count > runs.length && <p className="item-desc">Mostrando as {runs.length} mais recentes.</p>}
    </section>
  );
}
