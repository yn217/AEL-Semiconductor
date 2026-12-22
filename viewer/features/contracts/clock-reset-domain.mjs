// Presentation helpers for the Core domain matrix (docs/40 §8.4). No judgement here: relation and findings come from the Core.
export function matrixRows(matrix) {
  const cells = Array.isArray(matrix?.cells) ? matrix.cells : [];
  return cells.map((c) => ({ key: `${c.source}->${c.dest}`, source: c.source, dest: c.dest, relation: c.relation || 'unknown', crossingIds: c.crossingIds || [], codes: c.findingCodes || [] }));
}

export function crossingsOfCell(matrix, key) {
  const [source, dest] = String(key).split('->');
  return (matrix?.crossings || []).filter((c) => c.sourceClock === source && c.destClock === dest);
}

// Targets in the order circuit, SDC, source, evidence; an undeclared link stays unlinked (null).
export function linkTargets(crossing) {
  const links = crossing?.links || {};
  return ['circuit', 'sdc', 'source', 'evidence'].map((kind) => ({ kind, ref: typeof links[kind] === 'string' && links[kind] ? links[kind] : null }));
}

// Cycles of different domains are never merged into one position.
export function sameCycleScope(a, b) {
  return !!(a?.clock && b?.clock && a.clock === b.clock);
}
