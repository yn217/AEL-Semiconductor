import {compareInstanceFields} from './instance-comparison.mjs'

// Expand one module at a time. Keep source syntax and resolved definitions
// separate from elaborated connectivity.
export function* ancestors(id,parents){
  const seen=new Set([id])
  let parent=parents.get(id)
  while(parent&&!seen.has(parent)){
    seen.add(parent)
    yield parent
    parent=parents.get(parent)
  }
}

// Asks the app to show the source anchor (spec original / RTL / pattern); the app resolves the ID.
export function jumpToAnchor(id){
  if(id)window.dispatchEvent(new CustomEvent('sael:anchor-jump',{detail:{id}}))
}

// What an elaboration result says besides the selected hierarchy (ELAB-D06, REM-032). Branches that the
// selected parameters/defines did not elaborate and unresolved references are returned apart from the
// instances so they cannot be read as selected hierarchy or as an error-free build.
export function elaborationNotes(data){
  // Only a registered artifact ID can be opened; elaboration falls back to a raw file name when it cannot map one.
  const id=value=>typeof value==='string'&&/^[A-Z][A-Z0-9_-]*$/.test(value)?value:null
  const KIND={module:'モジュール',package:'package',interface:'interface',class:'class',member:'メンバ',identifier:'識別子'}
  const unresolved=(Array.isArray(data.unresolved)?data.unresolved:[]).map(item=>({
    label:(KIND[item.kind]||item.kind||'参照')+' '+(item.name?"'"+item.name+"'":'(名前不明)')+' が未解決',
    artifactId:id(item.file),line:Number.isInteger(item.line)?item.line:null}))
  const rows=Array.isArray(data.unselected)?data.unselected:[]
  const total=Number.isInteger(data.unselectedTotal)?data.unselectedTotal:rows.length
  return {
    partial:data.status==='partial',
    partialText:data.status==='partial'
      ?'未解決の参照があるため部分結果です。解決できた階層だけを表示しています（エラー '+(data.errorCount||0)+' 件）。':'',
    limited:data.status==='limit'||Boolean(data.truncated),
    unresolved,
    unresolvedTotal:Number.isInteger(data.unresolvedTotal)?data.unresolvedTotal:unresolved.length,
    unresolvedTruncated:Boolean(data.unresolvedTruncated),
    unselected:{total,shown:rows.length,truncated:Boolean(data.unselectedTruncated)||total>rows.length,capped:Boolean(data.unselectedTruncated),
      items:rows.map(item=>({label:item.path+(item.name?'':' (無名)'),artifactId:id(item.artifactId),
        line:Number.isInteger(item.line)?item.line:null}))}
  }
}

// A stored result is only current for the configuration it was made from. When the configuration digest of a new
// result differs from the one the reviewer last saw, name the parts that changed instead of silently swapping results.
const PART_LABEL={profileId:'profile',tops:'top',defines:'define',parameters:'parameter',includeDirs:'include ディレクトリ',languageMode:'言語モード',toolMode:'ツールモード',sources:'ソース(filelist)',includes:'include ファイル'}
// One remembered result per project and profile, so opening another project is not reported as a configuration change.
export function elaborationStorageKey(hash){
  const params=new URLSearchParams(String(hash||'').replace(/^#/,''))
  return 'sael.elaboration.last.'+(params.get('project')||'-')+'.'+(params.get('profile')||'-')
}
export function invalidationNote(previous,data){
  if(!previous||typeof previous!=='object'||typeof previous.digest!=='string')return null
  if(typeof data.configDigest!=='string'||previous.digest===data.configDigest)return null
  const before=previous.parts&&typeof previous.parts==='object'?previous.parts:null
  const after=data.configParts&&typeof data.configParts==='object'?data.configParts:null
  const changed=before&&after?Object.keys(PART_LABEL).filter(key=>before[key]!==after[key]):[]
  const names=changed.map(key=>PART_LABEL[key])
  return {changed,
    text:'構成が変更されたため、前回の解析結果は無効です'+(names.length?'（変更: '+names.join('、')+'）':'（変更箇所を特定できません。パーサの版が変わった可能性があります）')+'。以下は新しい構成での結果です。'}
}

// What a source change can have invalidated, from the server's comparison with the previous snapshot (REM-032).
// 'instances' is a lower bound: packages, macros and shared units are not traced, and the note says so.
// Parents of directly changed instances: their own text is unchanged but the port connections they make must be re-checked.
function connectionPart(impact){
  const paths=Array.isArray(impact.connectionPaths)?impact.connectionPaths.filter(path=>typeof path==='string').slice(0,100):[]
  const total=Number.isInteger(impact.connectionPathsTotal)?impact.connectionPathsTotal:paths.length
  if(!total||impact.scope!=='instances')return {connectionPaths:[],connectionText:''}
  return {connectionPaths:paths,
    connectionText:'ポート接続の再確認対象（親インスタンス、自身のテキストは変更なし）: '+total+' 件'+(total>paths.length?'（先頭 '+paths.length+' 件のみ表示）':'')}
}

const STAGE_LABELS={changed_file:'変更ファイル',include_dependency:'include依存',definition:'definition',instance:'instance',
  connection_type_dependency:'接続/型/依存',trace_candidate:'trace候補'}

function staged(impact){
  const stages=Array.isArray(impact.stageResults)?impact.stageResults.filter(s=>s&&STAGE_LABELS[s.stage]):[]
  const stageText=stages.length?'無効化の段階: '+stages.map(s=>STAGE_LABELS[s.stage]+' '+s.state).join(' · '):''
  const unknown=Array.isArray(impact.unknownPaths)?impact.unknownPaths.filter(path=>typeof path==='string'):[]
  const unknownTotal=Number.isInteger(impact.unknownPathsTotal)?impact.unknownPathsTotal:unknown.length
  const unknownText=unknownTotal?'他の定義への依存を追跡できず、影響の有無が未確認のインスタンス: '+unknownTotal+' 件':''
  const reresolution=Array.isArray(impact.reresolution)?impact.reresolution.filter(row=>row&&typeof row.oldPath==='string'):[]
  const reresolutionTotal=Number.isInteger(impact.reresolutionTotal)?impact.reresolutionTotal:reresolution.length
  const reresolutionText=reresolutionTotal?'前の版にあり今の版にないインスタンス: '+reresolutionTotal+' 件（自動では置き換えず、再解決候補として表示）':''
  const trace=impact.traceCandidates||{}
  const traceText=trace.status==='known'
    ?'実装 trace 候補: '+(trace.candidates||[]).length+' 件'
    :trace.status==='partial'
      ?'実装 trace 候補: '+(trace.candidates||[]).length+' 件（未確認のインスタンスの trace '+(trace.unconfirmed||[]).length+' 件は含まず、未判定）'
      :'trace候補: 未確認（対応表がないため）'
  return {stageText,unknownText,reresolutionText,traceText}
}

export function impactNote(impact){
  if(!impact||typeof impact!=='object')return null
  if(impact.status==='unavailable')return {paths:[],connectionPaths:[],connectionText:'',...staged({}),
    text:'前の版からの影響範囲は計算できませんでした（'+String(impact.reason||'不明')+'）。影響がないという意味ではありません。'}
  if(!['all','instances'].includes(impact.scope))return null
  const listed=Array.isArray(impact.affectedPaths)?impact.affectedPaths.filter(path=>typeof path==='string').slice(0,100):[]
  const total=Number.isInteger(impact.affectedPathsTotal)?impact.affectedPathsTotal:listed.length
  const files=Array.isArray(impact.changedFiles)?impact.changedFiles.length:0
  const cut=total>listed.length?'（先頭 '+listed.length+' 件のみ表示）':''
  const connection=connectionPart(impact)
  const extra=staged(impact)
  if(total===0)return {paths:[],...connection,...extra,text:'前回の版のインスタンスのうち、影響を受けるものは見つかりませんでした。'+
    (impact.scope==='instances'?'パッケージやマクロなど他の定義が依存するファイルは追跡していません。':'')}
  if(impact.scope==='all')return {paths:listed,...connection,...extra,
    text:'変更を局所化できないため、前回の版のすべてのインスタンス（'+total+' 件）が影響を受けうるものとして扱います。'+cut}
  return {paths:listed,...connection,...extra,
    text:'変更されたファイル '+files+' 件から、影響を受けうるインスタンスは '+total+' 件です。パッケージやマクロなど他の定義が依存するファイルは追跡していないため、これより多い可能性があります。'+cut}
}

export function setupHierarchy(panel,snapshotId,session,openSource,profileId=null){
  function element(tag,text){const node=document.createElement(tag);if(text)node.textContent=text;return node}
  const headers={'X-SAEL-Session':session||''}
  function selectable(expression){
    if(typeof expression!=='string'||expression.length>2048)return false
    function count(text,depth){
      text=text.trim()
      if(depth>8)return -1
      const match=text.match(/^[A-Za-z_][A-Za-z0-9_$]{0,255}\s*(?:\[\s*-?\d{1,9}\s*(?:(:|\+:|-:)\s*(-?\d{1,9})\s*)?\])?$/)
      if(match)return ['+:','-:'].includes(match[1])&&Number(match[2])<=0?-1:1
      if(/^(?:\d+)?'[sS]?[bBoOdDhH][0-9a-fA-F_xXzZ?]+$|^\d+$|^'[01xXzZ]$/.test(text))return 0
      if(!text.startsWith('{')||!text.endsWith('}'))return -1
      let level=0,start=1,total=0
      for(let i=1;i<text.length-1;i++){
        const char=text[i]
        if(char==='{'||char==='[')level++
        else if(char==='}'||char===']'){if(--level<0)return -1}
        else if(char===','&&level===0){
          const n=count(text.slice(start,i),depth+1)
          if(n<0)return -1
          total+=n;start=i+1
        }
      }
      const last=count(text.slice(start,-1),depth+1)
      return level||last<0||total+last>64?-1:total+last
    }
    return count(expression,0)>0
  }
  function signalDiagram(signal,items){
    const ns='http://www.w3.org/2000/svg'
    const svgNode=(tag,attrs={},text)=>{
      const node=document.createElementNS(ns,tag)
      for(const [key,value] of Object.entries(attrs))node.setAttribute(key,String(value))
      if(text!==undefined)node.textContent=text
      return node
    }
    const scroll=element('div');scroll.className='signal-diagram'
    const svg=svgNode('svg',{width:440,height:48+items.length*34,role:'img','aria-label':signal+' の接続先'})
    svg.append(svgNode('path',{d:`M24 30 V${Math.max(30,40+(items.length-1)*34)}`}))
    svg.append(svgNode('rect',{x:8,y:4,width:150,height:26,rx:4}),svgNode('text',{x:16,y:22},signal))
    items.forEach((item,i)=>{
      const y=38+i*34, label=item.instance+'.'+item.port+(item.segment!==item.expression?' · '+item.segment:'')+
        (item.match==='width_unknown'?' ?':'')
      svg.append(svgNode('path',{d:`M24 ${y+13} H168`,'stroke-dasharray':item.match==='width_unknown'?'4 4':'none'}),
        svgNode('rect',{x:168,y,width:264,height:26,rx:4}),svgNode('text',{x:176,y:y+18},label))
    })
    scroll.append(svg)
    return scroll
  }
  async function net(container,module,signal,start=0){
    const ticket=Symbol();container.ticket=ticket;container.textContent='接続先を取得中…'
    try{
      const params=new URLSearchParams({snapshot:snapshotId,module,signal,start:String(start),size:'50'})
      const response=await fetch('/api/v1/hierarchy/net?'+params,{headers})
      if(!response.ok)throw Error('接続先を取得できません。')
      const {data,profileId,snapshotId:returnedSnapshot}=await response.json()
      if(!container.isConnected||container.ticket!==ticket)return
      if(returnedSnapshot!==snapshotId)throw Error('スナップショットが一致しません。')
      container.replaceChildren(element('strong',signal+' · 同名の接続先 '+data.total+' 件'))
      container.append(signalDiagram(signal,data.items))
      for(const item of data.items){
        const line=element('div',item.instance+'.'+item.port+' · '+item.module+
          ' · '+item.expression+(item.match==='width_unknown'?'（全幅との重なりは未確定）':''))
        const symbol=item.segment?.match(/^([A-Za-z_][A-Za-z0-9_$]{0,255})(?:\s*\[|$)/)?.[1]
        if(symbol&&profileId&&data.artifactId){
          const compare=element('button','親モジュールの仕様と照合'),host=element('div')
          compare.onclick=async()=>{
            if(host.childElementCount){host.replaceChildren();return}
            try{
              const {renderSignalCompare}=await import('../features/spec-rtl/rtl-signal-compare.mjs')
              renderSignalCompare(host,{snapshotId,profileId,session,artifactId:data.artifactId,module,symbol,openSource})
            }catch(error){host.textContent=error.message}
          }
          line.append(' ',compare,host)
        }
        container.append(line)
      }
      const nav=element('div')
      if(start){const prev=element('button','前へ');prev.onclick=()=>net(container,module,signal,Math.max(0,start-50));nav.append(prev)}
      if(start+50<data.total){const next=element('button','次へ');next.onclick=()=>net(container,module,signal,start+50);nav.append(next)}
      if(nav.childElementCount)container.append(nav)
    }catch(error){if(container.isConnected&&container.ticket===ticket)container.textContent=error.message}
  }
  function appendElaborationNotes(container,data){
    const notes=elaborationNotes(data)
  if(notes.unresolved.length){
      const list=element('details'), title=element('summary','未解決の参照 '+notes.unresolvedTotal+(notes.unresolvedTruncated?' 件以上':' 件'))
    list.append(title)
    for(const item of notes.unresolved){
      const line=element('div',item.label+(item.line?' · '+item.line+' 行':''))
      if(item.artifactId&&item.line){const open=element('button','該当箇所を開く');open.onclick=()=>openSource(item.artifactId,item.line);line.append(open)}
      list.append(line)
    }
    if(notes.unresolvedTruncated)list.append(element('small','先頭 '+notes.unresolved.length+' 件を表示しています。'))
    container.append(list)
  }
  if(notes.unselected.total){
    const list=element('details'), title=element('summary','非選択の枝 '+notes.unselected.total+' 件（選択した parameter / define では展開されていません）')
    list.append(title)
    for(const item of notes.unselected.items){
      const line=element('div',item.label+(item.line?' · '+item.line+' 行':''))
      if(item.artifactId&&item.line){const open=element('button','定義を開く');open.onclick=()=>openSource(item.artifactId,item.line);line.append(open)}
      list.append(line)
    }
    if(notes.unselected.truncated)list.append(element('small','先頭 '+notes.unselected.shown+' 件のみ表示しています（全体 '+notes.unselected.total+(notes.unselected.capped?' 件以上':' 件')+'）。'))
    container.append(list)
  }
  }
  async function elaborated(container,offset=0,resumeId=null,readOnly=false){
    const ticket=Symbol();container.ticket=ticket
    container.textContent='プロファイルを展開中…'
    try{
      const post=async(path)=>{
        const response=await fetch(path,{method:'POST',headers:{...headers,'Content-Type':'application/json',
          'X-SAEL-Confirm':'yes'},body:JSON.stringify({snapshotId})})
        if(!response.ok)throw Error(response.status===503?'別の展開処理を実行中です。':'展開を開始できません。')
        return (await response.json()).data
      }
      const jobKey=elaborationStorageKey(location.hash)+'.job.'+snapshotId
      const remember=id=>{try{sessionStorage.setItem(jobKey,id)}catch(error){console.debug('job storage unavailable',error)}}
      const forget=()=>{try{sessionStorage.removeItem(jobKey)}catch(error){console.debug('job storage unavailable',error)}}
      const readJob=async id=>{
        const response=await fetch('/api/v1/elaboration/jobs/'+encodeURIComponent(id)+'?snapshot='+encodeURIComponent(snapshotId),{headers})
        if(response.status===409||response.status===404){forget();throw Error('保存した展開ジョブは利用できません。展開を再実行してください。')}
        if(!response.ok)throw Error('展開状態を取得できません。')
        const data=(await response.json()).data
        if(data.snapshotId!==snapshotId||data.jobId!==id)throw Error('展開ジョブの版が一致しません。')
        return data
      }
      let job=readOnly?{state:'completed'}:resumeId?await readJob(resumeId):await post('/api/v1/elaboration/jobs')
      if(job.snapshotId&&job.snapshotId!==snapshotId)throw Error('展開ジョブの版が一致しません。')
      if(job.jobId)remember(job.jobId)
      const cancelJob=()=>job.jobId?post('/api/v1/elaboration/jobs/'+job.jobId+'/cancel'):Promise.resolve()
      const cancel=element('button','展開をキャンセル')
      cancel.onclick=async()=>{
        cancel.disabled=true
        try{await cancelJob()}catch(error){console.debug('elaboration cancellation failed',error)}
      }
      if(job.state==='queued'||job.state==='running')container.append(cancel)
      while(job.state==='queued'||job.state==='running'){
        await new Promise(resolve=>setTimeout(resolve,400))
        // Jobs are shared by snapshot. Closing one view must not cancel another view's work.
        if(!container.isConnected||container.ticket!==ticket)return
        job=await readJob(job.jobId)
      }
      if(!container.isConnected||container.ticket!==ticket)return
      if(!readOnly)forget()
      if(job.state==='canceled'){container.textContent='展開をキャンセルしました。';return}
      if(job.state!=='completed'){
        container.replaceChildren(element('strong',job.message||'展開に失敗しました。入力と解析上限を確認してください。'))
        try{
          const previous=JSON.parse(sessionStorage.getItem(elaborationStorageKey(location.hash))||'null')
          const note=invalidationNote(previous,job)
          if(note)container.append(element('p',note.text))
        }catch(error){console.debug('elaboration notice unavailable',error)}
        appendElaborationNotes(container,job)
        if(Array.isArray(job.failedScopes)&&job.failedScopes.length){
          const details=element('details'), summary=element('summary','公開を妨げた診断 '+job.failedScopes.length+' 件')
          details.append(summary)
          for(const scope of job.failedScopes.slice(0,100))
            details.append(element('div',[scope.kind,scope.name||scope.problem||'',scope.file||'',scope.line||''].filter(Boolean).join(' · ')))
          if(job.failedScopes.length>100)details.append(element('small','先頭 100 件を表示しています。'))
          container.append(details)
        }
        return
      }
      const response=await fetch('/api/elaboration/'+snapshotId+'?offset='+offset,{headers})
      if(!response.ok)throw Error(response.status===503?'展開処理中です。再試行してください。':
        '展開できません。入力または解析上限を確認してください。')
      const data=await response.json()
      if(!container.isConnected||container.ticket!==ticket)return
      container.replaceChildren(element('strong','展開階層 · '+data.status))
      if(data.diagnostics)container.append(element('pre',data.diagnostics))
      if(data.truncated)container.append(element('small','解析上限に達したため結果は部分的です。'))
      const notes=elaborationNotes(data)
      try{
        const key=elaborationStorageKey(location.hash), previous=JSON.parse(sessionStorage.getItem(key)||'null')
        const note=previous&&previous.snapshotId!==snapshotId?invalidationNote(previous,data):null
        if(note)container.append(element('p',note.text))
        if(typeof data.configDigest==='string')sessionStorage.setItem(key,JSON.stringify({snapshotId,digest:data.configDigest,parts:data.configParts||null}))
      }catch(error){console.debug('elaboration notice unavailable',error)}
      const impactInfo=impactNote(data.impact)
      if(impactInfo){
        const list=element('details'), title=element('summary','前の版からの影響範囲')
        list.append(title,element('p',impactInfo.text))
        for(const path of impactInfo.paths)list.append(element('div',path))
        if(impactInfo.connectionText){
          list.append(element('p',impactInfo.connectionText))
          for(const path of impactInfo.connectionPaths)list.append(element('div',path))
        }
        for(const line of [impactInfo.stageText,impactInfo.unknownText,impactInfo.reresolutionText,impactInfo.traceText])
          if(line)list.append(element('p',line))
        container.append(list)
      }
      if(notes.partial)container.append(element('p',notes.partialText))
      appendElaborationNotes(container,data)
      for(const item of data.items){
        const row=element('details'), title=element('summary',item.path+' · '+item.module)
        const parameters=Object.entries(item.parameters||{})
        if(parameters.length){
          const values=parameters.slice(0,8).map(([key,value])=>key+' = '+String(value).slice(0,80)).join(' · ')
          title.append(element('small',' · '+values+(parameters.length>8?' · …':'')))
        }
        row.append(title)
        let shown=false
        row.ontoggle=()=>{
          if(!row.open||shown)return
          shown=true
          const source=element('button','定義RTLを開く')
          source.onclick=()=>openSource(item.artifactId,item.line)
          row.append(source,element('div',Object.entries(item.parameters).map(([k,v])=>k+' = '+v).join(' · ')))
          if(item.definitionRef){
            const compare=element('button','同一定義のインスタンスを比較'), panel=element('div')
            let request=0
            const show=async offset=>{
              const ticket=++request
              panel.textContent='比較を取得中…'
              try{
                const params=new URLSearchParams({definition:item.definitionRef})
                if(offset===null){
                  if(item.pathSegments?.length)params.set('selectedSegments',JSON.stringify(item.pathSegments))
                  else params.set('selected',item.path)
                }
                else params.set('offset',String(offset))
                const response=await fetch('/api/elaboration/'+snapshotId+'?'+params,{headers})
                if(!response.ok)throw Error('インスタンスを取得できません。')
                const data=await response.json()
                if(ticket!==request||!panel.isConnected)return
                if(data.snapshotId!==snapshotId||(profileId&&data.profileId!==profileId))
                  throw Error('インスタンス比較の版または profile が一致しません。')
                panel.replaceChildren(element('p','展開済み '+data.total+' 件'+(data.partial?' · 部分結果':'')))
                const table=element('table'), head=element('tr')
                head.append(element('th','項目'))
                if(data.selectionFound===false)panel.append(element('p','選択インスタンスは比較結果にありません。'))
                for(const instance of data.items){
                  const isSelected=data.selectedInstanceId?instance.instanceId===data.selectedInstanceId:instance.path===item.path
                  const cell=element('th',instance.path+(isSelected?' · 選択中':''))
                  if(isSelected)cell.setAttribute('aria-current','true')
                  head.append(cell)
                }
                table.append(head)
                for(const field of compareInstanceFields(data.items)){
                  const tr=element('tr'), heading=element('th',field.key)
                  heading.append(element('small',' · '+({different:'既知差分',unknown:'未判定',same:'表示範囲で一致'}[field.state])+
                    (field.hasUnknown&&field.state==='different'?' · 未取得あり':'')))
                  tr.append(heading)
                  for(const value of field.values){
                    const cell=element('td'), label=element(field.state==='different'&&value.state!=='unknown'?'mark':'span',
                      value.state==='unknown'?'不明':value.state==='absent'?'項目なし':value.text)
                    cell.append(label);tr.append(cell)
                  }
                  table.append(tr)
                }
                const scroll=element('div');scroll.style.overflow='auto';scroll.append(table);panel.append(scroll)
                panel.append(element('small','差分と一致は表示中の比較ページ内の既知値に基づきます。'))
                if(data.items.some(i=>i.portsTruncated))panel.append(element('small','一部のポートは表示上限に達しています。'))
                if(data.offset){const prev=element('button','前の比較');prev.onclick=()=>show(Math.max(0,data.offset-8));panel.append(prev)}
                if(data.nextOffset!=null){const next=element('button','次の比較');next.onclick=()=>show(data.nextOffset);panel.append(next)}
                const selected=element('button','選択インスタンスへ');selected.onclick=()=>show(null);panel.append(selected)
              }catch(error){if(ticket===request)panel.textContent=error.message}
            }
            compare.onclick=()=>void show(null)
            row.append(compare,panel)
          }
          for(const port of item.ports)row.append(element('div',port.name+' · '+port.direction+' · '+port.type))
          if(item.portCount>item.ports.length)row.append(element('small','ポート表示は先頭100件です。'))
        }
        container.append(row)
      }
      const nav=element('div')
      if(offset){const prev=element('button','前へ');prev.onclick=()=>elaborated(container,Math.max(0,offset-50),null,true);nav.append(prev)}
      if(offset+50<data.total){const next=element('button','次へ');next.onclick=()=>elaborated(container,offset+50,null,true);nav.append(next)}
      container.append(nav)
    }catch(error){if(container.isConnected&&container.ticket===ticket)container.textContent=error.message}
  }
  async function page(container,module,start,ancestors){
    const ticket=Symbol()
    container.ticket=ticket
    container.textContent='取得中…'
    try{
      const params=new URLSearchParams({snapshot:snapshotId,module,start:String(start),size:'50'})
      const response=await fetch('/api/v1/hierarchy?'+params,{headers})
      if(!response.ok)throw Error('階層を取得できません。')
      const {data}=await response.json()
      if(!container.isConnected||container.ticket!==ticket)return
      container.replaceChildren()
      if(data.status!=='available'){
        container.textContent='定義 '+({missing:'未登録',ambiguous:'複数候補',unsupported:'解析不能'}[data.status]||data.status)
        return
      }
      const source=element('button',module+' のRTLを開く')
      source.onclick=()=>openSource(data.artifactId,data.startLine)
      container.append(source)
      if(start===0&&ancestors.length===1){
        const button=element('button','プロファイル展開階層'), result=element('div')
        button.onclick=()=>elaborated(result)
        container.append(button)
        try{
          const saved=sessionStorage.getItem(elaborationStorageKey(location.hash)+'.job.'+snapshotId)
          if(saved&&/^[A-Z][A-Z0-9_-]*$/.test(saved)){
            const resume=element('button','展開ジョブの状態を再取得')
            resume.onclick=()=>elaborated(result,0,saved)
            container.append(resume)
          }
        }catch(error){console.debug('job storage unavailable',error)}
        container.append(result)
      }
      if(start===0&&ancestors.length===1){
        const button=element('button','接続一覧(契約比較)'), result=element('div')
        const loadConnections=async(offset=0)=>{
          try{
            const query=new URLSearchParams({snapshot:snapshotId,module,start:String(offset),size:'50'})
            const response=await fetch('/api/v1/interface-contract/connections?'+query,{headers})
            if(!response.ok)throw Error('接続一覧を取得できません。')
            const body=await response.json()
            if(body.snapshotId!==snapshotId||body.profileId!==profileId)throw Error('接続一覧の版が一致しません。')
            const {renderInterfaceContract}=await import('/interface-contract.mjs')
            renderInterfaceContract(result,body.data,{snapshot:body.snapshotId,profile:body.profileId},selection=>{
              if(selection.source?.anchorRef){jumpToAnchor(selection.source.anchorRef);return}
              if(selection.role==='rtl'){
                const hit=selection.endpoint || (selection.endpoints.length===1 ? selection.endpoints[0] : null)
                if(hit?.sourceAnchors?.length)jumpToAnchor(hit.sourceAnchors[0])
                else if(hit?.artifactId)openSource(hit.artifactId,1)
              }
            })
            if(offset>0){const prev=element('button','前の接続');prev.onclick=()=>loadConnections(Math.max(0,offset-50));result.append(prev)}
            if(offset+body.data.items.length<body.data.total){const next=element('button','次の接続');next.onclick=()=>loadConnections(offset+50);result.append(next)}
          }catch(error){result.textContent=error.message}
        }
        button.onclick=()=>loadConnections()
        container.append(button,result)
      }
      if(start===0&&ancestors.length===1){
        const button=element('button','メモリ契約比較'), result=element('div')
        button.onclick=async()=>{
          try{
            const response=await fetch('/api/v1/memory-contract/comparison?'+new URLSearchParams({snapshot:snapshotId}),{headers})
            if(!response.ok)throw Error('メモリ契約を取得できません。')
            const body=await response.json()
            if(body.snapshotId!==snapshotId)throw Error('メモリ契約の版が一致しません。')
            const {renderMemoryContract}=await import('/memory-contract.mjs')
            renderMemoryContract(result,body.data,{snapshot:body.snapshotId,profile:profileId},
              selection=>{result.dataset.selected=JSON.stringify(selection)},[],target=>jumpToAnchor(target.id))
          }catch(error){result.textContent=error.message}
        }
        container.append(button,result)
      }
      if(start===0&&ancestors.length===1){
        const button=element('button','割込み契約'), result=element('div')
        button.onclick=async()=>{
          try{
            const response=await fetch('/api/v1/interrupt-contract/analysis?'+new URLSearchParams({snapshot:snapshotId}),{headers})
            if(!response.ok)throw Error('割込み契約を取得できません。')
            const body=await response.json()
            const {renderInterruptContract}=await import('/interrupt-contract.mjs')
            renderInterruptContract(result,body.data,{snapshot:body.snapshotId,profile:profileId},selection=>{result.dataset.selected=JSON.stringify(selection);jumpToAnchor(selection.anchors[0])})
          }catch(error){result.textContent=error.message}
        }
        container.append(button,result)
      }
      if(start===0&&ancestors.length===1){
        const button=element('button','電源契約'), result=element('div')
        button.onclick=async()=>{
          try{
            const response=await fetch('/api/v1/power-contract/view?'+new URLSearchParams({snapshot:snapshotId}),{headers})
            if(!response.ok)throw Error('電源契約を取得できません。')
            const body=await response.json()
            const {renderPowerContract}=await import('/power-contract.mjs')
            result.replaceChildren()
            if(body.data.status!=='available'){result.textContent='未判定: '+(body.data.reason||'電源契約なし');return}
            for(const item of body.data.items){
              const host=element('div');host.dataset.powerItem=item.id;result.append(host)
              renderPowerContract(host,item.view,{onSelect:row=>{result.dataset.selected=JSON.stringify({id:row.id,anchor:row.anchor??null,snapshot:body.snapshotId,profile:item.view.profileId});jumpToAnchor(row.anchor)}})
            }
          }catch(error){result.textContent=error.message}
        }
        container.append(button,result)
      }
      if(start===0&&ancestors.length===1){
        const button=element('button','Transaction順序'), result=element('div')
        button.onclick=async()=>{
          try{
            const response=await fetch('/api/v1/transaction-ordering/view?'+new URLSearchParams({snapshot:snapshotId}),{headers})
            if(!response.ok)throw Error('Transaction順序を取得できません。')
            const body=await response.json()
            const {renderOrdering}=await import('/transaction-ordering.mjs')
            result.replaceChildren()
            if(body.data.status!=='available'){result.textContent='未判定: '+(body.data.reason||'順序契約なし');return}
            for(const item of body.data.items){
              const host=element('div');host.dataset.orderingItem=item.id;result.append(host)
              renderOrdering(host,item,{snapshot:body.snapshotId,profile:body.profileId},a=>window.dispatchEvent(new CustomEvent('sael:source-jump',{detail:{artifact:a.file,span:{startLine:a.line,startColumn:1,endLine:a.line,endColumn:2},search:true}})))
            }
          }catch(error){result.textContent=error.message}
        }
        container.append(button,result)
      }
      if(start===0&&ancestors.length===1){
        const button=element('button','SoC整合'), result=element('div')
        button.onclick=async()=>{
          try{
            const response=await fetch('/api/v1/soc-consistency/view?'+new URLSearchParams({snapshot:snapshotId}),{headers})
            if(!response.ok)throw Error('SoC整合を取得できません。')
            const body=await response.json()
            const {renderSocConsistency}=await import('/soc-consistency.mjs')
            result.replaceChildren()
            if(body.data.status!=='available'){result.textContent='未判定: '+(body.data.reason||'SoC整合データなし');return}
            for(const item of body.data.items){
              const host=element('div');host.dataset.socItem=item.id;result.append(host)
              renderSocConsistency(host,item.result,{snapshot:body.snapshotId,profile:item.profile},selection=>{
                result.dataset.selected=JSON.stringify(selection)
                if(selection.snapshot!==snapshotId||selection.profile!==item.profile)return
                jumpToAnchor(selection.anchorIds[0])
              })
            }
          }catch(error){result.textContent=error.message}
        }
        container.append(button,result)
      }
      if(!data.total)container.append(element('small',' 直接のインスタンス宣言なし'))
      for(const edge of data.items){
        const row=element('details'), summary=element('summary',edge.instance+' · '+edge.module+
          (edge.resolution==='resolved'?'':' · '+edge.resolution))
        row.append(summary)
        const body=element('div');body.className='hierarchy-body';row.append(body)
        let bindingsShown=false
        const showBindings=()=>{
          if(bindingsShown)return
          bindingsShown=true
          if(edge.connectionMode!=='named')body.append(element('small','位置指定または wildcard の接続は表示できません。'))
          if(edge.parameterMode==='unsupported')body.append(element('small','位置指定 parameter は表示できません。'))
          for(const port of edge.connections){
            const line=element('div',port.name+' = '+(port.expression??'未接続')+' ')
            if(selectable(port.expression)){
              const lookup=element('button','接続先'), result=element('div')
              lookup.onclick=()=>net(result,module,port.expression)
              line.append(lookup,result)
            }
            body.append(line)
          }
          if(edge.connectionCount>edge.connections.length)body.append(element('small','接続式の一部を省略'))
          if(edge.parameterOverrides.length)body.append(element('small','Parameter '+edge.parameterOverrides.map(p=>p.name+' = '+p.expression).join(', ')))
        }
        row.addEventListener('toggle',()=>{if(row.open)showBindings()})
        if(edge.resolution==='resolved'&&!ancestors.includes(edge.module)){
          const children=element('div');row.append(children)
          let loaded=false
          row.ontoggle=()=>{if(row.open&&!loaded){loaded=true;page(children,edge.module,0,[...ancestors,edge.module])}}
        }
        container.append(row)
      }
      const nav=element('div')
      if(start){const prev=element('button','前へ');prev.onclick=()=>page(container,module,Math.max(0,start-50),ancestors);nav.append(prev)}
      if(start+50<data.total){const next=element('button','次へ');next.onclick=()=>page(container,module,start+50,ancestors);nav.append(next)}
      if(nav.childElementCount)container.append(nav)
    }catch(error){if(container.isConnected&&container.ticket===ticket)container.textContent=error.message}
  }
  panel.addEventListener('click',event=>{
    const module=event.target.closest('[data-explore-module]')?.dataset.exploreModule
    if(!module)return
    const explorer=panel.querySelector('.hierarchy-explorer')
    if(explorer)page(explorer,module,0,[module])
  })
}
