// Cache normal-flow source geometry in pane coordinates. Scrolling a pane
// translates its rows without changing their layout. Other layout changes and
// nested scroll containers must invalidate the cache.
export function createTraceScrollGeometry(){
  let panes=new WeakMap()
  return {
    begin(pane,paneRect){
      let entry=panes.get(pane)
      if(!entry||entry.width!==paneRect.width||entry.height!==paneRect.height){
        entry={width:paneRect.width,height:paneRect.height,cache:new WeakMap()};panes.set(pane,entry)
      }
      const {cache}=entry
      const x=paneRect.left-pane.scrollLeft, y=paneRect.top-pane.scrollTop
      return (node,measure=element=>element.getBoundingClientRect())=>{
        let local=cache.get(node)
        if(!local){
          const r=measure(node)
          local={left:r.left-x,right:r.right-x,top:r.top-y,bottom:r.bottom-y}
          cache.set(node,local)
        }
        const left=local.left+x,right=local.right+x,top=local.top+y,bottom=local.bottom+y
        return {left,right,top,bottom,width:right-left,height:bottom-top}
      }
    },
    invalidate(pane){if(pane)panes.delete(pane);else panes=new WeakMap()}
  }
}
