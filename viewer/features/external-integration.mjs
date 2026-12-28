// Optional external selection overlay. Transport and authentication are supplied
// by an adapter after their contract has been reviewed.
export function setupExternalIntegration(root, { resolve, getContext, byId = null, onStatus = () => {} } = {}) {
  let epoch = 0, online = typeof resolve === 'function', follow = false, disposed = false;
  const seen = new Set();
  const highlighted = new Set();
  const style = root.ownerDocument.createElement('style');
  style.textContent = '.external-selection-highlight { filter: drop-shadow(0 0 5px #36bfff); outline: 2px solid #36bfff; }';
  root.ownerDocument.head.append(style);
  const clear = () => {
    for (const node of highlighted) node.classList.remove('external-selection-highlight');
    highlighted.clear();
  };
  const status = () => ({ online, follow, epoch });
  const changed = () => { epoch++; };
  const setOnline = value => {
    const next = Boolean(value) && typeof resolve === 'function' && !disposed;
    if (online !== next) changed();
    online = next; onStatus(status());
  };
  const setFollow = value => {
    const next = value === true;
    if (follow !== next) changed();
    follow = next; onStatus(status());
  };
  async function receive(message) {
    if (!online) return { status: 'offline', autoReveal: false };
    const token = message?.correlationToken;
    if (typeof token !== 'string' || !token.trim() || seen.has(token) || message.cause === 'programmatic')
      return { status: 'ignored', autoReveal: false };
    if (message.cause !== 'user') return { status: 'unknown', autoReveal: false };
    seen.add(token);
    if (seen.size > 4096) seen.delete(seen.values().next().value);
    // Each new user selection supersedes any outstanding external response.
    changed();
    const start = epoch, context = { ...getContext() };
    let result;
    try { result = await resolve(message, context, follow); }
    catch {
      if (start === epoch && !disposed) setOnline(false);
      return { status: 'offline', autoReveal: false };
    }
    const current = getContext();
    if (disposed || !online || start !== epoch || context.snapshotId !== current.snapshotId ||
        context.profileId !== current.profileId || context.artifactDigest !== current.artifactDigest)
      return { status: 'stale', autoReveal: false };
    if (result?.status === 'resolved' && result.autoReveal === true && follow && Array.isArray(result.candidates)) {
      clear();
      const ids = new Set(result.candidates.filter(id => typeof id === 'string'));
      const nodes = byId ? [...ids].map(id => byId.get(id)).filter(Boolean) :
        [...root.querySelectorAll('[data-element-id]')].filter(node => ids.has(node.dataset?.elementId));
      for (const node of nodes) {
        if (node) {
          node.classList.add('external-selection-highlight');
          highlighted.add(node);
        }
      }
    }
    onStatus({ ...status(), result });
    return result;
  }
  return { receive, changed, setOnline, setFollow, status,
    dispose() { disposed = true; online = false; epoch++; clear(); seen.clear(); style.remove(); } };
}
