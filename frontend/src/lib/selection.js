import { friendlyName } from './format.js';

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

// "A, B, C e mais 4"
export function shortList(names, max = 3) {
  const rest = names.length - max;
  return rest > 0 ? `${names.slice(0, max).join(', ')} e mais ${rest}` : names.join(', ');
}
