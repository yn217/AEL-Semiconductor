// 68章 6.1 PatternEditor layout. Only explicit fields and explicit references are used.
import {createEditorSession,registerPatternEditorCommands,buildReviewModel,renderReview} from './pattern-editor-commands.mjs'
import {createCommandRegistry} from '../../state/command-registry.mjs'
import {relatedPatternCandidates} from './pattern-comparison.mjs'
import {patternHandoff} from './pattern-handoff.mjs'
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
      const anchors=record?.kind==='Anchor'?[record]:record?.kind==='Artifact'?
        records.filter(r=>r.kind==='Anchor'&&r.artifact===record.id):[]
      for(const anchor of anchors){
        const artifact=byId.get(anchor.artifact)
        if(!anchor.valid||!artifact)continue
        if(target==='sva'&&artifact.artifactKind!=='sva')continue
        if(target==='source'&&artifact.artifactKind==='sva')continue
        found.set(anchor.id,{id:anchor.id,path:artifact.path,span:anchor.snapshot?.span,
          reviewState:trace.reviewState,scope:record.kind==='Artifact'?'artifact':'anchor'})
      }
    }
  }
  return [...found.values()]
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
  const center=el('section');center.dataset.part='tables';center.append(steps,cps)
  root.replaceChildren(header,pre,center,detail)
  return {select}
}

export function setupPatternWorkbench(button,{records,profileId,onAnchor=()=>{}}){
  const dialog=el('dialog');dialog.className='decision-preview';dialog.id='pattern-workbench'
  dialog.style.cssText='width:min(1200px,94vw);max-width:94vw;max-height:90vh;overflow:auto'
  const head=el('header');head.append(el('strong','検証パタン作成'),el('button','閉じる'))
  head.lastChild.onclick=()=>dialog.close()
  const select=el('select'), status=el('p'), toolbar=el('div'), body=el('section'), edit=el('section'), review=el('section')
  const reviewButton=el('button','レビュー'),download=el('button','Draft を出力')
  const handoff=el('button','実装引継ぎを出力')
  handoff.disabled=true
  status.setAttribute('role','status')
  const patterns=records.filter(r=>r.kind==='VerificationPattern')
  const obligations=Object.fromEntries(records.filter(r=>r.kind==='VerificationObligation').map(r=>[r.id,r]))
  const traces=records.filter(r=>r.kind==='Trace')
  for(const p of patterns){const o=el('option',p.id+' · '+p.title);o.value=p.id;select.append(o)}
  dialog.append(head,select,reviewButton,download,handoff,status,toolbar,body,edit,review);document.body.append(dialog)
  let session=null, registry=null, dirty=false, currentId=null
  const commands=['pattern.row.add','pattern.row.duplicate','pattern.row.move-up','pattern.row.move-down','pattern.row.delete']
  function external(){
    const out=[]
    for(const t of traces)for(const side of ['from','to']){
      const ep=t[side]
      if(ep?.id===currentId&&ep.fieldId)out.push(['Trace',t.id,ep.fieldId])
    }
    return out
  }
  function drawToolbar(){
    toolbar.replaceChildren()
    for(const id of commands){
      const c=registry.get(id),b=el('button',c.label);b.disabled=!c.enabledPredicate({})
      b.onclick=async()=>{const r=await registry.run(id);if(r.result?.ok===false)status.textContent=r.result.reason}
      toolbar.append(b)
    }
  }
  function selectRow(sel){
    session.selected=sel;edit.replaceChildren();drawToolbar()
    const row=session.draft[sel.kind==='step'?'stimulus':'expected'].find(r=>r.id===sel.id)
    if(!row)return
    const fields=sel.kind==='step'?['event','action','repeat']:['stimulusRef','timing','expected','observables','obligationRefs']
    for(const field of fields){
      const label=el('label',field+' '),input=el('input')
      input.value=Array.isArray(row[field])?JSON.stringify(row[field]):String(row[field]??'')
      input.onchange=()=>{
        try{
          let value=input.value
          if(['observables','obligationRefs'].includes(field)){value=JSON.parse(value);if(!Array.isArray(value)||value.some(v=>typeof v!=='string'))throw Error()}
          if(field==='repeat'){value=Number(value);if(!Number.isSafeInteger(value)||value<1)throw Error()}
          if(field==='stimulusRef'&&!session.draft.stimulus.some(s=>s.id===value))throw Error()
          row[field]=value;dirty=true;handoff.disabled=true;status.textContent='ローカル Draft を変更しました。'
        }catch{status.textContent='入力形式または参照が無効です。';input.value=Array.isArray(row[field])?JSON.stringify(row[field]):String(row[field]??'')}
      }
      label.append(input);edit.append(label,el('br'))
    }
  }
  function draw(){
    handoff.disabled=true
    review.replaceChildren();edit.replaceChildren()
    const model=buildPatternEditorModel(session.draft,{profileId})
    const view=renderPatternEditor(body,model,{onSelect:selectRow,onJump:r=>{
      const links=patternFieldTargets(records,currentId,r.rowId,r.target)
      status.replaceChildren()
      if(!links.length){status.textContent='このフィールドの関連先または原文位置は未解決です。';return}
      status.append(document.createTextNode('登録された原文位置を選択してください。'))
      for(const link of links){
        const b=el('button',link.id+' · '+(link.path||'')+' · '+link.reviewState+
          (link.scope==='artifact'?' · ファイル関連':''))
        b.type='button';b.onclick=()=>{dialog.close();onAnchor(link.id)};status.append(b)
      }
    }})
    if(session.selected)view.select(session.selected.kind,session.selected.id)
    drawToolbar()
  }
  function load(){
    const p=patterns.find(p=>p.id===select.value)
    if(!p){status.textContent='検証パタンが未登録です。';return}
    currentId=p.id;dirty=false
    session=createEditorSession(p,{revision:p.revision,origin:{sourceRefs:[]}})
    registry=createCommandRegistry()
    registerPatternEditorCommands(registry,session,{obligations,external:external(),onChange:()=>{dirty=true;draw()}})
    status.textContent='原本は読み取り専用です。変更はローカル Draft に保持します。'
    draw()
  }
  select.onchange=()=>{
    if(dirty&&!window.confirm('現在のローカル Draft を破棄して切り替えますか？')){select.value=currentId;return}
    load()
  }
  reviewButton.onclick=()=>{
    if(!session)return
    renderReview(review,buildReviewModel(session,{obligations}))
    const transfer=patternHandoff(session.draft,{profileId,dirty,obligations})
    handoff.disabled=!transfer.ready
    review.append(el('p',transfer.ready?'承認済み計画を実装へ引継ぎ可能です。実装と実行は未確認です。':
      '引継ぎ保留 · '+transfer.issues.join(' / ')))
    const section=el('section'), candidates=relatedPatternCandidates(session.draft,patterns)
    section.append(el('strong','重複候補との比較'))
    section.append(el('p','共通義務を持つ登録済みパタンの先頭20件を比較します。記録上の一致は意味の同等性を保証しません。'))
    if(!candidates.length)section.append(el('p','共通義務の候補はありません。義務未設定のパタンは比較対象外です。'))
    for(const {pattern,comparison} of candidates){
      const detail=el('details')
      detail.append(el('summary',pattern.id+' · '+pattern.title))
      for(const item of comparison){
        const row=el('div',item.field+' · '+(item.equal?'一致':'相違'))
        if(!item.equal){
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
    const url=URL.createObjectURL(new Blob([JSON.stringify({expectedRevision:session.revision,pattern:session.draft},null,2)],{type:'application/json'}))
    const a=el('a');a.href=url;a.download=currentId+'-draft.json';a.click();URL.revokeObjectURL(url)
  }
  handoff.onclick=()=>{
    const transfer=patternHandoff(session?.draft,{profileId,dirty,obligations})
    if(!transfer.ready){handoff.disabled=true;status.textContent=transfer.issues.join(' / ');return}
    const url=URL.createObjectURL(new Blob([JSON.stringify(transfer.package,null,2)],{type:'application/json'}))
    const a=el('a');a.href=url;a.download=currentId+'-handoff.json';a.click()
    setTimeout(()=>URL.revokeObjectURL(url),1000)
  }
  button.onclick=()=>{if(!session)load();dialog.showModal()}
}
