import { useEffect, useRef } from 'react';
import { AlertTriangle, Trash2, X } from 'lucide-react';
import { formatSize } from '../lib/format';
import { itemTitle } from '../lib/cleanup';

const ACTION_TEXT = {
  contents: 'apagar de vez',
  command: 'limpar pela ferramenta',
  trash: 'mandar para a Lixeira',
  empty_recycle_bin: 'esvaziar de vez',
};

// Mostra a simulação e pede confirmação. <dialog> nativo: prende o foco e fecha com Esc.
export function ConfirmDialog({ preview, itemsById, onConfirm, onCancel, isRunning }) {
  const ref = useRef(null);

  useEffect(() => {
    const dialog = ref.current;
    if (dialog && !dialog.open) dialog.showModal();
    return () => dialog && dialog.open && dialog.close();
  }, []);

  const title = (entry) => itemTitle(itemsById[entry.id] || entry);

  return (
    <dialog ref={ref} className="confirm-dialog" onCancel={(e) => { e.preventDefault(); if (!isRunning) onCancel(); }}
      aria-labelledby="confirm-title">
      <div className="dialog-head">
        <h2 id="confirm-title"><Trash2 size={24} aria-hidden="true" /> Confirmar limpeza</h2>
        <button type="button" className="icon-btn" onClick={onCancel} disabled={isRunning} aria-label="Cancelar">
          <X size={20} />
        </button>
      </div>

      <p>Vai liberar cerca de <strong>{formatSize(preview.total)}</strong>:</p>
      <ul className="confirm-list">
        {preview.items.map((entry) => (
          <li key={entry.id}>
            <span>{title(entry)}</span>
            <span className="confirm-action">{ACTION_TEXT[entry.action]}</span>
            <span className="confirm-size">{formatSize(entry.size)}</span>
          </li>
        ))}
      </ul>

      {preview.permanent > 0 && (
        <p className="warning-msg">
          <AlertTriangle size={16} className="icon-inline" aria-hidden="true" />
          {formatSize(preview.permanent)} são apagados de vez (não vão para a Lixeira). São caches que os programas recriam.
        </p>
      )}
      {preview.to_trash > 0 && (
        <p className="item-desc">{formatSize(preview.to_trash)} vão para a Lixeira: dá para recuperar até você esvaziá-la.</p>
      )}
      {preview.blocked.length > 0 && (
        <div className="blocked-box">
          <p><strong>Ficam de fora agora:</strong></p>
          <ul>
            {preview.blocked.map((b) => <li key={b.id}>{title(b)}: {b.reason}</li>)}
          </ul>
        </div>
      )}
      <p className="item-desc">Arquivos em uso são pulados. Um relatório fica salvo em Arquivos_de_Backup_Gerados.</p>

      <div className="dialog-actions">
        <button type="button" className="btn-secondary" onClick={onCancel} disabled={isRunning}>Cancelar</button>
        <button type="button" className="btn-danger" onClick={onConfirm} disabled={isRunning || preview.items.length === 0}
          aria-busy={isRunning}>
          <Trash2 size={20} aria-hidden="true" /> {isRunning ? 'Limpando...' : 'Limpar agora'}
        </button>
      </div>
    </dialog>
  );
}
