import {reviewNotifications} from '../../state/review-notifications.mjs'
// Review comment thread model and safe drawer rendering (docs/76 §6.1-6.3).
// Pure functions only: no network, no storage, no approval side effects.
export const THREAD_STATUSES=Object.freeze(['open','resolved','stale','reopened'])
// Findings remain review comments. They never change a requirement's approval state.
export const SPEC_FINDING_KINDS=Object.freeze([
  ['ambiguity','曖昧'],['conflict','矛盾'],['undefined','未定義'],['evidence','根拠不足'],
  ['condition','条件'],['exception','例外'],['time','時間・サンプル'],['numeric','数値'],['reference','参照']
])
export function specFindingBody({kind,evidence,reason,counterEvidence}){
  const label=SPEC_FINDING_KINDS.find(([id])=>id===kind)?.[1]
  if(!label||!evidence?.trim()||!reason?.trim())return null
  return `仕様レビュー指摘 [${label}]\n根拠: ${evidence.trim()}\n指摘: ${reason.trim()}`+
    (counterEvidence?.trim()?`\n反証・確認事項: ${counterEvidence.trim()}`:'')
}
const selectionKey=s=>JSON.stringify([s?.anchorRefs??[],s?.targetRefs??[]])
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
  const stale=thread.status==='stale'||thread.baseSnapshotId!==snapshotId||thread.profileId!==profileId
  return {status:stale?'stale':thread.status,stale,profileMismatch:thread.profileId!==profileId,
    anchorRefs:thread.anchorRefs,relocated:false,passes:false}
}

export function renderThreadDrawer(thread,ctx){
  const v=threadView(thread,ctx)
  const comments=thread.comments.map(c=>`<li data-comment-id="${esc(c.id)}"${c.replyTo?` data-reply-to="${esc(c.replyTo)}"`:''}><b>${esc(c.actorId)}</b> <time>${esc(c.createdAt)}</time>${c.editedAt?' (編集済)':''}<div class="comment-body">${renderCommentMarkdown(c.body)}</div></li>`)
  const [first,...replies]=comments
  return `<section class="review-thread-drawer" data-thread-id="${esc(thread.id)}" data-status="${esc(v.status)}" data-stale="${v.stale}" data-profile-mismatch="${v.profileMismatch}" data-revision="${thread.revision}">`+
    `<p class="thread-metadata">${esc(thread.id)} · ${esc(v.status)} · rev ${esc(thread.revision)} · `+
    `版 ${esc(thread.baseSnapshotId)} · Profile ${esc(thread.profileId)}`+
    (thread.assignee?` · 担当 ${esc(thread.assignee)}`:'')+`</p>`+
    `<h4>指摘</h4><ol>${first||''}</ol>`+
    `<h4>根拠</h4><ul>${thread.anchorRefs.map(a=>`<li data-anchor="${esc(a)}">${esc(a)}</li>`).join('')}${thread.targetRefs.map(a=>`<li data-target="${esc(a)}">${esc(a)}</li>`).join('')}</ul>`+
    `<h4>返信</h4><ol>${replies.join('')}</ol>`+
    `<h4>履歴</h4><ul>${thread.historyRefs.map(h=>`<li>${esc(typeof h==='string'?h:JSON.stringify(h))}</li>`).join('')}</ul>`+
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

// The drawer is fixed over the workbench so opening it never remounts comparison panes.
export function setupReviewComments(button,{request=fetch,snapshot,getSelection,openAnchor,openTarget}){
  button.id='review-thread-toggle';button.textContent='レビューコメント';button.setAttribute('aria-expanded','false')
  const drawer=document.createElement('section');drawer.className='review-thread-drawer'
  drawer.hidden=true;drawer.setAttribute('aria-label','レビューコメント')
  drawer.style.cssText='position:fixed;bottom:0;left:0;right:0;max-height:42vh;overflow:auto;z-index:30;background:Canvas;color:CanvasText;border-top:2px solid #70869a;padding:12px;box-shadow:0 -3px 12px #0003'
  document.body.append(drawer)
  const el=(tag,text)=>{const n=document.createElement(tag);if(text!=null)n.textContent=text;return n}
  const action=(label,fn)=>{const n=el('button',label);n.type='button';n.onclick=fn;return n}
  const headers={'X-SAEL-Session':snapshot.session||''}
  let sequence=0, threads=[], selected=null, selection=null, draft='', actor='', replyTo=null
  let queueFilter='all', scope='selection', pageOffset=0, pageInfo={total:0,offset:0,nextOffset:null,counts:null}
  const pageSize=50
  let searchTerm='',locatedThread=null,loadRequest=null
  const scopeTerms=new Map()
  let finding={kind:'',evidence:'',reason:''}
  const threadDrafts=new Map()
  const editDrafts=new Map()
  const editBases=new Map()
  const storageKey='sael:review-session:v1:'+JSON.stringify([snapshot.projectId,snapshot.profileId,snapshot.snapshotId])
  const receiptKey=storageKey+':receipt'
  let pendingSubmission=null,receiptAbsent=false,receiptCurrent=true,submissionBusy=false
  let persistEnabled=false,restoreThread=null
  try{
    const requestId=sessionStorage.getItem(receiptKey)
    if(requestId&&/^[A-Za-z0-9_-]{16,128}$/.test(requestId))pendingSubmission={requestId}
    const saved=JSON.parse(sessionStorage.getItem(storageKey)||'null')
    if(saved?.version===1&&Array.isArray(saved.threads)&&Array.isArray(saved.edits)){
      for(const [key,value] of saved.threads.slice(0,100)){
        if(typeof key==='string'&&typeof value?.draft==='string'&&value.draft.length<=8192&&
          value.finding&&Object.values(value.finding).every(v=>typeof v==='string'&&v.length<=8192))
          threadDrafts.set(key,value)
      }
      for(const [key,value] of saved.edits.slice(0,100))
        if(typeof key==='string'&&typeof value==='string'&&value.length<=8192)editDrafts.set(key,value)
      for(const [key,value] of (Array.isArray(saved.editBases)?saved.editBases:[]).slice(0,100))
        if(typeof key==='string'&&Number.isSafeInteger(value?.revision)&&
          typeof value.body==='string'&&value.body.length<=8192)editBases.set(key,value)
      for(const key of editDrafts.keys())
        if(!editBases.has(key))editBases.set(key,{revision:-1,body:'旧版の内容は保持されていません。'})
      restoreThread=typeof saved.threadId==='string'&&saved.threadId.length<=128?saved.threadId:null
      if(saved.pending?.requestId===requestId&&saved.pending?.payload?.snapshotId===snapshot.snapshotId&&
        saved.pending.payload.profileId===snapshot.profileId)pendingSubmission=saved.pending
      persistEnabled=true
    }
  }catch{}
  const draftKey=()=>selected?'thread:'+selected.id:'new:'+selectionKey(selection)
  function saveDraft(){
    if(draft||replyTo||Object.values(finding).some(Boolean))
      threadDrafts.set(draftKey(),{draft,finding:{...finding},replyTo})
    else threadDrafts.delete(draftKey())
  }
  function restoreDraft(){
    const saved=threadDrafts.get(draftKey())
    draft=saved?.draft??'';finding={kind:'',evidence:'',reason:'',...saved?.finding}
    replyTo=saved?.replyTo??null
  }
  function switchThread(next){
    if((selected?.id??null)!==(next?.id??null)){
      saveDraft();selected=next;restoreDraft()
    }else selected=next
  }
  const status=el('p');status.setAttribute('role','status')
  const pendingPanel=el('section');pendingPanel.setAttribute('role','status')
  function renderPending(){
    pendingPanel.hidden=!pendingSubmission
    pendingPanel.replaceChildren()
    if(!pendingSubmission)return
    pendingPanel.append(el('p','保存結果が未確認です。再送前に結果を確認してください。'),
      action('保存結果を確認',()=>void checkPending()))
    if(receiptAbsent){
      pendingPanel.append(el('p','登録記録はまだ見つかりません。'))
      if(!receiptCurrent)pendingPanel.append(el('p','仕様の版が変わりました。この操作は再送できません。'))
      if(receiptCurrent&&pendingSubmission.payload)pendingPanel.append(action('同じ操作を再送',()=>void sendPending()))
      pendingPanel.append(action('未登録の操作を取り消す',()=>void checkPending(true)))
    }
    for(const button of pendingPanel.querySelectorAll('button'))button.disabled=submissionBusy
  }
  function clearPending(){
    pendingSubmission=null;receiptAbsent=false
    try{sessionStorage.removeItem(receiptKey)}catch{}
    persistDrafts();renderPending()
  }
  function rememberPending(value){
    pendingSubmission=value;receiptAbsent=false
    try{sessionStorage.setItem(receiptKey,value.requestId)}catch{}
    persistDrafts();renderPending()
  }
  const sessionOption=el('input');sessionOption.type='checkbox';sessionOption.checked=persistEnabled
  const sessionLabel=el('label');sessionLabel.append(sessionOption,' このタブの再読み込み時に下書きを復元')
  const sessionStatus=el('span');sessionStatus.setAttribute('role','status')
  function persistDrafts(){
    if(!persistEnabled)return
    saveDraft()
    const data=JSON.stringify({version:1,threads:[...threadDrafts],edits:[...editDrafts],
      editBases:[...editBases].filter(([key])=>editDrafts.has(key)),threadId:selected?.id||null,
      pending:pendingSubmission?.payload?pendingSubmission:null})
    const oversized=[...threadDrafts.values()].some(v=>v.draft.length>8192||
      Object.values(v.finding).some(text=>typeof text!=='string'||text.length>8192))||
      [...editDrafts.values()].some(text=>text.length>8192)||
      [...editBases].some(([key,base])=>editDrafts.has(key)&&base.body.length>8192)
    if(threadDrafts.size>100||editDrafts.size>100||data.length>262144||oversized){
      sessionStatus.textContent='下書きが保存上限を超えています。画面内の入力は保持されています。';return
    }
    try{sessionStorage.setItem(storageKey,data);sessionStatus.textContent='このタブに下書きを保持しています。'}
    catch{sessionStatus.textContent='このタブへの保存に失敗しました。画面内の入力は保持されています。'}
  }
  sessionOption.onchange=()=>{
    persistEnabled=sessionOption.checked
    if(persistEnabled)persistDrafts()
    else{
      try{sessionStorage.removeItem(storageKey)}catch{}
      sessionStatus.textContent='保存した下書きを消去しました。'
    }
  }
  const body=el('div'), controls=el('div')
  const notice=el('aside');notice.hidden=true;notice.setAttribute('role','status')
  let changeRevision=0,otherSnapshot=false
  const noticeText=el('span')
  const reloadNotice=action('指摘を再取得',async()=>{
    const revision=changeRevision
    if(await load()&&revision===changeRevision){
      notice.hidden=true;button.textContent='レビューコメント'
    }
  })
  notice.append(noticeText,reloadNotice)
  const notifications=reviewNotifications(snapshot,message=>{
    changeRevision++
    otherSnapshot=otherSnapshot||message.snapshotId!==snapshot.snapshotId
    noticeText.textContent=otherSnapshot?'別の版で指摘が更新されました。現在の入力は保持されています。':
      '別のタブで指摘が更新されました。入力を保持したまま再取得できます。'
    reloadNotice.disabled=otherSnapshot
    notice.hidden=false;button.textContent='レビューコメント · 更新あり'
  })
  const scopeControl=el('select');scopeControl.setAttribute('aria-label','レビュー指摘の範囲')
  for(const [value,label] of [['selection','選択中の原文'],['project','プロジェクト全体']]){
    const option=el('option',label);option.value=value;scopeControl.append(option)
  }
  scopeControl.value=scope
  const searchForm=el('form'),searchInput=el('input')
  searchInput.type='search';searchInput.maxLength=128;searchInput.placeholder='指摘ID・原文ID・コメント・投稿者'
  searchInput.setAttribute('aria-label','レビュー指摘を検索')
  const searchSubmit=el('button','検索');searchSubmit.type='submit'
  const clearSearch=action('検索を解除',()=>{
    searchTerm='';locatedThread=null;searchInput.value='';switchThread(null);pageOffset=0;void load(0)
  })
  searchForm.append(searchInput,searchSubmit,clearSearch)
  searchForm.onsubmit=event=>{
    event.preventDefault();searchTerm=searchInput.value.trim();locatedThread=null
    scopeTerms.set(scope,searchTerm);switchThread(null);pageOffset=0;void load(0)
  }
  scopeControl.onchange=()=>{
    scopeTerms.set(scope,searchTerm)
    scope=scopeControl.value==='project'?'project':'selection'
    searchTerm=scopeTerms.get(scope)||'';searchInput.value=searchTerm;locatedThread=null
    switchThread(null);pageOffset=0;void load(0)
  }
  drawer.append(action('閉じる',()=>toggle(false)),scopeControl,searchForm,sessionLabel,sessionStatus,notice,pendingPanel,status,body,controls)
  renderPending()
  drawer.addEventListener('input',()=>queueMicrotask(persistDrafts))
  globalThis.addEventListener('pagehide',persistDrafts)
  function toggle(open){
    drawer.hidden=!open;button.setAttribute('aria-expanded',String(open))
    if(open){
      if(restoreThread){
        scope='project';scopeControl.value=scope;locatedThread=restoreThread;restoreThread=null
      }
      load()
    }else {persistDrafts();sequence++;loadRequest?.abort()}
  }
  button.onclick=()=>toggle(drawer.hidden)
  async function load(offset=pageOffset){
    loadRequest?.abort()
    const controller=loadRequest=new AbortController()
    const ticket=++sequence, nextSelection=getSelection?.()||null
    if(selectionKey(selection)!==selectionKey(nextSelection)){
      saveDraft()
      selected=null;selection=nextSelection;restoreDraft()
      threads=[];offset=0;pageOffset=0;body.replaceChildren();controls.replaceChildren()
    }
    selection=nextSelection
    if(scope==='selection'&&!selection?.anchorRefs?.length){status.textContent='比較画面で原文アンカーを選択してください。';body.replaceChildren();controls.replaceChildren();return}
    status.textContent='コメントを取得中…'
    try{
      const q=new URLSearchParams({snapshot:snapshot.snapshotId})
      if(scope==='selection'){
        q.set('anchor',selection.anchorRefs[0])
        if(selection.targetRefs?.[0])q.set('target',selection.targetRefs[0])
      }
      q.set('offset',String(offset));q.set('limit',String(pageSize))
      if(queueFilter!=='all')q.set('status',queueFilter)
      const searching=!!searchTerm||!!locatedThread
      const r=searching?await request('/api/v1/review-thread-search',{
        method:'POST',signal:controller.signal,headers:{...headers,'Content-Type':'application/json','X-SAEL-Confirm':'yes'},
        body:JSON.stringify({snapshotId:snapshot.snapshotId,profileId:snapshot.profileId,
          ...(scope==='selection'?{anchor:selection.anchorRefs[0],target:selection.targetRefs?.[0]}:{}),
          offset,limit:pageSize,...(queueFilter==='all'?{}:{status:queueFilter}),query:searchTerm,
          ...(locatedThread?{threadId:locatedThread}:{})})
      }):await request('/api/v1/review-threads?'+q,{headers,signal:controller.signal})
      if(!r.ok)throw Error('コメントを取得できません。')
      const data=await r.json();if(ticket!==sequence||drawer.hidden)return
      if(data.snapshotId!==snapshot.snapshotId||data.profileId!==snapshot.profileId)throw Error('表示版が変更されました。')
      if(Number.isInteger(data.total)&&data.total>0&&offset>=data.total)
        return load(Math.floor((data.total-1)/pageSize)*pageSize)
      threads=data.threads;pageOffset=data.total===0?0:offset
      pageInfo={total:data.total??threads.length,offset:data.offset??offset,nextOffset:data.nextOffset??null,counts:data.counts??null}
      const next=threads.find(t=>t.id===selected?.id)||threads[0]||null
      switchThread(next)
      status.textContent=locatedThread?'指定指摘 · '+locatedThread:'';render()
      return true
    }catch(e){if(ticket===sequence&&!controller.signal.aborted)status.textContent=e.message}
  }
  function render(){
    body.replaceChildren();controls.replaceChildren()
    const filter=el('select');filter.setAttribute('aria-label','レビュー指摘状態')
    const stateOf=t=>threadView(t,{snapshotId:snapshot.snapshotId,profileId:snapshot.profileId}).status
    const visible=queueFilter==='all'?threads:threads.filter(t=>stateOf(t)===queueFilter)
    if(selected&&!visible.some(t=>t.id===selected.id))switchThread(visible[0]||null)
    for(const key of ['all',...THREAD_STATUSES]){
      const count=key==='all'?(pageInfo.counts?Object.values(pageInfo.counts).reduce((a,b)=>a+b,0):threads.length)
        :(pageInfo.counts?.[key]??threads.filter(t=>stateOf(t)===key).length)
      const option=el('option',(key==='all'?'すべて':key)+' · '+count)
      option.value=key;filter.append(option)
    }
    filter.value=queueFilter
    filter.onchange=()=>{
      queueFilter=filter.value
      switchThread(null);pageOffset=0
      void load(0)
    }
    body.append(filter)
    const queue=el('nav');queue.setAttribute('aria-label','レビュー指摘一覧')
    for(const [index,t] of visible.entries()){
      const item=action(t.id+' · '+stateOf(t),()=>{
        switchThread(t);render();body.querySelectorAll('nav button')[index]?.focus()
      })
      item.setAttribute('aria-pressed',String(selected?.id===t.id))
      item.onkeydown=event=>{
        if(event.isComposing||!['ArrowUp','ArrowDown'].includes(event.key))return
        const next=index+(event.key==='ArrowUp'?-1:1)
        const target=queue.querySelectorAll('button')[next]
        if(target){event.preventDefault();target.click()}
      }
      queue.append(item)
    }
    body.append(queue)
    const pages=el('nav');pages.setAttribute('aria-label','指摘一覧のページ')
    const prev=action('前のページ',()=>load(Math.max(0,pageOffset-pageSize)))
    const next=action('次のページ',()=>load(pageInfo.nextOffset))
    prev.disabled=pageOffset===0;next.disabled=pageInfo.nextOffset===null
    pages.append(prev,el('span',pageInfo.total?`${pageOffset+1}–${Math.min(pageOffset+threads.length,pageInfo.total)} / ${pageInfo.total}`:'0'),next)
    body.append(pages)
    if(!visible.length)body.append(el('p','この状態の指摘はありません。'))
    if(selected){
      const view=el('div');view.innerHTML=renderThreadDrawer(selected,{snapshotId:snapshot.snapshotId,profileId:snapshot.profileId})
      body.append(view)
      for(const anchor of selected.anchorRefs){
        if(selected.baseSnapshotId!==snapshot.snapshotId){
          const preview=el('section')
          body.append(action('旧版原文を確認 · '+anchor,()=>previewAnchor(anchor,preview)),preview)
        }else if(openAnchor)body.append(action('原文へ · '+anchor,()=>openAnchor(anchor,selected.baseSnapshotId)))
      }
      if(openTarget)for(const target of selected.targetRefs)
        body.append(action('関連成果物へ · '+target,()=>openTarget(target)))
    }else body.append(el('p','この原文のコメントはありません。'))
    const who=el('input');who.placeholder='投稿者';who.value=actor;who.oninput=()=>actor=who.value
    const text=el('textarea');text.placeholder='コメントまたは解決理由';text.value=draft;text.oninput=()=>draft=text.value
    controls.append(who,text)
    const stale=selected&&(selected.status==='stale'||selected.baseSnapshotId!==snapshot.snapshotId)
    if(selected&&selected.profileId!==snapshot.profileId){
      controls.replaceChildren(el('p','profileが異なるため操作できません。'));return
    }
    if(stale){
      controls.append(el('p','旧版のアンカーは保持されています。現行アンカーを確認して明示的に再関連付けしてください。'))
      const inputs=new Map(), previewed=new Map(), threadId=selected.id, ticket=sequence
      const submit=action('対応を確認して再関連付け',()=>{
        const anchors=Object.fromEntries([...inputs].map(([old,input])=>[old,input.value.trim()]))
        if(Object.values(anchors).some(v=>!v)){status.textContent='すべての対応先を明示的に選択してください。';return}
        if(Object.entries(anchors).some(([old,id])=>previewed.get(old)!==id)){
          status.textContent='各対応先の原文と差分を確認してください。';return
        }
        void post('reanchor',{anchors})
      })
      for(const old of selected.anchorRefs){
        const label=el('label',old+' → '), input=el('input')
        input.value='';input.placeholder='現行アンカー ID'
        input.oninput=()=>previewed.delete(old)
        label.append(input);controls.append(label);inputs.set(old,input)
        const preview=el('section');controls.append(preview)
        controls.append(action('入力した対応先と差分を確認 · '+old,()=>{
          if(!input.value.trim()){status.textContent='現行アンカー ID を入力してください。';return}
          const candidate=input.value.trim()
          void previewAnchor(old,preview,candidate).then(ok=>{
            if(ok&&input.value.trim()===candidate)previewed.set(old,candidate)
          })
        }))
        preview.append(action('再アンカー候補と差分を取得 · '+old,async()=>{
          preview.replaceChildren(el('p','候補を取得中…'))
          try{
            const q=new URLSearchParams({snapshot:snapshot.snapshotId,thread:threadId,anchor:old})
            const r=await request('/api/v1/review-thread-reanchor?'+q,{headers})
            if(!r.ok)throw Error('候補を取得できません。')
            const data=await r.json()
            if(ticket!==sequence||selected?.id!==threadId||drawer.hidden)return
            preview.replaceChildren(el('p','候補 · '+data.status))
            if(data.oldSpan)preview.append(el('p','旧位置 L'+data.oldSpan.startLine+'–'+data.oldSpan.endLine),el('pre',data.originalText))
            for(const span of data.candidates||[]){
              preview.append(el('p','現行位置 L'+span.startLine+'–'+span.endLine+' · 原文一致候補'))
              for(const id of span.registeredAnchors||[])
                preview.append(action('対応先に選択 · '+id,()=>{input.value=id;status.textContent='対応先を選択しました。保存前に確認してください。'}))
            }
            if(!data.candidates?.length)preview.append(el('p','対応候補は未判定です。'))
          }catch(error){if(ticket===sequence)preview.replaceChildren(el('p',error.message))}
        }))
      }
      controls.append(submit)
      return
    }
    if(!selection?.anchorRefs?.length){
      controls.append(el('p','指摘を作成するには比較画面で原文アンカーを選択してください。'))
    }else{
    controls.append(action('スレッド作成',()=>post('create',{body:draft})))
    const findingBox=el('fieldset'), legend=el('legend','仕様レビュー指摘を作成')
    const kind=el('select');kind.setAttribute('aria-label','指摘分類')
    const placeholder=el('option','分類を選択');placeholder.value='';kind.append(placeholder)
    for(const [id,label] of SPEC_FINDING_KINDS){const opt=el('option',label);opt.value=id;kind.append(opt)}
    kind.value=finding.kind;kind.onchange=()=>finding.kind=kind.value
    const evidence=el('textarea');evidence.setAttribute('aria-label','原文・参照の根拠')
    evidence.placeholder='原文・参照の根拠';evidence.value=finding.evidence;evidence.oninput=()=>finding.evidence=evidence.value
    const refs=el('div')
    refs.append(el('p','選択中の原文アンカー'))
    for(const ref of selection.anchorRefs){
      refs.append(action('根拠に追加 · '+ref,()=>{
        const lines=new Set(evidence.value.split('\n').filter(Boolean))
        lines.add(ref);evidence.value=[...lines].join('\n');finding.evidence=evidence.value
        status.textContent='原文参照を根拠欄に追加しました。意味の一致を確認してください。'
      }))
      if(openAnchor)refs.append(action('原文を確認 · '+ref,()=>openAnchor(ref,snapshot.snapshotId)))
    }
    const reason=el('textarea');reason.setAttribute('aria-label','指摘理由')
    reason.placeholder='指摘理由';reason.value=finding.reason;reason.oninput=()=>finding.reason=reason.value
    const counter=el('textarea');counter.setAttribute('aria-label','反証・確認事項')
    counter.placeholder='反証・確認事項（任意）';counter.value=finding.counterEvidence||''
    counter.oninput=()=>finding.counterEvidence=counter.value
    findingBox.append(legend,kind,refs,evidence,reason,counter,action('指摘を登録',()=>{
      const body=specFindingBody(finding)
      if(!body){status.textContent='分類、根拠、指摘理由を入力してください。';return}
      void post('create',{body},true)
    }))
    controls.append(findingBox)
    }
    if(selected){
      controls.append(action('返信'+(replyTo?' · '+replyTo:''),()=>post('reply',{body:draft,...(replyTo?{replyTo}:{})})))
      for(const c of selected.comments)controls.append(action(c.id+' に返信',()=>{replyTo=c.id;render()}))
      if(selected.status==='open'||selected.status==='reopened')controls.append(action('理由を記録して解決',()=>{
        if(!draft.trim()){status.textContent='解決理由をコメント欄に入力してください。';return}
        void post('resolve',{reason:draft})
      }))
      if(selected.status==='resolved')controls.append(action('再開',()=>post('reopen',{})))
      for(const c of selected.comments)
        controls.append(action(c.id+' を編集',()=>{
          if(c.actorId!==actor){status.textContent='編集できるのは投稿者本人のみです。';return}
          const key=selected.id+' / '+c.id
          if(!editBases.has(key))editBases.set(key,{revision:c.revision,body:c.body})
          const editor=el('textarea');editor.value=editDrafts.get(key)??c.body;editor.setAttribute('aria-label','編集するコメント')
          editor.oninput=()=>editDrafts.set(key,editor.value)
          const box=el('section'),conflict=el('section')
          const save=action('編集を保存',()=>{
            editDrafts.set(key,editor.value);void post('edit',{commentId:c.id,body:editor.value})
          })
          if(editBases.get(key).revision!==c.revision){
            save.disabled=true
            conflict.append(el('p','編集中にコメントが更新されました。元の内容・現在の内容・編集欄を確認してください。'),
              el('p','編集開始時'),el('pre',editBases.get(key).body),el('p','現在の内容'),el('pre',c.body),
              action('現在の内容を確認して下書きを再適用',()=>{
                editBases.set(key,{revision:c.revision,body:c.body})
                conflict.replaceChildren();save.disabled=false;persistDrafts()
              }))
          }
          box.append(conflict,editor,save,
            action('編集を取消',()=>box.remove()))
          controls.append(box);editor.focus()
        }))
    }
    controls.append(action('再取得',()=>load()))
  }
  async function previewAnchor(anchor,host,candidate){
    const ticket=sequence, threadId=selected?.id
    if(!threadId)return
    host.replaceChildren(el('p','原文を取得中…'))
    try{
      const q=new URLSearchParams({snapshot:snapshot.snapshotId,thread:threadId,anchor})
      if(candidate)q.set('candidate',candidate)
      const r=await request('/api/v1/review-thread-reanchor?'+q,{headers})
      if(!r.ok)throw Error('原文または差分を取得できません。')
      const data=await r.json()
      if(ticket!==sequence||selected?.id!==threadId||drawer.hidden)return
      host.replaceChildren()
      if(typeof data.originalText!=='string'){host.append(el('p','旧版原文は未判定です。'));return false}
      host.append(el('p','旧版原文 · '+anchor),el('pre',data.originalText))
      if(candidate){
        if(data.candidateRef!==candidate||typeof data.candidateText!=='string'){
          host.append(el('p','候補原文は未判定です。'));return false
        }
        host.append(el('p','候補原文 · '+candidate),el('pre',data.candidateText??'未判定'),
          el('p',data.diff?'差分'+(data.truncated?' (一部)':''):'本文差分なし'))
        if(data.diff)host.append(el('pre',data.diff))
      }
      return true
    }catch(error){if(ticket===sequence&&!drawer.hidden)host.replaceChildren(el('p',error.message))}
  }
  async function post(operation,extra,isFinding=false){
    if(selectionKey(selection)!==selectionKey(getSelection?.())){
      await load();status.textContent='対象が変わりました。内容を確認して再操作してください。';return
    }
    if(!actor.trim()){status.textContent='投稿者を入力してください。';return}
    if(operation==='edit'){
      const base=editBases.get(selected.id+' / '+extra.commentId)
      const current=selected.comments.find(c=>c.id===extra.commentId)
      if(!base||!current||base.revision!==current.revision){
        status.textContent='コメントが更新されました。差分を確認して再適用してください。';return
      }
    }
    if(pendingSubmission){renderPending();status.textContent='先に保存結果を確認してください。';return}
    const payload={snapshotId:snapshot.snapshotId,profileId:snapshot.profileId,actorId:actor,operation,
      ...(operation==='create'?{anchorRefs:selection.anchorRefs,targetRefs:selection.targetRefs}:
        {threadId:selected.id,expectedRevision:selected.revision}),...extra}
    const bytes=crypto.getRandomValues(new Uint8Array(16))
    payload.requestId=Array.from(bytes,b=>b.toString(16).padStart(2,'0')).join('')
    rememberPending({requestId:payload.requestId,payload,isFinding,contextKey:selectionKey(selection),
      threadId:selected?.id||null,draftKey:JSON.stringify([draft,finding,replyTo])})
    await sendPending()
  }
  async function finishSubmission(p,thread){
    notifications.publish(thread)
    const same=p.payload&&p.contextKey===selectionKey(getSelection?.())&&p.threadId===(selected?.id||null)
    const unchanged=same&&p.draftKey===JSON.stringify([draft,finding,replyTo])
    if(p.payload?.operation==='edit'){
      const key=thread.id+' / '+p.payload.commentId
      if(editDrafts.get(key)===p.payload.body){editDrafts.delete(key);editBases.delete(key)}
    }
    if(unchanged){
      if(p.isFinding)finding={kind:'',evidence:'',reason:''}
      else if(['create','reply','resolve'].includes(p.payload.operation)){draft='';replyTo=null}
      if(p.payload.operation==='create'){pageOffset=0;queueFilter='all'}
      switchThread(thread)
    }
    clearPending();persistDrafts()
    if(!drawer.hidden){await load();status.textContent='保存結果を確認しました。'}
  }
  async function sendPending(){
    const p=pendingSubmission
    if(!p?.payload||submissionBusy)return
    submissionBusy=true;renderPending()
    try{
      const r=await request('/api/v1/review-threads',{method:'POST',
        headers:{...headers,'Content-Type':'application/json','X-SAEL-Confirm':'yes'},body:JSON.stringify(p.payload)})
      if(r.status===409||r.status===400||r.status===403){
        clearPending()
        if(r.status===409&&!drawer.hidden)await load()
        status.textContent='保存できませんでした。入力を保持しています。内容と版を確認してください。'
        return
      }
      if(!r.ok)throw Error('保存結果を確認できません。')
      const data=await r.json()
      await finishSubmission(p,data.thread)
    }catch(error){status.textContent='保存結果が不明です。結果を確認してください。'}
    finally{submissionBusy=false;renderPending()}
  }
  async function checkPending(cancel=false){
    const p=pendingSubmission
    if(!p||submissionBusy)return
    submissionBusy=true;renderPending()
    try{
      const r=await request('/api/v1/review-thread-receipt',{method:'POST',
        headers:{...headers,'Content-Type':'application/json','X-SAEL-Confirm':'yes'},
        body:JSON.stringify({snapshotId:snapshot.snapshotId,profileId:snapshot.profileId,
          requestId:p.requestId,...(cancel?{action:'cancel'}:{})})})
      if(!r.ok)throw Error('保存記録を確認できません。')
      const result=await r.json()
      if(result.found){
        if(!result.snapshotCurrent){
          notifications.publish(result.thread);clearPending()
          status.textContent='旧版への保存を確認しました。入力は保持しています。最新版を開いて確認してください。'
          return
        }
        await finishSubmission(p,result.thread);return
      }
      if(result.canceled){clearPending();status.textContent='未登録の操作を取り消しました。';return}
      receiptCurrent=result.snapshotCurrent
      receiptAbsent=true
    }catch(error){status.textContent=error.message}
    finally{submissionBusy=false;renderPending()}
  }

  return {
    refresh:()=>{if(!drawer.hidden)load()},
    close:()=>toggle(false),
    openThread(id){
      restoreThread=null
      scope='project';scopeControl.value=scope;searchTerm='';searchInput.value=''
      locatedThread=id;queueFilter='all';switchThread(null);pageOffset=0
      drawer.hidden=false;button.setAttribute('aria-expanded','true');void load(0)
    }
  }
}
