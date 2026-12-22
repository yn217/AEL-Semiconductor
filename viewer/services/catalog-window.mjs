// Fixed-height rows keep the scroll position independent of page boundaries.
export const CATALOG_ROW_HEIGHT=88
export const CATALOG_PAGE_SIZE=50
export function catalogWindow(scrollTop,viewportHeight,total,headerHeight=0){
  const height=CATALOG_ROW_HEIGHT, overscan=4
  const first=Math.max(0,Math.floor(Math.max(0,scrollTop-headerHeight)/height)-overscan)
  const end=Math.min(total,Math.ceil((Math.max(0,scrollTop-headerHeight)+viewportHeight)/height)+overscan)
  const start=Math.min(first,end)
  return {start,end,top:start*height,bottom:(total-end)*height}
}
