// Update only changed SVG elements. Keep the original geometry attached.
export function createDiagramPaint(byId){
  let matches=new Set(), selected=null
  function select(id){
    if(selected===id)return
    if(selected!==null)byId.get(selected)?.classList.remove('diagram-selected')
    selected=id
    if(id!==null)byId.get(id)?.classList.add('diagram-selected')
  }
  function highlight(ids){
    const next=new Set(ids)
    select(null)
    for(const id of matches)if(!next.has(id))byId.get(id)?.classList.remove('diagram-match')
    for(const id of next)if(!matches.has(id))byId.get(id)?.classList.add('diagram-match')
    matches=next
  }
  return {select,highlight}
}
