// Build once per rendered timeline. Arrow navigation then searches rows and columns.
function lowerBound(items,value,read){
  let lo=0,hi=items.length
  while(lo<hi){const mid=(lo+hi)>>>1;if(read(items[mid])<value)lo=mid+1;else hi=mid}
  return lo
}

export function timingNavigation(points){
  const byElement=new Map(),groups=new Map()
  for(const point of points){
    if(!Number.isFinite(point.row)||!Number.isFinite(point.col))continue
    byElement.set(point.el,point)
    if(!groups.has(point.row))groups.set(point.row,[])
    groups.get(point.row).push(point)
  }
  const rows=[...groups].sort(([a],[b])=>a-b).map(([row,items])=>({row,items:items.sort((a,b)=>a.col-b.col)}))
  function destination(el,key,{control=false,pageRows=1}={}){
    const from=byElement.get(el)
    if(!from||!rows.length)return null
    const index=lowerBound(rows,from.row,r=>r.row),row=rows[index]
    if(key==='Home'||key==='End'){
      const list=control?rows[key==='Home'?0:rows.length-1].items:row.items
      return list[key==='Home'?0:list.length-1].el
    }
    if(control)return null
    if(key==='ArrowLeft'||key==='ArrowRight'){
      const i=lowerBound(row.items,from.col,p=>p.col)
      let next=key==='ArrowLeft'?i-1:i
      if(key==='ArrowRight')while(next<row.items.length&&row.items[next].col===from.col)next++
      return row.items[next]?.el??null
    }
    const page=Number.isFinite(pageRows)?Math.max(1,Math.floor(pageRows)):1
    const step=new Map([['ArrowUp',-1],['ArrowDown',1],['PageUp',-page],['PageDown',page]]).get(key)
    if(!step)return null
    const next=rows[Math.max(0,Math.min(rows.length-1,index+step))]
    if(next===row)return null
    const col=lowerBound(next.items,from.col,p=>p.col)
    const before=next.items[col-1],after=next.items[col]
    return (!before?after:!after?before:from.col-before.col<=after.col-from.col?before:after)?.el??null
  }
  return {destination,rows}
}
