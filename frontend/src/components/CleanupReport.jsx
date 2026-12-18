import { CheckCircle, RefreshCw } from 'lucide-react';
import { formatSize } from '../lib/format';
import { itemTitle } from '../lib/cleanup';

const STATUS = { ok: 'Concluído', partial: 'Parcial (arquivos em uso foram pulados)', error: 'Erro' };

// Resultado da limpeza: o que saiu, o que ficou e o espaço antes/depois.
export function CleanupReport({ report, itemsById, onRescan }) {
  const drives = Object.keys(report.free_after || {});
  const pageBefore = (report.pagefile_before || []).reduce((s, p) => s + p.allocated, 0);
  const pageAfter = (report.pagefile_after || []).reduce((s, p) => s + p.allocated, 0);
  const pageGrew = pageAfter - pageBefore;

  return (
    <section className="asset-box report-box" role="status">
      <h2><CheckCircle size={28} aria-hidden="true" /> {formatSize(report.freed) || '0 KB'} liberados</h2>

      <div className="report-drives">
        {drives.map((d) => (
          <p key={d}>
            Disco <strong>{d}</strong>: {formatSize(report.free_before[d])} → <strong>{formatSize(report.free_after[d])}</strong> livres
          </p>
        ))}
      </div>
      {pageGrew > 256 * 1024 ** 2 && (
        <p className="warning-msg">
          O Windows aumentou o arquivo de paginação em {formatSize(pageGrew)} logo depois da limpeza, porque a memória
          estava no limite. Reiniciar o PC costuma devolver esse espaço.
        </p>
      )}

      <ul className="confirm-list">
        {report.items.map((r) => (
          <li key={r.id}>
            <span>{itemTitle(itemsById[r.id] || r)}</span>
            <span className={`confirm-action status-${r.status}`}>{STATUS[r.status]}{r.error ? `: ${r.error}` : ''}</span>
            <span className="confirm-size">{formatSize(r.freed) || '0 KB'}</span>
          </li>
        ))}
      </ul>
      {report.report_file && <p className="item-desc">Relatório salvo em <code className="inline-code">{report.report_file}</code></p>}

      <button type="button" className="btn-primary" onClick={onRescan}>
        <RefreshCw size={20} aria-hidden="true" /> Analisar de novo
      </button>
    </section>
  );
}
