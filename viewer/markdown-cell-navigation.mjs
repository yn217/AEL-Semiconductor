// A Markdown table contributes one Tab stop. Arrow keys move within it.
export function cellDestination(lengths,row,column,key,control=false){
  if(!lengths[row]||column<0||column>=lengths[row])return null
  let r=row,c=column
  if(key==='ArrowLeft')c=Math.max(0,c-1)
  else if(key==='ArrowRight')c=Math.min(lengths[r]-1,c+1)
  else if(key==='ArrowUp'||key==='ArrowDown'){
    const next=r+(key==='ArrowUp'?-1:1)
    if(next>=0&&next<lengths.length){r=next;c=Math.min(c,lengths[r]-1)}
  }else if(key==='Home'){r=control?0:r;c=0}
  else if(key==='End'){r=control?lengths.length-1:r;c=lengths[r]-1}
  else return null
  return {row:r,column:c}
}

const panes=new WeakMap()
export function syncMarkdownCellTabStops(pane){
  let state=panes.get(pane)
  if(!state){
    state={cells:new WeakMap()}
    panes.set(pane,state)
    pane.addEventListener('focusin',event=>{
      const position=state.cells.get(event.target)
      if(!position)return
      const {group}=position
      if(group.stop!==event.target){group.stop.tabIndex=-1;event.target.tabIndex=0;group.stop=event.target}
    })
    pane.addEventListener('keydown',event=>{
      if(event.altKey||event.metaKey||event.shiftKey)return
      const position=state.cells.get(event.target)
      if(!position)return
      const {group,row,column}=position
      const next=cellDestination(group.rows.map(cells=>cells.length),row,column,event.key,event.ctrlKey)
      if(!next)return
      event.preventDefault();event.stopPropagation()
      group.rows[next.row][next.column].focus()
    })
  }
  state.cells=new WeakMap()
  const rows=new Map()
  for(const cell of pane.querySelectorAll('[data-cell-start]')){
    const row=cell.closest('[data-source-line]')
    if(!row)continue
    if(!rows.has(row))rows.set(row,[])
    rows.get(row).push(cell)
    cell.tabIndex=-1
  }
  let previous=null,group=null
  const groups=[]
  for(const [row,cells] of rows){
    const before=row.previousElementSibling
    if(!previous||(before!==previous&&!(before?.classList.contains('md-divider')&&before.previousElementSibling===previous))){
      group={rows:[],stop:cells[0]}
      groups.push(group)
      group.stop.tabIndex=0
    }
    const index=group.rows.length
    group.rows.push(cells)
    cells.forEach((cell,column)=>state.cells.set(cell,{group,row:index,column}))
    previous=row
  }
  for(const group of groups){
    const active=group.rows.flat().find(cell=>cell===document.activeElement)
    if(active&&active!==group.stop){group.stop.tabIndex=-1;active.tabIndex=0;group.stop=active}
  }
}
