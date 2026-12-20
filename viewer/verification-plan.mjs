const labels={not_assessed:'未評価',candidate:'候補',applicable:'適用',NA:'承認済み対象外',conflict:'競合'}

export function setupVerificationPlan(button,{request,snapshot,openRequirement}){
  const dialog=document.createElement('dialog')
  dialog.className='decision-preview verification-plan'
  dialog.setAttribute('aria-label','検証計画の観点一覧')
  dialog.innerHTML='<header><strong>検証計画 · 観点適用一覧</strong><button data-close>閉じる</button></header>'+
    '<p>leaf 要求の受入条件と17観点を表示します。義務の承認状態を参照します。検証実行や網羅性の証明は含みません。</p>'+
    '<p role="status"></p><div class="decision-scroll"><table><thead></thead><tbody></tbody></table></div>'+
    '<nav><button data-prev>前へ</button><span data-page></span><button data-next>次へ</button></nav>'+
    '<section data-detail aria-label="選択した観点"></section>'
  document.body.append(dialog)
  const $=selector=>dialog.querySelector(selector)
  let controller=null,history=[],cursor=null,following=null
  async function page(token){
    controller?.abort()
    const active=new AbortController()
    controller=active;cursor=token;following=null
    $('tbody').replaceChildren();$('thead').replaceChildren();$('[data-detail]').replaceChildren()
    $('[data-prev]').disabled=!history.length;$('[data-next]').disabled=true
    $('[data-page]').textContent=(history.length+1)+' ページ'
    $('[role=status]').textContent='検証計画を取得中…'
    const query=new URLSearchParams({profile:snapshot.profileId,snapshot:snapshot.snapshotId,limit:'25'})
    if(token)query.set('cursor',token)
    try{
      const response=await request('/api/v1/verification-plan?'+query,{
        signal:active.signal,headers:{'X-SAEL-Session':snapshot.session||''}})
      const result=await response.json()
      if(!response.ok)throw Error(result.message||'取得できませんでした')
      if(active.signal.aborted)return
      if(result.snapshotId!==snapshot.snapshotId)throw Error('版が変わりました。再読み込みしてください。')
      const data=result.data
      $('[role=status]').textContent='受入条件 '+data.total+' · 分母 '+data.denominator+' 観点セル · '+
        Object.entries(data.counts).map(([key,n])=>(labels[key]||key)+' '+n).join(' / ')
      const header=document.createElement('tr')
      for(const name of ['要求 / 受入条件',...data.viewpoints]){
        const th=document.createElement('th');th.textContent=name;header.append(th)
      }
      $('thead').append(header)
      for(const row of data.rows){
        const tr=document.createElement('tr'), first=document.createElement('td'), link=document.createElement('button')
        link.textContent=row.requirementId+' / '+row.acceptanceId
        link.onclick=()=>{dialog.close();openRequirement(row.requirementId)}
        first.append(link);tr.append(first)
        for(const cell of row.cells){
          const td=document.createElement('td'), control=document.createElement('button')
          control.textContent=labels[cell.state]||cell.state
          control.setAttribute('aria-label',row.requirementId+' '+row.acceptanceId+' '+cell.viewpoint+' '+control.textContent)
          control.onclick=()=>{
            const detail=$('[data-detail]');detail.replaceChildren()
            const title=document.createElement('strong');title.textContent=row.requirementId+' / '+row.acceptanceId+' · '+cell.viewpoint
            detail.append(title)
            if(!cell.obligations.length){const p=document.createElement('p');p.textContent='登録義務なし';detail.append(p)}
            for(const ob of cell.obligations){
              const p=document.createElement('p')
              p.textContent=ob.id+' · '+ob.applicability+' · '+(ob.reviewed?'承認確認済み':'要確認')+' · '+ob.reason
              detail.append(p)
            }
          }
          td.append(control);tr.append(td)
        }
        $('tbody').append(tr)
      }
      following=result.nextCursor;$('[data-next]').disabled=!following
    }catch(error){if(!active.signal.aborted)$('[role=status]').textContent=error.message}
  }
  $('[data-close]').onclick=()=>dialog.close()
  dialog.onclose=()=>controller?.abort()
  $('[data-prev]').onclick=()=>{if(history.length)page(history.pop())}
  $('[data-next]').onclick=()=>{if(following){history.push(cursor);page(following)}}
  button.onclick=()=>{history=[];dialog.showModal();page(null)}
}
