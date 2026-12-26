export function setupHumanReview(button,{request,snapshot}){
  const d=document.createElement('dialog');d.className='decision-preview'
  d.style.cssText='width:min(1000px,94vw);max-width:94vw;max-height:90vh;overflow:auto'
  d.setAttribute('aria-label','人間レビュー')
  d.innerHTML='<header><strong>人間レビュー</strong> <button data-close>閉じる</button></header>'+
    '<p>ローカルポリシーに登録された担当者による判断を記録します。閲覧だけでは承認されません。</p>'+
    '<label>範囲 <select data-scope></select></label> <label>指標 <select data-metric></select></label> '+
    '<button data-load>取得</button><p role="status" data-status></p>'+
    '<div style="display:grid;grid-template-columns:1fr 1fr;gap:1rem"><section style="max-height:50vh;overflow:auto">'+
    '<div data-list></div><button data-prev>前へ</button> <button data-next>次へ</button></section>'+
    '<section><pre data-detail style="white-space:pre-wrap"></pre><label>担当者 <input data-actor></label>'+
    '<label>判断 <select data-decision><option>APPROVE</option><option>REJECT</option><option>REQUEST_REANALYSIS</option>'+
    '<option>REQUEST_SPEC_CHANGE</option><option>REQUEST_EVIDENCE</option><option>REOPEN</option></select></label>'+
    '<label>理由 <textarea data-reason></textarea></label><button data-preview>判断を確認</button> '+
    '<button data-commit disabled>記録</button></section></div>'
  document.body.append(d)
  const $=s=>d.querySelector(s), status=$('[data-status]'), sc=$('[data-scope]'), metric=$('[data-metric]')
  let offset=0,next=null,chosen,token,seq=0
  const opt=(s,id,label)=>{const o=document.createElement('option');o.value=id;o.textContent=label;s.append(o)}
  async function get(mode,params){
    const q=new URLSearchParams({snapshot:snapshot.snapshotId,mode,...params})
    const r=await request('/api/v1/coverage-dashboard?'+q,{headers:{'X-SAEL-Session':snapshot.session||''}})
    if(!r.ok)throw Error('指標一覧を取得できません。')
    return (await r.json()).data
  }
  async function post(operation,payload){
    const r=await request('/api/v1/human-review-action',{method:'POST',headers:{'Content-Type':'application/json',
      'X-SAEL-Session':snapshot.session||'','X-SAEL-Confirm':'yes'},body:JSON.stringify({snapshot:snapshot.snapshotId,scope:sc.value,operation,payload})})
    if(!r.ok){const e=await r.json().catch(()=>({}));throw Error(e.error||'操作を完了できません ('+r.status+')')}
    return (await r.json()).data
  }
  function clear(){token=null;$('[data-commit]').disabled=true}
  async function metrics(){
    clear();metric.replaceChildren()
    if(!sc.value)return
    const data=await get('overview',{scope:sc.value})
    for(const c of data.cards)for(const s of c.snapshots)if(s.status==='PUBLISHED')opt(metric,s.snapshotId,c.family+' '+s.axis)
  }
  async function load(){
    const id=++seq;clear();chosen=null;$('[data-detail]').textContent='';$('[data-list]').replaceChildren()
    status.textContent='取得中…'
    try{
      if(!sc.options.length){
        const data=await get('overview',{})
        for(const s of data.scopes)opt(sc,s.scopeId,s.scopeId)
        await metrics()
      }
      if(!metric.value){status.textContent='公開済み指標がありません。';return}
      const data=await post('page',{metric:metric.value,offset})
      if(id!==seq)return
      for(const row of data.items){
        const b=document.createElement('button');b.textContent=row.target+' · '+row.state
        b.style.display='block';b.onclick=()=>{chosen=row;clear();$('[data-detail]').textContent=JSON.stringify(row,null,2)}
        $('[data-list]').append(b)
      }
      next=data.nextOffset;$('[data-next]').disabled=next==null;$('[data-prev]').disabled=!offset
      status.textContent='Policy '+data.policy+(data.fresh?'':' · STALE')
    }catch(e){if(id===seq)status.textContent=e.message}
  }
  $('[data-preview]').onclick=async()=>{
    clear();if(!chosen){status.textContent='対象を選択してください。';return}
    const payload={metric:metric.value,target:chosen.target,version:chosen.version,actor:$('[data-actor]').value,
      decision:$('[data-decision]').value,reason:$('[data-reason]').value,key:crypto.randomUUID()}
    try{const r=await post('preview',payload);token={...payload,previewDigest:r.previewDigest}
      status.textContent='記録予定 '+r.state;$('[data-commit]').disabled=false}catch(e){status.textContent=e.message}
  }
  $('[data-commit]').onclick=async()=>{if(!token)return;const p=token;clear()
    try{await post('commit',p);await load()}catch(e){status.textContent=e.message}}
  for(const s of ['[data-actor]','[data-reason]','[data-decision]'])$(s).oninput=clear
  sc.onchange=async()=>{offset=0;try{await metrics();load()}catch(e){status.textContent=e.message}}
  metric.onchange=()=>{offset=0;load()}
  $('[data-load]').onclick=()=>{offset=0;load()}
  $('[data-prev]').onclick=()=>{offset=Math.max(0,offset-50);load()}
  $('[data-next]').onclick=()=>{if(next!=null){offset=next;load()}}
  $('[data-close]').onclick=()=>d.close()
  d.addEventListener('close',()=>{seq++;clear()})
  button.onclick=()=>{d.showModal();load()};button.onclick()
}
