// Review comment thread model and safe drawer rendering (docs/76 §6.1-6.3).
// Pure functions only: no network, no storage, no approval side effects.
export const THREAD_STATUSES=Object.freeze(['open','resolved','stale','reopened'])
const THREAD_KEYS=['id','revision','baseSnapshotId','profileId','targetRefs','anchorRefs','status','comments','historyRefs']
const COMMENT_KEYS=['id','actorId','createdAt','body','revision']
const esc=t=>String(t).replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;').replaceAll("'",'&#39;')
const str=v=>typeof v==='string'&&v!==''
const strs=v=>Array.isArray(v)&&v.every(str)

export function normalizeComment(raw){
  if(!raw||typeof raw!=='object')return {ok:false,missing:COMMENT_KEYS}
  const missing=COMMENT_KEYS.filter(k=>k==='revision'?!Number.isInteger(raw[k]):typeof raw[k]!=='string'||(k!=='body'&&raw[k]===''))
  if(missing.length)return {ok:false,missing}
  const value={id:raw.id,actorId:raw.actorId,createdAt:raw.createdAt,body:raw.body,revision:raw.revision}
  if(str(raw.replyTo))value.replyTo=raw.replyTo
  if(str(raw.editedAt))value.editedAt=raw.editedAt
  return {ok:true,value}
}

// Missing or malformed data yields ok:false; no field is guessed.
export function normalizeThread(raw){
  if(!raw||typeof raw!=='object')return {ok:false,missing:THREAD_KEYS}
  const missing=[]
  if(!str(raw.id))missing.push('id')
  if(!Number.isInteger(raw.revision))missing.push('revision')
  if(!str(raw.baseSnapshotId))missing.push('baseSnapshotId')
  if(!str(raw.profileId))missing.push('profileId')
  if(!strs(raw.targetRefs))missing.push('targetRefs')
  if(!strs(raw.anchorRefs))missing.push('anchorRefs')
  if(!THREAD_STATUSES.includes(raw.status))missing.push('status')
  if(!Array.isArray(raw.comments))missing.push('comments')
  if(!Array.isArray(raw.historyRefs))missing.push('historyRefs')
  const comments=[]
  if(Array.isArray(raw.comments))raw.comments.forEach((c,i)=>{
    const n=normalizeComment(c)
    if(n.ok)comments.push(n.value);else missing.push(`comments[${i}]`)
  })
  if(missing.length)return {ok:false,missing}
  const value={id:raw.id,revision:raw.revision,baseSnapshotId:raw.baseSnapshotId,profileId:raw.profileId,
    targetRefs:[...raw.targetRefs],anchorRefs:[...raw.anchorRefs],status:raw.status,comments,historyRefs:[...raw.historyRefs]}
  if(str(raw.assignee))value.assignee=raw.assignee
  return {ok:true,value}
}

// Safe Markdown subset: everything is escaped first, then only inert inline
// markup is added. Images and links never become elements, so nothing is
// fetched or navigated automatically.
export function renderCommentMarkdown(text){
  let html=esc(text)
  html=html.replace(/!\[([^\]]*)\]\(([^)]*)\)/g,(_,alt)=>`<span class="comment-image-blocked">[画像は読み込みません: ${alt}]</span>`)
  html=html.replace(/\[([^\]]+)\]\(([^)]*)\)/g,(_,label,url)=>`${label} (<span class="comment-link-text">${url}</span>)`)
  html=html.replace(/`([^`]+)`/g,'<code>$1</code>').replace(/\*\*([^*]+)\*\*/g,'<strong>$1</strong>')
  return html.split(/\n{2,}/).map(p=>`<p>${p.replaceAll('\n','<br>')}</p>`).join('')
}

const fail=(code,thread)=>({ok:false,code,thread})

// Actions: reply, resolve (reason required), reopen. Review approval is never an input or output.
export function applyThreadAction(thread,action,{expectedRevision,actorId,now,id}={}){
  if(expectedRevision!==thread.revision)return {ok:false,code:'conflict',status:409,thread,draft:action?.body??''}
  if(!str(actorId)||!str(now)||!str(id))return fail('invalid',thread)
  const next={...thread,revision:thread.revision+1,comments:[...thread.comments],historyRefs:[...thread.historyRefs]}
  const log=kind=>next.historyRefs.push(`${kind}:${id}@${next.revision}`)
  if(action.type==='reply'){
    if(!str(action.body?.trim?.()))return fail('empty_body',thread)
    next.comments.push({id,actorId,createdAt:now,body:action.body,revision:1,...(str(action.replyTo)?{replyTo:action.replyTo}:{})})
    log('reply')
  }else if(action.type==='resolve'){
    if(!['open','reopened'].includes(thread.status))return fail('bad_transition',thread)
    if(!str(action.reason?.trim?.()))return fail('reason_required',thread)
    next.status='resolved'
    next.comments.push({id,actorId,createdAt:now,body:action.reason,revision:1})
    log('resolve')
  }else if(action.type==='reopen'){
    if(thread.status!=='resolved'&&thread.status!=='stale')return fail('bad_transition',thread)
    next.status='reopened';log('reopen')
  }else return fail('unknown_action',thread)
  return {ok:true,thread:next}
}

// Edits keep the previous body in history.
export function editComment(thread,commentId,body,{expectedRevision,now}){
  const c=thread.comments.find(x=>x.id===commentId)
  if(!c)return fail('not_found',thread)
  if(expectedRevision!==c.revision)return {ok:false,code:'conflict',status:409,thread,draft:body}
  const next={...thread,revision:thread.revision+1,historyRefs:[...thread.historyRefs,`edit:${commentId}@${c.revision}:${c.body}`],
    comments:thread.comments.map(x=>x===c?{...x,body,revision:x.revision+1,editedAt:now}:x)}
  return {ok:true,thread:next}
}

// A thread from another snapshot is shown stale with its original anchors; never relocated, never counted as passing.
export function threadView(thread,{snapshotId,profileId}){
  const stale=thread.status==='stale'||thread.baseSnapshotId!==snapshotId
  return {status:stale&&thread.status!=='resolved'?'stale':thread.status,stale,profileMismatch:thread.profileId!==profileId,
    anchorRefs:thread.anchorRefs,relocated:false,passes:false}
}

export function renderThreadDrawer(thread,ctx){
  const v=threadView(thread,ctx)
  const comments=thread.comments.map(c=>`<li data-comment-id="${esc(c.id)}"${c.replyTo?` data-reply-to="${esc(c.replyTo)}"`:''}><b>${esc(c.actorId)}</b> <time>${esc(c.createdAt)}</time>${c.editedAt?' (編集済)':''}<div class="comment-body">${renderCommentMarkdown(c.body)}</div></li>`)
  const [first,...replies]=comments
  return `<section class="review-thread-drawer" data-thread-id="${esc(thread.id)}" data-status="${esc(v.status)}" data-stale="${v.stale}" data-profile-mismatch="${v.profileMismatch}" data-revision="${thread.revision}">`+
    `<h4>指摘</h4><ol>${first||''}</ol>`+
    `<h4>根拠</h4><ul>${thread.anchorRefs.map(a=>`<li data-anchor="${esc(a)}">${esc(a)}</li>`).join('')}${thread.targetRefs.map(a=>`<li data-target="${esc(a)}">${esc(a)}</li>`).join('')}</ul>`+
    `<h4>返信</h4><ol>${replies.join('')}</ol>`+
    `<h4>履歴</h4><ul>${thread.historyRefs.map(h=>`<li>${esc(h)}</li>`).join('')}</ul>`+
    (v.stale?'<p class="thread-stale">版が異なります。アンカーは移動していません。再アンカー候補は未判定です。</p>':'')+
    `</section>`
}

// A 409 must reload the thread but keep the unsent text.
export function postOutcome(draft,response){
  if(response.status===409)return {action:'reload',keepDraft:true,draft}
  if(response.ok)return {action:'done',keepDraft:false,draft:''}
  return {action:'retry',keepDraft:true,draft}
}

// A thread whose snapshot differs shows candidates only; the anchor never moves on its own.
export function anchorView(thread,currentSnapshotId,candidates={}){
  if(thread.baseSnapshotId===currentSnapshotId)return thread.anchorRefs.map(id=>({id,state:'current'}))
  return thread.anchorRefs.map(id=>{
    const list=candidates[id]||[]
    return {id,state:list.length?'candidates':'unknown',candidates:list}
  })
}
