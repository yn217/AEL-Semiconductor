// Cache normal-flow source geometry in pane coordinates. Scrolling a pane
// translates its rows without changing their layout. Other layout changes and
// nested scroll containers must invalidate the cache.
export function createTraceScrollGeometry({maxFragments=2048}={}){
  let panes=new WeakMap()
  return {
    begin(pane,paneRect){
      let entry=panes.get(pane)
      if(!entry||entry.width!==paneRect.width||entry.height!==paneRect.height){
        entry={width:paneRect.width,height:paneRect.height,cache:new WeakMap(),slices:new WeakMap(),count:0}
        panes.set(pane,entry)
      }
      const {cache}=entry
      const x=paneRect.left-pane.scrollLeft, y=paneRect.top-pane.scrollTop
      const get=(node,measure=element=>element.getBoundingClientRect())=>{
        let local=cache.get(node)
        if(!local){
          const r=measure(node)
          local={left:r.left-x,right:r.right-x,top:r.top-y,bottom:r.bottom-y}
          cache.set(node,local)
        }
        const left=local.left+x,right=local.right+x,top=local.top+y,bottom=local.bottom+y
        return {left,right,top,bottom,width:right-left,height:bottom-top}
      }
      // Cache the actual uncut fragments, not a clipped endpoint. A wrapped
      // source range can enter the viewport one line at a time during scroll.
      get.fragments=(node,from,to,measure)=>{
        let ranges=entry.slices.get(node)
        const key=from+'/'+to
        let local=ranges?.get(key)
        if(!local){
          const rects=measure(node,from,to)
          if(!rects.length||rects.length>maxFragments)return rects
          if(entry.count+rects.length>maxFragments){
            entry.slices=new WeakMap();entry.count=0;ranges=null
          }
          if(!ranges){ranges=new Map();entry.slices.set(node,ranges)}
          local=Array.from(rects,r=>({left:r.left-x,right:r.right-x,top:r.top-y,bottom:r.bottom-y}))
          ranges.set(key,local);entry.count+=local.length
          return rects
        }
        return local.map(r=>({left:r.left+x,right:r.right+x,top:r.top+y,bottom:r.bottom+y}))
      }
      return get
    },
    invalidate(pane){if(pane)panes.delete(pane);else panes=new WeakMap()}
  }
}
