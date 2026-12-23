import assert from 'node:assert/strict';
import { test } from 'node:test';
import { agentSummary, hasAgent, mcpEntries } from './agents.js';

const gems = [
  { gem_id: 'claude_memory', size: 10 }, { gem_id: 'claude_history', size: 500 }, { gem_id: 'antigravity', size: 300 },
  { gem_id: 'ssh', size: 1 },
];

test('separa memória de conversas e ignora os outros itens', () => {
  const { memory, history } = agentSummary(gems, ['antigravity']);
  assert.deepEqual([memory.size, memory.chosen.length], [10, 1]);
  assert.deepEqual([history.size, history.items.length, history.chosen.length], [800, 2, 1]);
  assert.ok(hasAgent(gems, 'claude') && hasAgent(gems, 'antigravity') && !hasAgent([], 'claude'));
});

test('servidores com o mesmo nome em projetos diferentes não se sobrepõem', () => {
  const entries = mcpEntries({ mcp_servers: [
    { name: 'banco', project: null, config: { command: 'a' } }, { name: 'banco', project: 'C:/app', config: { command: 'b' } },
  ] });
  assert.equal(new Set(entries.map((e) => e.key)).size, 2);
  assert.deepEqual(JSON.parse(`{${entries[1].text}}`), { banco: { command: 'b' } });
  assert.match(entries[1].where, /projeto C:\/app/);
});

test('cofre antigo, sem servidores MCP', () => {
  assert.deepEqual(mcpEntries({ wifi_passwords: [] }), []);
});
