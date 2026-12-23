import { friendlyName, isInside } from './format.js';

// O que está marcado na tela agora, no mesmo formato da `selection` que o backend grava no pacote.
export function currentSelection(scanData, state) {
  const kept = (items, key, excluded, nameOf) => (items || [])
    .filter((i) => !excluded.includes(i[key]))
    .map((i) => ({ id: i[key], name: nameOf(i) }));
  return {
    gems: kept(scanData.gems, 'gem_id', state.excludedGems, friendlyName),
    extras: (scanData.uncovered || [])
      .filter((e) => state.includedExtras.includes(e.gem_id))
      .map((e) => ({ id: e.gem_id, name: e.name })),
    packages: kept(scanData.apps && scanData.apps.auto, 'id', state.excludedPackages, (p) => p.name),
    bookmarks: kept(scanData.bookmarks, 'id', state.excludedBookmarks, (b) => `Favoritos: ${b.browser} ${b.profile}`),
  };
}

// Nomes do que está marcado e não entrou no pacote. Desmarcar algo depois não conta: o backup só tem
// coisa a mais. Sem pacote (`saved` nulo) não há o que comparar.
export function missingFromPackage(current, saved) {
  if (!saved) return [];
  return Object.entries(current).flatMap(([kind, items]) => {
    const packed = new Set(saved[kind] || []);
    return items.filter((i) => !packed.has(i.id)).map((i) => i.name);
  });
}

// A pasta vai inteira para o backup com o que está marcado agora? Mesma regra de is_covered (scanner.py). A busca de
// projetos já pula as pastas que a cópia ignora, como node_modules.
export function isCovered(path, scanData, state) {
  const within = (folder) => path.toLowerCase() === folder.toLowerCase() || isInside(path, folder);
  const gems = scanData.gems || [];
  const holds = (item) => item.kind === 'dir' && !item.projects && within(item.path) && !(item.exclude || []).some(within);
  if (gems.some((g) => !state.excludedGems.includes(g.gem_id) && holds(g))) return true;
  // Uma pasta desmarcada em Ouro Puro fica de fora mesmo quando a pasta em volta dela está marcada
  if (gems.some((g) => state.excludedGems.includes(g.gem_id) && within(g.path))) return false;
  return (scanData.uncovered || []).some((e) => state.includedExtras.includes(e.gem_id) && holds(e));
}

// "A, B, C e mais 4"
export function shortList(names, max = 3) {
  const rest = names.length - max;
  return rest > 0 ? `${names.slice(0, max).join(', ')} e mais ${rest}` : names.join(', ');
}
