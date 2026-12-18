import { AlertTriangle, BookOpen, FolderOpen, HardDrive } from 'lucide-react';
import { formatSize } from '../lib/format';
import { itemDescription, itemTitle, moveTutorial, RISKS, searchLinks } from '../lib/cleanup';
import { openCleanupItem } from '../services/api';
import { useToast } from './Toast';

// Pastas e jogos grandes no disco do Windows: só passo a passo, nada é movido pelo app.
export function MoveGuides({ items, targets }) {
  const notify = useToast();
  const meta = RISKS.move;
  const maxFree = Math.max(0, ...targets.map((t) => t.free));

  const open = async (item) => {
    try {
      await openCleanupItem(item.id);
    } catch (err) {
      notify('Não foi possível abrir a pasta: ' + err.message, 'error');
    }
  };

  return (
    <section className="section cleanup-group move-group" style={{ '--group-color': meta.color, '--group-glow': meta.glow }}>
      <div className="group-head">
        <h2>{meta.title}</h2>
        <span className="group-total">{formatSize(items.reduce((s, i) => s + i.size, 0))}</span>
      </div>
      <p>{meta.hint}</p>

      {targets.length > 0 && (
        <p className="move-targets">
          <HardDrive size={16} className="icon-inline" aria-hidden="true" />
          Espaço nos outros discos: {targets.map((t) => `${t.id.replace('\\', '')} ${formatSize(t.free)} livres`).join(' · ')}
        </p>
      )}

      <div className="guide-grid">
        {items.map((item) => {
          const title = itemTitle(item);
          const links = searchLinks(item.id.startsWith('steam_game:')
            ? 'como mover jogo para outro disco Steam'
            : `como mover pasta ${title.replace('Pasta ', '')} para outro disco Windows 11`);
          return (
            <article key={item.id} className="guide-card">
              <div className="guide-head">
                <h3>{title}</h3>
                <span className="badge size-badge">{formatSize(item.size)}</span>
              </div>
              <p className="item-desc">{itemDescription(item)}</p>
              {targets.length > 0 && item.size > maxFree && (
                <p className="warning-msg move-warning">
                  <AlertTriangle size={14} className="icon-inline" aria-hidden="true" />
                  Não cabe inteira em nenhum outro disco (o maior tem {formatSize(maxFree)} livres). Mova por partes, subpasta por subpasta.
                </p>
              )}
              <p className="guide-text"><BookOpen size={16} className="icon-inline" aria-hidden="true" />{moveTutorial(item)}</p>
              <div className="guide-actions">
                {!item.id.startsWith('steam_game:') && (
                  <button type="button" className="btn-secondary btn-compact" onClick={() => open(item)}>
                    <FolderOpen size={16} aria-hidden="true" /> Abrir pasta
                  </button>
                )}
                <a className="btn-secondary btn-compact" href={links.google} target="_blank" rel="noreferrer">Buscar no Google</a>
                <a className="btn-secondary btn-compact link-youtube" href={links.youtube} target="_blank" rel="noreferrer">Ver no YouTube</a>
              </div>
            </article>
          );
        })}
      </div>
    </section>
  );
}
