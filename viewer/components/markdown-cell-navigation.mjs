// A Markdown table contributes one Tab stop. Arrow keys move within it.
export function cellDestination(lengths,row,column,key,control=false,pageRows=1){
  if(!lengths[row]||column<0||column>=lengths[row])return null
  let r=row,c=column
  if(key==='ArrowLeft')c=Math.max(0,c-1)
  else if(key==='ArrowRight')c=Math.min(lengths[r]-1,c+1)
  else if(key==='ArrowUp'||key==='ArrowDown'){
    const next=r+(key==='ArrowUp'?-1:1)
    if(next>=0&&next<lengths.length){r=next;c=Math.min(c,lengths[r]-1)}
  }else if(key==='Home'){r=control?0:r;c=0}
  else if(key==='End'){r=control?lengths.length-1:r;c=lengths[r]-1}
  else if((key==='PageUp'||key==='PageDown')&&!control){
    const distance=Math.max(1,Math.floor(Number.isFinite(pageRows)?pageRows:1))
    r=Math.max(0,Math.min(lengths.length-1,row+(key==='PageUp'?-distance:distance)))
    c=Math.min(column,lengths[r]-1)
  }
  else return null
  return {row:r,column:c}
}

// Binary search actual row positions, including wrapped cells, without measuring every row.
export function pageRowDistance(count,row,direction,height,topAt){
  if(!Number.isFinite(height)||height<=0||!Number.isFinite(topAt(row)))return 1
  const target=topAt(row)+direction*height*0.85
  const first=direction>0?row+1:0, last=direction>0?count-1:row-1
  if(first>last)return 1
  let lo=first, hi=last+1
  while(lo<hi){
    const mid=Math.floor((lo+hi)/2)
    if(topAt(mid)<target)lo=mid+1
    else hi=mid
  }
  const after=Math.min(last,Math.max(first,lo)), before=Math.min(last,Math.max(first,lo-1))
  const best=Math.abs(topAt(before)-target)<Math.abs(topAt(after)-target)?before:after
  return Math.max(1,Math.abs(best-row))
}

const panes=new WeakMap()
export function syncMarkdownCellTabStops(pane){
  let state=panes.get(pane)
  if(!state){
    state={cells:new WeakMap(),layout:[]}
    panes.set(pane,state)
    pane.addEventListener('focusin',event=>{
      const position=state.cells.get(event.target)
      if(!position)return
      const {group}=position
      if(group.stop!==event.target){group.stop.tabIndex=-1;event.target.tabIndex=0;group.stop=event.target}
    })
    pane.addEventListener('keydown',event=>{
      if(event.altKey||event.metaKey||event.shiftKey)return
      if(event.isComposing||event.keyCode===229)return
      const position=state.cells.get(event.target)
      if(!position)return
      const {group,row,column}=position
      let distance=1
      if(!event.ctrlKey&&(event.key==='PageUp'||event.key==='PageDown')){
        distance=pageRowDistance(group.rows.length,row,event.key==='PageUp'?-1:1,pane.clientHeight,
          i=>group.rows[i][0].getBoundingClientRect().top)
      }
      const next=cellDestination(group.lengths,row,column,event.key,event.ctrlKey,distance)
      if(!next)return
      event.preventDefault();event.stopPropagation()
      group.rows[next.row][next.column].focus()
    })
  }
  // Reused source rows keep their cells attached while scrolling or changing
  // traces. Preserve their keyboard groups and tab stops if topology is unchanged.
  const cells=[...pane.querySelectorAll('[data-cell-start]')]
  const layout=cells.map(cell=>{
    const row=cell.closest('[data-source-line]')
    return {cell,row,before:row?.previousElementSibling,prior:row?.previousElementSibling?.previousElementSibling}
  })
  if(layout.length===state.layout.length&&layout.every((item,i)=>{
    const old=state.layout[i]
    return item.cell===old.cell&&item.row===old.row&&item.before===old.before&&item.prior===old.prior
  }))return
  state.layout=layout
  state.cells=new WeakMap()
  const rows=new Map()
  for(const {cell,row} of layout){
    if(!row)continue
    if(!rows.has(row))rows.set(row,[])
    rows.get(row).push(cell)
    cell.tabIndex=-1
  }
  let previous=null,group=null
  for(const [row,cells] of rows){
    const before=row.previousElementSibling
    if(!previous||(before!==previous&&!(before?.classList.contains('md-divider')&&before.previousElementSibling===previous))){
      group={rows:[],lengths:[],stop:cells[0]}
      group.stop.tabIndex=0
    }
    const index=group.rows.length
    group.rows.push(cells)
    group.lengths.push(cells.length)
    cells.forEach((cell,column)=>state.cells.set(cell,{group,row:index,column}))
    previous=row
  }
  const active=document.activeElement,position=state.cells.get(active)
  if(position&&active!==position.group.stop){
    position.group.stop.tabIndex=-1;active.tabIndex=0;position.group.stop=active
  }
}
