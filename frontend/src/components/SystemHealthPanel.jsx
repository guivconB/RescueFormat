import { Activity, AlertTriangle, BookOpen, Cpu, Power, Rocket, Server } from 'lucide-react';
import { EVENTS, HELP, searchLinks } from '../lib/cleanup';
import { formatSize } from '../lib/format';

function Help({ text, query }) {
  const links = searchLinks(query);
  return (
    <div className="health-help">
      <p><BookOpen size={16} className="icon-inline" aria-hidden="true" />{text}</p>
      <div className="guide-actions">
        <a className="btn-secondary btn-compact" href={links.google} target="_blank" rel="noreferrer">Buscar no Google</a>
        <a className="btn-secondary btn-compact link-youtube" href={links.youtube} target="_blank" rel="noreferrer">Ver no YouTube</a>
      </div>
    </div>
  );
}

// Diagnóstico do que deixa o Windows lento. Só mostra e ensina: o app não muda configurações.
export function SystemHealthPanel({ health }) {
  const startupOn = health.startup.filter((e) => e.enabled && e.status === 'ok');
  const broken = health.startup.filter((e) => e.status !== 'ok');
  const manual = health.services.filter((s) => s.suggest_manual);
  const memory = health.memory;
  const pagefile = health.pagefile || [];
  const commitPct = memory ? Math.round((100 * memory.commit_used) / memory.commit_limit) : null;

  return (
    <section className="health-panel">
      <h2 className="panel-title"><Activity size={26} aria-hidden="true" /> O que pode estar deixando o PC lento</h2>

      <div className="health-grid">
        {memory && (
          <article className="asset-box health-card">
            <h3><Cpu size={20} className="icon-inline" aria-hidden="true" />Memória</h3>
            <p>
              RAM em uso: <strong>{memory.load_pct}%</strong> de {formatSize(memory.total)}.
              {memory.load_pct >= 85 && <span className="warning-msg inline-warning"> Quase cheia: veja abaixo o que inicia com o Windows.</span>}
            </p>
            <p>
              Memória comprometida: <strong>{formatSize(memory.commit_used)}</strong> de {formatSize(memory.commit_limit)}
              {commitPct >= 80 && <span className="warning-msg inline-warning"> (alta: feche programas pesados)</span>}
            </p>
            {pagefile.map((p) => (
              <p key={p.path} className="item-desc">
                Arquivo de paginação ({p.path}): {formatSize(p.allocated)} reservados no disco. Quando o disco enche,
                ele não consegue crescer. Quando há espaço de novo, o Windows pode aumentá-lo na hora e "comer" parte do
                que foi liberado. Reiniciar o PC devolve esse espaço.
              </p>
            ))}
          </article>
        )}

        <article className="asset-box health-card">
          <h3><Rocket size={20} className="icon-inline" aria-hidden="true" />Iniciam com o Windows ({startupOn.length})</h3>
          <ul className="health-list">
            {startupOn.map((e) => <li key={`${e.scope}-${e.name}`}>{e.name}</li>)}
          </ul>
          {broken.length > 0 && (
            <>
              <p className="warning-msg">Entradas quebradas ({broken.length}): o programa não existe mais.</p>
              <ul className="health-list muted">
                {broken.map((e) => <li key={`${e.scope}-${e.name}`}>{e.name} {e.status === 'empty' ? '(vazia)' : ''}</li>)}
              </ul>
            </>
          )}
          <Help text={HELP.startup} query="como desativar programas que iniciam com o Windows 11" />
        </article>

        <article className="asset-box health-card">
          <h3><Server size={20} className="icon-inline" aria-hidden="true" />Serviços sempre ligados</h3>
          {manual.length > 0 ? (
            <>
              <p>Podem ficar em <strong>Manual</strong> (ligam só quando você usar):</p>
              <ul className="health-list">{manual.map((s) => <li key={s.name}>{s.display_name}</li>)}</ul>
            </>
          ) : <p>Nenhum serviço de banco de dados ou acesso remoto ligado o tempo todo.</p>}
          <p className="item-desc">Outros {health.services.length - manual.length} serviços de terceiros estão em execução automática.</p>
          <Help text={HELP.services} query="como mudar serviço para inicialização manual Windows" />
        </article>

        {health.fast_startup && (
          <article className="asset-box health-card">
            <h3><Power size={20} className="icon-inline" aria-hidden="true" />Inicialização Rápida ligada</h3>
            <p>
              Ela não desliga o Windows de verdade. Se aparecerem erros de BitLocker, de Inicialização Rápida ou
              desligamentos estranhos abaixo, desativá-la costuma resolver.
            </p>
            <Help text={HELP.fastStartup} query="como desativar inicialização rápida Windows 11" />
          </article>
        )}
      </div>

      {health.events.length > 0 && (
        <article className="asset-box events-box">
          <h3><AlertTriangle size={20} className="icon-inline" aria-hidden="true" />Erros nos últimos 14 dias</h3>
          <ul className="event-list">
            {health.events.map((e) => {
              const known = EVENTS[e.known];
              return (
                <li key={`${e.provider}-${e.id}`}>
                  <div className="event-head">
                    <strong>{known ? known[0] : `${e.provider} (${e.id})`}</strong>
                    <span className="badge size-badge">{e.count} {e.count === 1 ? 'vez' : 'vezes'}</span>
                  </div>
                  <p className="item-desc">{known ? known[1] : e.message}</p>
                  {!known && (
                    <a className="badge" href={searchLinks(`${e.provider} evento ${e.id}`).google} target="_blank" rel="noreferrer">Pesquisar este erro</a>
                  )}
                </li>
              );
            })}
          </ul>
        </article>
      )}
    </section>
  );
}
