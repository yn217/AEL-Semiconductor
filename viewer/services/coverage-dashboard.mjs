// Navigate only populated cells. Missing denominator cells stay unselectable.
export function coverageCellDestination(cells,row,col,key,{control=false}={}){
  if(!cells.size)return null
  const positions=[...cells.keys()].map(k=>k.split(',').map(Number)).sort((a,b)=>a[0]-b[0]||a[1]-b[1])
  if(key==='Home'||key==='End'){
    const same=control?positions:positions.filter(([r])=>r===row)
    const p=key==='Home'?same[0]:same.at(-1)
    return p?cells.get(p.join(',')):null
  }
  if(control)return null
  const delta={ArrowUp:[-1,0],ArrowDown:[1,0],ArrowLeft:[0,-1],ArrowRight:[0,1]}[key]
  if(!delta)return null
  const candidates=positions.filter(([r,c])=>delta[0]?c===col&&(r-row)*delta[0]>0:r===row&&(c-col)*delta[1]>0)
  candidates.sort((a,b)=>Math.abs(a[0]-row)+Math.abs(a[1]-col)-Math.abs(b[0]-row)-Math.abs(b[1]-col))
  return candidates.length?cells.get(candidates[0].join(',')):null
}

export function setupCoverageDashboard(button,{request,snapshot,openRequirement=()=>{},openPattern=()=>{}}){
  const dialog=document.createElement('dialog')
  dialog.className='decision-preview'
  dialog.style.cssText='width:min(1200px,94vw);max-width:94vw;max-height:90vh;overflow:auto'
  dialog.setAttribute('aria-label','網羅性ダッシュボード')
  dialog.innerHTML='<header><strong>網羅性ダッシュボード</strong> <button data-close>閉じる</button></header>'+
    '<p>指標ごとの期待集合を表示します。総合完成度は算出しません。</p>'+
    '<label>対象範囲 <select data-scope></select></label> <button data-refresh>更新</button>'+
    '<p data-context></p><nav><button data-overview>指標一覧</button> <button data-matrix>章・観点マトリクス</button> '+
    '<button data-registered>登録義務の網羅性</button> <button data-metric>義務指標の詳細</button> <button data-quality>AI 抽出評価</button> <button data-gates>Completion Gate</button> <button data-back>戻る</button></nav>'+
    '<p role="status" data-status></p><section data-content></section>'
  document.body.append(dialog)
  const $=s=>dialog.querySelector(s), content=$('[data-content]'), status=$('[data-status]'), scope=$('[data-scope]')
  let generation=0, controller, state={mode:'overview'}, history=[], overview, resolution=null, boardCache=null
  const metricCache=new Map()
  const el=(tag,text)=>{const e=document.createElement(tag);if(text!=null)e.textContent=String(text);return e}
  const action=(label,fn)=>{const b=el('button',label);b.type='button';b.onclick=fn;return b}
  async function api(mode,extra={},signal){
    const q=new URLSearchParams({snapshot:snapshot.snapshotId,mode,...extra})
    if(scope.value)q.set('scope',scope.value)
    const r=await request('/api/v1/coverage-dashboard?'+q,{signal,headers:{'X-SAEL-Session':snapshot.session||''}})
    if(!r.ok)throw Error('データを取得できません ('+r.status+')')
    const result=await r.json()
    if(result.snapshotId!==snapshot.snapshotId)throw Error('表示版が変更されました')
    return result.data
  }
  function navigate(next){history.push(state);state=next;load()}
  function table(headers,rows){
    const wrap=el('div');wrap.style.cssText='overflow:auto;max-height:52vh'
    const t=el('table'),head=el('thead'),tr=el('tr')
    headers.forEach(h=>tr.append(el('th',h)));head.append(tr);t.append(head)
    const body=el('tbody')
    rows.forEach(row=>{const r=el('tr');row.forEach(v=>{const c=el('td');if(v instanceof Node)c.append(v);else c.textContent=String(v??'—');r.append(c)});body.append(r)})
    t.append(body);wrap.append(t);return wrap
  }
  function pager(next){
    const nav=el('nav')
    if(state.offset)nav.append(action('前へ',()=>{state.offset=Math.max(0,state.offset-50);load()}))
    if(next!=null)nav.append(action('次へ',()=>{state.offset=next;load()}))
    content.append(nav)
  }
  function renderMatrix(data){
    const controls=el('div'), area=el('div'), filter=el('input')
    filter.placeholder='文書・グループを絞り込み';filter.setAttribute('aria-label','取得ページ内の絞り込み')
    filter.value=state.matrixQuery||''
    const transpose=action('転置',()=>{state.transposed=!state.transposed;draw()})
    controls.append(transpose,filter,el('small','取得ページ内の表示'))
    content.append(controls,area)
    function draw(){
      area.replaceChildren()
      transpose.textContent=state.transposed?'文書を行に表示':'グループを行に表示'
      const query=filter.value.trim().toLocaleLowerCase()
      const cells=data.items.filter(r=>!query||[r.document,r.group].some(v=>String(v).toLocaleLowerCase().includes(query)))
      const rowKey=state.transposed?'group':'document', colKey=state.transposed?'document':'group'
      const rows=[...new Set(cells.map(r=>r[rowKey]))], cols=[...new Set(cells.map(r=>r[colKey]))]
      const columnIndex=new Map(cols.map((col,index)=>[col,index]))
      const rowCells=new Map(rows.map(row=>[row,new Map()]))
      for(const cell of cells)rowCells.get(cell[rowKey]).set(columnIndex.get(cell[colKey]),cell)
      const wrap=el('div');wrap.style.cssText='overflow:auto;max-height:52vh'
      const t=el('table'), h=el('thead'), hr=el('tr'), body=el('tbody'), buttons=new Map()
      t.style.cssText='table-layout:auto;width:max-content;min-width:100%;white-space:nowrap'
      let focused=null
      for(const label of [state.transposed?'グループ / 文書':'文書 / グループ',...cols]){
        const th=el('th',label);th.style.cssText='position:sticky;top:0;background:var(--panel);z-index:1';hr.append(th)
      }
      h.append(hr);t.append(h,body)
      rows.forEach((row,i)=>{
        const tr=el('tr'), th=el('th',row);th.scope='row';tr.append(th)
        // Collapse consecutive absent cells into one spanning cell.
        const gap=count=>{
          if(!count)return
          const td=el('td','—');td.colSpan=count
          td.setAttribute('aria-label','該当なし · '+count+' 列');tr.append(td)
        }
        let nextColumn=0
        for(const [j,r] of [...rowCells.get(row)].sort((a,b)=>a[0]-b[0])){
            gap(j-nextColumn)
            const td=el('td')
            const b=action(r.numerator+'/'+r.denominator,()=>navigate({mode:'detail',sid:state.sid,
              view:'denominator',group:r.group,document:r.document,offset:0}))
            b.title='承認 '+r.approved+' · 承認対象外 '+r.excluded
            b.setAttribute('aria-label',r.document+' '+r.group+' '+b.textContent+' '+b.title)
            buttons.set(i+','+j,b)
            b.tabIndex=buttons.size===1?0:-1
            b.onfocus=()=>{
              if(focused&&focused!==b)focused.tabIndex=-1
              b.tabIndex=0;focused=b
            }
            b.onkeydown=e=>{
              if(e.altKey||e.metaKey||e.shiftKey)return
              const next=coverageCellDestination(buttons,i,j,e.key,{control:e.ctrlKey})
              if(next){e.preventDefault();next.focus()}
            }
            td.append(b)
            td.append(action('残件',()=>navigate({mode:'detail',sid:state.sid,
              view:'remaining',group:r.group,document:r.document,offset:0})))
            tr.append(td);nextColumn=j+1
        }
        gap(cols.length-nextColumn)
        body.append(tr)
      })
      wrap.append(t);area.append(wrap)
      if(!cells.length)area.append(el('p','このページに該当するセルはありません。'))
    }
    filter.oninput=()=>{state.matrixQuery=filter.value;draw()};draw()
  }
  async function load(){
    const id=++generation
    resolution?.dispose();resolution=null
    controller?.abort();controller=new AbortController()
    const signal=controller.signal
    status.textContent='取得中…';content.replaceChildren()
    $('[data-back]').disabled=!history.length
    try{
      if(state.mode==='metric'){
        const headers={'X-SAEL-Session':snapshot.session||''}
        const base='/api/browse/'+snapshot.snapshotId+'/coverage-dashboard'
        const read=async(path)=>{
          const response=await request(path,{signal,headers})
          if(!response.ok)throw Error(response.status===409?'集計の版が変わりました。再取得してください。':'指標を取得できません。')
          return response.json()
        }
        const runQuery=state.run?'?'+new URLSearchParams({run:state.run}):''
        const boardKey=snapshot.snapshotId+'/'+(state.run||'')
        const board=boardCache?.key===boardKey?boardCache.data:await read(base+runQuery)
        if(id!==generation)return
        if(board.snapshotId!==snapshot.snapshotId||board.profileId!==snapshot.profileId)throw Error('集計の版が一致しません。')
        boardCache={key:boardKey,data:board}
        const run=el('select');run.setAttribute('aria-label','実行範囲')
        for(const value of ['',...board.runs]){
          const opt=el('option',value||'実行指定なし');opt.value=value;run.append(opt)
        }
        run.value=state.run||'';run.onchange=()=>{state.run=run.value;state.memberPage=0;load()}
        const metric=el('select');metric.setAttribute('aria-label','義務指標')
        for(const value of ['applicability','plan','implementation','evaluated','passed']){
          const opt=el('option',value);opt.value=value;metric.append(opt)
        }
        metric.value=state.metric||'plan';metric.onchange=()=>{state.metric=metric.value;state.memberPage=0;load()}
        content.append(el('h3','登録義務の指標詳細 · profile 全体'),run,metric)
        const q=new URLSearchParams({metric:metric.value,digest:board.scopeDigest})
        if(state.run)q.set('run',state.run)
        const page=Math.max(0,state.memberPage||0),offset=page*100
        const cacheKey=board.scopeDigest+'/'+metric.value+'/'+offset
        const pageQuery=new URLSearchParams(q);pageQuery.set('offset',String(offset))
        const response=metricCache.get(cacheKey)??await read(base+'/members?'+pageQuery)
        if(id!==generation)return
        const data=response.data
        if(response.snapshotId!==snapshot.snapshotId||data.scopeDigest!==board.scopeDigest)throw Error('集計と詳細の範囲が一致しません。')
        metricCache.delete(cacheKey);metricCache.set(cacheKey,response)
        while(metricCache.size>4)metricCache.delete(metricCache.keys().next().value)
        status.textContent='範囲 '+data.scopeDigest+' · 分母 '+(data.rate?.denominator??'不明')+
          ' · 内訳 '+JSON.stringify(data.denominatorBreakdown)+' · 未判定 '+data.unknownCount
        content.append(action('同一範囲を CSV 出力',async()=>{
          try{
            const exported=await read(base+'/export?'+q)
            if(id!==generation||exported.data.scopeDigest!==board.scopeDigest)return
            const url=URL.createObjectURL(new Blob([exported.data.csv],{type:'text/csv;charset=utf-8'}))
            const a=el('a');a.href=url;a.download='coverage-'+metric.value+'.csv';a.click()
            setTimeout(()=>URL.revokeObjectURL(url),1000)
          }catch(error){if(id===generation)status.textContent=error.message}
        }))
        content.append(table(['要求','義務','分母','達成','根拠','Checkpoint / Compare'],data.members.map(row=>{
          const req=action(row.requirementId,()=>{dialog.close();openRequirement(row.requirementId)})
          const cps=el('div')
          for(const cp of row.checkpoints)cps.append(action(cp.patternId+' / '+cp.checkpointId,()=>{
            dialog.close();openPattern(cp.patternId,row.requirementId)
          }))
          cps.append(action('Compare',()=>{dialog.close();openRequirement(row.compare.requirementId)}))
          return [req,row.obligationId??'未登録',String(row.inDenominator),row.unknown?'未判定':String(row.met),
            row.reasons.join(' / '),cps]
        })))
        const nav=el('nav')
        if(page>0)nav.append(action('前へ',()=>{state.memberPage=page-1;load()}))
        nav.append(el('span',data.total?` ${offset+1}–${offset+data.members.length} / ${data.total} `:' 0 / 0 '))
        if(data.nextOffset!=null)nav.append(action('次へ',()=>{state.memberPage=page+1;load()}))
        content.append(nav)
        return
      }
      if(state.mode==='registered'){
        const q=new URLSearchParams({snapshot:snapshot.snapshotId,offset:String(state.offset||0),gaps:state.gaps?'1':'0'})
        const response=await request('/api/v1/registered-coverage?'+q,{signal,headers:{'X-SAEL-Session':snapshot.session||''}})
        if(!response.ok)throw Error('登録義務を取得できません ('+response.status+')')
        const result=await response.json();if(id!==generation)return
        const data=result.data
        status.textContent='登録済み義務のみ · '+data.total+' 件 / applicable '+data.applicable+' · その他 '+data.other
        const labels={patterns:'計画リンク',sourceLinks:'実装関連',currentRuns:'現行実行記録',recordedPass:'PASS 記録あり'}
        for(const [key,label] of Object.entries(labels))content.append(el('p',label+' '+data.counts[key]+'/'+data.applicable))
        content.append(el('p','PASS 記録ありは義務の承認や全実行の成功を示しません。'))
        content.append(action(state.gaps?'全義務を表示':'残件のみ',()=>{state.gaps=!state.gaps;state.offset=0;load()}))
        const links=(r,k)=>{
          const box=el('div')
          for(const id of r[k]){
            if(k==='patterns'&&r.requirementId)box.append(action(id,()=>{dialog.close();openPattern(id,r.requirementId)}))
            else if(k==='sourceLinks')box.append(action(id,()=>{
              dialog.close();document.dispatchEvent(new CustomEvent('sael:review-trace',{detail:id}))
            }))
            else box.append(el('span',id+' '))
          }
          if(r.linkCounts[k]>r[k].length)box.append(el('small',' … '+r.linkCounts[k]+' 件'))
          if(!r[k].length)box.append(el('span','未登録'))
          return box
        }
        content.append(table(['義務','要求','適用','計画','実装関連','現行実行','PASS 記録'],data.items.map(r=>[
          r.id,r.requirementId?action(r.requirementId,()=>{dialog.close();openRequirement(r.requirementId)}):'—',r.applicability,
          links(r,'patterns'),links(r,'sourceLinks'),links(r,'currentRuns'),links(r,'recordedPass')])))
        pager(data.next);return
      }
      if(!scope.options.length){
        const list=await api('overview',{},signal);if(id!==generation)return
        for(const s of list.scopes){const o=el('option',s.scopeId);o.value=s.scopeId;scope.append(o)}
        if(!scope.options.length){status.textContent='対象範囲がありません。原文カバレッジで範囲を作成してください。';return}
      }
      if(state.mode==='resolution'){
        const {mountCoverageResolution}=await import('../features/coverage/coverage-resolution.mjs')
        if(id!==generation)return
        async function transport(operation,payload,signal){
          const response=await request('/api/v1/coverage-resolution',{method:'POST',signal,
            headers:{'Content-Type':'application/json','X-SAEL-Session':snapshot.session||'','X-SAEL-Confirm':'yes'},
            body:JSON.stringify({snapshot:snapshot.snapshotId,scope:scope.value,operation,payload})})
          const result=await response.json()
          if(!response.ok)throw Error(result.message||'残件情報を取得できません。')
          if(result.snapshotId!==snapshot.snapshotId)throw Error('表示版が変更されました。')
          return result.data
        }
        status.textContent=''
        resolution=mountCoverageResolution(content,{api:transport,metricId:state.sid,binding:overview?.binding,
          downloadCsv:async (payload,signal)=>{
            const q=new URLSearchParams({snapshot:snapshot.snapshotId,scope:scope.value,metric:payload.snapshotId,
              view:payload.view||'remaining',...(payload.group?{group:payload.group}:{})})
            const response=await request('/api/v1/coverage-resolution-export?'+q,{
              signal,headers:{'X-SAEL-Session':snapshot.session||''}})
            if(!response.ok)throw Error('CSV を取得できません ('+response.status+')')
            return response.blob()
          },
          openTool:(id,context)=>{
            const target=document.getElementById(id)
            if(!target||target.disabled||target.hidden)return false
            if(id==='formal-verification-open'&&context?.modelDigest&&context?.obligationId)
              target.dataset.coverageFormal=JSON.stringify(context)
            target.click()
            return true
          },
          openTarget:(id,refs)=>{
            const target=document.getElementById('source-map-open')
            if(!target)return
            const focus=document.activeElement
            const scrolls=[dialog,...content.querySelectorAll('*')].filter(e=>e.scrollTop||e.scrollLeft)
              .map(e=>[e,e.scrollTop,e.scrollLeft])
            const restore=()=>{
              if(!dialog.open)return
              for(const [e,top,left] of scrolls){e.scrollTop=top;e.scrollLeft=left}
              if(focus?.isConnected)focus.focus({preventScroll:true})
            }
            document.addEventListener('sael:source-map-closed',restore,{once:true})
            target.dataset.mapScope=overview?.scopeId||scope.value
            target.dataset.mapReference=String(refs?.[0]||id)
            target.click()
          }})
        return
      }
      const data=await api(state.mode==='detail'?'page':state.mode,
        state.mode==='detail'?{sid:state.sid,view:state.view||'remaining',offset:String(state.offset||0),...(state.group?{group:state.group}:{}),...(state.document?{document:state.document}:{}),...(state.view==='dimension'?{dimension:state.dimension,value:state.value}:{})}:
        state.mode==='matrix'?{sid:state.sid,offset:String(state.offset||0)}:{},signal)
      if(id!==generation)return
      status.textContent=''
      if(state.mode==='overview'){
        overview=data
        $('[data-context]').textContent='Snapshot '+data.snapshot+' · Profile '+data.profile+' · Generation '+data.generation+
          ' · Policy '+(data.policy||'—')+' · '+(data.denominatorState||'UNKNOWN')
        const groups=[['原文管理',0,3],['要求抽出',3,8],['分析・レビュー',8,13],['動作網羅性',13,18],['形式検査・指摘',18,20],['設計・検証',20,24]]
        for(const [title,start,end] of groups){
          content.append(el('h3',title))
          const grid=el('div');grid.style.cssText='display:grid;grid-template-columns:repeat(auto-fit,minmax(215px,1fr));gap:.6rem'
          for(const card of data.cards.slice(start,end)){
            const box=el('article');box.style.cssText='border:1px solid #8886;border-radius:8px;padding:.7rem'
            box.append(el('strong',card.family+' '+card.name))
            if(!card.snapshots.length)box.append(el('p','未計測'))
            for(const s of card.snapshots){
              const st=s.stats, line=el('p')
              line.append(el('span',s.axis+' · '+s.state+' · '+s.status+' '))
              line.append(action(st?(st.display||'N/A')+' ('+(st.numerator??'？')+'/'+(st.denominator??'？')+')':'詳細',
                ()=>navigate({mode:'detail',sid:s.snapshotId,view:'remaining',offset:0})))
              line.append(action('行列',()=>navigate({mode:'matrix',sid:s.snapshotId,offset:0})))
              line.append(action('元の分母',()=>navigate({mode:'detail',sid:s.snapshotId,view:'denominator',offset:0})))
              line.append(action('完了残件',()=>navigate({mode:'detail',sid:s.snapshotId,view:'remaining',offset:0})))
              box.append(line)
            }
            grid.append(box)
          }
          content.append(grid)
        }
      }else if(state.mode==='matrix'){
        content.append(el('h3','文書 × 観点・グループ'),el('p',data.fresh?'取得時点で一致':'上流データ変更の可能性があります'))
        renderMatrix(data)
        pager(data.nextOffset)
      }else if(state.mode==='quality'){
        content.append(el('h3','対象文書の AI 抽出評価'),el('p','原文処理率と抽出精度は別の指標です。証跡の再検証は評価 Workbench で行ってください。'))
        if(!data.available){content.append(el('p','一致する公開可能な評価結果はありません。'));return}
        content.append(table(['評価 ID','構成','Recall','Precision','F1','重大見落とし','未裁定'],data.reports.map(r=>
          [r.reportId,r.configuration,...['EVAL-001','EVAL-002','EVAL-003'].map(k=>{
            const m=r.metrics[k];return m?.state==='VALIDATED'&&m.value!=null?(m.value*100).toFixed(1)+'%':m?.state||'UNKNOWN'
          }),r.criticalMisses,r.criticalUnresolved])))
        content.append(el('p','原文ハッシュ一致・DEV/TUNE のみ · '+data.freshness+(data.truncated?' · 最新50件まで':'')))
      }else if(state.mode==='detail'){
        content.append(el('h3','期待集合の詳細 · '+data.axis),el('p',data.fresh?'取得時点で一致':'上流データ変更の可能性があります'))
        content.append(el('p','分母状態 '+data.state+' · 全体分母 '+(data.wholeDenominator??'不明')+
          ' · 選択範囲の元の分母 '+(data.denominator??'不明')+
          ' · 完了残件 '+(data.remaining??'不明')+' · 表示対象 '+(data.filteredCount??'—')+
          (state.document?' · 文書 '+state.document:'')+(state.group?' · グループ '+state.group:'')))
        if(data.whole){
          const w=data.whole
          content.append(el('p','全体 · 指標 '+(w.numerator??'不明')+'/'+(w.denominator??'不明')+
            ' · 処理 '+w.processed+' · 承認 '+w.approved+' · 除外 '+w.excluded+
            ' · 完了残件 '+(w.remaining??'不明')+' · 同条件の表示対象 '+w.filteredCount))
        }
        if(data.stateCounts){
          const labels={processing:'処理',semantic:'仕様定義',review:'レビュー',reachability:'到達性',execution:'実行'}
          content.append(table(['区分','状態別件数'],Object.entries(data.stateCounts).map(([key,counts])=>
            [labels[key]||key,(()=>{
              const links=el('div')
              for(const [value,n] of Object.entries(counts)){
                const b=action(value+' '+n,()=>navigate({...state,view:'dimension',dimension:key,value,offset:0}))
                b.disabled=n===0;links.append(b)
              }
              return links
            })()])))
        }
        content.append(action('残件解消・版比較',()=>navigate({mode:'resolution',sid:state.sid})))
        const select=el('select')
        select.setAttribute('aria-label','義務の表示条件')
        for(const [v,label] of Object.entries({remaining:'完了残件',denominator:'元の分母全体',
          numerator:'指標達成',unmet:'指標未達',unprocessed:'未処理',excluded:'承認済み除外',unapproved:'未承認',
          failed:'実行 FAIL',notRun:'未実行',semanticUnknown:'仕様定義不明'})){
          const o=el('option',label);o.value=v;select.append(o)
        }
        if(state.view==='dimension'){
          const o=el('option',state.dimension+' · '+state.value);o.value='dimension';select.append(o)
        }
        select.value=state.view||'remaining';select.onchange=()=>{state.view=select.value;state.offset=0;load()}
        content.append(select)
        content.append(table(['義務 ID','状態','原文・証跡参照'],data.items.map(r=>{
          const refs=el('div')
          for(const ref of r.refs){
            refs.append(action(String(ref),()=>{
              const target=document.getElementById('source-map-open')
              if(!target)return
              target.dataset.mapScope=overview?.scopeId||scope.value
              target.dataset.mapReference=String(ref)
              dialog.close();target.click()
            }))
          }
          return [r.id,JSON.stringify(r.states),refs]
        })))
        pager(data.nextOffset)
      }else{
        if(!data.available){content.append(el('p','Gate 評価は未登録です。'));return}
        content.append(el('h3',data.stage+' · '+data.overall),el('p',data.fresh?'評価入力と一致':'評価入力が変更されています'))
        content.append(table(['Gate','状態','理由'],Object.values(data.gates).map(g=>[g.title,g.status,(g.reasons||[]).join(', ')])))
      }
    }catch(e){if(id===generation&&e.name!=='AbortError')status.textContent=e.message}
  }
  $('[data-close]').onclick=()=>dialog.close()
  dialog.addEventListener('close',()=>{generation++;controller?.abort();resolution?.dispose();resolution=null})
  $('[data-overview]').onclick=()=>navigate({mode:'overview'})
  $('[data-metric]').onclick=()=>navigate({mode:'metric',metric:'plan',run:''})
  $('[data-registered]').onclick=()=>navigate({mode:'registered',offset:0,gaps:true})
  $('[data-gates]').onclick=()=>navigate({mode:'gates'})
  $('[data-quality]').onclick=()=>navigate({mode:'quality'})
  $('[data-matrix]').onclick=()=>{if(state.sid)navigate({mode:'matrix',sid:state.sid,offset:0});else status.textContent='指標一覧の「行列」から対象を選択してください。'}
  $('[data-back]').onclick=()=>{if(history.length){state=history.pop();load()}}
  $('[data-refresh]').onclick=()=>{metricCache.clear();boardCache=null;load()}
  scope.onchange=()=>{metricCache.clear();boardCache=null;history=[];state={mode:'overview'};load()}
  button.onclick=()=>{dialog.showModal();load()}
}
