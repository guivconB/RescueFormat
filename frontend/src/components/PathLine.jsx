import { Copy } from 'lucide-react';
import { useToast } from './Toast';

// Caminho completo (aparece no hover/foco) + botão de copiar, que funciona também no toque e no teclado.
export function PathLine({ path, label = 'caminho' }) {
  const notify = useToast();

  const copy = async () => {
    try {
      await navigator.clipboard.writeText(path);
      notify(`${label[0].toUpperCase()}${label.slice(1)} copiado.`, 'success');
    } catch {
      notify('Não foi possível copiar. Selecione o texto e use Ctrl+C.', 'error');
    }
  };

  return (
    <div className="path-row">
      <span className="path-tooltip">{path}</span>
      <button type="button" className="copy-btn" onClick={copy} aria-label={`Copiar ${label}: ${path}`} title={`Copiar ${label}`}>
        <Copy size={14} aria-hidden="true" /> Copiar
      </button>
    </div>
  );
}
