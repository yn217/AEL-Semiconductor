// 68章 6.1 PatternEditor layout. Only explicit fields and explicit references are used.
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
export function renderPatternEditor(root,model,{onJump=()=>{}}={}){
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
