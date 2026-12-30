// Keep required-but-unobserved checkpoints visible, including those that
// disappeared from the new plan. A change of status is not a sign-off.
function indexRun(run){
  const required=new Set(Array.isArray(run?.requiredCheckpointIds)?run.requiredCheckpointIds:[])
  const observed=new Map()
  let invalid=0
  for(const cp of Array.isArray(run?.checkpoints)?run.checkpoints:[]){
    if(typeof cp?.id!=='string'||!cp.id.trim()){invalid++;continue}
    observed.set(cp.id,observed.has(cp.id)?'duplicate':cp.status||'unknown')
  }
  return {required,observed,invalid}
}

export function checkpointChanges(current,baseline){
  const left=indexRun(baseline),right=indexRun(current)
  const ids=new Set([...right.required,...right.observed.keys(),...left.required,...left.observed.keys()])
  const rows=[],attention=[]
  for(const id of ids){
    const before=left.observed.get(id),after=right.observed.get(id)
    const wasRequired=left.required.has(id),required=right.required.has(id)
    const row={id,before,after,wasRequired,required}
    rows.push(row)
    if(after!=='pass'||(baseline&&(before!==after||required!==wasRequired)))attention.push(row)
  }
  return {rows,attention,invalid:left.invalid+right.invalid}
}

function cell(status,required){
  const label=status==='duplicate'?'重複記録':status??'記録なし'
  return required?label+' · 必須':label
}

export function checkpointTable(current,baseline,node,openEvidence){
  const {rows,attention,invalid}=checkpointChanges(current,baseline)
  const section=node('section','')
  section.className='regression-checkpoints'
  section.append(node('h4',baseline?'チェックポイント比較':'チェックポイント結果'))
  if(invalid)section.append(node('p','ID 不明の記録 '+invalid+' 件は比較できません。'))
  if(!rows.length){section.append(node('p','チェックポイントの記録なし'));return section}
  const toggle=node('button','差分・要確認 '+attention.length+' / '+rows.length)
  const table=node('table',''),nav=node('div',''),evidence=node('div','')
  let filtered=attention.length>0&&attention.length<rows.length
  function page(start){
    const items=filtered?attention:rows
    toggle.setAttribute('aria-pressed',String(filtered))
    toggle.disabled=attention.length===0||attention.length===rows.length
    table.replaceChildren();nav.replaceChildren();evidence.replaceChildren()
    const head=node('tr','')
    head.append(node('th','チェックポイント'))
    if(baseline)head.append(node('th','基準 '+(baseline.runId??'未記録')))
    head.append(node('th',(baseline?'最新 ':'選択 ')+(current.runId??'未記録')))
    table.append(head)
    for(const row of items.slice(start,start+25)){
      const tr=node('tr',''),name=node('td',row.id)
      const parts=typeof row.id==='string'&&/^([A-Z][A-Z0-9_-]{0,159})\/([A-Z][A-Z0-9_-]{0,159})$/.exec(row.id)
      if(openEvidence&&parts){
        const button=node('button',row.id)
        button.title='このチェックポイントの全 Run 証跡を確認'
        button.onclick=()=>{
          const host=node('div',''),heading=node('h4',row.id+' · 登録済みの全 Run')
          heading.tabIndex=-1
          evidence.replaceChildren(heading,host);heading.focus()
          openEvidence(host,parts[1],parts[2])
        }
        name.replaceChildren(button)
      }
      tr.append(name)
      if(baseline)tr.append(node('td',cell(row.before,row.wasRequired)))
      tr.append(node('td',cell(row.after,row.required)))
      if(row.after==='fail')tr.dataset.result='fail'
      else if(row.after!=='pass'||(baseline&&(row.before!==row.after||row.wasRequired!==row.required)))tr.dataset.result='review'
      table.append(tr)
    }
    if(items.length>25){
      const prev=node('button','前の25件'),next=node('button','次の25件')
      prev.disabled=start===0;next.disabled=start+25>=items.length
      prev.onclick=()=>page(start-25);next.onclick=()=>page(start+25)
      nav.append(prev,node('span',(start+1)+'–'+Math.min(items.length,start+25)+' / '+items.length),next)
    }
  }
  toggle.onclick=()=>{filtered=!filtered;page(0)}
  section.append(toggle,table,nav,evidence)
  if(baseline)section.append(node('small','記録された結果を比較しています。再試行の PASS だけでは修正完了を判定できません。'))
  page(0)
  return section
}
