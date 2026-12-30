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

// Axis-aligned bounds of a rectangle transformed by a 2D affine matrix.
export function transformedDiagramBounds(b,m){
  const x=m.a*b.x+m.c*b.y+m.e,y=m.b*b.x+m.d*b.y+m.f
  const dx=m.a*b.width,dy=m.b*b.width,ex=m.c*b.height,ey=m.d*b.height
  return [x+Math.min(0,dx)+Math.min(0,ex),y+Math.min(0,dy)+Math.min(0,ey),
    x+Math.max(0,dx)+Math.max(0,ex),y+Math.max(0,dy)+Math.max(0,ey)]
}

// Use progressively coarser grids for large elements so viewport queries do
// not scan every wide wire or module on each pan.
export function createDiagramSpatialIndex(bounds, divisions=64){
  const [x,y,w,h]=bounds
  if(![x,y,w,h].every(Number.isFinite)||w<=0||h<=0||
    !Number.isSafeInteger(divisions)||divisions<1||divisions>256)throw RangeError('Invalid diagram bounds')
  const levels=[], overflow=[], overflowBlocks=[], entries=new Map()
  for(let n=divisions;;n=Math.max(1,Math.floor(n/2))){
    levels.push({n,cells:new Map(),
      cellX:v=>Math.floor((v-x)/w*n),cellY:v=>Math.floor((v-y)/h*n)})
    if(n===1)break
  }
  const coarseFirst=[...levels].reverse()
  function add(id,b){
    if(!Array.isArray(b)||b.length!==4||!b.every(Number.isFinite)||b[2]<b[0]||b[3]<b[1]||entries.has(id))return
    const item={id,bounds:[...b]};entries.set(id,item)
    if(b[0]<x||b[1]<y||b[2]>x+w||b[3]>y+h){
      overflow.push(item)
      if(overflow.length===256)flushOverflow()
      return
    }
    for(const {n,cells,cellX,cellY} of levels){
      const clamp=v=>Math.max(0,Math.min(n-1,v))
      const [l,t,r,bt]=[cellX(b[0]),cellY(b[1]),cellX(b[2]),cellY(b[3])].map(clamp)
      if((r-l+1)*(bt-t+1)>64)continue
      for(let j=t;j<=bt;j++)for(let i=l;i<=r;i++){
        const key=j*n+i
        if(!cells.has(key))cells.set(key,[])
        cells.get(key).push(item)
      }
      return
    }
  }
  // Merge sorted blocks as indexing progresses. Queries during an incremental
  // import never trigger a rebuild of the entire overflow index.
  function flushOverflow(){
    let sorted=overflow.splice(0).sort((a,b)=>a.bounds[0]-b.bounds[0]),level=0
    while(overflowBlocks[level]){
      const prior=overflowBlocks[level].sorted,merged=[]
      let i=0,j=0
      while(i<prior.length&&j<sorted.length)
        merged.push(prior[i].bounds[0]<=sorted[j].bounds[0]?prior[i++]:sorted[j++])
      while(i<prior.length)merged.push(prior[i++])
      while(j<sorted.length)merged.push(sorted[j++])
      overflowBlocks[level]=null;sorted=merged;level++
    }
    function branch(lo,hi){
      if(lo>=hi)return null
      const mid=Math.floor((lo+hi)/2), item=sorted[mid]
      const left=branch(lo,mid),right=branch(mid+1,hi),b=[...item.bounds]
      for(const child of [left,right])if(child){
        b[0]=Math.min(b[0],child.bounds[0]);b[1]=Math.min(b[1],child.bounds[1])
        b[2]=Math.max(b[2],child.bounds[2]);b[3]=Math.max(b[3],child.bounds[3])
      }
      return {item,left,right,bounds:b}
    }
    overflowBlocks[level]={sorted,tree:branch(0,sorted.length)}
  }
  function query(view,limit=100){
    if(!Number.isSafeInteger(limit)||limit<1)throw RangeError('Invalid result limit')
    const [vx,vy,vw,vh]=view, right=vx+vw,bottom=vy+vh
    const found=[],seen=new Set()
    function visit(item){
      if(seen.has(item.id))return false
      seen.add(item.id)
      const [l,t,r,b]=item.bounds
      if(r<vx||b<vy||l>right||t>bottom)return false
      found.push(item)
      return found.length>limit
    }
    for(const item of overflow)if(visit(item))return {items:found.slice(0,limit),more:true}
    const stack=overflowBlocks.filter(Boolean).map(block=>block.tree)
    while(stack.length){
      const node=stack.pop(),[l,t,r,b]=node.bounds
      if(r<vx||b<vy||l>right||t>bottom)continue
      if(visit(node.item))return {items:found.slice(0,limit),more:true}
      if(node.left)stack.push(node.left)
      if(node.right)stack.push(node.right)
    }
    if(right<x||bottom<y||vx>x+w||vy>y+h)return {items:found,more:false}
    for(const {n,cells,cellX,cellY} of coarseFirst){
      const l=Math.min(n-1,Math.max(0,cellX(vx))),t=Math.min(n-1,Math.max(0,cellY(vy)))
      const r=Math.min(n-1,cellX(right)),b=Math.min(n-1,cellY(bottom))
      for(let j=t;j<=b;j++)for(let i=l;i<=r;i++)
        for(const item of cells.get(j*n+i)||[])if(visit(item))return {items:found.slice(0,limit),more:true}
    }
    return {items:found,more:false}
  }
  return {add,query,get size(){return entries.size}}
}
