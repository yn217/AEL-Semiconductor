import {waveSignalLabels} from './wave-signal-labels.mjs'
import {request as fetch} from '../../services/connection.mjs'
import {createWaveCursorReader,signalEventPreview,signalEventWindow,evaluateWaveEdge,withUnobservedCutoff,
  omittedAtCursor,cursorPoint,adjacentChange} from './waveform-values.mjs'
import {moveWindow,zoomWindow,waveTickAt,waveLaneAt,waveLaneViewport,failureWaveWindow} from './wave-window.mjs'
import {formatWaveValue,waveValuePreview,createWaveValueFormatter,compareWaveSample} from './wave-radix.mjs'
import {createWaveRenderCache} from '../../rendering/wave-pixels.mjs'
import {buildSignalTable} from '../../components/accessibility.mjs'
import {createWaveResizeScheduler} from './wave-resize.mjs'
import {declaredRange,parseWaveSlice,projectWaveSlices,projectWaveSlicesAsync,orderWaveSignals,waveSliceDescription} from './wave-slices.mjs'
import {buildHierarchy} from './waveform-analysis.mjs'

export function setupWaveform(files,snapshot,{requirement,searchRtl,requirementContext=()=>null},trigger=null){
  const artifacts=files.filter(f=>/\.vcd$/i.test(f.path))
  const button=trigger||document.createElement('button')
  button.textContent='波形 VCD'
  if(!trigger)document.getElementById('evidence-commands').append(button)
  const panel=document.createElement('dialog')
  panel.className='wave-panel'
  panel.setAttribute('aria-label','VCD 波形')
  panel.innerHTML='<header><strong>VCD 波形</strong><span data-context></span><button data-close>閉じる</button></header>'+
    '<p>記録波形。仕様の期待値との一致は自動判定しません。</p>'+
    '<div class="wave-controls"><label>ファイル <select data-file></select></label>'+
    '<button data-cancel hidden>索引を停止</button><button data-retry hidden>再試行</button></div>'+
    '<div class="wave-layout"><aside><label>信号検索 <input data-search type="search" maxlength="256"></label>'+
    '<div data-chosen></div><div class="wave-controls"><button data-save-view disabled>表示設定を保存</button>'+
    '<button data-restore-view disabled>保存した表示設定を適用</button><small data-view-status role="status"></small></div><div data-signals></div><button data-more hidden>次の信号</button></aside>'+
    '<main><form data-window><label>開始 tick <input data-start value="0" inputmode="numeric"></label>'+
    '<label>終了 tick <input data-end value="0" inputmode="numeric"></label><button>表示</button>'+
    '<button type="button" data-earlier>前の区間</button><button type="button" data-later>次の区間</button>'+
    '<button type="button" data-zoom>カーソル付近を拡大</button>'+
    '<label>バス表示 <select data-radix><option value="binary">2進</option><option value="hex">16進</option>'+
    '<option value="unsigned">符号なし10進</option><option value="signed">符号付き10進</option></select></label></form>'+
    '<button type="button" data-return-diagram hidden>元の回路図へ戻る</button><p data-status role="status"></p><div class="wave-canvas"><div class="wave-surface"><canvas role="img" aria-label="VCD 波形。同じ内容は下の表で確認できます"></canvas><i data-wave-lane hidden></i><i data-wave-cursor hidden></i></div></div>'+
    '<details data-wave-table><summary>波形の値変化を表で確認</summary><div data-wave-table-body></div></details>'+
    '<form data-cursor-form><label>カーソル対象 <select data-cursor-signal><option value="">全選択信号</option></select></label><button type="button" data-prev-change>元信号の前の変化</button>' +
    '<label>カーソル tick <input data-tick inputmode="numeric" maxlength="19"></label><button>移動</button>' +
    '<button type="button" data-next-change>元信号の次の変化</button></form>' +
    '<div class="wave-controls"><output data-point-state aria-live="polite"></output><button data-point-retry hidden>この時刻を再取得</button></div>'+
    '<details data-tick-events><summary>同一 tick の変化と入力した期待値</summary>'+
      '<p>記録値の照合です。信号間の実行順序・SV 領域は未確定です。期待値は元信号の全ビットと照合します。</p>'+
      '<div data-event-rows></div></details>'+
    '<div class="wave-controls"><label>マーカー名 <input data-marker-name maxlength="80" placeholder="CP-01"></label>'+ 
    '<button data-add-marker disabled>カーソルにマーカー追加</button></div><div data-markers></div>'+
    '<p>期待値は手動入力です。照合はVCD時刻末の値を使用し、NBA等のサンプリング位相は未確認です。</p>'+
    '<div class="wave-controls"><label>期待信号 <select data-expected-signal></select></label>'+
    '<label>期待値（0/1/X/Z） <input data-expected-value maxlength="1024"></label>'+
    '<button data-add-expected disabled>カーソルに期待値を追加</button></div><div data-expected-list></div>'+
    '<div class="wave-controls"><button data-edge-evaluate>選択信号をクロックとして時点評価</button><output data-edge-result></output></div><p data-cursor role="status">カーソル未選択</p>'+
    '<details data-value-inspector><summary>カーソル信号の完全な値</summary><p data-value-label></p><pre data-value-full tabindex="0"></pre></details>'+
    '<div data-source-candidate hidden><span data-source-candidate-label></span> <button data-source-candidate-open>候補RTL原文へ戻る</button></div>'+
    '<section data-requirement-context></section><div data-links></div></main></div>'
  document.body.append(panel)
  const $=s=>panel.querySelector('[data-'+s+']')
  $('edge-evaluate').onclick=()=>{
    const out=$('edge-result')
    if(!wave||cursor===null||activeSignal===null){
      out.textContent='クロック信号と tick を選択してください。';return
    }
    if(point?.loading){out.textContent='対象時刻の取得後に再評価してください。';return}
    const result=evaluateWaveEdge(cursorView().signals,activeSignal,cursor,wave.start,wave.end)
    out.textContent=result.status==='known'
      ? result.edge+' · pre/post · SV region 未確定 · '+result.values.map(v=>v.name+' '+(v.pre??'unknown')+' → '+(v.post??'unknown')).join(' · ')
      : '未判定 · '+result.reason
  }
  const canvas=panel.querySelector('canvas'), ctx=canvas.getContext('2d')
  let cursorGeometry=null, paintedViewport=null, scrollFrame=null, linksWave=null
  const renderSignal=createWaveRenderCache()
  let denseRedraw=null
  const cursorValue=createWaveCursorReader(), formattedValues=new WeakMap(), signalLabels=new WeakMap()
  const cursorTick=document.createElement('span'), cursorValues=document.createElement('span')
  let cursorSummary=null, cursorWave=null, summarySignal=null, activeSignal=null, signalOptionsKey=''
  const confirmFailureTick=document.createElement('button')
  confirmFailureTick.type='button'
  confirmFailureTick.dataset.confirmFailureTick=''
  confirmFailureTick.textContent='FAIL 時刻を VCD tick として確認して移動'
  confirmFailureTick.hidden=true
  $('return-diagram').after(confirmFailureTick)
  const select=$('file'), chosen=new Map()
  const headers={'X-SAEL-Session':snapshot.session||''}
  let generation=0, current=null, wave=null, rawWave=null, offset=0, search='', cursor=null, pendingSignalId=null, pendingSignalName=null
  let failureContext=null, failureTick=null
  let projectionController=null
  let point=null,pointTimer=null,eventFrame=null,eventTable=null,eventPage=0
  const eventPageSize=16
  const pointCache=new Map()
  const slices=new Map()
  const savedViews=new Map()
  const markers=new Map()
  const expected=new Map()
  const waveNotesKey='sael:wave-notes:v1:'+snapshot.snapshotId+':'+snapshot.profileId
  let notesAllowed=true
  const allowedFiles=new Set(artifacts.map(file=>file.id))
  try{
    const saved=JSON.parse(sessionStorage.getItem(waveNotesKey)||'{}')
    for(const [file,items] of Object.entries(saved.markers||{})){
      if(!allowedFiles.has(file)||!Array.isArray(items))continue
      const valid=items.slice(0,100).filter(e=>Array.isArray(e)&&typeof e[0]==='string'&&e[0].length>0&&
        e[0].length<=80&&/^\d{1,19}$/.test(e[1]))
      markers.set(file,new Map(valid.map(([name,tick])=>[name,BigInt(tick)])))
    }
    for(const [file,items] of Object.entries(saved.expected||{})){
      if(!allowedFiles.has(file)||!Array.isArray(items))continue
      expected.set(file,items.slice(0,256).filter(e=>Number.isSafeInteger(e.id)&&e.id>0&&
        typeof e.name==='string'&&e.name.length<=1024&&/^\d{1,19}$/.test(e.tick)&&
        typeof e.value==='string'&&/^[01xz]{1,1024}$/.test(e.value))
        .map(e=>({...e,tick:BigInt(e.tick)})))
    }
  }catch{}
  function saveNotes(){
    if(!notesAllowed)return
    try{
      const markerData=Object.fromEntries([...markers].map(([file,rows])=>[file,
        [...rows].map(([name,tick])=>[name,String(tick)])]))
      const expectedData=Object.fromEntries([...expected].map(([file,rows])=>[file,
        rows.map(e=>({...e,tick:String(e.tick)}))]))
      sessionStorage.setItem(waveNotesKey,JSON.stringify({markers:markerData,expected:expectedData}))
    }catch{}
  }
  window.addEventListener('sael:permission-revoked',()=>{
    notesAllowed=false;markers.clear();expected.clear()
    try{sessionStorage.removeItem(waveNotesKey)}catch{}
  },{once:true})
  function expectedRows(){return expected.get(select.value)||[]}
  function showExpected(){
    const list=$('expected-list');list.replaceChildren()
    for(const e of expectedRows()){
      const row=node('span',e.name+' · T'+e.tick+' = '+e.value+' '), remove=node('button','削除')
      remove.onclick=()=>{expected.set(select.value,expectedRows().filter(v=>v!==e));saveNotes();showExpected();draw()}
      row.append(remove);list.append(row)
    }
  }
  $('add-expected').onclick=()=>{
    const signal=chosen.get(Number($('expected-signal').value)), value=$('expected-value').value.trim().toLowerCase()
    if(cursor===null||!signal||! /^[01xz]+$/.test(value)||value.length!==signal.width){
      $('status').textContent='選択信号の幅と同じ長さの 0/1/X/Z を入力してください。';return
    }
    const rows=expectedRows().filter(e=>!(e.id===signal.id&&e.tick===cursor))
    if(rows.length>=256){$('status').textContent='期待値の保存上限に達しました。';return}
    rows.push({id:signal.id,name:signal.name,tick:cursor,value});expected.set(select.value,rows);saveNotes()
    showExpected();draw()
  }
  function showMarkers(){
    const list=$('markers');list.replaceChildren()
    for(const [name,tick] of markers.get(select.value)||[]){
      const go=node('button',name+' · T'+tick), remove=node('button','削除')
      go.onclick=()=>{
        if(wave&&tick>=BigInt(wave.start)&&tick<=BigInt(wave.end)){setCursor(tick);return}
        if(!current)return
        const last=BigInt(current.end), span=wave?(BigInt(wave.end)-BigInt(wave.start)||1n):100n
        const end=tick+span>last?last:tick+span
        applyWindow([tick,end]);pendingCursor=tick
      }
      remove.onclick=()=>{markers.get(select.value)?.delete(name);saveNotes();showMarkers();draw()}
      const row=node('span');row.append(go,remove);list.append(row)
    }
  }
  $('add-marker').onclick=()=>{
    const name=$('marker-name').value.trim()
    if(cursor===null||!name||!select.value)return
    if(!markers.has(select.value))markers.set(select.value,new Map())
    if(!markers.get(select.value).has(name)&&markers.get(select.value).size>=100){
      $('status').textContent='マーカーの保存上限に達しました。';return
    }
    markers.get(select.value).set(name,cursor);saveNotes();showMarkers();draw()
  }
  let seekGeneration=0, pendingCursor=null
  const activeRequests=new Map(), timers=new Map()
  let activeSeek=null
  function node(tag,text){const n=document.createElement(tag);if(text!==undefined)n.textContent=text;return n}
  function appendScopes(parent,scope,labels){
    for(const child of scope.children.values()){
      const group=node('details');group.open=true
      group.append(node('summary',child.name));appendScopes(group,child,labels);parent.append(group)
    }
    for(const signal of scope.signals)parent.append(labels.get(signal.id))
  }
  for(const file of artifacts){const option=node('option',file.path);option.value=file.id;select.append(option)}
  function stopPolling(){
    generation++;seekGeneration++
    clearPoint(true)
    for(const timer of timers.values())clearTimeout(timer)
    timers.clear()
    for(const controller of activeRequests.values())controller.abort()
    activeRequests.clear();activeSeek?.abort();activeSeek=null
  }
  function url(params){return '/api/v1/waveform/'+snapshot.snapshotId+'/'+select.value+'?'+new URLSearchParams(params)}
  async function request(params,kind){
    if(!select.value)return
    const ticket=generation
    activeRequests.get(kind)?.abort();clearTimeout(timers.get(kind));timers.delete(kind)
    const controller=new AbortController()
    activeRequests.set(kind,controller)
    try{
      const response=await fetch(url(params),{headers,signal:controller.signal})
      if(!response.ok)throw Error('波形を取得できません。')
      const data=await response.json()
      if(ticket!==generation||controller.signal.aborted||!panel.open)return
      if(data.state!=='ready'){
        $('status').textContent=({running:'VCDを索引中…',busy:'別の波形を索引中…',failed:'索引に失敗しました。',canceled:'索引を停止しました。'}[data.state]||data.state)
        $('cancel').hidden=data.state!=='running';$('retry').hidden=!['failed','canceled'].includes(data.state)
        if(['running','busy'].includes(data.state))timers.set(kind,setTimeout(()=>request(params,kind),1000))
        return
      }
      $('cancel').hidden=true;$('retry').hidden=true;current=data.meta
      if(kind==='signals'){
        $('restore-view').disabled=!savedViews.has(select.value)
        if(!$('end').dataset.edited)$('end').value=current.end
        if(failureContext){
          const context=failureContext
          failureContext=null
          const candidate=failureWaveWindow(context,data.runs,BigInt(current.end))
          if(candidate.status==='run-unconfirmed'){
            $('status').textContent='この VCD と FAIL の Run / profile の対応を確認できません。時刻への自動移動を停止しました。'
            updateWindowControls();return
          }
          if(candidate.status==='time-unconfirmed'){
            $('status').textContent='FAIL の時刻をこの VCD の tick として確認できません。'
            updateWindowControls();return
          }
          confirmFailureTick.hidden=false
          confirmFailureTick.onclick=()=>{
            $('start').value=String(candidate.start);$('end').value=String(candidate.end)
            $('end').dataset.edited='yes';failureTick=candidate.tick
            confirmFailureTick.hidden=true;confirmFailureTick.onclick=null
            $('status').textContent='FAIL tick '+candidate.tick+' を確認しました。信号を選択してください。'
            if(chosen.size)loadWave(true)
          }
        }
        updateWindowControls()
        const box=$('signals');box.replaceChildren()
        let selectedPending=false
        const labels=new Map()
        for(const signal of data.signals){
          if(signal.id===pendingSignalId&&signal.name===pendingSignalName){
            chosen.set(signal.id,signal);pendingSignalId=null;pendingSignalName=null;selectedPending=true
          }
          const label=node('label'), check=node('input');check.type='checkbox';check.checked=chosen.has(signal.id)
          check.dataset.signalId=String(signal.id)
          check.onchange=()=>{
            if(check.checked){
              if(chosen.size>=32){check.checked=false;return}
              chosen.set(signal.id,signal)
            }else chosen.delete(signal.id)
            loadWave(true)
          }
          label.append(check,node('span',signal.name+' ['+signal.width+']'));labels.set(signal.id,label)
        }
        appendScopes(box,buildHierarchy(data.signals),labels)
        $('more').hidden=data.nextAfter==null
        $('more').onclick=()=>{offset=data.nextAfter;request({search,after:offset},'signals')}
        const freshnessLabels={current:'現行入力版',stale:'旧入力版',demo:'DEMO',blocked:'無効',
          other_profile:'別Profile',deprecated:'廃止',unknown:'版未確認'}
        const runs=data.runs?.map(r=>r.runId+' · '+r.profileId+' · '+(freshnessLabels[r.freshness]||r.freshness)).join(', ')
        $('status').textContent='時刻単位 '+current.scale+' · 最大 tick '+current.end+
          (runs?' · 関連実行 '+runs+' · 全 '+(data.runCount??data.runs.length)+' 件（実行結果の合否は別途確認）':' · 実行証跡の関連なし')+
          (Number(current.skipped)?' · 非対応値 '+current.skipped:'')+
          ( !confirmFailureTick.hidden?' · FAIL 時刻の timebase を確認してください。':'')
        if(selectedPending)loadWave()
        else if(pendingSignalId!==null){
          if(data.nextAfter!=null){offset=data.nextAfter;request({search,after:offset},'signals')}
          else{pendingSignalId=null;pendingSignalName=null;$('status').textContent='指定された信号は現在の索引にありません。'}
        }
      }else{
        rawWave=orderWaveSignals(withUnobservedCutoff(data),chosen.keys())
        const projected=await projectWaveSlicesAsync(rawWave,new Map(slices),controller.signal)
        if(!projected||controller.signal.aborted||ticket!==generation||!panel.open)return
        wave=orderWaveSignals(projected,chosen.keys());draw()
        if(pendingCursor!==null){setCursor(pendingCursor);pendingCursor=null}
        $('status').textContent='時刻単位 '+current.scale+(data.truncated?' · 表示上限を超えた区間は未描画です。カーソル位置の値は個別に取得します。':'')
      }
    }catch(error){if(!controller.signal.aborted&&ticket===generation){$('status').textContent=error.message;$('retry').hidden=false}}
    finally{if(activeRequests.get(kind)===controller)activeRequests.delete(kind)}
  }
  function moveSignal(id,delta){
    const entries=[...chosen],index=entries.findIndex(([key])=>key===id),target=index+delta
    if(index<0||target<0||target>=entries.length)return
    ;[entries[index],entries[target]]=[entries[target],entries[index]]
    chosen.clear();for(const entry of entries)chosen.set(...entry)
    if(rawWave){
      rawWave=orderWaveSignals(rawWave,chosen.keys())
      if(wave)wave=orderWaveSignals(wave,chosen.keys())
      draw();if(cursor!==null)setCursor(cursor)
    }
    renderChosen()
    const moved=$('chosen').querySelector('[data-move-id="'+id+'"][data-direction="'+delta+'"]')
    ;(moved?.disabled?$('chosen').querySelector('[data-move-id="'+id+'"][data-direction="'+(-delta)+'"]'):moved)?.focus()
    $('view-status').textContent='表示順を変更しました。'
  }
  $('save-view').onclick=()=>{
    if(!chosen.size||!select.value)return
    savedViews.set(select.value,{signals:[...chosen],slices:new Map(slices),radix:$('radix').value})
    $('restore-view').disabled=false;$('view-status').textContent='この画面のセッションに表示設定を保存しました。'
  }
  $('restore-view').onclick=()=>{
    const saved=savedViews.get(select.value)
    if(!saved)return
    chosen.clear();for(const entry of saved.signals)chosen.set(...entry)
    slices.clear();for(const entry of saved.slices)slices.set(...entry)
    $('radix').value=saved.radix
    for(const check of $('signals').querySelectorAll('[data-signal-id]'))check.checked=chosen.has(Number(check.dataset.signalId))
    loadWave(true);$('view-status').textContent='保存した表示設定を適用しました。'
  }
  function renderChosen(){
    const chips=$('chosen');chips.replaceChildren()
    $('save-view').disabled=!chosen.size;$('restore-view').disabled=!savedViews.has(select.value)
    for(const [id,signal] of chosen){
      const remove=node('button',signal.name+' ×')
      remove.onclick=()=>{
        chosen.delete(id);slices.delete(id)
        const check=$('signals').querySelector('[data-signal-id="'+id+'"]')
        if(check)check.checked=false
        loadWave(true)
      }
      const row=node('div'), input=node('input'), apply=node('button','範囲を表示')
      const range=declaredRange(signal.name,signal.width)
      row.append(remove)
      const index=[...chosen.keys()].indexOf(id)
      for(const [delta,label] of [[-1,'上へ'],[1,'下へ']]){
        const move=node('button',label);move.type='button';move.dataset.moveId=String(id);move.dataset.direction=String(delta)
        move.setAttribute('aria-label',signal.name+' を'+label)
        move.disabled=index+delta<0||index+delta>=chosen.size
        move.onclick=()=>moveSignal(id,delta);row.append(move)
      }
      if(range){
        input.placeholder='['+range.left+':'+range.right+']'
        input.setAttribute('aria-label',signal.name+' のビット範囲')
        input.value=slices.get(id)?.label||''
        input.maxLength=32
        apply.onclick=async()=>{
          const slice=input.value.trim()?parseWaveSlice(input.value,range):null
          if(input.value.trim()&&!slice){
            input.setCustomValidity('宣言方向に沿った範囲を1024ビット以内で指定してください。')
            input.reportValidity();return
          }
          input.setCustomValidity('')
          if(slice)slices.set(id,slice);else slices.delete(id)
          if(rawWave){
            // The initial response may still be projecting its older slice
            // selection. Prevent it from replacing this newer selection.
            activeRequests.get('wave')?.abort()
            projectionController?.abort()
            const controller=projectionController=new AbortController(), source=rawWave
            $('view-status').textContent='ビット範囲を計算中…'
            try{
              const projected=await projectWaveSlicesAsync(source,new Map(slices),controller.signal)
              if(!projected||controller.signal.aborted||!rawWave)return
              wave=orderWaveSignals(projected,chosen.keys());draw();if(cursor!==null)setCursor(cursor)
              $('view-status').textContent='ビット範囲を表示しました。'
            }catch(error){if(!controller.signal.aborted)$('view-status').textContent=error.message}
            finally{if(projectionController===controller)projectionController=null}
          }
        }
        input.oninput=()=>input.setCustomValidity('')
        row.append(input,apply)
      }
      chips.append(row)
    }
  }
  function loadWave(preserveCursor=false){
    projectionController?.abort();projectionController=null
    clearPoint(true)
    const restore=preserveCursor?(failureTick??cursor??pendingCursor):null
    activeRequests.get('wave')?.abort();clearTimeout(timers.get('wave'));timers.delete('wave')
    activeSeek?.abort();activeSeek=null;seekGeneration++
    wave=null;rawWave=null;cursor=null;pendingCursor=restore
    updateValueInspector()
    $('links').replaceChildren();$('cursor').textContent='カーソル未選択';draw()
    $('tick').value='';$('prev-change').disabled=$('next-change').disabled=true
    $('add-marker').disabled=true;showMarkers()
    $('add-expected').disabled=true;showExpected()
    const expectedSelect=$('expected-signal');expectedSelect.replaceChildren()
    for(const [id,s] of chosen){const opt=node('option',s.name);opt.value=String(id);expectedSelect.append(opt)}
    renderChosen()
    if(!chosen.size){pendingCursor=null;draw();$('links').replaceChildren();return}
    failureTick=null
    const start=$('start').value,end=$('end').value
    if(!/^\d{1,19}$/.test(start)||!/^\d{1,19}$/.test(end)||BigInt(start)>BigInt(end)){
      $('status').textContent='有効な tick 区間を指定してください。';return
    }
    request({signals:[...chosen.keys()].join(','),start,end},'wave')
  }
  function updateWindowControls(){
    let start,end,last
    try{
      if(!current||!/^\d{1,19}$/.test($('start').value)||!/^\d{1,19}$/.test($('end').value))throw Error()
      start=BigInt($('start').value);end=BigInt($('end').value);last=BigInt(current.end)
      if(start>end||end>last)throw Error()
    }catch{$('earlier').disabled=$('later').disabled=$('zoom').disabled=true;return}
    $('earlier').disabled=start===0n;$('later').disabled=end===last;$('zoom').disabled=end-start<2n
  }
  function applyWindow(range){
    $('start').value=String(range[0]);$('end').value=String(range[1]);$('end').dataset.edited='yes'
    updateWindowControls();loadWave(true)
  }
  function reset(initial=null){
    projectionController?.abort();projectionController=null
    stopPolling();chosen.clear();slices.clear();wave=null;rawWave=null;current=null;cursor=null;pendingCursor=null;offset=0;search='';activeSignal=null
    failureContext=initial?.failureContext??null;failureTick=null
    confirmFailureTick.hidden=true;confirmFailureTick.onclick=null
    $('signals').replaceChildren();$('more').hidden=true
    updateValueInspector()
    showMarkers();showExpected();$('expected-signal').replaceChildren()
    $('add-marker').disabled=$('add-expected').disabled=true
    pendingSignalId=initial?.signalId??null;pendingSignalName=initial?.name||null;search=(initial?.name||'').slice(-256)
    const returnButton=$('return-diagram')
    const returnAction=initial?.returnToFailure??initial?.returnToDiagram
    returnButton.textContent=initial?.returnToFailure?'元の FAIL へ戻る':'元の回路図へ戻る'
    returnButton.hidden=typeof returnAction!=='function'
    returnButton.onclick=returnButton.hidden?null:()=>{
      if(returnAction()){panel.close();return}
      $('status').textContent='元の回路図の選択が変わりました。回路図から選び直してください。'
    }
    const candidate=initial?.sourceCandidate
    const valid=candidate&&files.some(file=>file.id===candidate.artifact&&file.hash===candidate.hash)&&
      candidate.span&&Number.isSafeInteger(candidate.span.startLine)&&Number.isSafeInteger(candidate.span.startColumn)
    $('source-candidate').hidden=!valid
    $('source-candidate-label').textContent=valid?'名前一致の候補 · '+initial.name+' ↔ '+candidate.word+' · 対応未確認':''
    $('source-candidate-open').onclick=valid?()=>{
      panel.close()
      window.dispatchEvent(new CustomEvent('sael:source-jump',{detail:{artifact:candidate.artifact,
        hash:candidate.hash,span:candidate.span,search:true}}))
    }:null
    $('search').value=search;$('start').value='0';$('end').value='0';delete $('end').dataset.edited
    $('links').replaceChildren();$('chosen').replaceChildren();draw()
    $('save-view').disabled=true;$('restore-view').disabled=true;$('view-status').textContent=''
    updateWindowControls()
    if(select.value)request(search?{search,after:0}:{},'signals')
    else $('status').textContent='プロファイルに登録済みの VCD がありません。'
  }
  let tableWave=null,tableRadix=null
  function renderSignalTable(){
    const body=$('wave-table-body'),radix=$('radix').value
    if(!wave){body.replaceChildren();tableWave=null;return}
    if(tableWave===wave&&tableRadix===radix)return
    const start=BigInt(wave.start),end=BigInt(wave.end)
    body.replaceChildren(buildSignalTable(wave.signals.map(signal=>({
      name:signal.name,width:signal.width,...signalEventPreview(signal,start,end,20)
    })),(value,width)=>formatWaveValue(value,width,radix)))
    tableWave=wave;tableRadix=radix
  }
  function draw(viewportOnly=false){
    if(viewportOnly!==true)$('cursor').setAttribute('aria-live','polite')
    canvas.onclick=null
    canvas.onpointerdown=canvas.onpointermove=canvas.onpointerup=canvas.onpointercancel=null
    cursorGeometry=null
    if(viewportOnly!==true)syncCursorSignals()
    $('wave-cursor').hidden=true
    $('wave-lane').hidden=true
    const width=Math.max(480,canvas.parentElement.parentElement.clientWidth||700), lane=42, label=180
    const expectedBySignal=new Map()
    for(const row of expectedRows()){
      if(!chosen.has(row.id))continue
      if(!expectedBySignal.has(row.id))expectedBySignal.set(row.id,[])
      expectedBySignal.get(row.id).push(row)
    }
    const expectedIds=[...expectedBySignal.keys()]
    const scroller=canvas.parentElement.parentElement
    const viewport=waveLaneViewport(scroller.scrollTop,scroller.clientHeight||400,
      (wave?.signals.length||0)+expectedIds.length)
    renderSignal.retainVisible(wave?.signals.slice(viewport.first,viewport.last)||[])
    paintedViewport=viewport
    const {height,top:offset,bottom,first,last}=viewport
    const canvasHeight=bottom-offset, dpr=window.devicePixelRatio||1
    canvas.parentElement.style.height=height+'px'
    canvas.parentElement.style.width=width+'px'
    canvas.style.position='absolute';canvas.style.top=offset+'px'
    canvas.style.width=width+'px';canvas.style.height=canvasHeight+'px'
    // Assigning canvas dimensions clears its backing store and resets the
    // context even when the dimensions are unchanged.
    const pixelWidth=Math.floor(width*dpr),pixelHeight=Math.floor(canvasHeight*dpr)
    if(canvas.width!==pixelWidth)canvas.width=pixelWidth
    if(canvas.height!==pixelHeight)canvas.height=pixelHeight
    ctx.setTransform(dpr,0,0,dpr,0,-offset*dpr)
    ctx.fillStyle='#111b25';ctx.fillRect(0,offset,width,canvasHeight)
    if(!wave){renderSignalTable();return}
    const start=BigInt(wave.start), end=BigInt(wave.end), span=end-start||1n
    if($('wave-table').open)renderSignalTable()
    const px=t=>label+Number((BigInt(t)-start)*1000000n/span)/1000000*(width-label-12)
    ctx.font='12px monospace'
    for(let i=0;i<=5;i++){
      const t=start+span*BigInt(i)/5n,x=px(t)
      ctx.strokeStyle='#344653';ctx.beginPath();ctx.moveTo(x,22);ctx.lineTo(x,bottom);ctx.stroke()
      ctx.fillStyle='#b6c8d4';ctx.fillText(String(t),Math.min(x,width-65),15)
    }
    for(const [name,tick] of markers.get(select.value)||[]){
      if(tick<start||tick>end)continue
      const x=px(tick)
      ctx.strokeStyle='#e8b85c';ctx.beginPath();ctx.moveTo(x,20);ctx.lineTo(x,bottom);ctx.stroke()
      ctx.fillStyle='#e8b85c';ctx.fillText(name,Math.min(x,width-65),26)
    }
    let names=signalLabels.get(wave)
    if(!names){names=waveSignalLabels(wave.signals);signalLabels.set(wave,names)}
    const displayRadix=$('radix').value
    const signalEnd=Math.min(last,wave.signals.length)
    for(let i=first;i<signalEnd;i++){
      const signal=wave.signals[i]
      const labels=new Map()
      function valueLabel(value){
        if(labels.has(value))return labels.get(value)
        const label=formatWaveValue(value,signal.width,displayRadix)
        // Bound retained labels for wide buses and high-entropy traces.
        if(labels.size<64&&label.length<=4096)labels.set(value,label)
        return label
      }
      const y=26+i*lane
      ctx.fillStyle='#dceaf2';ctx.fillText(names.get(signal.id)||signal.name.slice(-24),5,y+20)
      const drawingWave=wave
      const painted=renderSignal.tryRender(signal,start,end,width-label-12,failed=>{
        if(wave!==drawingWave||!panel.open)return
        if(failed){$('status').textContent='波形集約に失敗しました。';return}
        if(denseRedraw===null)denseRedraw=requestAnimationFrame(()=>{denseRedraw=null;draw(true)})
      })
      if(!painted){
        ctx.fillStyle='#83929c';ctx.fillText('波形を集約中…',label,y+20)
        continue
      }
      const {events,buckets}=painted
      if(buckets){
        let from=label, value=events[0][1]
        const segment=(left,right,v)=>{
          if(right<=left)return
          ctx.strokeStyle=v===null?'#83929c':/[xz]/i.test(v)?'#efae58':'#58d9aa'
          ctx.beginPath()
          if(v==='0'||v==='1'){
            const level=y+(v==='1'?5:29)
            ctx.moveTo(left,level);ctx.lineTo(right,level)
          }else{
            ctx.rect(left,y+7,right-left,21)
            if(right-left>30){
              ctx.fillStyle='#dceaf2'
              ctx.fillText(valueLabel(v),left+3,y+22,Math.max(1,right-left-6))
            }
          }
          ctx.stroke()
        }
        for(const bucket of buckets){
          const x=label+bucket.x
          segment(from,x,value)
          // A vertical mark preserves activity even when a pulse fits in one pixel.
          ctx.strokeStyle=bucket.unknown?'#efae58':'#58d9aa'
          ctx.beginPath()
          if(signal.width===1&&bucket.unknown){
            ctx.moveTo(x,y+5);ctx.lineTo(x,y+29)
          }else if(signal.width===1&&bucket.min!==null&&bucket.max!==null){
            ctx.moveTo(x,y+(bucket.max===0n?29:5));ctx.lineTo(x,y+(bucket.min===1n?5:29))
          }else{
            ctx.moveTo(x,y+7);ctx.lineTo(x,y+28)
          }
          ctx.stroke()
          from=x+1;value=bucket.last
        }
        segment(from,width-12,value)
        continue
      }
      for(let j=0;j<events.length-1;j++){
        const [t,value]=events[j], x=px(t), right=px(events[j+1][0])
        if(right<=x)continue
        ctx.strokeStyle=value===null?'#83929c':/[xz]/i.test(value)?'#efae58':'#58d9aa'
        ctx.beginPath()
        if(value==='0'||value==='1'){
          const level=y+(value==='1'?5:29)
          ctx.moveTo(x,y+5);ctx.lineTo(x,y+29);ctx.moveTo(x,level);ctx.lineTo(right,level)
        }else{
          ctx.rect(x,y+7,right-x,21)
          if(right-x>30){ctx.fillStyle='#dceaf2';ctx.fillText(valueLabel(value),x+3,y+22,Math.max(1,right-x-6))}
        }
        ctx.stroke()
      }
    }
    for(let i=Math.max(0,first-wave.signals.length);i<Math.min(expectedIds.length,last-wave.signals.length);i++){
      const id=expectedIds[i], y=26+(wave.signals.length+i)*lane
      ctx.fillStyle='#e8b85c';ctx.fillText('期待 '+(names.get(id)||chosen.get(id).name.slice(-20)),5,y+20)
      for(const e of expectedBySignal.get(id).filter(e=>e.tick>=start&&e.tick<=end)){
        const x=px(e.tick);ctx.strokeStyle='#e8b85c';ctx.strokeRect(x-3,y+8,6,18)
        ctx.fillText(e.value,x+5,y+20,Math.max(1,width-x-6))
      }
    }
    cursorGeometry={px,width,height}
    paintCursor()
    if(viewportOnly!==true){
      if(cursor!==null)setCursor(cursor)
      else updateCursorControls()
    }
    const geometry=cursorGeometry
    let pointer=null, left=0, pending=null, frame=false
    const selectAt=x=>setCursor(waveTickAt(x-left,label,width,start,end))
    canvas.onpointerdown=e=>{
      if(e.button!==0)return
      const rect=canvas.getBoundingClientRect()
      left=rect.left
      const index=waveLaneAt(offset+(e.clientY-rect.top)*canvasHeight/rect.height,26,lane,wave.signals.length)
      if(index!==null)setCursorSignal(wave.signals[index].id)
      if(e.clientX-left<label)return
      $('cursor').setAttribute('aria-live','off')
      pointer=e.pointerId;canvas.setPointerCapture(pointer);selectAt(e.clientX)
    }
    canvas.onpointermove=e=>{
      if(e.pointerId!==pointer)return
      pending=e.clientX
      if(frame)return
      frame=true
      requestAnimationFrame(()=>{
        frame=false
        if(cursorGeometry===geometry&&pointer!==null&&pending!==null)selectAt(pending)
        pending=null
      })
    }
    canvas.onpointerup=e=>{
      if(e.pointerId!==pointer)return
      selectAt(e.clientX);pointer=null;pending=null
      $('cursor').setAttribute('aria-live','polite')
    }
    canvas.onpointercancel=()=>{
      pointer=null;pending=null;$('cursor').setAttribute('aria-live','polite')
    }
    if(linksWave!==wave){
      linksWave=wave
      const links=$('links');links.replaceChildren()
      let position=0
      const more=node('button','RTL検索リンクをさらに表示')
      function appendLinks(){
        more.remove()
        const fragment=document.createDocumentFragment()
        const stop=Math.min(position+100,wave.signals.length)
        for(;position<stop;position++){
          const signal=wave.signals[position]
          const name=signal.name.split('.').pop().replace(/\[.*$/, '')
          if(!/^[A-Za-z_][A-Za-z0-9_$]*$/.test(name))continue
          const link=node('button',signal.name+' → RTL検索')
          link.onclick=()=>searchRtl(name);fragment.append(link)
        }
        links.append(fragment)
        if(position<wave.signals.length)links.append(more)
      }
      more.onclick=appendLinks;appendLinks()
    }
  }
  function updateCursorControls(){
    $('prev-change').disabled=!wave||cursor===0n
    $('next-change').disabled=!wave||cursor===BigInt(current.end)
  }
  function syncCursorSignals(){
    if(activeSignal!==null&&!chosen.has(activeSignal))activeSignal=null
    const select=$('cursor-signal')
    const key=JSON.stringify([...chosen].map(([id,s])=>[id,s.name]))
    if(key!==signalOptionsKey){
      signalOptionsKey=key;select.replaceChildren(new Option('全選択信号',''))
      for(const [id,signal] of chosen)select.add(new Option(signal.name,String(id)))
    }
    select.value=activeSignal===null?'':String(activeSignal)
    select.disabled=!chosen.size
  }
  function setCursorSignal(id){
    $('edge-result').textContent=''
    activeSeek?.abort();activeSeek=null;seekGeneration++
    activeSignal=id!==null&&chosen.has(id)?id:null
    const position=activeSignal===null?undefined:cursorSignalIndex().get(activeSignal)
    if(position!==undefined&&$('tick-events').open){
      const page=Math.floor(position/eventPageSize)
      if(page!==eventPage){eventPage=page;eventTable=null}
    }
    $('cursor-signal').value=activeSignal===null?'':String(activeSignal)
    if(cursor!==null)setCursor(cursor)
    else paintCursor()
  }
  async function moveToChange(direction){
    if(!wave)return
    const ticket=++seekGeneration
    activeSeek?.abort();activeSeek=null
    const base=cursor??(direction>0?BigInt(wave.start)-1n:BigInt(wave.end)+1n)
    // Seek in the original, unsliced lanes when the full interval is present.
    // A missing neighbour or a truncated window still needs the Core index.
    if(rawWave&&!rawWave.truncated){
      const lanes=activeSignal===null?rawWave.signals:rawWave.signals.filter(s=>s.id===activeSignal)
      const tick=adjacentChange(lanes,base,direction,BigInt(rawWave.start),BigInt(rawWave.end))
      if(tick!==null){setCursor(tick);return}
    }
    const controller=activeSeek=new AbortController()
    try{
      const signals=activeSignal===null?[...chosen.keys()]:[activeSignal]
      const response=await fetch(url({signals:signals.join(','),seekTick:String(base),
        direction:direction>0?'next':'previous'}),{headers,signal:controller.signal})
      if(!response.ok)throw Error('波形の変化点を取得できません。')
      const data=await response.json()
      if(ticket!==seekGeneration||!panel.open||!wave)return
      if(data.state!=='ready')throw Error('波形索引を利用できません。')
      if(data.tick===null){$('cursor').textContent='該当方向に記録された変化はありません。';return}
      const tick=BigInt(data.tick), start=BigInt(wave.start), end=BigInt(wave.end)
      if(tick>=start&&tick<=end&&!wave.truncated){setCursor(tick);return}
      const last=BigInt(current.end), span=end-start||1n
      applyWindow([tick,tick+span>last?last:tick+span])
      pendingCursor=tick
    }catch(error){if(!controller.signal.aborted&&ticket===seekGeneration)$('cursor').textContent=error.message}
    finally{if(activeSeek===controller)activeSeek=null}
  }
  const cursorSignalIndexes=new WeakMap()
  function cursorSignalIndex(){
    let index=cursorSignalIndexes.get(wave)
    if(!index){
      index=new Map(wave.signals.map((signal,position)=>[signal.id,position]))
      cursorSignalIndexes.set(wave,index)
    }
    return index
  }
  function cursorView(){return point?.view??wave}
  function cursorSignals(){
    if(activeSignal===null)return cursorView().signals
    const position=cursorSignalIndex().get(activeSignal)
    return position===undefined?[]:[cursorView().signals[position]]
  }
  function clearPoint(reset=false){
    clearTimeout(pointTimer)
    point?.controller?.abort();point=null
    $('point-state').textContent='';$('point-retry').hidden=true
    $('edge-result').textContent=''
    if(reset){
      if(eventFrame!==null)cancelAnimationFrame(eventFrame)
      eventFrame=null;eventTable=null;eventPage=0;pointCache.clear();$('event-rows').replaceChildren()
    }
  }
  function resolvePoint(tick){
    if(point?.wave===wave&&point.tick===tick)return
    if(point)clearPoint()
    if(!wave.truncated)return
    const omitted=omittedAtCursor(rawWave,tick)
    if(!omitted.length)return
    const entry=point={wave,tick,loading:true}
    const key=String(tick)
    function apply(data){
      const raw=cursorPoint(rawWave,tick,omitted,data)
      entry.raw=raw
      const patch=projectWaveSlices(withUnobservedCutoff(data),slices)
      const mapped=new Map(patch.signals.map(s=>[s.id,s]))
      entry.view={...wave,signals:wave.signals.map(s=>mapped.get(s.id)??s)}
      entry.loading=false
      $('point-state').textContent='tick '+tick+' · '+omitted.length+' 信号を個別取得'+
        (data.truncated?' · この時刻にも上限あり。省略された値は不明です。':'')
    }
    if(pointCache.has(key)){apply(pointCache.get(key));return}
    $('point-state').textContent='tick '+tick+' · 未描画の値を取得中…'
    pointTimer=setTimeout(async()=>{
      if(point!==entry||!panel.open)return
      const controller=entry.controller=new AbortController()
      try{
        const response=await fetch(url({signals:omitted.map(s=>s.id).join(','),start:key,end:key}),
          {headers,signal:controller.signal})
        if(!response.ok)throw Error('対象時刻を取得できません。')
        const data=await response.json()
        if(point!==entry||wave!==entry.wave||!panel.open)return
        apply(data)
        pointCache.set(key,data)
        if(pointCache.size>3)pointCache.delete(pointCache.keys().next().value)
        updateCursorValues()
      }catch(error){
        if(point!==entry||controller.signal.aborted)return
        entry.loading=false
        $('point-state').textContent=error.message+' 省略範囲の値は不明です。'
        $('point-retry').hidden=false
      }
    },90)
  }
  $('point-retry').onclick=()=>{if(wave&&cursor!==null){clearPoint();setCursor(cursor)}}
  function buildEventTable(){
    const table=node('table'),head=node('tr'),title=node('strong')
    for(const label of ['信号','変化数','直前','時刻末','期待値（全幅）','照合'])head.append(node('th',label))
    table.append(head)
    const start=eventPage*eventPageSize
    const rows=wave.signals.slice(start,start+eventPageSize).map(s=>{
      const row=node('tr'),label=node('button',s.name),cell=node('td')
      label.onclick=()=>setCursorSignal(s.id)
      const cells=Array.from({length:5},()=>node('td'))
      cell.append(label);row.append(cell,...cells);table.append(row)
      return {row,label,cells}
    })
    const controls=node('div'),prev=node('button','前の信号'),next=node('button','次の信号')
    prev.disabled=eventPage===0;next.disabled=start+eventPageSize>=wave.signals.length
    const move=delta=>{
      eventPage=Math.max(0,Math.min(Math.ceil(wave.signals.length/eventPageSize)-1,eventPage+delta))
      eventTable=null;eventRows()
    }
    prev.onclick=()=>move(-1);next.onclick=()=>move(1)
    controls.append(prev,node('span',' '+(start+1)+'–'+Math.min(start+eventPageSize,wave.signals.length)+' / '+wave.signals.length+' '),next)
    $('event-rows').replaceChildren(title,controls,table)
    return {wave,title,rows,start}
  }
  function eventRows(){
    if(eventFrame!==null||!$('tick-events').open)return
    eventFrame=requestAnimationFrame(()=>{
      eventFrame=null
      if(!wave||cursor===null||!$('tick-events').open)return
      const view=cursorView(),raw=point?.raw??rawWave
      const expectedAt=new Map(expectedRows().filter(e=>e.tick===cursor).map(e=>[e.id,e.value]))
      if(eventTable?.wave!==wave){
        if(eventTable&&eventTable.wave!==wave)eventPage=0
        eventPage=Math.min(eventPage,Math.max(0,Math.ceil(wave.signals.length/eventPageSize)-1))
        eventTable=buildEventTable()
      }
      const radix=$('radix').value
      eventTable.title.textContent='tick '+cursor+' · '+view.signals.length+' 信号'
      for(const [local,{row,label,cells}] of eventTable.rows.entries()){
        const i=eventTable.start+local,s=view.signals[i]
        if(!s)continue
        const events=signalEventWindow(s,cursor,cursor),value=cursorValue(s,cursor)
        const omitted=s.validBefore!=null&&cursor>=BigInt(s.validBefore)
        const display=v=>waveValuePreview(formatWaveValue(v,s.width,radix),60).text
        const expected=expectedAt.get(s.id)
        const selected=String(activeSignal===s.id)
        if(label.getAttribute('aria-pressed')!==selected)label.setAttribute('aria-pressed',selected)
        let verdict='—'
        if(expected!==undefined){
          const actual=cursorValue(raw.signals[i],cursor)
          const comparison=compareWaveSample(actual,expected,raw.signals[i].width)
          verdict=({MATCH:'時刻末一致',DIFFERENT:'時刻末に差異あり',FOUR_STATE_MATCH:'4値一致・機能判定保留',
            UNKNOWN:'未知値・判定保留',UNAVAILABLE:'未観測・判定保留'})[comparison]
        }
        const values=[omitted?'不明':String(events.count),display(events.initial),display(value),
          expected===undefined?'—':waveValuePreview(expected,60).text,verdict]
        for(let j=0;j<values.length;j++)if(cells[j].textContent!==values[j])cells[j].textContent=values[j]
        row.classList.toggle('wave-disagreement',verdict==='時刻末に差異あり')
      }
    })
  }
  $('tick-events').ontoggle=eventRows
  const formatInspectorValue=createWaveValueFormatter()
  let inspectorText=null
  function updateValueInspector(){
    if(!$('value-inspector').open)return
    const signal=wave&&cursor!==null?cursorSignals()[0]:null
    if(!signal){
      $('value-label').textContent='カーソル信号を選択してください。'
      $('value-full').textContent=''
      inspectorText=null
      return
    }
    const radix=$('radix').value,value=cursorValue(signal,cursor)
    $('value-label').textContent=signal.name+' · '+signal.width+' bit · '+radix+' · tick '+cursor+waveSliceDescription(signal,radix)
    const text=formatInspectorValue(value,signal.width,radix)
    if(inspectorText!==text){$('value-full').textContent=text;inspectorText=text}
  }
  $('value-inspector').ontoggle=updateValueInspector
  function setCursor(tick){
    if(!wave||tick<BigInt(wave.start)||tick>BigInt(wave.end))return
    if(cursor!==tick){
      activeSeek?.abort();activeSeek=null;seekGeneration++
      $('edge-result').textContent=''
    }
    cursor=tick
    resolvePoint(tick)
    updateCursorValues()
  }
  function updateCursorValues(){
    const tick=cursor
    $('add-marker').disabled=false
    $('add-expected').disabled=!chosen.size
    $('tick').value=String(tick)
    const status=$('cursor'), radix=$('radix').value
    let changed=cursorWave!==cursorView()||summarySignal!==activeSignal
    cursorWave=cursorView();summarySignal=activeSignal
    const allSignals=cursorSignals()
    // Pointer motion must not format or concatenate every lane in a large
    // trace. All signals remain available through the signal selector and
    // value inspector; disclose the omitted summary entries explicitly.
    const signals=allSignals.length>12?allSignals.slice(0,12):allSignals
    for(const signal of signals){
      const value=cursorValue(signal,tick)
      let formatted=formattedValues.get(signal)
      if(!formatted||formatted.value!==value||formatted.radix!==radix){
        const preview=waveValuePreview(formatWaveValue(value,signal.width,radix))
        formatted={value,radix,label:signal.name+'='+preview.text+(preview.truncated?' (省略)':'')}
        formattedValues.set(signal,formatted);changed=true
      }
    }
    const attached=cursorTick.parentNode===status&&cursorValues.parentNode===status
    if(!attached)status.replaceChildren(cursorTick,cursorValues)
    const tickText='tick '+tick
    if(cursorTick.textContent!==tickText)cursorTick.textContent=tickText
    if(changed||!attached||cursorSummary===null){
      const text=' · '+signals.map(signal=>formattedValues.get(signal).label).join(' · ')+
        (allSignals.length>signals.length?' · ほか '+(allSignals.length-signals.length)+' 信号（信号選択で確認）':'')
      if(text!==cursorSummary||!attached)cursorValues.textContent=text
      cursorSummary=text
    }
    updateCursorControls()
    updateValueInspector()
    eventRows()
    paintCursor()
  }
  function paintCursor(){
    const mark=$('wave-cursor')
    const laneMark=$('wave-lane')
    const index=wave&&activeSignal!==null?(cursorSignalIndex().get(activeSignal)??-1):-1
    laneMark.hidden=!cursorGeometry||index<0
    if(!laneMark.hidden)laneMark.style.top=(26+index*42)+'px'
    mark.hidden=!cursorGeometry||cursor===null
    if(!mark.hidden)mark.style.transform='translateX('+cursorGeometry.px(cursor)+'px)'
  }
  function open(fileId,initial=null){
    if(fileId!==undefined){
      if(!artifacts.some(f=>f.id===fileId))return false
      select.value=fileId
    }
    if(!panel.open)panel.show();$('context').textContent=requirement()||'';reset(initial)
    const box=$('requirement-context'), context=requirementContext()
    box.replaceChildren()
    if(!context){box.append(node('p','要求が選択されていません。'));return true}
    box.append(node('strong','選択中の要求 · '+context.id),node('p',context.title||''))
    if(context.statement)box.append(node('p',context.statement))
    if(context.anchor){
      const jump=node('button','仕様原文へ')
      jump.onclick=()=>{panel.close();window.dispatchEvent(new CustomEvent('sael:source-jump',{
        detail:{artifact:context.anchor.artifact,span:context.anchor.snapshot.span,search:true,relatedIds:[context.id]}}))}
      box.append(jump)
    }else box.append(node('p','有効な仕様原文の範囲が取得されていません。'))
    box.append(node('small','選択中の要求は波形との対応や検証結果を保証しません。'))
    return true
  }
  button.onclick=()=>open()
  $('close').onclick=()=>panel.close()
  const resize=createWaveResizeScheduler(
    ()=>panel.open?[canvas.parentElement.parentElement.clientWidth,
      canvas.parentElement.parentElement.clientHeight,window.devicePixelRatio||1]:null,
    draw)
  const waveScroller=canvas.parentElement.parentElement
  waveScroller.addEventListener('scroll',()=>{
    if(!panel.open||scrollFrame!==null)return
    scrollFrame=requestAnimationFrame(()=>{
      scrollFrame=null
      if(!panel.open||!paintedViewport)return
      const next=waveLaneViewport(waveScroller.scrollTop,waveScroller.clientHeight||400,
        paintedViewport.count)
      if(next.top!==paintedViewport.top||next.bottom!==paintedViewport.bottom)draw(true)
    })
  },{passive:true})
  panel.onclose=()=>{
    projectionController?.abort();projectionController=null
    if(scrollFrame!==null)cancelAnimationFrame(scrollFrame)
    if(denseRedraw!==null)cancelAnimationFrame(denseRedraw)
    denseRedraw=null;renderSignal.retainVisible([])
    scrollFrame=null;resize.reset();stopPolling()
  }
  window.addEventListener('sael:source-trace',()=>{if(panel.open)panel.close()})
  select.onchange=()=>reset()
  let debounce
  $('search').oninput=()=>{pendingSignalId=null;pendingSignalName=null;clearTimeout(debounce);debounce=setTimeout(()=>{
    offset=0;search=$('search').value;request({search,after:offset},'signals')
  },200)}
  $('start').oninput=updateWindowControls
  $('end').oninput=()=>{$('end').dataset.edited='yes';updateWindowControls()}
  $('window').onsubmit=e=>{e.preventDefault();loadWave(true)}
  $('radix').onchange=draw
  $('cursor-signal').onchange=()=>setCursorSignal($('cursor-signal').value===''?null:Number($('cursor-signal').value))
  $('wave-table').ontoggle=()=>{if($('wave-table').open)renderSignalTable()}
  $('cursor-form').onsubmit=e=>{
    e.preventDefault()
    const text=$('tick').value
    if(!wave||!/^\d{1,19}$/.test(text)||BigInt(text)<BigInt(wave.start)||BigInt(text)>BigInt(wave.end)){
      $('cursor').textContent='表示区間内の tick を指定してください。';return
    }
    setCursor(BigInt(text))
  }
  for(const [name,direction] of [['prev-change',-1],['next-change',1]]){
    $(name).onclick=()=>moveToChange(direction)
  }
  for(const [name,direction] of [['earlier',-1],['later',1]])$(name).onclick=()=>{
    try{applyWindow(moveWindow(BigInt($('start').value),BigInt($('end').value),BigInt(current.end),direction))}catch{}
  }
  $('zoom').onclick=()=>{
    try{applyWindow(zoomWindow(BigInt($('start').value),BigInt($('end').value),BigInt(current.end),cursor))}catch{}
  }
  $('cancel').onclick=async()=>{
    await fetch('/api/v1/waveform/cancel',{method:'POST',headers:{...headers,'Content-Type':'application/json',
      'X-SAEL-Confirm':'yes'},body:JSON.stringify({snapshotId:snapshot.snapshotId,artifactId:select.value})})
  }
  $('retry').onclick=()=>request({retry:'1'},'signals')
  new ResizeObserver(()=>{if(panel.open)resize.notify()}).observe(canvas.parentElement.parentElement)
  window.addEventListener('resize',()=>{if(panel.open)resize.notify()})
  return {openFile:fileId=>open(fileId),openFailure:(fileId,context)=>open(fileId,{failureContext:context,returnToFailure:context.returnToFailure}),
    openSignal:({artifactId,signalId,name,sourceCandidate,returnToDiagram})=>{
    if(!Number.isSafeInteger(signalId)||signalId<1||typeof name!=='string'||!name||name.length>1024)return false
    return open(artifactId,{signalId,name,sourceCandidate,returnToDiagram})
  }}
}
