/** Collapse repeated layout invalidations into one paint per animation frame. */
export function coalesceFrame(draw, requestFrame = requestAnimationFrame) {
  let pending = false
  return () => {
    if (pending) return
    pending = true
    requestFrame(() => {
      pending = false
      draw()
    })
  }
}
