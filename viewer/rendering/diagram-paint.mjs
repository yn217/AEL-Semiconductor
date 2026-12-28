// Update only changed SVG elements. Keep the original geometry attached.
export function createDiagramPaint(byId,{schedule=fn=>requestAnimationFrame(fn),batchSize=256}={}){
  if(!Number.isSafeInteger(batchSize)||batchSize<1)throw RangeError('Invalid paint batch size')
  const matches=new Set()
  let selected=null, generation=0
  function select(id){
    if(selected===id)return
    if(selected!==null)byId.get(selected)?.classList.remove('diagram-selected')
    selected=id
    if(id!==null)byId.get(id)?.classList.add('diagram-selected')
  }
  function highlight(ids){
    select(null)
    const token=++generation
    // Build the requested set and apply its delta in bounded slices. When
    // nothing is painted yet, stream additions directly to the DOM.
    function* update(){
      const next=new Set(), initial=matches.size===0
      for(const id of ids){
        if(!next.has(id)){
          next.add(id)
          if(initial){byId.get(id)?.classList.add('diagram-match');matches.add(id)}
        }
        yield
      }
      if(initial)return
      for(const id of matches){
        if(!next.has(id)){byId.get(id)?.classList.remove('diagram-match');matches.delete(id)}
        yield
      }
      for(const id of next){
        if(!matches.has(id)){byId.get(id)?.classList.add('diagram-match');matches.add(id)}
        yield
      }
    }
    const work=update()
    function paint(){
      if(token!==generation)return
      for(let i=0;i<batchSize;i++)if(work.next().done)return
      schedule(paint)
    }
    paint()
  }
  return {select,highlight}
}

// SVG geometry is stable until the diagram is replaced. Bound retained
// measurements so repeated trace navigation avoids synchronous layout reads.
export function createDiagramBoundsCache(limit=4096){
  if(!Number.isSafeInteger(limit)||limit<1)throw RangeError('Invalid bounds cache limit')
  const values=new Map()
  return {
    get(id,measure){
      if(values.has(id)){
        const value=values.get(id);values.delete(id);values.set(id,value);return value
      }
      const value=measure()
      if(!Array.isArray(value)||value.length!==4||!value.every(Number.isFinite))return null
      if(values.size===limit)values.delete(values.keys().next().value)
      values.set(id,value);return value
    },
    clear(){values.clear()},
    get size(){return values.size}
  }
}

// Translate the view without changing its scale. Oversized elements are
// centered on the affected axis because they cannot fit in the current view.
export function revealDiagramBounds(box,bounds){
  const [x,y,w,h]=box, [left,top,right,bottom]=bounds
  function offset(start,size,low,high){
    if(high-low>size)return (low+high-size)/2
    if(low<start)return low
    if(high>start+size)return high-size
    return start
  }
  return [offset(x,w,left,right),offset(y,h,top,bottom),w,h]
}
