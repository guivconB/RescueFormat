import { AlertTriangle, Bookmark, FileText } from 'lucide-react';
import '../bookmarks.css';

const countText = (n) => `${n.toLocaleString('pt-BR')} ${n === 1 ? 'favorito' : 'favoritos'}`;

// Só navegador, perfil e contagem: títulos e links não chegam à interface.
export function BookmarksPanel({ bookmarks, excluded, onToggle }) {
  const total = bookmarks.reduce((sum, b) => (excluded.includes(b.id) ? sum : sum + b.count), 0);

  return (
    <section className="asset-box bookmarks-box" aria-labelledby="bookmarks-title">
      <div className="bookmarks-head">
        <h3 id="bookmarks-title">
          <Bookmark size={20} className="icon-inline" aria-hidden="true" />
          Favoritos do Chrome e do Edge
        </h3>
        {bookmarks.length > 0 && <span className="bookmarks-count">{countText(total)}</span>}
      </div>

      {bookmarks.length === 0 ? (
        <p>Nenhum favorito encontrado no Chrome ou no Edge deste usuário.</p>
      ) : (
        <>
          <p>
            Cada perfil marcado vira um arquivo na pasta <code className="inline-code">Favoritos</code> do backup,
            que você importa em qualquer navegador.
          </p>
          <ul className="bookmarks-list">
            {bookmarks.map((b) => (
              <li key={b.id}>
                <label className="bookmarks-row">
                  <input type="checkbox" checked={!excluded.includes(b.id)} onChange={() => onToggle(b.id)} />
                  <span className="bookmarks-name"><strong>{b.browser}</strong> {b.profile}</span>
                  <span className="bookmarks-count">{countText(b.count)}</span>
                </label>
                {b.partial && (
                  <p className="bookmarks-warning">
                    <AlertTriangle size={15} className="icon-inline" aria-hidden="true" />
                    Parte dos favoritos deste perfil não pôde ser lida. Feche o navegador e refaça a varredura.
                  </p>
                )}
              </li>
            ))}
          </ul>
        </>
      )}
    </section>
  );
}

// Modo Pós-Formatação: onde estão os arquivos e como importar.
export function BookmarksRestore({ bookmarks }) {
  if (bookmarks.length === 0) return null;
  const total = bookmarks.reduce((sum, b) => sum + b.count, 0);

  return (
    <section className="section web bookmarks-restore">
      <div className="group-head">
        <h2><Bookmark size={22} color="var(--accent-blue)" aria-hidden="true" /> Favoritos do navegador</h2>
        <span className="group-total" style={{ '--group-color': 'var(--accent-blue)' }}>{countText(total)}</span>
      </div>
      <p>
        Se você entrar na conta do navegador e os favoritos voltarem sozinhos, não precisa importar: eles ficariam
        repetidos. Senão, faça assim:
      </p>
      <ol className="bookmarks-steps">
        <li>No Chrome ou no Edge, aperte <kbd>Ctrl + Shift + O</kbd> para abrir o gerenciador de favoritos.</li>
        <li>
          No menu de três pontos dessa página, escolha <strong>Importar favoritos</strong>. No Edge, se ele perguntar a
          origem, escolha arquivo HTML de favoritos.
        </li>
        <li>Selecione o arquivo do seu perfil, que está na pasta <code className="inline-code">Favoritos</code> do backup.</li>
      </ol>
      <ul className="bookmarks-list">
        {bookmarks.map((b) => (
          <li key={b.id} className="bookmarks-row">
            <FileText size={18} aria-hidden="true" />
            <span className="bookmarks-name">
              <strong>{b.browser}</strong> {b.profile}
              <span className="bookmarks-file">
                {b.file ? `Favoritos\\${b.file}` : 'O arquivo é criado quando você gerar o pacote de backup.'}
              </span>
            </span>
            <span className="bookmarks-count">{countText(b.count)}</span>
          </li>
        ))}
      </ul>
    </section>
  );
}
