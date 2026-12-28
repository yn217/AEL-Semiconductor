// docs/70 6.2 selection event for the viewer. Mirrors multi_pane.py; no ordering priority is invented.
export const KINDS=Object.freeze(['direct','candidate','indirect'])
export const OUTCOME_LABEL=Object.freeze({
  reveal:'移動',missing:'対応なし','tab-mismatch':'対象タブ不一致','follow-off':'Follow OFF（移動せず）',
  pinned:'固定中（タブを維持）',
  'candidate-only':'候補のみ（移動せず）','indirect-only':'間接のみ（移動せず）',ambiguous:'曖昧（移動せず）',unknown:'未判定'})
const KIND_LABEL=Object.freeze({direct:'直接',candidate:'候補',indirect:'間接'})

export function createCoordinator(snapshotId,profileId){
  let seq=0, epoch=0, searchRevision=0, ctx={snapshotId,profileId}, selection=null, related=[]
  const accepts=response=>{
    if(!selection)return {ok:false,reasons:['no-selection']}
    const reasons=[]
    if(response.token!==selection.token)reasons.push('token')
    if(response.contextEpoch!==epoch)reasons.push('contextEpoch')
    if(response.snapshotId!==ctx.snapshotId||response.profileId!==ctx.profileId)reasons.push('snapshot/profile')
    if(response.searchRevision!=null&&response.searchRevision!==searchRevision)reasons.push('searchRevision')
    return {ok:!reasons.length,reasons}
  }
  return {
    get selection(){return selection},get related(){return related},get epoch(){return epoch},
    changeContext(next){epoch++;ctx={...ctx,...next};selection=null;related=[];return epoch},
    userSelect(stableId,sourcePane){
      seq++
      selection={token:seq,contextEpoch:epoch,snapshotId:ctx.snapshotId,profileId:ctx.profileId,stableId,sourcePane}
      return {...selection}
    },
    manualScroll(){return null},
    accepts,
    // Search results carry the issuing selection's identity, even when a
    // search implementation ignores cancellation.
    async search(ticket,lookup,panes){
      if(!accepts(ticket).ok)return {status:'discarded',reasons:accepts(ticket).reasons,reveals:[],related}
      // A selection may be searched again without changing its token. Fence
      // those requests independently, including their later reveal delivery.
      const revision=++searchRevision
      const links=await lookup(ticket)
      return this.resolve({...ticket,links,searchRevision:revision},typeof panes==='function'?panes():panes)
    },
    resolve(response,panes){
      const check=accepts(response)
      if(!check.ok)return {status:'discarded',reasons:check.reasons,reveals:[],related}
      const reveals=[], outcomes={}, all=[]
      for(const [paneId,pane] of Object.entries(panes)){
        if(paneId===selection.sourcePane)continue
        const links=(response.links||[]).filter(l=>l.paneId===paneId)
        const current=Array.isArray(pane.tabKey)&&pane.tabKey[2]===ctx.snapshotId&&pane.tabKey[3]===ctx.profileId
        const tabLinks=current?links.filter(l=>Array.isArray(l.tabKey)&&JSON.stringify(l.tabKey)===JSON.stringify(pane.tabKey)):[]
        all.push(...links)
        const known=tabLinks.filter(l=>KINDS.includes(l.kind))
        const direct=known.filter(l=>l.kind==='direct')
        if(!links.length)outcomes[paneId]='missing'
        else if(!tabLinks.length)outcomes[paneId]=current&&pane.pinned===true&&links.some(l=>
          l.kind==='direct'&&Array.isArray(l.tabKey)&&l.tabKey[2]===ctx.snapshotId&&l.tabKey[3]===ctx.profileId)
          ?'pinned':'tab-mismatch'
        else if(known.length!==tabLinks.length||known.some(l=>typeof l.target!=='string'||!l.target))outcomes[paneId]='unknown'
        else if(direct.length>1||(direct.length&&new Set(known.map(l=>l.target)).size>1))outcomes[paneId]='ambiguous'
        else if(direct.length===1){
          if(pane.follow===false)outcomes[paneId]='follow-off'
          else{outcomes[paneId]='reveal';reveals.push({paneId,target:direct[0].target,tabKey:[...pane.tabKey],
            token:selection.token,contextEpoch:epoch,snapshotId:ctx.snapshotId,profileId:ctx.profileId,
            ...(response.searchRevision==null?{}:{searchRevision:response.searchRevision}),programmatic:true})}
        }else outcomes[paneId]=known.every(l=>l.kind==='candidate')?'candidate-only':'indirect-only'
      }
      related=all
      return {status:'accepted',reasons:[],reveals,related,outcomes}
    },
    // Check again at delivery time. A pane can change tabs, pin or disable
    // Follow while a source read is pending.
    deliver(request,panes,guard,reveal){
      if(!accepts(request).ok)return false
      const pane=panes[request.paneId]
      if(!pane||pane.follow===false||!Array.isArray(pane.tabKey)||
        JSON.stringify(pane.tabKey)!==JSON.stringify(request.tabKey))return false
      guard.reveal(()=>reveal(request))
      return true
    }
  }
}

// Programmatic reveals set a guard so the user-event handlers ignore them.
export function createUserEventGuard(){
  let depth=0
  return {
    reveal(fn){depth++;try{return fn()}finally{depth--}},
    user(handler){return event=>depth?undefined:handler(event)}
  }
}

// Scroll never reaches the coordinator: it is not a selection change.
export function bindPane(element,{coordinator,guard,paneId,stableIdOf}){
  element.addEventListener('click',guard.user(event=>{
    const id=stableIdOf(event)
    if(id)coordinator.userSelect(id,paneId)
  }))
  element.addEventListener('scroll',()=>coordinator.manualScroll(paneId))
}

// Fills a container with the related list. Unknown kinds are shown as 未判定, never as a confirmed value.
export function renderRelated(container,related,outcomes={}){
  container.replaceChildren()
  for(const link of related){
    const row=container.ownerDocument.createElement('li')
    row.dataset.paneId=link.paneId;row.dataset.kind=KINDS.includes(link.kind)?link.kind:'unknown'
    row.textContent=(KIND_LABEL[link.kind]||'未判定')+': '+link.target
    container.append(row)
  }
  const summary=container.ownerDocument.createElement('li')
  summary.dataset.outcomes='1'
  summary.textContent=Object.entries(outcomes).map(([p,o])=>p+'='+(OUTCOME_LABEL[o]||'未判定')).join(' / ')
  if(summary.textContent)container.append(summary)
}
