// 68章 6.1 PatternEditor layout. Only explicit fields and explicit references are used.
import {createEditorSession,createEditorFromCase,registerPatternEditorCommands,buildReviewModel,renderReview,validateEditorSession,setEditorTypedField,deletionImpact} from './pattern-editor-commands.mjs'
import {createCommandRegistry} from '../../state/command-registry.mjs'
import {relatedPatternCandidates} from './pattern-comparison.mjs'
import {request} from '../../services/connection.mjs'
const UNKNOWN='未判定'

function text(value){return typeof value==='string'&&value!==''?value:null}

// checker/approval state are not part of the VerificationPattern schema; they must come
// from the caller (read API). Absent evidence is shown as unknown, never as approved.
export function buildPatternEditorModel(pattern,{profileId=null,approval=null,checkers=null}={}){
  if(!pattern||pattern.kind!=='VerificationPattern')throw Error('検証パタンではありません。')
  const stimulus=Array.isArray(pattern.stimulus)?pattern.stimulus:[]
  const expected=Array.isArray(pattern.expected)?pattern.expected:[]
  const stepIds=new Set(stimulus.map(s=>s.id))
  const profiles=Array.isArray(pattern.profiles)?pattern.profiles:[]
  const profileState=profileId===null?'unknown':profiles.includes(profileId)?'match':'mismatch'
  const header={
    id:pattern.id,
    viewpoints:pattern.viewpoints||[],
    profiles,
    profileState,
    method:text(pattern.method)||UNKNOWN,
    approval:text(approval)||UNKNOWN,
    revision:pattern.revision??null,
  }
  const preconditions=(pattern.preconditions||[]).map(p=>({id:p.id,text:p.text}))
  const steps=stimulus.map(s=>({id:s.id,event:s.event??'',action:s.action??'',
    repeat:Number.isInteger(s.repeat)?s.repeat:null,
    checkpointIds:expected.filter(c=>c.stimulusRef===s.id).map(c=>c.id)}))
  const checkpoints=expected.map(c=>({
    id:c.id,
    stimulusRef:c.stimulusRef??null,
    stimulusState:!c.stimulusRef?'missing':stepIds.has(c.stimulusRef)?'ok':'dangling',
    timing:text(c.timing)||UNKNOWN,
    expected:text(c.expected)||'TBD',
    observables:Array.isArray(c.observables)?c.observables:[],
    obligationRefs:Array.isArray(c.obligationRefs)?c.obligationRefs:[],
    checker:checkers&&Object.hasOwn(checkers,c.id)&&text(checkers[c.id])?checkers[c.id]:UNKNOWN,
  }))
  return {header,preconditions,steps,checkpoints}
}

// Selected-row detail. Source moves are only offered for fields that carry a target.
export function rowDetail(model,kind,id){
  const list=kind==='step'?model.steps:kind==='checkpoint'?model.checkpoints:null
  const row=list?.find(r=>r.id===id)
  if(!row)return null
  const fields=Object.entries(row).filter(([k])=>k!=='id').map(([name,value])=>({name,value}))
  return {kind,id,fields}
}

// A field-level jump request: carries ids only; the caller resolves source/SVA ranges.
export function fieldJumpRequest(model,kind,id,field,target){
  if(target!=='source'&&target!=='sva')throw Error('移動先が不明です。')
  const detail=rowDetail(model,kind,id)
  if(!detail||!detail.fields.some(f=>f.name===field))return null
  return {patternId:model.header.id,kind,rowId:id,field,target}
}

// Resolve only explicit trace endpoints. An artifact-wide reference can offer
// its registered anchors for selection, without claiming a field-level match.
export function patternFieldTargets(records,patternId,rowId,target){
  const byId=new Map(records.map(r=>[r.id,r])), found=new Map()
  for(const trace of records){
    if(trace.kind!=='Trace')continue
    for(const side of ['from','to']){
      const endpoint=trace[side],other=trace[side==='from'?'to':'from']
      if(endpoint?.id!==patternId||endpoint.fieldId!==rowId||!other)continue
      const record=byId.get(other.id)
      const explicit=new Set((trace.anchors||[]).map(a=>a.anchorId))
      const anchors=record?.kind==='Anchor'?[record]:record?.kind==='Artifact'?
        records.filter(r=>r.kind==='Anchor'&&r.artifact===record.id&&(!explicit.size||explicit.has(r.id))):[]
      for(const anchor of anchors){
        const artifact=byId.get(anchor.artifact)
        if(!anchor.valid||!artifact)continue
        if(target==='sva'&&artifact.artifactKind!=='sva')continue
        if(target==='source'&&artifact.artifactKind!=='spec')continue
        found.set(anchor.id,{id:anchor.id,path:artifact.path,span:anchor.snapshot?.span,
          reviewState:trace.reviewState||UNKNOWN,scope:record.kind==='Artifact'?'artifact':'anchor'})
      }
    }
  }
  return [...found.values()]
}

// A review belongs to the registered revision. Changed rows and their changed
// stimulus cannot inherit that review in the local draft.
export function editorReviewMetadata(session,traces){
  const {base,draft}=session
  const checkers={}
  for(const cp of draft.expected){
    const old=base.expected.find(c=>c.id===cp.id)
    const step=draft.stimulus.find(s=>s.id===cp.stimulusRef)
    const oldStep=base.stimulus.find(s=>s.id===cp.stimulusRef)
    if(JSON.stringify(cp)!==JSON.stringify(old)||JSON.stringify(step)!==JSON.stringify(oldStep)){
      checkers[cp.id]='要再確認';continue
    }
    const links=traces.filter(t=>t.relation==='observed_by'&&
      [t.from,t.to].some(e=>e?.id===draft.id&&e.fieldId===cp.id))
    if(links.length)checkers[cp.id]=links.some(t=>t.reviewState==='approved')?'承認リンクあり':
      links.some(t=>t.reviewState==='stale')?'要再確認':'リンク未承認'
  }
  const changed=JSON.stringify(base)!==JSON.stringify(draft)
  return {approval:changed?'Draft・要確認':session.reviewState||UNKNOWN,checkers}
}

// Latest-wins gate: a late response is shown only if it answers the newest request
// and carries the requested pattern id and revision; otherwise the caller keeps the current view.
export function createResponseGate(){
  let ticket=0,want=null
  return {
    begin(patternId,revision=null){want={patternId,revision};return ++ticket},
    accept(t,pattern){
      return t===ticket&&want!==null&&pattern?.kind==='VerificationPattern'
        &&pattern.id===want.patternId&&(pattern.revision??null)===want.revision
    },
  }
}

const el=(tag,t)=>{const n=document.createElement(tag);if(t!==undefined)n.textContent=t;return n}

function table(headers,rows,kind,state,onSelect){
  const t=el('table');t.dataset.kind=kind
  const head=el('tr');for(const h of headers)head.append(el('th',h));t.append(head)
  for(const cells of rows){
    const tr=el('tr');tr.dataset.id=cells[0]
    tr.setAttribute('aria-selected',String(state.selected?.kind===kind&&state.selected.id===cells[0]))
    for(const c of cells){tr.append(el('td',String(c)))}
    const open=el('button','選択');open.type='button';open.dataset.select=cells[0]
    open.onclick=()=>onSelect(kind,cells[0])
    const td=el('td');td.append(open);tr.append(td);t.append(tr)
  }
  return t
}

// Renders into root. Selecting a row never touches scroll positions of other panes.
export function renderPatternEditor(root,model,{onJump=()=>{},onSelect=()=>{}}={}){
  const state={selected:null}
  const header=el('section');header.dataset.part='header'
  const h=model.header
  header.append(el('strong',h.id))
  for(const [k,v] of [['観点',h.viewpoints.join(', ')||UNKNOWN],['profile',h.profiles.join(', ')],
    ['method',h.method],['承認状態',h.approval]]){
    const s=el('span',k+': '+v);s.dataset.field=k;header.append(' ',s)
  }
  if(h.profileState==='mismatch')header.append(el('p','表示中の profile はこのパタンの対象外です。'))
  const pre=el('details');pre.dataset.part='preconditions'
  pre.append(el('summary','前提 ('+model.preconditions.length+')'))
  for(const p of model.preconditions)pre.append(el('div',p.id+' '+p.text))
  const detail=el('section');detail.dataset.part='detail';detail.setAttribute('role','status')
  detail.textContent='行を選択してください。'
  function select(kind,id){
    state.selected={kind,id}
    for(const tr of root.querySelectorAll('tr[data-id]'))
      tr.setAttribute('aria-selected',String(tr.dataset.id===id&&tr.closest('table').dataset.kind===kind))
    const d=rowDetail(model,kind,id);detail.replaceChildren(el('strong',id))
    onSelect({kind,id})
    for(const f of d.fields){
      const row=el('div',f.name+': '+(Array.isArray(f.value)?f.value.join(', '):f.value??UNKNOWN))
      for(const target of ['source','sva']){
        const b=el('button',target==='source'?'原文':'SVA');b.type='button'
        b.onclick=()=>onJump(fieldJumpRequest(model,kind,id,f.name,target))
        row.append(' ',b)
      }
      detail.append(row)
    }
  }
  const steps=table(['step ID','event','action','repeat','checkpoint'],
    model.steps.map(s=>[s.id,s.event,s.action,s.repeat??UNKNOWN,s.checkpointIds.join(', ')]),'step',state,select)
  const cps=table(['checkpoint ID','刺激参照','時点','期待','観測','義務','checker状態'],
    model.checkpoints.map(c=>[c.id,c.stimulusRef??UNKNOWN,c.timing,c.expected,c.observables.join(', '),
      c.obligationRefs.join(', '),c.checker]),'checkpoint',state,select)
  const center=el('section');center.dataset.part='tables';center.style.overflowX='auto';center.append(steps,cps)
  root.replaceChildren(header,pre,center,detail)
  return {select}
}

export function setupPatternWorkbench(button,{records,profileId,sessionId='',snapshotId='',
  currentContext=()=>({snapshotId,profileId}),onAnchor=()=>{},onCase=()=>{}}){
  const context={snapshotId,profileId}
  const isCurrent=()=>{
    const active=currentContext()
    return !!snapshotId&&!!profileId&&active?.snapshotId===snapshotId&&active?.profileId===profileId
  }
  const requireCurrent=()=>{
    if(!isCurrent())throw Error('版または profile が変わりました。パタンを再読込してください。')
  }
  const dialog=el('dialog');dialog.className='decision-preview';dialog.id='pattern-workbench'
  dialog.style.cssText='width:min(1200px,94vw);max-width:94vw;max-height:90vh;overflow:auto'
  const head=el('header');head.append(el('strong','検証パタン作成'),el('button','閉じる'))

  const select=el('select'), status=el('p'), toolbar=el('div'), body=el('section'), edit=el('section'), review=el('section')
  const source=el('aside'), work=el('section'), split=el('div'), typed=el('details')
  const historyBar=el('nav'),back=el('button','戻る'),forward=el('button','進む')
  historyBar.setAttribute('aria-label','編集履歴');historyBar.append(back,forward)
  typed.append(el('summary','reset / domain / sample / post'))
  source.dataset.part='source-pane';split.dataset.part='editor-split'
  split.style.cssText='display:grid;grid-template-columns:minmax(180px,32%) minmax(0,1fr);gap:12px;align-items:start'
  source.style.cssText='position:sticky;top:0;max-height:65vh;overflow:auto;min-width:0;border:1px solid var(--border,#888);padding:8px'
  const deletePreview=el('section');deletePreview.hidden=true
  deletePreview.setAttribute('aria-label','削除影響プレビュー')
  work.style.minWidth='0';work.append(toolbar,deletePreview,body,edit,typed,review);split.append(source,work)
  const reviewButton=el('button','レビュー'),download=el('button','Draft を出力')
  const previewStored=el('button','サーバーで検査'),saveStored=el('button','Draft を保存'),reloadStored=el('button','保存版を再読込')
  const rebaseStored=el('button','手動確認後に再編集版を保存'),conflictPanel=el('section')
  rebaseStored.hidden=true
  previewStored.disabled=true;saveStored.disabled=true
  const originPanel=el('section');originPanel.dataset.part='case-origin'
  const handoff=el('button','実装引継ぎを出力')
  handoff.disabled=true
  const generation=el('details'), bindingInput=el('textarea'), generate=el('button','UVM / SVA 候補を確認')
  const generated=el('section')
  generation.append(el('summary','型付き実装候補の生成'),
    el('p','clocking block・reset・期待値・観測時点を明示した binding JSON を入力してください。生成結果は未実行の候補です。'),
    bindingInput,generate,generated)
  bindingInput.value='{"uvm": {}, "sva": {}}'
  bindingInput.setAttribute('aria-label','UVM / SVA binding JSON')
  bindingInput.rows=6;bindingInput.style.width='100%'
  work.append(generation)
  status.setAttribute('role','status')
  const patterns=records.filter(r=>r.kind==='VerificationPattern')
  const obligations=Object.fromEntries(records.filter(r=>r.kind==='VerificationObligation').map(r=>[r.id,r]))
  const traces=records.filter(r=>r.kind==='Trace')
  const evidence=records.filter(r=>r.kind==='EvidenceRun')
  for(const p of patterns){const o=el('option',p.id+' · '+p.title);o.value=p.id;select.append(o)}
  dialog.append(head,select,reviewButton,previewStored,saveStored,reloadStored,rebaseStored,download,handoff,status,conflictPanel,originPanel,historyBar,split);document.body.append(dialog)
  let session=null, registry=null, dirty=false, currentId=null
  // Drafts remain in this editor's snapshot/profile scope and never enter source files.
  const retainedDrafts=new Map()
  let draftPrompt=null
  const draftKey=(id,origin)=>JSON.stringify([snapshotId,profileId,id,origin?.caseId??null,origin?.expectationId??null])
  async function draftDisposition(){
    if(!dirty)return 'discard'
    if(draftPrompt)return 'cancel'
    const prompt=draftPrompt=el('dialog')
    prompt.className='decision-preview';prompt.setAttribute('aria-label','未保存の検証パタン')
    prompt.append(el('h3','未保存の検証パタン'),el('p','入力をこの画面のセッション内に保持できます。再読み込みすると失われます。'))
    const keep=el('button','保持して続行'),discard=el('button','破棄して続行'),cancel=el('button','取消')
    keep.disabled=retainedDrafts.size>=20&&!retainedDrafts.has(draftKey(currentId,caseContext))
    prompt.append(keep,discard,cancel);document.body.append(prompt)
    const choice=await new Promise(resolve=>{
      const finish=value=>{prompt.close();resolve(value)}
      keep.onclick=()=>finish('keep');discard.onclick=()=>finish('discard');cancel.onclick=()=>finish('cancel')
      prompt.addEventListener('cancel',event=>{event.preventDefault();finish('cancel')},{once:true})
      prompt.showModal()
    })
    prompt.remove();draftPrompt=null
    if(choice==='keep')retainedDrafts.set(draftKey(currentId,caseContext),structuredClone(session))
    if(choice==='discard')retainedDrafts.delete(draftKey(currentId,caseContext))
    return choice
  }
  async function closeEditor(){
    const wasDirty=dirty,choice=await draftDisposition()
    if(choice==='cancel')return false
    if(wasDirty&&choice==='discard'){session=null;dirty=false}
    dialog.close();return true
  }
  head.lastChild.onclick=closeEditor
  dialog.addEventListener('cancel',event=>{event.preventDefault();void closeEditor()})
  window.addEventListener('sael:permission-revoked',()=>{
    retainedDrafts.clear()
    if(draftPrompt)draftPrompt.dispatchEvent(new Event('cancel',{cancelable:true}))
    session=null;dirty=false
    if(dialog.open)dialog.close()
    dialog.remove()
  })
  let storeRevision=null,storeGeneration=0,storeBusy=false,candidate=false,storedPresent=false,storedLoaded=false,staleStored=false,rebasing=false
  const fingerprint=()=>JSON.stringify([session?.draft,session?.origin,session?.tbd,session?.typedFields])
  let generationTicket=0
  generate.onclick=async()=>{
    if(!session||!isCurrent())return
    const active=session, before=fingerprint(), ticket=++generationTicket
    generate.disabled=true;generated.textContent='候補を生成中…'
    try{
      const bindings=JSON.parse(bindingInput.value)
      const draftRequest={action:'preview',snapshotId,profileId,patternId:currentId,
        expectedRevision:active.revision,storeRevision:storeRevision??0,pattern:active.draft,
        origin:active.origin,tbd:active.tbd,typedFields:active.typedFields}
      const response=await fetch('/api/v1/pattern-editor/generation-preview',{method:'POST',headers:{
        'Content-Type':'application/json','X-SAEL-Session':sessionId,'X-SAEL-Confirm':'yes'},
        body:JSON.stringify({draftRequest,bindings})})
      const result=await response.json()
      if(ticket!==generationTicket||session!==active||!isCurrent()||fingerprint()!==before)return
      if(!response.ok)throw Error(result.message||'生成候補を取得できません。')
      if(result.snapshotId!==snapshotId||result.profileId!==profileId)throw Error('版が変わりました。')
      generated.replaceChildren()
      for(const [kind,model] of [['UVM',result.uvm],['SVA',result.sva]]){
        const section=el('details');section.append(el('summary',kind+' · '+model.status))
        for(const artifact of model.artifacts||[]){
          const code=el('pre',artifact.text);section.append(el('h4',artifact.id+' · '+artifact.role),code)
        }
        const diagnostics=el('pre',JSON.stringify({unmappedCheckpointRefs:model.unmappedCheckpointRefs,
          unsupported:model.unsupported,needsInput:model.needsInput,unconvertedSyntax:model.unconvertedSyntax},null,2))
        section.append(diagnostics);generated.append(section)
      }
    }catch(error){if(ticket===generationTicket)generated.textContent=error.message}
    finally{if(ticket===generationTicket)generate.disabled=false}
  }
  async function storeAction(action){
    if(!session||storeBusy&&action!=='load')return
    if(!isCurrent()){status.textContent='版または profile が変わりました。';return}
    if(action==='save'&&storedPresent&&!storedLoaded&&!window.confirm('既存の保存済み Draft を現在の内容で置き換えますか？'))return
    const active=session,generation=++storeGeneration,before=fingerprint()
    storeBusy=true;previewStored.disabled=true;saveStored.disabled=true;rebaseStored.disabled=true
    try{
      const body={action,snapshotId,profileId,patternId:currentId,expectedRevision:active.revision}
      if(action!=='load')Object.assign(body,{storeRevision,pattern:active.draft,origin:active.origin,
        tbd:active.tbd,typedFields:active.typedFields})
      const response=await fetch('/api/v1/pattern-editor/draft',{method:'POST',headers:{
        'Content-Type':'application/json','X-SAEL-Session':sessionId,'X-SAEL-Confirm':'yes'},body:JSON.stringify(body)})
      const result=await response.json()
      if(generation!==storeGeneration||active!==session||!isCurrent())return
      if(!response.ok)throw Error(response.status===409?'保存版が競合しました。再読込してください。':result.message||'Draft 操作に失敗しました。')
      if(result.status!=='draft'||!Number.isSafeInteger(result.revision)||result.revision<0)throw Error('Draft 応答が無効です。')
      storeRevision=result.revision
      if(action==='load'){
        storedPresent=!!result.pattern;staleStored=result.stale===true
        if(staleStored&&result.pattern){
          const old=result.pattern
          conflictPanel.replaceChildren(el('strong','保存版と現行原本が異なります。自動マージは行いません。'),
            el('pre','現行原本 · revision '+active.revision+'\n'+JSON.stringify(active.base,null,2)),
            el('pre','保存版 · '+(result.savedSnapshotId??'版不明')+' / '+(result.savedBaseRevision??'revision 不明')+'\n'+JSON.stringify(old,null,2)))
          const adopt=el('button','旧 Draft を手動再編集の候補に取り込む')
          adopt.onclick=()=>{
            if(!window.confirm('現行原本との差分を確認し、手動で再編集しますか？'))return
            if(old.id!==currentId||old.kind!=='VerificationPattern')return
            active.draft={...structuredClone(active.base),stimulus:structuredClone(old.stimulus),
              expected:structuredClone(old.expected)}
            active.origin=structuredClone(result.origin??null);active.tbd=structuredClone(result.tbd??{})
            active.typedFields=structuredClone(result.typedFields??{})
            active.issued=[...new Set([...active.issued,...(result.issued||[]),
              ...active.draft.stimulus.map(r=>r.id),...active.draft.expected.map(r=>r.id)])]
            dirty=true;candidate=true;rebasing=true;storedLoaded=true
            rebaseStored.hidden=false;rebaseStored.disabled=false;draw();drawTyped();drawSource()
            status.textContent='現行原本と照合して手動で編集してください。'
          }
          conflictPanel.append(adopt)
        }
      }
      if(action==='load'&&result.pattern&&!staleStored&&!dirty&&before===fingerprint()){
        if(result.pattern.id!==currentId||result.pattern.kind!=='VerificationPattern')throw Error('Draft 対象が一致しません。')
        active.draft=structuredClone(result.pattern);active.origin=result.origin??active.origin
        active.tbd=structuredClone(result.tbd??{});active.typedFields=structuredClone(result.typedFields??{})
        active.issued=[...new Set([...active.issued,...(result.issued||[]),
          ...active.draft.stimulus.map(r=>r.id),...active.draft.expected.map(r=>r.id)])]
        dirty=false;candidate=true;storedLoaded=true;draw();drawTyped();drawSource()
      }
      if(action==='save'||action==='rebase'){
        candidate=true;storedPresent=true;storedLoaded=true;if(before===fingerprint())dirty=false
        if(action==='rebase'){staleStored=false;rebasing=false;rebaseStored.hidden=true;conflictPanel.replaceChildren()}
      }
      const issues=result.diagnostics||[]
      status.textContent=action==='save'||action==='rebase'?'Draft を保存しました。承認・実行は未確認です。':action==='preview'
        ?(issues.length?'検査: '+issues.map(d=>d.ruleId||d.code||'要確認').join(' / '):'Draft 検査が完了しました。')
        :staleStored?'保存版が古いため再編集が必要です。':result.pattern?'保存済み Draft を読み込みました。':'保存済み Draft はありません。'
    }catch(error){
      if(generation===storeGeneration&&active===session){status.textContent=error.message;storeRevision=null}
    }finally{
      if(generation===storeGeneration){storeBusy=false;previewStored.disabled=storeRevision===null||staleStored
        saveStored.disabled=storeRevision===null||staleStored;rebaseStored.disabled=storeRevision===null||!rebasing}
    }
  }
  previewStored.onclick=()=>storeAction('preview')
  saveStored.onclick=()=>storeAction('save')
  rebaseStored.onclick=()=>{if(rebasing&&window.confirm('手動で照合した再編集版を保存しますか？'))storeAction('rebase')}
  reloadStored.onclick=()=>{
    if(dirty&&!window.confirm('現在の未保存変更を破棄して保存版を再読込しますか？'))return
    load(caseContext)
  }
  const commands=['pattern.row.add','pattern.checkpoint.add','pattern.row.duplicate','pattern.row.move-up','pattern.row.move-down','pattern.row.delete','pattern.row.obligations']
  const byId=new Map(records.map(r=>[r.id,r]))
  let sourceRequest=null,activeSource=null,history=[],historyIndex=-1,restoring=false
  function rememberNavigation(){
    if(restoring||!session)return
    if(historyIndex>=0)history[historyIndex].scroll=source.scrollTop
    const selected=session.selected?{...session.selected}:null,anchorId=activeSource?.anchor.id??null
    const old=history[historyIndex]
    if(old&&JSON.stringify(old.selected)===JSON.stringify(selected)&&old.anchorId===anchorId)return
    history=history.slice(0,historyIndex+1);history.push({selected,anchorId,scroll:source.scrollTop});historyIndex++
    back.disabled=historyIndex<=0;forward.disabled=historyIndex>=history.length-1
  }
  async function restoreNavigation(index){
    if(index<0||index>=history.length)return
    if(historyIndex>=0)history[historyIndex].scroll=source.scrollTop
    historyIndex=index;const entry=history[index];restoring=true
    try{
      session.selected=entry.selected?{...entry.selected}:null;draw()
      const anchor=byId.get(entry.anchorId),artifact=anchor&&byId.get(anchor.artifact)
      if(anchor&&artifact)await showSource({anchor,artifact})
      source.scrollTop=entry.scroll
    }finally{restoring=false;back.disabled=historyIndex<=0;forward.disabled=historyIndex>=history.length-1}
  }
  back.onclick=()=>restoreNavigation(historyIndex-1);forward.onclick=()=>restoreNavigation(historyIndex+1)
  // Source references come from the selected pattern's registered requirements.
  // They are requirement-level context unless an explicit row trace exists.
  function sourceLinks(){
    const links=[]
    for(const aid of session.origin?.caseId?session.origin.sourceRefs:[]){
      const anchor=byId.get(aid),artifact=anchor&&byId.get(anchor.artifact)
      if(anchor?.valid&&artifact?.artifactKind==='spec')links.push({anchor,artifact,cps:[]})
    }
    for(const rid of session.draft.requirements||[]){
      const req=byId.get(rid)
      if(req?.kind!=='Requirement')continue
      const cps=session.draft.expected.filter(c=>c.obligationRefs?.some(o=>obligations[o]?.requirementId===rid))
      for(const aid of req.sourceAnchors||[]){
        const anchor=byId.get(aid),artifact=anchor&&byId.get(anchor.artifact)
        if(anchor?.valid&&artifact?.artifactKind==='spec')links.push({anchor,artifact,cps})
      }
    }
    return links
  }
  async function showSource(link){
    if(!isCurrent()){sourceRequest?.abort();status.textContent='版または profile が変わりました。';return}
    sourceRequest?.abort()
    activeSource=link
    const controller=new AbortController();sourceRequest=controller
    const {anchor,artifact}=link,span=anchor.snapshot?.span
    // Resolved spans belong to the current snapshot, including relocated anchors.
    const hash=artifact.hash||anchor.snapshot?.contentHash||artifact.contentHash
    const content=el('pre','原文を読み込み中…');content.style.cssText='white-space:pre-wrap;overflow-wrap:anywhere'
    source.querySelector('[data-part="source-text"]')?.remove();content.dataset.part='source-text'
    source.insertBefore(content,source.children[1]||null)
    if(!hash||!span?.startLine){content.textContent='原文位置は未判定です。';return}
    try{
      const query=new URLSearchParams({artifact:artifact.id,hash,first:String(span.startLine),count:String(Math.min(66,Math.max(1,(span.endLine||span.startLine)-span.startLine+1)))})
      const response=await fetch('/api/v1/source-preview?'+query,{signal:controller.signal,headers:{'X-SAEL-Session':sessionId}})
      if(!response.ok)throw Error(response.status===409?'原文の版が変わりました。':'原文を取得できません。')
      const data=await response.json()
      if(!controller.signal.aborted&&isCurrent())content.textContent=(data.rows||[]).join('\n')
      else if(!controller.signal.aborted)content.textContent='版または profile が変わりました。'
    }catch(error){if(!controller.signal.aborted)content.textContent=error.message}
  }
  function drawSource(){
    sourceRequest?.abort();source.replaceChildren(el('strong','仕様原文'))
    const links=sourceLinks()
    if(!links.length){source.append(el('p','原文参照は未判定です。'));return}
    for(const link of links){
      const b=el('button',link.anchor.id+' · '+link.artifact.path);b.type='button'
      b.onclick=()=>{showSource(link);rememberNavigation()};source.append(b)
      for(const cp of link.cps){
        const jump=el('button',cp.id+' へ');jump.type='button'
        jump.onclick=()=>{view?.select('checkpoint',cp.id);session.log.push({command:'pattern.source.jump',selected:cp.id,ok:true})}
        source.append(jump)
      }
    }
    showSource(links[0])
  }
  let view=null
  function drawTyped(){
    typed.replaceChildren(el('summary','reset / domain / sample / post'))
    for(const name of ['reset','domain','sample','post']){
      const row=el('div'),mode=el('select'),value=el('input'),save=el('button','Draft に設定')
      for(const [id,label] of [['none','未設定'],['free','自由記述'],['typed','型付き JSON']]){
        const option=el('option',label);option.value=id;mode.append(option)
      }
      const prior=session.typedFields[name];mode.value=prior?.mode||'none'
      value.value=prior?(prior.mode==='free'?prior.value:JSON.stringify(prior.value)):''
      save.onclick=()=>{
        try{
          requireCurrent()
          if(mode.value==='typed')setEditorTypedField(session,name,{typed:JSON.parse(value.value)})
          else if(mode.value==='free')setEditorTypedField(session,name,{freeText:value.value})
          else setEditorTypedField(session,name)
          dirty=true;handoff.disabled=true;status.textContent='Draft の補足欄を変更しました。'
        }catch(error){status.textContent=error.message||'型付き値には JSON オブジェクトを指定してください。'}
      }
      row.append(el('span',name+' '),mode,value,save);typed.append(row)
    }
  }
  function external(){
    const out=[]
    for(const t of traces)for(const side of ['from','to']){
      const ep=t[side]
      if(ep?.id===currentId&&ep.fieldId)out.push(['Trace',t.id,ep.fieldId])
    }
    for(const run of evidence)for(const result of run.results||[])
      if(result.patternId===currentId&&result.checkpointId)out.push(['EvidenceRun',run.id,result.checkpointId])
    return out
  }
  function drawToolbar(){
    toolbar.replaceChildren()
    for(const id of commands){
      const c=registry.get(id),b=el('button',c.label);b.disabled=!c.enabledPredicate({})
      b.onclick=async()=>{
        if(!isCurrent()){handoff.disabled=true;status.textContent='版または profile が変わりました。';return}
        if(id==='pattern.row.delete'){
          const impact=deletionImpact(session,session.selected,external())
          if(!impact)return
          deletePreview.replaceChildren(el('strong','削除影響 · '+impact.selection.id))
          deletePreview.hidden=false
          deletePreview.append(el('p','参照 '+impact.references.length+' · 関連義務 '+(impact.obligations.join('、')||'なし')))
          for(const [kind,ref] of impact.references)deletePreview.append(el('p',kind+' '+ref+' → '+impact.selection.id))
          if(!impact.removable)deletePreview.append(el('p','参照を解消するまで削除できません。'))
          const confirm=el('button','削除を確定'),cancel=el('button','取消')
          confirm.disabled=!impact.removable
          cancel.onclick=()=>{deletePreview.hidden=true;deletePreview.replaceChildren()}
          confirm.onclick=async()=>{
            if(!isCurrent()||JSON.stringify(session.selected)!==JSON.stringify(impact.selection)){
              deletePreview.hidden=true;status.textContent='選択または版が変わりました。';return
            }
            const current=deletionImpact(session,session.selected,external())
            if(!current?.removable||JSON.stringify(current)!==JSON.stringify(impact)){
              deletePreview.hidden=true;status.textContent='削除影響が変わりました。再確認してください。';return
            }
            confirm.disabled=true
            const result=await registry.run(id)
            deletePreview.hidden=true;deletePreview.replaceChildren()
            if(result.result?.ok===false)status.textContent=result.result.reason
          }
          deletePreview.append(confirm,cancel)
          return
        }
        const r=await registry.run(id)
        if(id==='pattern.row.obligations'&&r.result?.ok){
          edit.replaceChildren(el('strong','関連義務'))
          for(const o of r.result.obligations)edit.append(el('p',`${o.checkpoint} · ${o.obligation} · ${o.requirementId??UNKNOWN}`))
        }
        if(r.result?.ok===false)status.textContent=r.result.reason+(r.result.refs?' · '+JSON.stringify(r.result.refs):'')
      }
      toolbar.append(b)
    }
  }
  function selectRow(sel){
    if(!isCurrent()){status.textContent='版または profile が変わりました。再読込してください。';return}
    session.selected=sel;edit.replaceChildren();drawToolbar()
    rememberNavigation()
    const row=session.draft[sel.kind==='step'?'stimulus':'expected'].find(r=>r.id===sel.id)
    if(!row)return
    const fields=sel.kind==='step'?['event','action','repeat']:['stimulusRef','timing','expected','observables','obligationRefs']
    for(const field of fields){
      const label=el('label',field+' '),input=el('input')
      input.value=Array.isArray(row[field])?JSON.stringify(row[field]):String(row[field]??'')
      input.onchange=()=>{
        try{
          requireCurrent()
          let value=input.value
          if(['observables','obligationRefs'].includes(field)){value=JSON.parse(value);if(!Array.isArray(value)||value.some(v=>typeof v!=='string'))throw Error()}
          if(field==='repeat'){value=Number(value);if(!Number.isSafeInteger(value)||value<1)throw Error()}
          if(field==='stimulusRef'&&!session.draft.stimulus.some(s=>s.id===value))throw Error()
          if(field==='expected'&&(!value.trim()||/^(tbd|tbc|todo|未定|未確定)$/i.test(value.trim()))){
            delete row.expected;session.tbd[row.id]=['expected']
          }else{
            row[field]=value
            if(field==='expected')delete session.tbd[row.id]
          }
          const model=buildPatternEditorModel(session.draft,{profileId})
          const tr=[...body.querySelectorAll('table[data-kind] tr[data-id]')].find(t=>t.dataset.id===sel.id&&t.closest('table').dataset.kind===sel.kind)
          const item=(sel.kind==='step'?model.steps:model.checkpoints).find(r=>r.id===sel.id)
          if(tr&&item){
            const cells=sel.kind==='step'?[item.id,item.event,item.action,item.repeat??UNKNOWN,item.checkpointIds.join(', ')]:
              [item.id,item.stimulusRef??UNKNOWN,item.timing,item.expected,item.observables.join(', '),item.obligationRefs.join(', '),item.checker]
            cells.forEach((v,i)=>{tr.cells[i].textContent=String(v)})
          }
          dirty=true;handoff.disabled=true;status.textContent='ローカル Draft を変更しました。'
        }catch{status.textContent='入力形式または参照が無効です。';input.value=Array.isArray(row[field])?JSON.stringify(row[field]):String(row[field]??'')}
      }
      label.append(input);edit.append(label,el('br'))
    }
  }
  function draw(){
    handoff.disabled=true
    review.replaceChildren();edit.replaceChildren()
    const model=buildPatternEditorModel(session.draft,{profileId,...editorReviewMetadata(session,traces)})
    view=renderPatternEditor(body,model,{onSelect:selectRow,onJump:r=>{
      const explicit=patternFieldTargets(records,currentId,r.rowId,r.target)
      if(r.target==='source'){
        const cps=r.kind==='checkpoint'?[r.rowId]:session.draft.expected.filter(c=>c.stimulusRef===r.rowId).map(c=>c.id)
        const links=explicit.length?[]:sourceLinks().filter(l=>l.cps.some(c=>cps.includes(c.id)))
        if(links.length===1){showSource(links[0]);rememberNavigation();status.textContent='関連要件の原文を表示しました。';return}
        if(links.length>1){
          status.replaceChildren(document.createTextNode('関連要件の原文を選択してください。'))
          for(const link of links){
            const b=el('button',link.anchor.id+' · '+link.artifact.path)
            b.type='button';b.onclick=()=>{showSource(link);rememberNavigation()};status.append(b)
          }
          return
        }
      }
      const links=explicit
      status.replaceChildren()
      if(!links.length){status.textContent='このフィールドの関連先または原文位置は未解決です。';return}
      status.append(document.createTextNode('登録された原文位置を選択してください。'))
      for(const link of links){
        const b=el('button',link.id+' · '+(link.path||'')+' · '+link.reviewState+
          (link.scope==='artifact'?' · ファイル関連':''))
        b.type='button';b.onclick=async()=>{
          const anchor=byId.get(link.id),artifact=anchor&&byId.get(anchor.artifact)
          if(anchor&&artifact){showSource({anchor,artifact});rememberNavigation()}
          else if(await closeEditor())onAnchor(link.id)
        };status.append(b)
      }
    }})
    if(session.selected)view.select(session.selected.kind,session.selected.id)
    drawToolbar()
  }
  let caseContext=null
  function load(origin=null){
    const p=patterns.find(p=>p.id===select.value)
    if(!p){status.textContent='検証パタンが未登録です。';return}
    currentId=p.id;dirty=!!origin;caseContext=origin;candidate=false
    storeRevision=null;storeBusy=false;storedPresent=false;storedLoaded=false;staleStored=false;rebasing=false;storeGeneration++
    rebaseStored.hidden=true;conflictPanel.replaceChildren()
    previewStored.disabled=true;saveStored.disabled=true
    history=[];historyIndex=-1;activeSource=null;back.disabled=true;forward.disabled=true
    const sourceRefs=[...new Set((p.requirements||[]).flatMap(id=>byId.get(id)?.sourceAnchors||[]))]
    session=origin?createEditorFromCase(p,{revision:p.revision,...origin,context}):
      createEditorSession(p,{revision:p.revision,origin:{sourceRefs},context})
    const savedKey=draftKey(p.id,origin),retained=retainedDrafts.get(savedKey)
    if(retained){
      session=structuredClone(retained);retainedDrafts.delete(savedKey);dirty=true
    }
    originPanel.replaceChildren()
    if(origin){
      originPanel.append(el('strong','組合せからの Draft · '+origin.caseId+' / '+origin.expectationId),
        el('p','原文参照 · '+origin.sourceRefs.join(', ')))
      if(origin.observation)originPanel.append(el('p','組合せの期待候補 · '+origin.observation))
      const back=el('button','組合せ case へ戻る');back.onclick=async()=>{if(await closeEditor())onCase(origin.caseId)};originPanel.append(back)
      originPanel.append(el('p','上の一覧で基準パタンを選択できます。刺激と期待の対応を確認してください。'))
    }
    registry=createCommandRegistry()
    const active=session
    async function issueCoreId(kind,issued){
      requireCurrent()
      const response=await fetch('/api/v1/pattern-editor/issue-id',{method:'POST',headers:{
        'Content-Type':'application/json','X-SAEL-Session':sessionId,'X-SAEL-Confirm':'yes'},
        body:JSON.stringify({snapshotId,patternId:p.id,revision:p.revision,kind,issued})})
      if(!response.ok)throw Error(response.status===409?'版が変わりました。再読み込みしてください。':'ID を発行できません。')
      const result=await response.json()
      requireCurrent()
      if(active!==session||result.snapshotId!==snapshotId||result.revision!==p.revision)throw Error('応答の版が一致しません。')
      return result.id
    }
    registerPatternEditorCommands(registry,session,{obligations,external:external(),issueCoreId,onChange:()=>{dirty=true;draw()}})
    status.textContent=origin?'組合せの参照を保持したローカル Draft を作成しました。':'原本は読み取り専用です。変更はローカル Draft に保持します。'
    draw();drawSource();drawTyped();rememberNavigation();storeAction('load')
  }
  select.onchange=async()=>{
    const next=select.value
    select.value=currentId
    if(next===currentId||await draftDisposition()==='cancel')return
    if(!isCurrent())return
    select.value=next;load(caseContext)
  }
  reviewButton.onclick=()=>{
    if(!session)return
    if(!isCurrent()){handoff.disabled=true;status.textContent='版または profile が変わりました。再読込してください。';return}
    renderReview(review,buildReviewModel(session,{obligations}))
    const diagnostics=validateEditorSession(session,{revision:session.revision,obligations,context,
      requirements:new Set(records.filter(r=>r.kind==='Requirement').map(r=>r.id))})
    review.append(el('p',diagnostics.length?'検査結果 · '+diagnostics.map(d=>d.ruleId+' '+d.id).join(' / '):'参照検査に問題はありません。'))
    handoff.disabled=!!(dirty||candidate)
    review.append(el('p',dirty||candidate?'引継ぎ保留 · 未保存の変更があります。':
      '引継ぎ出力時に現行版の承認・義務・期待値を確認します。実装と実行は未確認です。'))
    const section=el('section'), candidates=relatedPatternCandidates(session.draft,patterns)
    section.append(el('strong','重複候補との比較'))
    section.append(el('p','取得済みパタンから共通義務または同一刺激を持つ先頭20件を比較します。記録上の一致は意味の同等性を保証しません。'))
    if(!candidates.length)section.append(el('p','取得済みパタンに共通義務・同一刺激の候補はありません。'))
    for(const {pattern,comparison} of candidates){
      const detail=el('details')
      detail.append(el('summary',pattern.id+' · '+pattern.title))
      for(const item of comparison){
        const names={method:'検証方法',profiles:'プロファイル',requirements:'要求',viewpoints:'観点',
          preconditions:'前提',stimulus:'刺激',expected:'期待と時点',checkpoints:'チェックポイント対応',
          observables:'観測対象',obligations:'義務'}
        const row=el('div',(names[item.field]||item.field)+' · '+(!item.equal?'相違':item.known?'記録値一致':'未確定'))
        if(!item.equal||!item.known){
          row.append(el('pre','Draft: '+JSON.stringify(item.left,null,2)),
            el('pre',pattern.id+': '+JSON.stringify(item.right,null,2)))
        }
        detail.append(row)
      }
      section.append(detail)
    }
    review.append(section)
  }
  download.onclick=()=>{
    if(!session)return
    if(!isCurrent()){status.textContent='版または profile が変わりました。再読込してください。';return}
    const url=URL.createObjectURL(new Blob([JSON.stringify({context:session.context,expectedRevision:session.revision,pattern:session.draft,origin:session.origin,tbd:session.tbd,typedFields:session.typedFields,changes:buildReviewModel(session).diff},null,2)],{type:'application/json'}))
    const a=el('a');a.href=url;a.download=currentId+'-draft.json';a.click();URL.revokeObjectURL(url)
  }
  handoff.onclick=async()=>{
    if(!isCurrent()||!session||dirty||candidate){status.textContent='現行版の保存済み計画を選択してください。';return}
    const selected=session, id=currentId
    handoff.disabled=true;status.textContent='現行版の引継ぎ条件を確認中…'
    try{
      const response=await request('/api/v1/verification-plan-handoff/'+snapshotId+'/'+id,
        {headers:{'X-SAEL-Session':sessionId}})
      if(!response.ok)throw Error('引継ぎ条件を取得できません。版を確認してください。')
      const data=await response.json()
      if(!isCurrent()||session!==selected||dirty||candidate||
        data.snapshotId!==snapshotId||data.profileId!==profileId)return
      if(!data.ready||!data.package){status.textContent='引継ぎ保留 · '+data.issues.join(' / ');return}
      const url=URL.createObjectURL(new Blob([JSON.stringify(data.package,null,2)],{type:'application/json'}))
      const a=el('a');a.href=url;a.download=id+'-handoff.json';a.click()
      setTimeout(()=>URL.revokeObjectURL(url),1000)
      status.textContent='承認済み計画を出力しました。実装と実行は未確認です。'
    }catch(error){status.textContent=error.message}
    finally{if(isCurrent()&&session===selected&&!dirty&&!candidate)handoff.disabled=false}
  }
  button.onclick=()=>{if(!session)load();dialog.showModal()}
  return {async openFromCase(origin){
    if(!patterns.length)throw Error('基準にする検証パタンが未登録です。')
    // Validate before replacing any existing draft.
    createEditorFromCase(patterns[0],origin)
    if(await draftDisposition()==='cancel'||!isCurrent())return false
    load(origin);if(!dialog.open)dialog.showModal();return true
  }}
}
