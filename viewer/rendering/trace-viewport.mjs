// A pane can extend beyond the browser viewport, especially in stacked or
// narrow layouts. Intersect it before querying source rows or text ranges.
export function clipTraceViewport(bounds, viewport) {
  const left=Math.max(bounds.left,viewport.left)
  const right=Math.max(left,Math.min(bounds.right,viewport.right))
  const top=Math.max(bounds.top,viewport.top)
  const bottom=Math.max(top,Math.min(bounds.bottom,viewport.bottom))
  return {left,right,top,bottom,width:right-left,height:bottom-top}
}
