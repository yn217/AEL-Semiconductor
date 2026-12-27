import {jumpToAnchor} from '../../components/hierarchy.js'
// Renders Core results (dft_contract.py build_view) as table models. No judgement here: unknown stays unknown.
const cell=v=>v===undefined||v===null||v===''||(typeof v==='object'&&!Array.isArray(v))?'unknown':Array.isArray(v)?v.join(', '):String(v)
const table=(columns,rows)=>({columns,rows:rows.map(r=>({id:r.id,anchorRef:r.anchorRef,span:r.span,cells:columns.map(c=>cell(r[c]))}))})
export function dftTables(view){
  if(!view||!view.modes)throw new Error('dft view required')
  return {
    profile:view.profile,snapshot:view.snapshot,
    modes:table(['id','kind','entryConditions','exitConditions','clockRefs','resetRules','scanEnableRule'],view.modes.rows),
    chains:table(['id','modeRef','clockDomainRef','elementCount','phases'],view.chains.rows),
    memories:table(['id','status','testRefs','exclusionReason'],view.memories.rows),
    report:table(['id','memoryRef','result','applicability','execution','exclusionReason'],view.report.rows),
    findings:[...view.modes.findings,...view.chains.findings,...view.memories.findings,...view.report.findings]
  }
}
export function selectDftRow(tables,section,id){
  const row=tables[section]?.rows.find(r=>r.id===id)
  return row?{id:row.id,anchorRef:row.anchorRef??null,span:row.span??null}:null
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
  const stale=payload.snapshot!==context.snapshot||payload.profile!==context.profile
  host.dataset.state=stale?'stale':'current'
  const head=document.createElement('p')
  head.dataset.role='status'
  head.textContent=stale?'版またはprofileが現在と異なります（古い結果）':`${payload.snapshot} / ${payload.profile}`
  host.append(head)
  const tables=dftTables(payload)
  const choose=(section,id)=>{
    host.querySelectorAll('tr[aria-selected="true"]').forEach(r=>r.removeAttribute('aria-selected'))
    const tr=[...host.querySelectorAll(`table[data-role="${section}"] tr`)].find(r=>r.dataset.id===id)
    if(!tr)return
    tr.setAttribute('aria-selected','true')
    tr.scrollIntoView?.({block:'nearest'})
    host.dataset.selected=id
    onSelect?.(section,selectDftRow(tables,section,id))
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
        const td=tr.insertCell();const text=row.cells[i]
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
    '<button data-open-source disabled>選択行の原文を開く</button>'
  document.body.append(dialog)
  const $=s=>dialog.querySelector(s)
  $('[data-contract]').value=JSON.stringify({profile:snapshot.profileId,snapshot:snapshot.snapshotId,modes:[],chains:[],memories:[],memoryTests:[]})
  const setSelection=sel=>{
    dialog.dataset.selection=sel?sel.id:''
    dialog.dataset.selectionAnchor=sel?.anchorRef??''
    $('[data-open-source]').disabled=!sel?.anchorRef
  }
  $('[data-open-source]').onclick=()=>{
    const anchor=dialog.dataset.selectionAnchor
    if(!anchor)return
    dialog.close()
    jumpToAnchor(anchor)
  }
  let active=null
  async function load(){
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
      renderDftContract($('[data-host]'),result.data,{snapshot:snapshot.snapshotId,profile:snapshot.profileId},
        (section,sel)=>setSelection(sel))
    }catch(error){
      if(!controller.signal.aborted){$('[data-status]').textContent=error.message;$('[data-host]').replaceChildren()}
    }
  }
  $('[data-load]').onclick=load
  $('[data-close]').onclick=()=>dialog.close()
  dialog.onclose=()=>{active?.abort();active=null}
  button.onclick=()=>{dialog.showModal();load()}
}
