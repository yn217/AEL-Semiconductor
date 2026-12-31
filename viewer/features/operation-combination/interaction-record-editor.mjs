import {changeNoticeKey,validChangeNotice} from '../../services/connection.mjs'
import {threeWayChanges} from '../spec-rtl/three-way-diff.mjs'
import {createInteractionEditor} from './interaction-editor.mjs'

// Edit a canonical interaction as a local, unapproved record.
export function openInteractionRecordEditor({id,snapshot,request,onSaved}){
  const make=(tag,text='')=>{const el=document.createElement(tag);el.textContent=text;return el}
  const dialog=make('dialog'),title=make('h2','動作組合せ候補 · '+id),status=make('p')
  dialog.setAttribute('aria-label','動作組合せレコード候補')
  dialog.style.cssText='width:min(900px,94vw);max-height:92vh;overflow:auto'
  status.setAttribute('role','status')
  const field=make('textarea'),reason=make('input'),save=make('button','候補を保存')
  const form=make('section'),raw=make('label','ケース JSON')
  raw.hidden=true;raw.append(field)
  const structured=createInteractionEditor(form,field)
  const comparison=make('details'),summary=make('summary','全候補の基準版・現行版・候補の差分'),diff=make('pre')
  comparison.append(summary,diff);comparison.hidden=true
  const reload=make('button','最新版を再読込'),rebase=make('button','現行版と照合して再設定'),close=make('button','閉じる')
  reload.hidden=true
  field.setAttribute('aria-label','動作組合せ JSON');field.style.cssText='width:100%;height:40vh;font-family:monospace'
  reason.placeholder='変更理由';reason.setAttribute('aria-label','変更理由')
  save.disabled=true;rebase.hidden=true
  dialog.append(title,status,comparison,form,raw,reason,save,rebase,reload,close);document.body.append(dialog);dialog.showModal()
  const controller=new AbortController(),headers={'X-SAEL-Session':snapshot.session||''}
  let context=null,dirty=false,saving=false,rebasing=false,reviewed=[]
  dialog.addEventListener('input',()=>{dirty=true})
  dialog.addEventListener('change',()=>{dirty=true})
  async function load(){
    const query=new URLSearchParams({snapshot:snapshot.snapshotId,case:id})
    const response=await request('/api/v1/interaction-record-draft?'+query,{signal:controller.signal,headers})
    if(!response.ok)throw Error('候補を取得できません。')
    reload.hidden=true;dirty=rebasing=false;reviewed=[];context=await response.json();field.value=JSON.stringify(context.case,null,2)
    structured.load(context.case,context.operations||{})
    status.textContent='候補版 '+context.revision+' · '+(context.stale?'元の版が変更されています。':'未承認')
    save.disabled=!!context.stale;rebase.hidden=!context.stale
    if(context.stale){
      comparison.hidden=false
      const items=[...(context.rebaseItems||[])]
      if(!items.some(item=>item.id===id))items.push({id,base:context.currentSource,current:context.currentSource,candidate:context.case})
      diff.textContent=items.map(item=>{
        if(!item.base||!item.current)return item.id+' · 基準版または現行版がありません。別途確認してください。'
        const changes=threeWayChanges(...[item.base,item.current,item.candidate].map(v=>JSON.stringify(v,null,2)))
        return item.id+'\n'+(changes.map(c=>`L${c.startLine}–${c.endLine} · ${c.state}\n旧版: ${c.base}\n現行: ${c.current}\n候補: ${c.draft}`).join('\n')||'差分なし')
      }).join('\n\n')
      reviewed=items.map(item=>item.id)
    }
  }
  rebase.onclick=()=>{
    try{
      if(!confirm('表示された全候補の差分を確認しましたか？ 自動統合は行いません。'))return
      const record=structured.read();record.baseSnapshotId=snapshot.snapshotId;record.lifecycle='draft'
      field.value=JSON.stringify(record,null,2);structured.load(record,context.operations||{});context.baseDigest=context.currentBaseDigest
      rebasing=dirty=true;save.disabled=false;rebase.hidden=true;comparison.hidden=true
      status.textContent='他の候補も現行版で参照を再検査します。'
    }catch{status.textContent='JSONを確認してください。'}
  }
  save.onclick=async()=>{
    if(!context||saving)return
    try{
      const record=structured.read()
      if(record.id!==id||!reason.value.trim())throw Error('IDと変更理由を確認してください。')
      saving=true;form.inert=true;save.disabled=close.disabled=field.disabled=reason.disabled=true
      const response=await request('/api/v1/interaction-record-draft',{method:'POST',signal:controller.signal,
        headers:{...headers,'Content-Type':'application/json','X-SAEL-Confirm':'yes'},
        body:JSON.stringify({snapshotId:snapshot.snapshotId,baseDigest:context.baseDigest,
          revision:context.revision,case:record,reason:reason.value,rebase:rebasing,reviewed:rebasing?reviewed:undefined})})
      if(response.status===409){reload.hidden=false;throw Error('版が変わりました。入力内容を確認して再読込してください。')}
      if(!response.ok)throw Error('形式と参照を確認してください。')
      const saved=await response.json();dirty=false;onSaved(saved);dialog.close()
    }catch(error){status.textContent=error.message}
    finally{saving=false;form.inert=false;save.disabled=close.disabled=field.disabled=reason.disabled=false}
  }
  close.onclick=()=>{if(!saving&&(!dirty||confirm('未保存の変更を破棄しますか？'))){dirty=false;dialog.close()}}
  dialog.addEventListener('cancel',event=>{if(saving||dirty&&!confirm('未保存の変更を破棄しますか？'))event.preventDefault();else dirty=false})
  const revoke=()=>{dirty=false;field.value=reason.value='';controller.abort();if(dialog.open)dialog.close()}
  const external=event=>{
    if(event.key!==changeNoticeKey||!validChangeNotice(event.newValue))return
    reload.hidden=false;status.textContent='別タブで保存されました。編集中の内容は保持しています。'
  }
  window.addEventListener('storage',external)
  reload.onclick=async()=>{
    if(saving||dirty&&!confirm('未保存の変更を破棄して最新版を読み込みますか？'))return
    saving=true;reload.disabled=close.disabled=field.disabled=reason.disabled=save.disabled=true
    try{await load()}
    catch(error){status.textContent=error.message}
    finally{
      saving=false;reload.disabled=close.disabled=field.disabled=reason.disabled=false
      save.disabled=!!context?.stale
    }
  }
  window.addEventListener('sael:permission-revoked',revoke,{once:true})
  dialog.addEventListener('close',()=>{controller.abort();window.removeEventListener('storage',external);window.removeEventListener('sael:permission-revoked',revoke);dialog.remove()})
  void load().catch(error=>{if(!controller.signal.aborted)status.textContent=error.message})
}
