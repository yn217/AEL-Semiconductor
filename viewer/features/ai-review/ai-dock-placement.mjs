// Keep the user's preferred placement when the available width changes.
export function aiDockPlacement(preferred, availableWidth, minimumWorkspace) {
  return preferred === 'right' && availableWidth >= minimumWorkspace + 240 ? 'right' : 'bottom'
}

// Only a right dock in the flex layout occupies workspace width. A bottom
// dock and a maximized overlay must not be counted as additional width.
export function aiDockAvailableWidth(workspaceWidth, panelWidth, inFlowRight) {
  return workspaceWidth + (inFlowRight ? panelWidth : 0)
}
