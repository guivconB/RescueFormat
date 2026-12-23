import { Bot, Copy } from 'lucide-react';
import '../projects.css';
import { agentSummary, hasAgent, MEMORY_PROMPT } from '../lib/agents';
import { formatSize } from '../lib/format';
import { useToast } from './Toast';

function Level({ title, part, children }) {
  if (part.items.length === 0) return null;
  const all = part.chosen.length === part.items.length;
  return (
    <li>
      <div className="check-row uncovered-static">
        <strong className="friendly-title">{title}</strong>
        <span className="badge badge-blue">{formatSize(part.size)}</span>
        <span className={`badge ${all ? 'badge-emerald' : 'badge-amber'}`}>
          {all ? 'no backup' : `${part.chosen.length} de ${part.items.length} no backup`}
        </span>
      </div>
      <p className="database-guide">{children}</p>
    </li>
  );
}

// Agentes de IA que a pessoa já usa. O app não tem IA própria: só explica o que vai no backup.
export function AgentsPanel({ gems, excludedGems, agents, isCovered }) {
  const notify = useToast();
  const { memory, history } = agentSummary(gems, excludedGems);
  const { mcp = [], obsidian = [] } = agents || {};
  if (memory.items.length + history.items.length + obsidian.length === 0) return null;
  const hasClaude = hasAgent(gems, 'claude');
  const hasAntigravity = hasAgent(gems, 'antigravity');

  const copyPrompt = async () => {
    try {
      await navigator.clipboard.writeText(MEMORY_PROMPT);
      notify('Pedido copiado. Cole no seu agente, dentro de cada projeto importante.', 'success');
    } catch {
      notify('Não foi possível copiar o pedido.', 'error');
    }
  };

  return (
    <section className="section web agents-panel" aria-labelledby="agents-title">
      <div className="group-head">
        <h2 id="agents-title"><Bot size={22} aria-hidden="true" /> Agentes de IA</h2>
      </div>
      <p>
        Para o agente continuar de onde parou, basta a memória. As conversas servem para consulta. Marque ou desmarque cada
        item na lista Ouro Puro.
      </p>

      <ul className="file-list repo-list">
        <Level title="Memória e configurações" part={memory}>
          O que os agentes sabem de você e dos projetos, com instruções e skills. A pasta <code>Memoria_dos_Agentes</code> do
          backup traz uma versão em texto, que também abre no Obsidian.
        </Level>
        <Level title="Conversas" part={history}>
          Histórico completo. Pode ser grande, e vai sem criptografia.
        </Level>
        {mcp.map((m) => (
          <li key={m.agent}>
            <div className="check-row uncovered-static">
              <strong className="friendly-title">Servidores MCP: {m.agent}</strong>
              <span className={`badge ${excludedGems.includes(m.gem_id) ? 'badge-amber' : 'badge-blue'}`}>
                {excludedGems.includes(m.gem_id) ? 'fora do backup' : 'só no cofre'}
              </span>
            </div>
            <p className="database-guide">
              {m.names.join(', ')}. Podem conter chaves, então só são salvos se você criar a senha do backup.
            </p>
          </li>
        ))}
        {obsidian.map((vault) => (
          <li key={vault.path}>
            <div className="check-row uncovered-static">
              <strong className="friendly-title">Obsidian: {vault.name}</strong>
              <span className={`badge ${isCovered(vault) ? 'badge-emerald' : 'badge-red'}`}>
                {isCovered(vault) ? 'no backup' : 'fora do backup'}
              </span>
            </div>
            <p className="database-guide">
              {isCovered(vault) ? 'O cofre de anotações vai junto.' : 'Marque a pasta do cofre no backup para não perder as anotações.'}
            </p>
          </li>
        ))}
      </ul>

      <section className="uncovered-group" aria-labelledby="agents-tips">
        <h3 id="agents-tips">Antes de formatar</h3>
        <ul className="agent-tips">
          <li>Peça ao agente para passar a memória a limpo. O app não resume conversas, porque não usa IA.</li>
          <li>Se puder, use o mesmo nome de usuário no Windows novo: os agentes guardam caminhos completos.</li>
          {hasAntigravity && <li>Feche o Antigravity antes de rodar o backup, para a cópia das conversas sair inteira.</li>}
          {hasClaude && (
            <li>
              O Claude Code apaga conversas com mais de 30 dias. Para manter o histórico, aumente <code>cleanupPeriodDays</code> no{' '}
              <code>settings.json</code> antes de abri-lo no Windows novo.
            </li>
          )}
          <li>O login não é copiado. Você entra na conta de novo.</li>
        </ul>
        <button type="button" className="btn-secondary btn-compact" onClick={copyPrompt}>
          <Copy size={16} aria-hidden="true" /> Copiar pedido para o agente
        </button>
      </section>
    </section>
  );
}
