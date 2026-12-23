import { useEffect, useRef } from 'react';
import { AppWindow, X } from 'lucide-react';
import '../backup.css';

// A mesma pergunta do Realizar_Backup.bat: um programa aberto prende ou muda os próprios arquivos.
export function OpenAppsDialog({ apps, retried, onRetry, onIgnore, onCancel }) {
  const ref = useRef(null);

  useEffect(() => {
    const dialog = ref.current;
    if (dialog && !dialog.open) dialog.showModal();
    return () => dialog && dialog.open && dialog.close();
  }, []);

  return (
    <dialog ref={ref} className="confirm-dialog apps-dialog" onCancel={(e) => { e.preventDefault(); onCancel(); }} aria-labelledby="apps-title">
      <div className="dialog-head">
        <h2 id="apps-title"><AppWindow size={24} aria-hidden="true" /> Feche antes de copiar</h2>
        <button type="button" className="icon-btn" onClick={onCancel} aria-label="Cancelar">
          <X size={20} />
        </button>
      </div>
      <p role="status">
        {retried
          ? 'Ainda há programas abertos, às vezes só no ícone ao lado do relógio:'
          : 'Com estes programas abertos, alguns arquivos deles podem ficar de fora da cópia:'}
      </p>
      <ul className="confirm-list">
        {apps.map((name) => <li key={name}>{name}</li>)}
      </ul>
      <p className="item-desc">
        Se o painel está aberto em um deles, pode fechar mesmo assim: o backup não depende desta página. Depois é só abrir o painel de novo.
      </p>
      <div className="dialog-actions">
        <button type="button" className="btn-secondary" onClick={onIgnore}>Copiar assim mesmo</button>
        <button type="button" className="btn-primary" onClick={onRetry}>Já fechei</button>
      </div>
    </dialog>
  );
}
