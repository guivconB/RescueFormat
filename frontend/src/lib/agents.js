// Agentes de IA (backend/agents.py): o que a tela explica sobre memória, conversas e servidores MCP.

const MEMORY_GEMS = ['claude_code', 'claude_memory', 'antigravity_config', 'antigravity_rules', 'agents_rules', 'agent_skills'];
const HISTORY_GEMS = ['claude_history', 'antigravity', 'antigravity_ide', 'antigravity_cli'];

// Itens dos agentes na varredura, separados em memória e conversas. `chosen` são os marcados.
export function agentSummary(gems, excludedGems) {
  const part = (ids) => {
    const items = gems.filter((g) => ids.includes(g.gem_id));
    const chosen = items.filter((g) => !excludedGems.includes(g.gem_id));
    return { items, chosen, size: items.reduce((sum, g) => sum + (g.size || 0), 0) };
  };
  return { memory: part(MEMORY_GEMS), history: part(HISTORY_GEMS) };
}

export const hasAgent = (gems, name) => gems.some((g) => g.gem_id.startsWith(name));

// Pedido para a pessoa colar no agente dela. O app não usa IA, então não resume nada sozinho.
export const MEMORY_PROMPT = `Vou formatar este PC. Antes disso, revise sua memória sobre mim e sobre os meus projetos:

1. Registre na memória as decisões, preferências e pendências das nossas conversas que ainda não estão lá.
2. Corrija o que estiver desatualizado e junte o que estiver repetido.
3. Para cada projeto, anote em que ponto ele parou e qual é o próximo passo.
4. Não grave senhas, tokens nem chaves.

No fim, liste os arquivos de memória que você alterou.
`;

// Servidores MCP do cofre já aberto, um por linha: o mesmo nome pode existir em projetos diferentes
export function mcpEntries(secrets) {
  const files = (secrets.mcp_files || []).map((f) => ({
    key: f.relative,
    title: `Antigravity: ${f.servers.join(', ')}`,
    where: `%USERPROFILE%\\${f.relative}`,
    text: f.content,
  }));
  const servers = (secrets.mcp_servers || []).map((s) => ({
    key: `${s.project || ''}/${s.name}`,
    title: `Claude Code: ${s.name}`,
    where: s.project ? `"mcpServers" do projeto ${s.project}, em %USERPROFILE%\\.claude.json` : '"mcpServers", em %USERPROFILE%\\.claude.json',
    text: `${JSON.stringify(s.name)}: ${JSON.stringify(s.config, null, 2)}`,
  }));
  return [...files, ...servers];
}
