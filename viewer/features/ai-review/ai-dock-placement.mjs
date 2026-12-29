// Keep the user's preferred placement when the available width changes.
export function aiDockPlacement(preferred, availableWidth, minimumWorkspace) {
  return preferred === 'right' && availableWidth >= minimumWorkspace + 240 ? 'right' : 'bottom'
}

// A recommendation must never move an already placed dock.
export function aiDockLayoutState(preferred, availableWidth, minimumWorkspace) {
  const placement = preferred === 'right' ? 'right' : 'bottom'
  return {placement, suggestBottom: placement === 'right' &&
    aiDockPlacement('right', availableWidth, minimumWorkspace) === 'bottom'}
}

export function clampAiDockSize(value, min, max) {
  const size = Number(value)
  if (!Number.isFinite(size)) return min
  return Math.min(max, Math.max(min, Math.round(size)))
}

// Only a right dock in the flex layout occupies workspace width. A bottom
// dock and a maximized overlay must not be counted as additional width.
export function aiDockAvailableWidth(workspaceWidth, panelWidth, inFlowRight) {
  return workspaceWidth + (inFlowRight ? panelWidth : 0)
}

// Receiving an answer never changes the user's open or pinned workspace.
export function aiDockArrivalMode({hidden,current,received,focusInside}) {
  if(hidden||current!==received)return 'pending'
  return focusInside?'defer':'refresh'
}
