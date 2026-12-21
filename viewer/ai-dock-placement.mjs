// Keep the user's preferred placement when the available width changes.
export function aiDockPlacement(preferred, availableWidth, minimumWorkspace) {
  return preferred === 'right' && availableWidth >= minimumWorkspace + 240 ? 'right' : 'bottom'
}
