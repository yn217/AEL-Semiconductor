// Draws the Core-built register map view; no address/field rules are decided here.
export function bandColumns(band){
  return (band||[]).map(c=>({label:c.kind==='field'?c.fields[0]:c.kind==='conflict'?c.fields.join('/'):'unspecified',
    span:c.width,msb:c.msb,lsb:c.lsb,kind:c.kind}))
}
export function selectField(view,registerId,fieldName){
  const reg=view&&view.registers&&view.registers[registerId]
  const field=reg&&reg.fields.find(f=>f.name===fieldName)
  if(!field)return null
  const links={}
  for(const k of ['rtl','ral','fw','spec'])links[k]=(field.links||reg.links)[k]
  return {registerId,field:field.name,anchorRef:field.anchorRef,links,
    linkScope:field.linkScope,mirror:reg.values.mirror,actual:reg.values.actual}
}
export function valueText(v,radix){
  return !v||!v.known?'unknown':radix==='dec'?String(v.value):'0x'+v.value.toString(16).toUpperCase()
}
const kinds=['rtl','ral','fw','spec']

async function loadSide(request,snapshot,profileId,link,index=0){
  if(!link||link.status!=='linked'||!link.refs.length)return {state:'unknown',text:'unknown'}
  const target=link.targets?.[index]||{artifactRef:link.refs[index]}
  if(!target.artifactRef)return {state:'unknown',text:'unknown'}
  const query=new URLSearchParams({snapshot:snapshot.snapshotId,profile:profileId,
    start:String(target.startLine||1),end:String(target.endLine||40)})
  try{
    const response=await request('/api/v1/source/'+encodeURIComponent(target.artifactRef)+'?'+query)
    if(!response.ok)return {state:'unresolved',text:'unresolved: '+target.artifactRef}
    const payload=await response.json()
    if(payload.snapshotId!==snapshot.snapshotId||payload.profileId!==profileId)return {state:'unresolved',text:'版またはprofileが一致しません'}
    return {state:'loaded',text:payload.data.text,ref:target.artifactRef}
  }catch{return {state:'unresolved',text:'unresolved: '+link.refs[0]}}
}

export function setupRegisterMap(button,{request,snapshot,profileId}){
  const dialog=document.createElement('dialog')
  dialog.id='register-map-view';dialog.className='decision-preview';dialog.setAttribute('aria-label','レジスタマップ')
  dialog.innerHTML='<header><strong>レジスタマップ (候補)</strong><button data-close>閉じる</button></header>'+
    '<label>表示 <select data-rm-radix><option value="hex">hex</option><option value="dec">dec</option></select></label> '+
    '<label>対象profile <input data-rm-target></label> <button data-rm-load>読込</button>'+
    '<p role="status" data-rm-status></p><div data-rm-table></div><div data-rm-band></div><div data-rm-fields></div>'+
    '<div data-rm-values></div>'+
    '<div data-rm-compare hidden><label>左 <select data-rm-left></select></label> <label>右 <select data-rm-right></select></label> '+
    '<label>左の根拠 <select data-rm-left-target></select></label> <label>右の根拠 <select data-rm-right-target></select></label> '+
    '<button data-rm-run>比較</button><div style="display:flex;gap:8px"><pre data-rm-left-pane></pre><pre data-rm-right-pane></pre></div></div>'
  document.body.append(dialog)
  const q=s=>dialog.querySelector(s)
  const status=q('[data-rm-status]'),left=q('[data-rm-left]'),right=q('[data-rm-right]')
  for(const k of kinds){left.append(new Option(k,k));right.append(new Option(k,k))}
  left.value='spec';right.value='rtl'
  const log=[];dialog.dataset.rmLog='[]'
  let view=null,selected=null,compareGeneration=0
  const record=e=>{log.push(e);dialog.dataset.rmLog=JSON.stringify(log)}
  const radix=()=>q('[data-rm-radix]').value
  const clear=()=>{for(const s of ['[data-rm-table]','[data-rm-band]','[data-rm-fields]','[data-rm-values]'])q(s).replaceChildren();q('[data-rm-compare]').hidden=true;selected=null}

  function showRegister(registerId){
    compareGeneration++
    const reg=view.registers[registerId]
    selected={registerId,field:null}
    const band=q('[data-rm-band]');band.replaceChildren()
    band.dataset.rmRegister=registerId
    for(const c of bandColumns(reg.band)){
      const cell=document.createElement('span')
      cell.dataset.rmCell=c.kind;cell.dataset.rmMsb=c.msb;cell.dataset.rmLsb=c.lsb
      cell.style.cssText='display:inline-block;border:1px solid;padding:2px;margin:1px;min-width:'+(c.span*8)+'px'
      cell.textContent=`[${c.msb}:${c.lsb}] ${c.label}`
      band.append(cell)
    }
    const fields=q('[data-rm-fields]');fields.replaceChildren()
    for(const f of reg.fields){
      const b=document.createElement('button')
      b.dataset.rmField=f.name;b.textContent=`${f.name} ${f.access} reset:${f.reset.known==='full'?valueText({known:true,value:f.reset.value},radix()):f.reset.known}`
      b.addEventListener('click',()=>showField(registerId,f.name))
      fields.append(b)
    }
    for(const finding of reg.findings||[]){
      const p=document.createElement('p');p.dataset.rmFinding=finding.code;p.textContent=finding.code;fields.append(p)
    }
    const values=q('[data-rm-values]')
    values.textContent=`mirror ${valueText(reg.values.mirror,radix())} / actual ${valueText(reg.values.actual,radix())} / match ${reg.values.match===null?'unknown':reg.values.match}`
    values.dataset.rmMirror=valueText(reg.values.mirror,radix());values.dataset.rmActual=valueText(reg.values.actual,radix())
    q('[data-rm-compare]').hidden=true
    record({select:'register',registerId})
  }
  function showField(registerId,name){
    compareGeneration++
    const s=selectField(view,registerId,name)
    if(!s)return
    selected={registerId,field:name,links:s.links}
    q('[data-rm-compare]').hidden=false
    for(const p of ['[data-rm-left-pane]','[data-rm-right-pane]']){q(p).textContent='';delete q(p).dataset.rmState}
    record({select:'field',registerId,field:name})
  }
  async function compare(){
    if(!selected||!selected.field)return
    const generation=++compareGeneration, selection=selected
    const sides=[[left.value,'[data-rm-left-pane]','[data-rm-left-target]'],[right.value,'[data-rm-right-pane]','[data-rm-right-target]']]
    const states=[]
    for(const [kind,sel,targetSel] of sides){
      const link=selection.links[kind], picker=q(targetSel), previous=picker.dataset.kind===kind?picker.value:'0'
      picker.replaceChildren()
      for(const [i,t] of (link?.targets||[]).entries())picker.append(new Option(t.artifactRef+(t.startLine?` L${t.startLine}–${t.endLine}`:' (artifact)'),String(i)))
      picker.dataset.kind=kind;picker.value=previous||'0'
      const r=await loadSide(request,snapshot,profileId,link,Number(picker.value||0))
      if(generation!==compareGeneration)return
      const pane=q(sel);pane.textContent=r.text;pane.dataset.rmState=r.state;pane.dataset.rmKind=kind
      states.push(kind+':'+r.state)
    }
    record({compare:states,registerId:selection.registerId,field:selection.field})
  }
  async function load(){
    clear()
    const query=new URLSearchParams({snapshot:snapshot.snapshotId,profile:profileId,radix:radix()})
    const target=q('[data-rm-target]').value.trim()
    if(target)query.set('targetProfile',target)
    status.textContent='取得中…'
    try{
      const response=await request('/api/v1/register-map?'+query)
      if(!response.ok)throw new Error(response.status===409?'スナップショットを再読込してください':'取得できません')
      const payload=await response.json()
      if(payload.snapshotId!==snapshot.snapshotId||payload.profileId!==profileId)throw new Error('版またはprofileが一致しません')
      view=payload.data
      status.dataset.rmStatus=view.status
      if(view.status!=='ok'){status.textContent=`${view.status}: ${view.reason||''}`;record({load:view.status});return}
      status.textContent=`完了 (${view.provenance||'unspecified'})`
      const table=q('[data-rm-table]')
      for(const row of view.rows){
        const b=document.createElement('button')
        b.dataset.rmRow=row.registerId;b.dataset.rmIndex=row.index;b.dataset.rmAddress=row.addressText
        b.textContent=`${row.addressText} ${row.name}`
        b.addEventListener('click',()=>showRegister(row.registerId))
        table.append(b)
      }
      record({load:'ok',rows:view.rows.length})
    }catch(error){
      status.textContent=error.message;record({error:error.message})
    }
  }
  q('[data-rm-load]').addEventListener('click',load)
  q('[data-rm-run]').addEventListener('click',compare)
  q('[data-close]').addEventListener('click',()=>dialog.close())
  button.addEventListener('click',()=>dialog.showModal?.())
  return {load}
}
