import {changeNoticeKey,validChangeNotice} from '../../services/connection.mjs'
import {bindTextHistory} from '../../state/text-history.mjs'
import {threeWayChanges} from '../spec-rtl/three-way-diff.mjs'
import {createCanonicalDecisionFields} from './decision-record-fields.mjs'

// Local draft editor for canonical DecisionTable records. Source records are read-only.
export function openDecisionRecordEditor({tableId,snapshot,request=fetch,onSaved=()=>{}}){
  const dialog=document.createElement('dialog')
  dialog.setAttribute('aria-label','決定表レコード候補')
  dialog.style.cssText='width:min(900px,94vw);max-height:92vh;overflow:auto'
  const make=(tag,text='')=>{const el=document.createElement(tag);el.textContent=text;return el}
  const title=make('h2','決定表候補 · '+tableId),status=make('p'),text=make('textarea')
  status.setAttribute('role','status');text.setAttribute('aria-label','決定表候補 JSON')
  text.style.cssText='width:100%;height:36vh;font-family:monospace'
  const reason=make('input'),save=make('button','候補を保存'),rebase=make('button','現行版と照合して再設定')
  reason.placeholder='変更理由';reason.setAttribute('aria-label','変更理由')
  const comparison=make('details'),summary=make('summary','基準版・現行版・候補の差分'),diff=make('pre')
  comparison.append(summary,diff);comparison.hidden=true
  const preview=make('button','保存候補を評価'),next=make('button','次の評価ページ'),output=make('pre')
  const reload=make('button','最新版を再読込'),close=make('button','閉じる'),controller=new AbortController()
  reload.hidden=true
  let draft=null,dirty=false,saving=false,offset=0
  rebase.hidden=true;save.disabled=preview.disabled=next.disabled=true
  const history=bindTextHistory(text,()=>{dirty=true;preview.disabled=next.disabled=true})
  const fields=createCanonicalDecisionFields(text)
  dialog.append(title,status,comparison,fields,text,history.undo,history.redo,reason,save,rebase,preview,next,reload,close,output)
  document.body.append(dialog);dialog.showModal()
  const headers={'X-SAEL-Session':snapshot.session||''}
  const query=extra=>new URLSearchParams({snapshot:snapshot.snapshotId,table:tableId,...extra})
  async function read(extra={}){
    const response=await request('/api/v1/decision-record-draft?'+query(extra),{signal:controller.signal,headers})
    if(!response.ok)throw Error('候補を取得できません。対象版を確認してください。')
    return response.json()
  }
  function show(d){
    reload.hidden=true;draft={...d,rebase:false};text.value=JSON.stringify(d.table,null,2);history.reset(text.value);dirty=false
    status.textContent='候補版 '+d.revision+' · '+(d.stale?'元の版が変更されています。':'未承認')
    comparison.hidden=true
    rebase.hidden=!d.stale;save.disabled=d.stale
    if(d.stale){
      comparison.hidden=false
      if(d.sourceBase&&d.currentSource){
        const changes=threeWayChanges(JSON.stringify(d.sourceBase,null,2),JSON.stringify(d.currentSource,null,2),text.value)
        diff.textContent=changes.map(c=>`L${c.startLine}–${c.endLine} · ${c.state}\n旧版: ${c.base}\n現行: ${c.current}\n候補: ${c.draft}`).join('\n')||'差分なし'
      }else diff.textContent='旧基準版の内容が保存されていません。現行版を別途確認してください。'
    }
    preview.disabled=!d.revision||d.stale;next.disabled=true;output.textContent='';offset=0
  }
  text.oninput=reason.oninput=()=>{dirty=true;preview.disabled=next.disabled=true}
  rebase.onclick=()=>{
    if(!draft?.stale)return
    try{
      if(!confirm('基準版と現行版を確認しましたか？ 候補の内容は自動統合されません。'))return
      const table=JSON.parse(text.value);table.baseSnapshotId=snapshot.snapshotId;table.lifecycle='draft'
      text.value=JSON.stringify(table,null,2);history.record(text.value)
      draft.baseDigest=draft.currentBaseDigest;draft.stale=false;draft.rebase=true;dirty=true
      comparison.hidden=true;rebase.hidden=true;save.disabled=false;status.textContent='候補を現行版と照合し、変更理由を入力してください。'
    }catch{status.textContent='JSONを確認してください。'}
  }
  save.onclick=async()=>{
    if(!draft||saving)return
    try{
      if(fields.hasPending())throw Error('構造編集の入力を候補 JSON に反映してください。')
      const table=JSON.parse(text.value)
      if(!reason.value.trim())throw Error('変更理由を入力してください。')
      saving=true;save.disabled=close.disabled=true;text.disabled=reason.disabled=true;fields.inert=true
      const response=await request('/api/v1/decision-record-draft',{method:'POST',signal:controller.signal,
        headers:{...headers,'Content-Type':'application/json','X-SAEL-Confirm':'yes'},
        body:JSON.stringify({snapshotId:snapshot.snapshotId,tableId,baseDigest:draft.baseDigest,
          revision:draft.revision,table,reason:reason.value,rebase:!!draft.rebase})})
      if(response.status===409){reload.hidden=false;throw Error('版が変わりました。入力内容を確認して再読込してください。')}
      if(!response.ok)throw Error('形式または参照を確認してください。')
      const saved=await response.json();show(saved);reason.value='';onSaved(saved)
    }catch(error){status.textContent=error.message}
    finally{saving=false;close.disabled=text.disabled=reason.disabled=false;fields.inert=false;save.disabled=!!draft?.stale}
  }
  async function evaluate(start){
    if(!draft?.revision||dirty)return
    preview.disabled=next.disabled=true
    try{
      const page=await read({revision:String(draft.revision),start:String(start)})
      output.textContent=JSON.stringify(page.rows.map(row=>({selections:row.selections,cells:row.cells})),null,2)
      offset=page.nextStart??page.next??null
      status.textContent='保存候補の評価 · '+(start+1)+'–'+(start+page.rows.length)+' / '+page.total+' · 未承認'
      next.disabled=offset==null
    }catch(error){status.textContent=error.message}
    finally{preview.disabled=false}
  }
  preview.onclick=()=>void evaluate(0);next.onclick=()=>{if(offset!=null)void evaluate(Number(offset))}
  close.onclick=()=>dialog.close()
  dialog.addEventListener('cancel',event=>{if(saving||dirty&&!confirm('未保存の変更を破棄しますか？'))event.preventDefault();else dirty=false})
  const revoke=()=>{dirty=false;text.value=reason.value='';controller.abort();if(dialog.open)dialog.close()}
  const external=event=>{
    if(event.key!==changeNoticeKey||!validChangeNotice(event.newValue))return
    reload.hidden=false;status.textContent='別タブで保存されました。編集中の内容は保持しています。'
  }
  window.addEventListener('storage',external)
  reload.onclick=async()=>{
    if(saving||dirty&&!confirm('未保存の変更を破棄して最新版を読み込みますか？'))return
    saving=true;reload.disabled=close.disabled=text.disabled=reason.disabled=save.disabled=true
    try{await read().then(show)}
    catch(error){status.textContent=error.message}
    finally{
      saving=false;reload.disabled=close.disabled=text.disabled=reason.disabled=false
      save.disabled=!!draft?.stale
    }
  }
  window.addEventListener('sael:permission-revoked',revoke,{once:true})
  dialog.addEventListener('close',()=>{
    if(dirty&&!confirm('未保存の変更を破棄しますか？')){dialog.showModal();return}
    window.removeEventListener('storage',external);window.removeEventListener('sael:permission-revoked',revoke)
    controller.abort();dialog.remove()
  })
  void read().then(show,error=>{if(!controller.signal.aborted)status.textContent=error.message})
  return dialog
}
