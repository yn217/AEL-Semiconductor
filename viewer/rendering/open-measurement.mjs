// Measure only an actual visible row belonging to the requested artifact.
export function targetRowPainted(pane, artifact, line){
  if(!pane?.getClientRects().length)return false
  const row=pane.querySelector('[data-source-line="'+line+'"][data-source-artifact="'+CSS.escape(artifact)+'"]')
  if(!row||!row.getClientRects().length)return false
  const a=row.getBoundingClientRect(), b=pane.getBoundingClientRect()
  return a.height>0&&a.bottom>b.top&&a.top<b.bottom
}

// Opt-in, bounded measurement. A superseded or timed-out open remains in the record.
export function createOpenMeasurement({enabled,now,frame,emit,painted=targetRowPainted,timeoutMs=15000}){
  let pending=null, sequence=0
  function finish(item,outcome){
    if(pending!==item)return
    pending=null
    emit('sael:open-measured',{token:item.token,side:item.side,artifact:item.artifact,line:item.line,lineCount:item.lineCount,
      outcome,elapsedMs:now()-item.start})
  }
  return {start(pane,artifact,line,lineCount=null){
    if(!enabled())return
    if(pending)finish(pending,'superseded')
    const item={token:++sequence,side:pane.id,artifact,line,lineCount,start:now()}
    pending=item
    emit('sael:open-start',{token:item.token,side:pane.id,lineCount})
    function check(){
      if(pending!==item)return
      if(now()-item.start>=timeoutMs){finish(item,'timeout');return}
      if(painted(pane,artifact,line)){
        // Require a subsequent frame so a DOM insertion alone is not a paint.
        frame(()=>{if(pending===item&&painted(pane,artifact,line))finish(item,'completed');else if(pending===item)frame(check)})
      }else frame(check)
    }
    frame(check)
  },stop(){if(pending)finish(pending,'stopped')}}
}
