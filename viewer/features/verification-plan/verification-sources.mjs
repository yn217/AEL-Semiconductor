export function setupVerificationSources(button,{request,snapshot}){
  const dialog=document.createElement('dialog');dialog.className='decision-preview'
  dialog.setAttribute('aria-label','検証実装の根拠')
  dialog.innerHTML='<header><strong>検証実装の根拠</strong><button data-close>閉じる</button></header>'+
    '<p>登録された関連と原文位置を表示します。関連の存在は意味一致や実行成功を示しません。</p>'+
    '<form><label>検証パタン ID <input data-pattern required maxlength="128" placeholder="VP-FIFO-002-01"></label> <button>表示</button></form>'+
    '<p data-status role="status"></p><section data-rows></section>'+
    '<nav><button data-prev>前へ</button><button data-next>次へ</button></nav>'
  document.body.append(dialog)
  const $=name=>dialog.querySelector('[data-'+name+']')
  const node=(tag,text)=>{const e=document.createElement(tag);e.textContent=text;return e}
  let controller=null,offset=0,following=null,pattern=''
  async function load(start=0){
    controller?.abort();controller=new AbortController();const signal=controller.signal
    $('status').textContent='取得中…';$('rows').replaceChildren()
    $('prev').disabled=$('next').disabled=true
    try{
      const query=new URLSearchParams({snapshot:snapshot.snapshotId,pattern,offset:String(start)})
      const response=await request('/api/v1/verification-source-inventory?'+query,{
        signal,headers:{'X-SAEL-Session':snapshot.session||''}})
      const result=await response.json()
      if(!response.ok)throw Error(result.message||'取得できませんでした。')
      if(signal.aborted)return
      if(result.snapshotId!==snapshot.snapshotId)throw Error('snapshot が変更されました。')
      const data=result.data;offset=start;following=data.next
      $('status').textContent=data.total+' 件 · '+data.profileId+' · 構文・関連の確認用'
      for(const item of data.items){
        const row=node('article','')
        row.append(node('strong',item.traceId+' · '+(item.checkpointId||'パタン全体')),
          node('p',item.relation+' · '+(item.path||item.artifactId||'未解決')+' · '+item.reviewState))
        for(const anchor of item.anchors){
          const jump=node('button',anchor.id+' · L'+anchor.span.startLine)
          jump.onclick=()=>{
            dialog.close()
            window.dispatchEvent(new CustomEvent('sael:source-jump',{detail:{artifact:item.artifactId,
              span:anchor.span,search:true,relatedIds:[pattern]}}))
          }
          row.append(jump)
        }
        if(!item.anchors.length)row.append(node('p','原文位置未解決'))
        $('rows').append(row)
      }
      $('prev').disabled=!offset;$('next').disabled=following===null
    }catch(error){if(!signal.aborted)$('status').textContent=error.message}
  }
  dialog.querySelector('form').onsubmit=e=>{e.preventDefault();pattern=$('pattern').value.trim();load()}
  $('prev').onclick=()=>load(Math.max(0,offset-50))
  $('next').onclick=()=>{if(following!==null)load(following)}
  $('close').onclick=()=>dialog.close()
  dialog.onclose=()=>controller?.abort()
  button.onclick=()=>dialog.showModal()
  dialog.showModal()
}
