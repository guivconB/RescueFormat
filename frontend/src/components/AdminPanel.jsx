import { useState } from 'react';
import { ShieldCheck } from 'lucide-react';
import { ADMIN_TASKS } from '../lib/cleanup';
import { formatSize } from '../lib/format';
import { runAdminCleanup } from '../services/api';
import { useToast } from './Toast';

// Tarefas que precisam de administrador: o app abre um script fixo e o Windows pede confirmação.
export function AdminPanel({ adminItems }) {
  const notify = useToast();
  const [tasks, setTasks] = useState(() => new Set(ADMIN_TASKS.filter((t) => t.checked).map((t) => t.id)));
  const [isOpening, setIsOpening] = useState(false);
  const measured = adminItems.reduce((s, i) => s + i.size, 0);

  const toggle = (id) => setTasks((prev) => {
    const next = new Set(prev);
    if (next.has(id)) next.delete(id); else next.add(id);
    return next;
  });

  const launch = async () => {
    setIsOpening(true);
    try {
      const payload = await runAdminCleanup([...tasks]);
      notify(payload.message, 'success');
    } catch (err) {
      notify('Não foi possível abrir a limpeza de administrador: ' + err.message, 'error');
    }
    setIsOpening(false);
  };

  return (
    <section className="asset-box admin-box">
      <h3><ShieldCheck size={20} className="icon-inline" aria-hidden="true" />Limpeza do sistema (administrador)</h3>
      <p>
        Partes do Windows que só o administrador pode limpar ou verificar
        {measured > 0 ? <> (pelo menos <strong>{formatSize(measured)}</strong> visíveis sem permissão)</> : ''}.
        Abre uma janela do PowerShell e o Windows pede a sua confirmação.
      </p>
      <ul className="admin-tasks">
        {ADMIN_TASKS.map((t) => (
          <li key={t.id}>
            <label className="check-row">
              <input type="checkbox" checked={tasks.has(t.id)} onChange={() => toggle(t.id)} />
              <span><strong>{t.label}</strong><span className="item-desc">{t.description}</span></span>
            </label>
          </li>
        ))}
      </ul>
      <button type="button" className="btn-secondary" onClick={launch} disabled={tasks.size === 0 || isOpening} aria-busy={isOpening}>
        <ShieldCheck size={20} aria-hidden="true" /> {isOpening ? 'Abrindo...' : 'Abrir limpeza de administrador'}
      </button>
    </section>
  );
}
