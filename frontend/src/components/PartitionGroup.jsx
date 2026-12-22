import { AlertTriangle } from 'lucide-react';
import { formatSize } from '../lib/format';
import { PathLine } from './PathLine';

// Outras partições do disco físico do Windows. Só informa: elas só se perdem se forem apagadas na instalação.
export function PartitionGroup({ items }) {
  return (
    <section className="uncovered-group database" aria-labelledby="uncovered-partition">
      <div className="uncovered-group-head">
        <h3 id="uncovered-partition">
          <AlertTriangle size={18} className="icon-inline" aria-hidden="true" />
          Outras partições do mesmo disco
        </h3>
        <span className="uncovered-count">{items.length} {items.length === 1 ? 'item' : 'itens'}</span>
      </div>
      <p className="uncovered-hint">
        Ficam no mesmo disco físico do Windows, e o app não copia partições. Formatar só a unidade do Windows não mexe nelas, mas
        apagar todas as partições durante a instalação leva estes arquivos junto. Se for fazer isso, copie antes para outro disco.
      </p>
      <ul className="file-list database-list">
        {items.map((item) => (
          <li key={item.gem_id}>
            <div className="check-row uncovered-static">
              <strong className="friendly-title">{item.name}</strong>
              <span className="badge badge-amber">{formatSize(item.size)} em uso</span>
            </div>
            <PathLine path={item.path} />
          </li>
        ))}
      </ul>
    </section>
  );
}
