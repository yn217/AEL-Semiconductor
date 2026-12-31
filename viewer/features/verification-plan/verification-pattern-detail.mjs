// Renders the Core verdict of /api/v1/verification-pattern-detail. No judgement here: unknown stays 未判定.
const UNJUDGED='未判定'
const STATUS_TEXT={pass:'pass',fail:'fail',incomplete:'incomplete',na:'NA'}
const state=(known,stale)=>stale?'stale':known?'known':'unknown'

export function renderPatternVerdict(host,payload,context,onSelect,onSource){
  host.replaceChildren()
  if(!payload||!Array.isArray(payload.checkpoints)){
    const none=document.createElement('p');none.dataset.status='missing';none.textContent=UNJUDGED;host.append(none);return
  }
  const stale=payload.snapshotId!==context.snapshot||payload.profileId!==context.profile
  host.dataset.state=stale?'stale':'current'
  const head=document.createElement('p');head.dataset.role='status'
  head.textContent=stale?'版またはprofileが現在と異なります（古い結果）':`${payload.snapshotId} / ${payload.profileId}`
  host.append(head)
  const verdict=document.createElement('p');verdict.dataset.role='verdict'
  const text=STATUS_TEXT[payload.status]
  verdict.dataset.state=state(text!==undefined,stale)
  verdict.dataset.value=text===undefined?'unknown':text
  verdict.textContent=`${text===undefined?UNJUDGED:text}: ${payload.reason??''}`
  host.append(verdict)
  const el=document.createElement('table');el.dataset.role='checkpoints'
  const tr0=el.createTHead().insertRow()
  for(const c of ['id','required','result','freshness','counted']){const th=document.createElement('th');th.textContent=c;tr0.append(th)}
  const body=el.createTBody()
  for(const cp of payload.checkpoints){
    const tr=body.insertRow();tr.dataset.id=cp.id
    tr.onclick=()=>{
      host.querySelectorAll('tr[aria-selected="true"]').forEach(r=>r.removeAttribute('aria-selected'))
      tr.setAttribute('aria-selected','true')
      host.dataset.selected=cp.id
      onSelect?.({id:cp.id})
    }
    const cells={id:cp.id,required:cp.required?'必須':'任意',result:cp.result,freshness:cp.freshness,counted:cp.counted??UNJUDGED}
    for(const [field,value] of Object.entries(cells)){
      const td=tr.insertCell();td.dataset.field=field
      td.textContent=value
      td.dataset.state=stale||cp.mismatch?'stale':field==='counted'&&cp.counted==null?'unknown':'known'
      if(field==='id'&&!stale&&!cp.mismatch){
        for(const [key,label] of [['sourceAnchorRefs','原文'],['checkerAnchorRefs','SVA'],['scoreboardAnchorRefs','scoreboard']]){
          for(const ref of cp[key]||[]){
            const link=document.createElement('button');link.type='button';link.textContent=label+' · '+ref
            link.onclick=e=>{e.stopPropagation();onSource?.(ref)};td.append(link)
          }
        }
      }
    }
    if(cp.mismatch)tr.dataset.mismatch='true'
  }
  host.append(el)
}

export function setupPatternVerdict(button,{request,snapshot,jump}){
  const dialog=document.createElement('dialog')
  dialog.className='decision-preview'
  dialog.setAttribute('aria-label','検証パタン判定')
  dialog.innerHTML='<header><strong>検証パタン判定</strong><button data-close>閉じる</button></header>'+
    '<p>必須checkpointの結果と鮮度を別々に表示します。根拠の無い判定は未判定です。</p>'+
    '<label>checkpoints JSON <textarea data-checkpoints rows="6" cols="60">[]</textarea></label> '+
    '<button data-load>表示</button><p role="status" data-status></p><div data-host></div>'
  document.body.append(dialog)
  const $=s=>dialog.querySelector(s)
  let active=null
  async function load(){
    active?.abort()
    const controller=new AbortController();active=controller
    const query=new URLSearchParams({profile:snapshot.profileId,snapshot:snapshot.snapshotId,checkpoints:$('[data-checkpoints]').value})
    $('[data-status]').textContent='取得中…'
    try{
      const response=await request('/api/v1/verification-pattern-detail?'+query,{signal:controller.signal,headers:{'X-SAEL-Session':snapshot.session||''}})
      const result=await response.json()
      if(!response.ok)throw Error(result.message||'取得できませんでした')
      if(controller.signal.aborted)return
      $('[data-status]').textContent=''
      renderPatternVerdict($('[data-host]'),result.data,{snapshot:snapshot.snapshotId,profile:snapshot.profileId},
        sel=>{dialog.dataset.selection=sel.id},ref=>{dialog.close();jump?.(ref)})
    }catch(error){
      if(!controller.signal.aborted){$('[data-status]').textContent=error.message;$('[data-host]').replaceChildren()}
    }
  }
  $('[data-load]').onclick=load
  $('[data-close]').onclick=()=>dialog.close()
  dialog.onclose=()=>{active?.abort();active=null}
  button.onclick=()=>{dialog.showModal();load()}
}
