import {request as fetch} from '../../services/connection.mjs'

export function setupUvm(files,snapshot,trigger=null){
  const button=trigger||document.createElement('button');button.textContent='UVM 構造'
  if(!trigger)document.getElementById('evidence-commands').append(button)
  const dialog=document.createElement('dialog');dialog.className='uvm-dialog'
  dialog.setAttribute('aria-label','UVM 構造')
  dialog.innerHTML='<header><strong>UVM 構造</strong><button data-close>閉じる</button></header>'+
    '<p>構文上の宣言と呼出候補。マクロは未展開です。実行時の階層や接続を示す証跡ではありません。</p>'+
    '<div class="uvm-controls"><select data-file aria-label="検証ファイル"></select>'+
    '<select data-kind aria-label="種類"><option value="">全種類</option>'+
    ['class','task','function','covergroup','coverpoint','property','sequence','call','macro'].map(k=>'<option>'+k+'</option>').join('')+
    '</select><input data-search type="search" placeholder="名前・スコープ・役割・呼出引数" maxlength="256"></div>'+
    '<p data-status role="status"></p><div data-rows></div>'+
    '<nav><button data-prev>前へ</button><button data-next>次へ</button></nav>'
  document.body.append(dialog)
  const $=k=>dialog.querySelector('[data-'+k+']')
  const node=(tag,text)=>{const n=document.createElement(tag);n.textContent=text;return n}
  for(const f of files.filter(f=>['uvm','test'].includes(f.artifactKind)&&/\.svh?$/i.test(f.path))){
    const opt=node('option',f.path);opt.value=f.id;$('file').append(opt)
  }
  let offset=0,next=null,ticket=0,timer=null,debounce=null,controller=null
  async function load(start=0){
    clearTimeout(timer)
    controller?.abort();controller=new AbortController()
    const t=++ticket;offset=start
    if(!$('file').value){$('status').textContent='登録済みの検証SVファイルがありません。';return}
    $('status').textContent='構文索引を取得中…';$('rows').replaceChildren()
    $('prev').disabled=$('next').disabled=true
    try{
      const params=new URLSearchParams({offset:String(start),kind:$('kind').value,search:$('search').value})
      const response=await fetch('/api/v1/uvm/'+snapshot.snapshotId+'/'+$('file').value+'?'+params,
        {headers:{'X-SAEL-Session':snapshot.session||''},signal:controller.signal})
      if(!response.ok)throw Error('UVM構造を取得できません。')
      const data=await response.json()
      if(t!==ticket||!dialog.open)return
      if(data.state==='running'||data.state==='busy'){timer=setTimeout(()=>load(start),1000);return}
      if(data.state!=='ready')throw Error(data.message||'構文解析に失敗しました。')
      next=data.nextOffset
      $('status').textContent=data.total+' 件 · syntax_only'+(data.stale?' · 原文変更後':'')+
        (data.conditional?' · 条件付きコンパイル未評価':'')+
        (data.parseDiagnostics?' · 構文診断 '+data.parseDiagnostics+' 件':'')
      $('prev').disabled=!start;$('next').disabled=next===null
      for(const row of data.items){
        const card=node('article','')
        card.append(node('strong',row.kind+' · '+(row.name||'')+' · L'+row.span.startLine),
          node('small',[row.scope,row.label?'label '+row.label:'',row.base?'extends '+row.base:'',row.role,row.category,row.callArguments||row.arguments].filter(Boolean).join(' · ')))
        const artifact=$('file').value
        const jump=node('button','原文へ')
        jump.onclick=()=>{dialog.close();window.dispatchEvent(new CustomEvent('sael:source-jump',{detail:{
          artifact,span:row.span,search:true}}))}
        card.append(jump);$('rows').append(card)
      }
    }catch(e){if(t===ticket)$('status').textContent=e.message}
  }
  button.onclick=()=>{dialog.showModal();load()}
  $('close').onclick=()=>dialog.close()
  dialog.onclose=()=>{ticket++;controller?.abort();clearTimeout(timer);clearTimeout(debounce)}
  $('file').onchange=$('kind').onchange=()=>load()
  $('search').oninput=()=>{clearTimeout(debounce);debounce=setTimeout(()=>load(),200)}
  $('prev').onclick=()=>load(Math.max(0,offset-100))
  $('next').onclick=()=>{if(next!==null)load(next)}
}
