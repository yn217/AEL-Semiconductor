import {request as fetch} from './connection.mjs'

// The catalog is independent of the current detail page. Only the selected
// pattern is hydrated in the workbench.
export function setupPatternCatalog(button,{snapshot,owner,select}){
  const dialog=document.createElement('dialog')
  dialog.className='pattern-catalog-dialog'
  dialog.setAttribute('aria-label','検証パタン一覧')
  dialog.innerHTML='<header><strong>検証パタン一覧</strong><button type="button" data-close>閉じる</button></header>'+
    '<form><label>検索 <input name="q" maxlength="128" placeholder="ID・タイトル・手法"></label><button>検索</button></form>'+
    '<p role="status"></p><div class="pattern-catalog-scroll"><table><thead><tr></tr></thead><tbody></tbody></table></div>'+
    '<nav><button data-prev>前へ</button><button data-next>次へ</button></nav>'
  document.body.append(dialog)
  const status=dialog.querySelector('[role=status]'), body=dialog.querySelector('tbody')
  const head=dialog.querySelector('thead tr'), input=dialog.querySelector('input')
  let requirement=null, query='', sort='id', desc=false, start=0, next=null, controller=null
  const columns=[['id','ID',160],['title','タイトル',200],['method','手法',110],
    ['profiles','Profile',120],['preconditions','前提（先頭2件）',180],['stimulus','刺激（先頭2件）',180],
    ['expected','期待結果',250],['verification','実装・実行証跡',220],['lifecycle','状態',100]]
  function headers(){
    head.replaceChildren()
    for(const [key,label,width] of columns){
      const th=document.createElement('th');th.style.width=width+'px';th.scope='col'
      const title=document.createElement(['id','title','method'].includes(key)?'button':'span')
      title.textContent=label+(sort===key?(desc?' ↓':' ↑'):'')
      if(title.tagName==='BUTTON'){
        title.type='button';title.onclick=()=>{desc=sort===key?!desc:false;sort=key;start=0;headers();load()}
        th.setAttribute('aria-sort',sort===key?(desc?'descending':'ascending'):'none')
      }
      const handle=document.createElement('span');handle.className='catalog-resize';handle.tabIndex=0
      handle.setAttribute('role','separator');handle.setAttribute('aria-label',label+' 列幅')
      handle.setAttribute('aria-orientation','vertical')
      handle.onkeydown=e=>{if(e.key==='ArrowLeft'||e.key==='ArrowRight'){
        e.preventDefault();th.style.width=Math.max(70,th.getBoundingClientRect().width+(e.key==='ArrowRight'?16:-16))+'px'
      }}
      handle.onpointerdown=e=>{e.preventDefault();handle.setPointerCapture(e.pointerId)
        const x=e.clientX,w=th.getBoundingClientRect().width
        handle.onpointermove=ev=>{th.style.width=Math.max(70,w+ev.clientX-x)+'px'}
        handle.onlostpointercapture=()=>{handle.onpointermove=null}
      }
      th.append(title,handle);head.append(th)
    }
  }
  async function load(){
    controller?.abort();const request=controller=new AbortController()
    status.textContent='取得中…';body.replaceChildren()
    dialog.querySelector('[data-prev]').disabled=true;dialog.querySelector('[data-next]').disabled=true
    try{
      const params=new URLSearchParams({q:query,sort,desc:desc?'1':'0',start:String(start)})
      const response=await fetch('/api/browse/'+snapshot.snapshotId+'/pattern-catalog/'+requirement+'?'+params,{signal:request.signal})
      if(!response.ok)throw Error('パタン一覧を取得できません。')
      const page=await response.json();if(request.signal.aborted)return
      next=page.next;status.textContent=requirement+' · '+page.total+' 件'+(page.items.length?' · '+(start+1)+'–'+(start+page.items.length):'')
      for(const item of page.items){
        const tr=document.createElement('tr')
        for(const [key] of columns){
          const td=document.createElement('td')
          if(key==='id'){
            const link=document.createElement('button');link.textContent=item.id
            link.onclick=async()=>{
              if(owner()!==requirement){status.textContent='対象要求が変わりました。開き直してください。';return}
              link.disabled=true
              try{if(await select(item.id,requirement))dialog.close()}
              catch(error){status.textContent=error.message}
              finally{link.disabled=false}
            }
            td.append(link)
          }else if(key==='verification'){
            const labels={pass:'PASS',fail:'FAIL',not_run:'未実行',stale:'旧版',demo:'DEMO',
              blocked:'保留',inconclusive:'判定不能',multiple:'複数実行'}
            const v=item.verification
            td.textContent='承認済み実装リンク '+v.approvedImplementationLinks+' · '+
              (Object.entries(v.checkpointStates).map(([state,count])=>(labels[state]||state)+' '+count).join(' / ')||'期待なし')
            td.title='チェックポイント別の状態件数。カバレッジは要求単位の測定を参照。'
          }else td.textContent=Array.isArray(item[key])?item[key].join(' / ')+(key==='expected'&&item.expectedCount>2?' …':''):item[key]
          tr.append(td)
        }
        body.append(tr)
      }
      dialog.querySelector('[data-prev]').disabled=start===0
      dialog.querySelector('[data-next]').disabled=next===null
    }catch(error){if(!request.signal.aborted)status.textContent=error.message}
  }
  button.onclick=()=>{requirement=owner();if(!requirement)return
    query='';input.value='';start=0;sort='id';desc=false;headers();dialog.showModal();load()}
  dialog.querySelector('[data-close]').onclick=()=>dialog.close()
  dialog.addEventListener('close',()=>controller?.abort())
  dialog.querySelector('form').onsubmit=e=>{e.preventDefault();query=input.value.trim();start=0;load()}
  dialog.querySelector('[data-prev]').onclick=()=>{start=Math.max(0,start-50);load()}
  dialog.querySelector('[data-next]').onclick=()=>{if(next!==null){start=next;load()}}
}
