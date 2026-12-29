// Attribute the window request used by a selection without charging prefetch to its latency.
export function windowTiming(entries, id, start, end, previouslySelected) {
  const matches = entries.filter(e => {
    const path = new URL(e.name, 'http://localhost').pathname
    return path.endsWith('/window/' + encodeURIComponent(id)) && e.responseEnd > 0 && e.responseEnd <= end
  }).sort((a, b) => b.responseEnd - a.responseEnd)
  const entry = matches[0]
  if (!entry) return {origin: 'missing', coreMs: null}
  const timing = (entry.serverTiming || []).find(t => t.name === 'window-core')
  const origin = entry.startTime >= start ? 'selection-request'
    : previouslySelected ? 'previous-selection' : 'prefetch'
  return {origin, coreMs: timing && timing.description !== 'wire-cache-hit' ? timing.duration : null}
}
