import {parseTimingChart,timingWindow,timingDensity,timingValueAt,timingAdjacentChange,createTimingMarkers} from './timing-chart.mjs'
import {readTimingSource} from './timing-source.mjs'
import {previewSegments} from './candidate-compare.mjs'
import {request} from './connection.mjs'

export function setupTimingChart({files=[],searchRtl,requirementContext=()=>null,jumpToSource=()=>{},jumpToRtl=()=>{},session=''},trigger=null){
  const button=trigger||document.createElement('button')
  button.textContent='Timing Chart'
  if(!trigger)document.getElementById('evidence-commands').append(button)
  const panel=document.createElement('dialog')
  panel.className='wave-panel'
  panel.setAttribute('aria-label','Timing Chart 読み取り')
  panel.innerHTML='<header><strong>Timing Chart · 仕様図</strong><button data-close>閉じる</button></header>'+
    '<p>ローカルの tcd v2 を読み取り専用で表示します。時刻はチャートの source-time です。実測証跡ではありません。</p>'+
    '<label>登録済みチャート <select data-registered></select></label>'+
    '<label>ローカルファイル <input data-file type="file" accept=".tcd,.json,application/json"></label>'+
    '<p data-status role="status"></p><section data-context></section><details data-notes hidden>'+
    '<summary>チャート注記</summary><div></div></details><div class="wave-layout"><aside>'+
    '<label>信号検索 <input data-search type="search"></label><div data-list></div>'+
    '<button data-more hidden>次の信号</button><div data-chosen></div></aside>'+
    '<main><form data-window><label>開始 source-time <input data-start value="0" inputmode="numeric"></label>'+
    '<label>終了 source-time <input data-end value="1" inputmode="numeric"></label><button>表示</button></form>'+
    '<div class="wave-canvas"><canvas></canvas></div><div class="wave-controls">'+
    '<button type="button" data-prev-change>前の変化</button><label>カーソル source-time '+
    '<input data-cursor type="number" min="0" step="0.5"></label>'+
    '<button type="button" data-next-change>次の変化</button></div><p data-values role="status"></p>'+
    '<form data-marker-form><label>マーカー名 <input data-marker-name maxlength="64" required></label>'+
    '<button data-add-marker>カーソルを記録</button></form><div data-markers aria-label="時刻マーカー"></div>'+
    '<section data-rtl-compare hidden><strong data-rtl-title></strong><p>指定RTL内の文字列一致です。コメントも対象で、関連付けは未確認です。</p>'+
    '<label>ファイル絞込み <input data-rtl-filter type="search"></label><label>RTL <select data-rtl-file></select></label>'+
    '<button data-rtl-search>一致を検索</button><button data-rtl-next disabled>次の結果</button>'+
    '<p data-rtl-status role="status"></p><div data-rtl-results></div><pre class="timing-spec-preview" data-rtl-preview></pre>'+
    '<button data-rtl-open disabled>RTL原文へ</button></section></main></div>'
  document.body.append(panel)
  const $=name=>panel.querySelector('[data-'+name+']')
  const canvas=panel.querySelector('canvas'),ctx=canvas.getContext('2d')
  const base=document.createElement('canvas')
  const chosen=new Map()
  const markers=createTimingMarkers()
  let chart=null,offset=0,ticket=0,cursor=null,geometry=null,controller=null,contextController=null,sourceLabel=''
  let rtlController=null,rtlTerm='',rtlNext=null,rtlTarget=null,rtlPreviewTicket=0
  const rtlFiles=files.filter(f=>f.artifactKind==='rtl'&&/^[a-f0-9]{64}$/.test(f.hash||''))
  function element(tag,text){const e=document.createElement(tag);e.textContent=text;return e}
  const sources=files.filter(f=>f.artifactKind==='timing'&&/^[a-f0-9]{64}$/.test(f.hash||'')&&
    Number.isSafeInteger(f.lines)&&f.lines>0&&f.lines<=200000)
  const placeholder=element('option','選択してください');placeholder.value='';$('registered').append(placeholder)
  for(const file of sources){const option=element('option',file.path);option.value=file.id;$('registered').append(option)}
  $('registered').disabled=!sources.length
  function list(){
    const box=$('list'), query=$('search').value.toLowerCase()
    box.replaceChildren()
    const matches=(chart?.signals||[]).filter(s=>(s.name+' '+s.id).toLowerCase().includes(query))
    for(const s of matches.slice(offset,offset+100)){
      const add=element('button',s.name+' · '+s.type)
      add.onclick=()=>{if(chosen.size<32){chosen.set(s.id,s);render()}}
      box.append(add)
    }
    $('more').hidden=offset+100>=matches.length
  }
  function render(){
    const selection=$('chosen');selection.replaceChildren()
    for(const s of chosen.values()){
      const remove=element('button',s.name+' ×')
      remove.onclick=()=>{chosen.delete(s.id);render()}
      selection.append(remove)
      const term=s.source||s.name
      if(/^[A-Za-z_][A-Za-z0-9_$]*$/.test(term)){
        const jump=element('button','RTL 名を検索 · '+term)
        jump.onclick=()=>{panel.close();searchRtl(term)}
        selection.append(jump)
        const compare=element('button','RTL照合 · '+term)
        compare.onclick=()=>{resetRtl();rtlTerm=term;$('rtl-compare').hidden=false
          $('rtl-title').textContent='RTL文字列照合 · '+term;fillRtlFiles()}
        selection.append(compare)
      }
    }
    const a=$('start').value,b=$('end').value,start=Number(a),end=Number(b)
    if(!/^\d+$/.test(a)||!/^\d+$/.test(b)||!Number.isSafeInteger(start)||
        !Number.isSafeInteger(end)||end<=start||(chart&&end>chart.end)){
      $('status').textContent='有効な source-time 区間を指定してください。';return
    }
    const width=Math.max(480,canvas.parentElement.clientWidth),height=Math.max(70,32+chosen.size*42)
    const dpr=window.devicePixelRatio||1
    canvas.style.width=width+'px';canvas.style.height=height+'px'
    canvas.width=width*dpr;canvas.height=height*dpr;ctx.scale(dpr,dpr)
    ctx.fillStyle='#111b25';ctx.fillRect(0,0,width,height);ctx.font='12px monospace'
    const label=180,px=t=>label+(Number(t)-start)/(end-start)*(width-label-12)
    ctx.fillStyle='#b6c8d4'
    for(let i=0;i<=5;i++){
      const t=start+(end-start)*i/5
      ctx.fillText(String(Math.round(t)),Math.min(px(t),width-60),15)
    }
    let row=0,budget=5000,limited=false,dense=false
    for(const s of chosen.values()){
      const y=26+row++*42
      ctx.fillStyle='#dceaf2';ctx.fillText(s.name.slice(-24),5,y+20)
      if(s.clock&&!budget){limited=true;continue}
      const window=timingWindow(s,start,end,Math.max(1,budget))
      if(!s.clock&&window.validBefore!==null){
        dense=true
        const pixels=Math.min(4096,Math.max(1,Math.floor(width-label-12)))
        for(const bucket of timingDensity(s,start,end,pixels)){
          const x=label+bucket.pixel*(width-label-12)/pixels
          ctx.strokeStyle=bucket.hasX?'#f3aa56':bucket.hasZ?'#bd9aff':'#58d9aa'
          ctx.beginPath();ctx.moveTo(x,y+5);ctx.lineTo(x,y+29);ctx.stroke()
        }
        continue
      }
      budget=Math.max(0,budget-window.changes.length)
      if(window.validBefore!==null)limited=true
      if(s.type==='event'){
        for(const [time,value] of window.changes){
          const x=px(time)
          ctx.strokeStyle='#efae58';ctx.beginPath();ctx.moveTo(x,y+4);ctx.lineTo(x,y+32);ctx.stroke()
          if(width-x>30){ctx.fillStyle='#dceaf2';ctx.fillText(value,x+3,y+20,Math.max(1,width-x-6))}
        }
        continue
      }
      const points=[[start,window.initial],...window.changes.map(([t,v])=>[Number(t),v])]
      const stop=window.validBefore===null?end:Number(window.validBefore)
      for(let i=0;i<points.length;i++){
        const [t,v]=points[i],right=i+1<points.length?points[i+1][0]:stop
        if(right<=t)continue
        ctx.strokeStyle=v===null?'#83929c':'#58d9aa';ctx.beginPath()
        if(['binary','clock','logic','pulse'].includes(s.type)&&(v==='0'||v==='1')){
          const level=y+(v==='1'?5:29)
          ctx.moveTo(px(t),y+5);ctx.lineTo(px(t),y+29);ctx.moveTo(px(t),level);ctx.lineTo(px(right),level)
        }else{
          ctx.rect(px(t),y+7,px(right)-px(t),21)
          if(px(right)-px(t)>25){ctx.fillStyle='#dceaf2';ctx.fillText(v??'未定',px(t)+3,y+22,Math.max(1,px(right)-px(t)-6))}
        }
        ctx.stroke()
      }
    }
    $('status').textContent=(chart?sourceLabel+' · '+chart.signals.length+' 信号 · 未対応 '+chart.unsupported.length+' 件':'')+
      (dense?' · 密集変化を画素単位で表示（橙: X、紫: Z）。拡大で詳細を確認できます。':'')+
      (limited?' · 表示上限。区間を狭めてください。':'')
    base.width=canvas.width;base.height=canvas.height
    base.getContext('2d').drawImage(canvas,0,0)
    geometry={start,end,width,height,label,px}
    if(cursor!==null&&(cursor<start||cursor>end))cursor=null
    renderMarkers()
    paintCursor()
  }
  function resetRtl(){
    rtlController?.abort();rtlController=null;rtlNext=null;rtlTarget=null;++rtlPreviewTicket
    $('rtl-next').disabled=true;$('rtl-open').disabled=true
    $('rtl-results').replaceChildren();$('rtl-preview').textContent='';$('rtl-status').textContent=''
  }
  function fillRtlFiles(){
    const query=$('rtl-filter').value.toLowerCase(), select=$('rtl-file')
    select.replaceChildren()
    const empty=element('option','選択してください');empty.value='';select.append(empty)
    const matches=rtlFiles.filter(f=>f.path.toLowerCase().includes(query)||f.id.toLowerCase().includes(query))
    for(const file of matches.slice(0,100)){
      const option=element('option',file.path);option.value=file.id;select.append(option)
    }
    $('rtl-status').textContent=matches.length>100?'先頭100件。ファイル名で絞り込んでください。':matches.length+' ファイル'
  }
  async function searchColumns(position={line:1,column:1}){
    resetRtl()
    const file=rtlFiles.find(f=>f.id===$('rtl-file').value)
    if(!file||!rtlTerm)return
    const owner=rtlController=new AbortController(), signal=owner.signal
    $('rtl-status').textContent='検索中…'
    try{
      let page
      do{
        const searchId=crypto.randomUUID().replaceAll('-','')
        const cancel=()=>request('/api/v1/source-search/cancel',{method:'POST',keepalive:true,
          headers:{'Content-Type':'application/json','X-SAEL-Session':session,'X-SAEL-Confirm':'yes'},
          body:JSON.stringify({searchId})}).catch(()=>{})
        const query=new URLSearchParams({artifact:file.id,hash:file.hash,term:rtlTerm,
          line:String(position.line),column:String(position.column),searchId})
        signal.addEventListener('abort',cancel,{once:true})
        try{
          const response=await request('/api/v1/source-search?'+query,{signal,headers:{'X-SAEL-Session':session}})
          if(!response.ok)throw Error(response.status===429?'検索枠が混み合っています。再試行してください。':'RTLを検索できません。版を確認してください。')
          page=await response.json()
        }finally{signal.removeEventListener('abort',cancel)}
        position=page.next
      }while(!page.items.length&&position&&!signal.aborted)
      if(signal.aborted)return
      rtlNext=page.next;$('rtl-next').disabled=!rtlNext
      $('rtl-status').textContent=page.items.length+' 件'+(rtlNext?' · 続きあり':' · 終了')
      for(const item of page.items){
        const hit=element('button','L'+item.line+':'+item.column+' · '+item.preview)
        hit.onclick=async()=>{
          const span={startLine:item.line,endLine:item.line,startColumn:item.column,endColumn:item.column+Array.from(rtlTerm).length}
          const ticket=++rtlPreviewTicket, column=Math.max(1,item.column-24)
          rtlTarget=null;$('rtl-open').disabled=true;$('rtl-preview').textContent='RTL原文を取得中…'
          try{
            const query=new URLSearchParams({artifact:file.id,hash:file.hash,line:String(item.line),column:String(column)})
            const response=await request('/api/v1/source-columns?'+query,{signal,headers:{'X-SAEL-Session':session}})
            if(!response.ok)throw Error('RTL原文を取得できません。')
            const data=await response.json()
            if(signal.aborted||ticket!==rtlPreviewTicket)return
            const [before,match,after]=previewSegments(data.text,item.line,span,column)
            const preview=$('rtl-preview');preview.replaceChildren(document.createTextNode(before))
            if(match)preview.append(element('mark',match))
            preview.append(document.createTextNode(after))
            if(match){rtlTarget={file,span};$('rtl-open').disabled=false}
          }catch(error){if(!signal.aborted&&ticket===rtlPreviewTicket)$('rtl-preview').textContent=error.message}
        }
        $('rtl-results').append(hit)
      }
    }catch(error){if(!signal.aborted)$('rtl-status').textContent=error.message}
  }
  $('rtl-filter').oninput=()=>{resetRtl();fillRtlFiles()}
  $('rtl-file').onchange=()=>resetRtl()
  $('rtl-search').onclick=()=>searchColumns()
  $('rtl-next').onclick=()=>{if(rtlNext)searchColumns(rtlNext)}
  $('rtl-open').onclick=()=>{if(rtlTarget){const target=rtlTarget;panel.close();jumpToRtl(target.file,target.span)}}
  function paintCursor(){
    if(!geometry)return
    const {width,height,px}=geometry
    ctx.drawImage(base,0,0,width,height)
    for(const marker of markers.list()){
      if(marker.time<geometry.start||marker.time>geometry.end)continue
      const x=px(marker.time)
      ctx.strokeStyle='#a9a0f5';ctx.setLineDash([3,3]);ctx.beginPath()
      ctx.moveTo(x,20);ctx.lineTo(x,height);ctx.stroke();ctx.setLineDash([])
    }
    updateChangeButtons()
    $('add-marker').disabled=cursor===null
    if(cursor===null){$('values').textContent='カーソル未選択';return}
    const x=px(cursor)
    ctx.strokeStyle='#ffdb77';ctx.beginPath();ctx.moveTo(x,20);ctx.lineTo(x,height);ctx.stroke()
    $('values').textContent='source-time '+cursor+' · '+[...chosen.values()]
      .map(s=>s.name+'='+String(timingValueAt(s,cursor)??'未定')).join(' · ')
  }
  function renderMarkers(){
    const box=$('markers');box.replaceChildren()
    for(const marker of markers.list()){
      const row=element('p','')
      const jump=element('button',marker.label+' · '+marker.time)
      jump.type='button';jump.onclick=()=>{
        if(!geometry||marker.time<geometry.start||marker.time>geometry.end){
          const width=geometry?geometry.end-geometry.start:1
          const start=Math.max(0,Math.floor(marker.time-width/2))
          $('start').value=String(start);$('end').value=String(Math.min(chart.end,Math.max(start+1,Math.ceil(start+width))))
          render()
        }
        setCursor(marker.time)
      }
      const remove=element('button','削除');remove.type='button'
      remove.onclick=()=>{markers.remove(marker.id);renderMarkers();paintCursor()}
      const values=element('small',[...chosen.values()]
        .map(signal=>signal.name+'='+String(timingValueAt(signal,marker.time)??'未定')).join(' · '))
      row.append(jump,remove,values);box.append(row)
    }
  }
  $('marker-form').onsubmit=e=>{
    e.preventDefault()
    if(cursor===null||!chart)return
    if(!markers.add(cursor,$('marker-name').value,chart.end)){
      $('status').textContent='マーカー名または件数（最大32件）を確認してください。';return
    }
    $('marker-name').value='';renderMarkers();paintCursor()
  }
  function setCursor(value){
    if(!geometry||!Number.isFinite(value)||value<geometry.start||value>geometry.end)return
    cursor=value;$('cursor').value=String(value);paintCursor()
  }
  function adjacent(direction){
    if(!geometry||!chosen.size)return null
    const time=cursor??(direction===1?geometry.start:geometry.end)
    let nearest=null
    for(const signal of chosen.values()){
      const boundaryChange=cursor===null&&timingWindow(signal,time,time,2).changes.length>0
      const candidate=boundaryChange?time:timingAdjacentChange(signal,time,direction)
      if(candidate===null||candidate<geometry.start||candidate>geometry.end)continue
      if(nearest===null||(direction===1?candidate<nearest:candidate>nearest))nearest=candidate
    }
    return nearest
  }
  function updateChangeButtons(){
    $('prev-change').disabled=adjacent(-1)===null
    $('next-change').disabled=adjacent(1)===null
  }
  $('prev-change').onclick=()=>setCursor(adjacent(-1))
  $('next-change').onclick=()=>setCursor(adjacent(1))
  canvas.onclick=e=>{
    if(!geometry)return
    const {start,end,width,label}=geometry
    const x=e.clientX-canvas.getBoundingClientRect().left
    if(x<label||x>width-12)return
    setCursor(Math.round((start+(x-label)/(width-label-12)*(end-start))*2)/2)
  }
  $('cursor').onchange=()=>{if($('cursor').value!=='')setCursor(Number($('cursor').value))}
  function reset(){
    resetRtl();$('rtl-compare').hidden=true
    controller?.abort();controller=null
    const current=++ticket
    chart=null;sourceLabel='';cursor=null;$('cursor').value='';chosen.clear();markers.clear();renderMarkers();offset=0
    $('notes').hidden=true;$('notes').querySelector('div').replaceChildren();list();render()
    return current
  }
  function accept(text,label){
      chart=parseTimingChart(text);sourceLabel=label;$('start').value='0';$('end').value=String(chart.end)
      const notes=$('notes').querySelector('div')
      for(const note of chart.notes.slice(0,100))notes.append(element('p',note.name+' · '+note.text))
      $('notes').querySelector('summary').textContent='チャート注記 · '+chart.notes.length+
        (chart.notes.length>100?' 件（先頭100件を表示）':' 件')
      $('notes').hidden=!chart.notes.length
      list();render()
  }
  $('file').onchange=async()=>{
    const current=reset(),file=$('file').files[0];$('registered').value=''
    if(!file)return
    try{
      if(file.size>4*1024*1024)throw Error('4 MiB 以下のファイルを選択してください。')
      const text=await file.text()
      if(current!==ticket)return
      accept(text,file.name)
    }catch(error){if(current===ticket)$('status').textContent=error.message}
  }
  $('registered').onchange=async()=>{
    const current=reset(),file=sources.find(f=>f.id===$('registered').value)
    $('file').value=''
    if(!file)return
    const owner=controller=new AbortController()
    $('status').textContent='版固定チャートを取得中…'
    try{
      const text=await readTimingSource(file,{signal:owner.signal})
      if(current===ticket&&!owner.signal.aborted)accept(text,file.path+' · '+file.hash.slice(0,12))
    }catch(error){if(current===ticket&&!owner.signal.aborted)$('status').textContent=error.message}
  }
  $('search').oninput=()=>{offset=0;list()}
  $('more').onclick=()=>{offset+=100;list()}
  $('window').onsubmit=e=>{e.preventDefault();render()}
  $('close').onclick=()=>panel.close()
  panel.onclose=()=>{
    resetRtl()
    contextController?.abort();contextController=null
    if(controller){controller.abort();controller=null;++ticket}
  }
  button.onclick=()=>{
    contextController?.abort()
    panel.show();render()
    const box=$('context'), context=requirementContext()
    box.replaceChildren()
    if(!context){box.append(element('small','要求は未選択です。'));return}
    box.append(element('strong','選択中の要求 · '+context.id),element('p',context.title||''))
    if(context.anchor){
      const jump=element('button','選択中の仕様原文へ')
      jump.onclick=()=>{panel.close();jumpToSource(context.anchor,context.id)}
      box.append(jump)
      const anchor=context.anchor, file=files.find(f=>f.id===anchor.artifact), span=anchor.snapshot?.span
      if(file?.hash&&span){
        const preview=element('pre','仕様原文を取得中…')
        preview.className='timing-spec-preview';box.append(preview)
        const owner=contextController=new AbortController()
        const first=Math.max(1,span.startLine-2)
        const query=new URLSearchParams({artifact:file.id,hash:file.hash,first:String(first)})
        request('/api/v1/source-preview?'+query,{signal:owner.signal,headers:{'X-SAEL-Session':session}})
          .then(response=>{if(!response.ok)throw Error('仕様原文を取得できません。');return response.json()})
          .then(data=>{
            if(owner.signal.aborted)return
            const fragment=document.createDocumentFragment()
            data.rows.slice(0,8).forEach((line,i)=>{
              const number=first+i, [before,hit,after]=previewSegments(line,number,span)
              fragment.append(document.createTextNode(String(number).padStart(4,' ')+'  '+before))
              if(hit)fragment.append(element('mark',hit))
              fragment.append(document.createTextNode(after+(data.truncated.includes(number)?' …（長行省略）':'')+'\n'))
            })
            preview.replaceChildren(fragment)
          }).catch(error=>{if(!owner.signal.aborted)preview.textContent=error.message})
      }
    }
    box.append(element('small','チャートと要求の対応は未確認です。'))
  }
}
