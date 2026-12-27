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

// Row navigation uses the full result count, including rows not yet mounted.
export function catalogRowDestination(index,key,total,pageRows=1){
  if(!Number.isInteger(index)||index<0||index>=total)return null
  const page=Number.isFinite(pageRows)?Math.max(1,Math.floor(pageRows)):1
  const offsets={ArrowUp:-1,ArrowDown:1,PageUp:-page,PageDown:page}
  if(key==='Home')return 0
  if(key==='End')return total-1
  return Object.hasOwn(offsets,key)?Math.max(0,Math.min(total-1,index+offsets[key])):null
}

// An ID remains authoritative when the result order changes.
export function catalogFocusTarget(rows,id){
  return id==null?null:rows.find(row=>row.id===id)||null
}
