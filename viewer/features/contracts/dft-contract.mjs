import {jumpToAnchor} from '../../components/hierarchy.js'
// Renders Core results (dft_contract.py build_view) as table models. No judgement here: unknown stays unknown.
const cell=v=>v===undefined||v===null||v===''||(typeof v==='object'&&!Array.isArray(v))?'unknown':
  Array.isArray(v)?(v.length?v.map(cell).join(', '):'[]'):String(v)
const table=(columns,rows)=>({columns,rows:rows.map(r=>({id:r.id,anchorRef:r.anchorRef,span:r.span,
  reportAnchorRef:typeof r.reportAnchorRef==='string'&&r.reportAnchorRef?r.reportAnchorRef:null,
  rtlAnchorRefs:Array.isArray(r.rtlAnchorRefs)?r.rtlAnchorRefs:[],
  patternAnchorRefs:Array.isArray(r.patternAnchorRefs)?r.patternAnchorRefs:[],
  cells:columns.map(c=>cell(r[c]))}))})
export function dftScopeState(view,context){
  const valid=v=>typeof v==='string'&&v.trim().length>0
  if(![view?.snapshot,view?.profile,context?.snapshot,context?.profile].every(valid))return 'unknown'
  return view.snapshot===context.snapshot&&view.profile===context.profile?'current':'stale'
}
export function dftTables(view){
  if(!view||!view.modes)throw new Error('dft view required')
  return {
    profile:view.profile,snapshot:view.snapshot,
    modes:table(['id','kind','entryConditions','exitConditions','clockRefs','resetRules','scanEnableRule','allowedFunctionalOperations'],view.modes.rows),
    chains:table(['id','modeRef','clockDomainRef','elementCount','phases'],view.chains.rows),
    memories:table(['id','status','testRefs','exclusionReason'],view.memories.rows),
    report:table(['id','memoryRef','result','applicability','execution','exclusionReason'],view.report.rows),
    findings:[...view.modes.findings,...view.chains.findings,...view.memories.findings,...view.report.findings]
  }
}
export function selectDftRow(tables,section,id){
  const row=tables[section]?.rows.find(r=>r.id===id)
  if(!row)return null
  const selection={id:row.id,anchorRef:row.anchorRef??null,span:row.span??null}
  if(row.reportAnchorRef)selection.reportAnchorRef=row.reportAnchorRef
  if(row.rtlAnchorRefs.length)selection.rtlAnchorRefs=row.rtlAnchorRefs
  if(row.patternAnchorRefs.length)selection.patternAnchorRefs=row.patternAnchorRefs
  return selection
}
export function findingTarget(finding,tables){
  const key=finding.id??finding.testRef??finding.memoryRef
  if(!key)return null
  const section=['modes','chains','memories','report'].find(s=>tables[s]?.rows.some(r=>r.id===key))
  return section?{section,id:key}:null
}

export function findingEvidence(finding,tables){
  const target=findingTarget(finding,tables)
  const row=target?tables[target.section].rows.find(r=>r.id===target.id):null
  const anchorRef=finding.anchorRef??row?.anchorRef??null
  return anchorRef?`原文: ${anchorRef}`:'原文anchor未設定'
}

const SECTIONS=[['modes','モード表'],['chains','chain一覧'],['memories','memory割当'],['report','外部DFT報告']]
const UNJUDGED='未判定'
const cellState=(text,stale)=>stale?'stale':text==='unknown'||text==='notRun'?'unknown':text==='stale'?'stale':'known'

// payload: Core `data` of /api/v1/dft-contract; context: the snapshot/profile the screen is pinned to.
export function renderDftContract(host,payload,context,onSelect){
  host.replaceChildren()
  if(!payload||!payload.modes){
    const none=document.createElement('p');none.dataset.status='missing';none.textContent=UNJUDGED;host.append(none);return
  }
  const state=dftScopeState(payload,context)
  const stale=state==='stale'
  host.dataset.state=state
  const head=document.createElement('p')
  head.dataset.role='status'
  head.textContent=stale?'版またはprofileが現在と異なります（古い結果）':
    state==='unknown'?UNJUDGED:`${payload.snapshot} / ${payload.profile}`
  host.append(head)
  const tables=dftTables(payload)
  const choose=(section,id)=>{
    host.querySelectorAll('tr[aria-selected="true"]').forEach(r=>r.removeAttribute('aria-selected'))
    const tr=[...host.querySelectorAll(`table[data-role="${section}"] tr`)].find(r=>r.dataset.id===id)
    if(!tr)return
    tr.setAttribute('aria-selected','true')
    tr.scrollIntoView?.({block:'nearest'})
    host.dataset.selected=id
    const selection=selectDftRow(tables,section,id)
    // The common source viewer is pinned to the current snapshot.
    onSelect?.(section,state==='current'?selection:{id,anchorRef:null,span:null})
  }
  for(const [section,title] of SECTIONS){
    const t=tables[section]
    const h=document.createElement('h4');h.textContent=title;host.append(h)
    const el=document.createElement('table');el.dataset.role=section
    const tr0=el.createTHead().insertRow()
    for(const c of t.columns){const th=document.createElement('th');th.textContent=c;tr0.append(th)}
    const body=el.createTBody()
    for(const row of t.rows){
      const tr=body.insertRow();tr.dataset.id=row.id??''
      tr.onclick=()=>choose(section,row.id)
      t.columns.forEach((c,i)=>{
        const td=tr.insertCell();const text=state==='unknown'?'unknown':row.cells[i]
        td.dataset.field=c;td.dataset.state=cellState(text,stale)
        td.textContent=text==='unknown'?UNJUDGED:text
      })
    }
    host.append(el)
  }
  const list=document.createElement('ul');list.dataset.role='findings'
  for(const f of tables.findings){
    const li=document.createElement('li');li.dataset.code=f.code
    const label=`${f.code}${f.id?': '+f.id:f.memoryRef?': '+f.memoryRef:f.testRef?': '+f.testRef:''}`
    const target=findingTarget(f,tables)
    if(target){
      const link=document.createElement('button');link.type='button';link.dataset.role='finding-link';link.textContent=label
      link.onclick=()=>choose(target.section,target.id)
      li.append(link)
    }else li.textContent=label
    const evidence=document.createElement('span');evidence.dataset.role='finding-evidence'
    evidence.textContent=' '+findingEvidence(f,tables)
    li.append(evidence)
    list.append(li)
  }
  host.append(list)
}

export function setupDftContract(button,{request,snapshot}){
  const dialog=document.createElement('dialog')
  dialog.className='decision-preview'
  dialog.setAttribute('aria-label','DFT契約')
  dialog.innerHTML='<header><strong>DFT契約</strong><button data-close>閉じる</button></header>'+
    '<p>モード表・chain一覧・memory割当・外部DFT報告との比較を表示します。根拠の無い項目は未判定です。</p>'+
    '<label>contract JSON <textarea data-contract rows="6" cols="60"></textarea></label> '+
    '<label>report JSON <textarea data-report rows="4" cols="60"></textarea></label> '+
    '<button data-load>表示</button><p role="status" data-status></p><div data-host></div>'+
    '<button data-open-source disabled>選択行の原文を開く</button> '+
    '<button data-open-report disabled>外部報告の原文を開く</button> '+
    '<select data-rtl-anchor aria-label="RTL原文"></select><button data-open-rtl disabled>RTLを開く</button> '+
    '<select data-pattern-anchor aria-label="検証パタン原文"></select><button data-open-pattern disabled>検証パタンを開く</button>'
  document.body.append(dialog)
  const $=s=>dialog.querySelector(s)
  const returnButton=document.createElement('button')
  returnButton.type='button'
  returnButton.textContent='DFT選択に戻る'
  returnButton.hidden=true
  button.after(returnButton)
  let selection=null,returnSelection=null
  const setAnchors=(type,refs=[])=>{
    const list=$('[data-'+type+'-anchor]')
    list.replaceChildren()
    for(const ref of refs){
      const option=document.createElement('option')
      option.value=ref;option.textContent=ref;list.append(option)
    }
    $('[data-open-'+type+']').disabled=!refs.length
  }
  $('[data-contract]').value=JSON.stringify({profile:snapshot.profileId,snapshot:snapshot.snapshotId,modes:[],chains:[],memories:[],memoryTests:[]})
  const setSelection=sel=>{
    dialog.dataset.selection=sel?sel.id:''
    dialog.dataset.selectionAnchor=sel?.anchorRef??''
    dialog.dataset.reportAnchor=sel?.reportAnchorRef??''
    $('[data-open-source]').disabled=!sel?.anchorRef
    $('[data-open-report]').disabled=!sel?.reportAnchorRef
    setAnchors('rtl',sel?.rtlAnchorRefs)
    setAnchors('pattern',sel?.patternAnchorRefs)
  }
  const openAnchor=anchor=>{
    if(!anchor)return
    returnSelection=selection
    returnButton.hidden=!returnSelection
    dialog.close()
    jumpToAnchor(anchor)
  }
  $('[data-open-source]').onclick=()=>{
    openAnchor(dialog.dataset.selectionAnchor)
  }
  $('[data-open-report]').onclick=()=>{
    openAnchor(dialog.dataset.reportAnchor)
  }
  for(const type of ['rtl','pattern']){
    $('[data-open-'+type+']').onclick=()=>openAnchor($('[data-'+type+'-anchor]').value)
  }
  let active=null
  async function load(restore=null){
    active?.abort()
    const controller=new AbortController();active=controller
    const query=new URLSearchParams({profile:snapshot.profileId,snapshot:snapshot.snapshotId,contract:$('[data-contract]').value})
    if($('[data-report]').value)query.set('report',$('[data-report]').value)
    $('[data-status]').textContent='取得中…'
    try{
      const response=await request('/api/v1/dft-contract?'+query,{signal:controller.signal,headers:{'X-SAEL-Session':snapshot.session||''}})
      const result=await response.json()
      if(!response.ok)throw Error(result.message||'取得できませんでした')
      if(controller.signal.aborted)return
      $('[data-status]').textContent=''
      setSelection(null)
      const host=$('[data-host]')
      renderDftContract(host,result.data,{snapshot:snapshot.snapshotId,profile:snapshot.profileId},
        (section,sel)=>{selection={section,id:sel.id};setSelection(sel)})
      if(restore){
        const table=host.querySelector('table[data-role="'+restore.section+'"]')
        const row=[...(table?.querySelectorAll('tr')||[])].find(r=>r.dataset.id===restore.id)
        row?.click()
      }
    }catch(error){
      if(!controller.signal.aborted){$('[data-status]').textContent=error.message;$('[data-host]').replaceChildren()}
    }
  }
  $('[data-load]').onclick=load
  $('[data-close]').onclick=()=>dialog.close()
  dialog.onclose=()=>{active?.abort();active=null}
  button.onclick=()=>{dialog.showModal();load()}
  returnButton.onclick=()=>{dialog.showModal();load(returnSelection)}
}
