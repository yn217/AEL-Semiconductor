// Core owns the comparison. This view never treats a declaration match as RTL proof.
export function setupHwfw(button,{request,snapshot,jump}){
  const dialog=document.createElement('dialog')
  dialog.id='hwfw-consistency-view';dialog.className='decision-preview'
  dialog.setAttribute('aria-label','HW/FW レジスタ照合')
  dialog.innerHTML='<header><strong>HW/FW レジスタ照合</strong><button data-close>閉じる</button></header>'+
    '<label>登録済みモデル ID <input data-artifact placeholder="空欄は合成例"></label> '+
    '<button data-load>読込</button> <label>シナリオ <select data-scenario></select></label>'+
    '<p role="status" data-status></p><table><thead><tr><th>対象</th><th>項目</th><th>HW</th><th>FW</th><th>判定</th><th>根拠</th></tr></thead>'+
    '<tbody data-rows></tbody></table><p>宣言の静的比較。RTL動作とFW実行は未確認。</p>'
  document.body.append(dialog)
  const q=s=>dialog.querySelector(s), select=q('[data-scenario]'), status=q('[data-status]')
  let scenarios=[],controller=null,generation=0,provenance=''
  function draw(){
    const rows=q('[data-rows]');rows.replaceChildren()
    const model=scenarios.find(s=>s.id===select.value)
    if(!model)return
    status.textContent=provenance+' · '+model.id
    for(const f of model.findings){
      const row=document.createElement('tr')
      for(const value of [f.ref,f.kind,f.expected,f.observed,f.status]){
        const cell=document.createElement('td')
        cell.textContent=value==null?'unknown':typeof value==='object'?JSON.stringify(value):String(value)
        row.append(cell)
      }
      const links=document.createElement('td')
      for(const [side,refs] of [['HW',f.hwRefs],['FW',f.fwRefs]])for(const ref of refs||[]){
        const link=document.createElement('button');link.textContent=side+' '+ref
        link.addEventListener('click',async()=>{
          if(await jump(ref))dialog.close()
          else status.textContent='根拠anchorを解決できません: '+ref
        });links.append(link)
      }
      row.append(links)
      rows.append(row)
    }
  }
  async function load(){
    controller?.abort();controller=new AbortController()
    const current=++generation
    select.replaceChildren();q('[data-rows]').replaceChildren();status.textContent='取得中…'
    const query=new URLSearchParams({snapshot:snapshot.snapshotId,profile:snapshot.profileId})
    const artifact=q('[data-artifact]').value.trim()
    if(artifact)query.set('artifact',artifact)
    try{
      const response=await request('/api/v1/hwfw-consistency?'+query,{signal:controller.signal,
        headers:{'X-SAEL-Session':snapshot.session||''}})
      if(!response.ok)throw Error('照合モデルを取得できません。 ('+response.status+')')
      const payload=await response.json()
      if(current!==generation)return
      if(payload.snapshotId!==snapshot.snapshotId||payload.profileId!==snapshot.profileId)
        throw Error('版またはprofileが一致しません。')
      scenarios=payload.data.scenarios;provenance=payload.data.provenance
      for(const s of scenarios)select.add(new Option(s.id,s.id))
      draw()
    }catch(error){if(current===generation&&!controller.signal.aborted)status.textContent=error.message}
  }
  select.addEventListener('change',draw);q('[data-load]').addEventListener('click',load)
  q('[data-close]').addEventListener('click',()=>dialog.close())
  dialog.addEventListener('close',()=>{generation++;controller?.abort()})
  button.addEventListener('click',()=>{dialog.showModal();void load()})
}
