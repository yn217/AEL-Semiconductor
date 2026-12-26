// Shared identity and request fencing for the active workspace selection.
export function createSelectionContext(project){
  const base=Object.freeze({...project})
  let primary=null,mode='rtl',revision=0,panes=Object.freeze({})
  const lanes=new Map()
  function value(){return Object.freeze({...base,primary,mode,revision,panes})}
  return {
    value,
    select(kind,id){
      primary=id?Object.freeze({kind,id}):null
      panes=Object.freeze({})
      revision++;lanes.clear()
      return value()
    },
    pane(pane,kind,id,anchor=null){
      if(!['spec','rtl','verification'].includes(pane))return value()
      const next={...panes}
      if(id)next[pane]=Object.freeze({kind,id,anchor:anchor&&typeof anchor==='object'?Object.freeze({...anchor}):anchor})
      else delete next[pane]
      panes=Object.freeze(next)
      return value()
    },
    mode(kind){
      if(mode!==kind){mode=kind;revision++;lanes.clear()}
      return value()
    },
    begin(lane){
      const ticket=Object.freeze({lane,revision,nonce:Symbol(lane)})
      lanes.set(lane,ticket)
      return ticket
    },
    accepts(ticket){return !!ticket&&ticket.revision===revision&&lanes.get(ticket.lane)===ticket},
    cancel(lane){lanes.delete(lane)}
  }
}

export function describeSelection(context){
  return [context.profile||'profile 未指定',context.primary?.id||'対象未選択'].join(' · ')
}
