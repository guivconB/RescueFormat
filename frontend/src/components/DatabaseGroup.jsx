import { AlertTriangle } from 'lucide-react';
import { DATABASE_EXPORT, formatSize } from '../lib/format';
import { PathLine } from './PathLine';

// A pasta do MySQL, por exemplo, só abre como administrador: não dá para medir
const sizeText = (item) => (item.size > 0 ? formatSize(item.size) : 'tamanho protegido');

// Bancos de dados achados no disco do Windows. Só informa: o app não copia arquivos de banco.
export function DatabaseGroup({ items }) {
  return (
    <section className="uncovered-group database" aria-labelledby="uncovered-database">
      <div className="uncovered-group-head">
        <h3 id="uncovered-database">
          <AlertTriangle size={18} className="icon-inline" aria-hidden="true" />
          Bancos de dados: exporte antes de formatar
        </h3>
        <span className="uncovered-count">{items.length} {items.length === 1 ? 'item' : 'itens'}</span>
      </div>
      <p className="uncovered-hint">
        O app não copia bancos de dados, porque copiar os arquivos com o banco ligado pode corromper a cópia. Exporte os que você
        usa para uma pasta marcada no backup, como Documentos, antes de rodar o <code className="inline-code">Realizar_Backup.bat</code>.
      </p>
      <ul className="file-list database-list">
        {items.map((item) => {
          const guide = DATABASE_EXPORT[item.engine];
          return (
            <li key={item.gem_id}>
              <div className="check-row uncovered-static">
                <strong className="friendly-title">{item.name}</strong>
                <span className="badge badge-amber">{sizeText(item)}</span>
              </div>
              <PathLine path={item.path} />
              {item.in_use === false ? (
                <p className="database-guide">
                  Nenhum serviço do Windows usa esta pasta. Ela pode ser de uma versão que você já removeu, e a exportação de outra
                  versão não inclui estes dados. Confira se ainda precisa deles.
                </p>
              ) : guide && (
                <>
                  <p className="database-guide">{guide.text}</p>
                  {guide.command && <PathLine path={guide.command} label="comando" />}
                </>
              )}
            </li>
          );
        })}
      </ul>
    </section>
  );
}
