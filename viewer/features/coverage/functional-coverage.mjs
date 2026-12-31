// Functional coverage GUI (docs/57 9.4). Renders only what the pinned API returned; missing or
// unverifiable evidence is shown as 未判定/未収集 and never as a confirmed hit or rate.
export const STATE_LABEL={hit:'到達',below_goal:'目標未達',zero:'0件',not_collected:'未収集',unsupported:'未対応',unknown:'未判定'}
export const CELL=28
const MAX_WINDOW=200

export const stateLabel=s=>STATE_LABEL[s]||'未判定'

function add(parent,tag,text,cls){
  const el=document.createElement(tag)
  if(text!==undefined)el.textContent=text
  if(cls)el.className=cls
  parent.append(el)
  return el
}

export function rateText(d){
  if(d.percent===null||d.percent===undefined)return '達成率 未確定（未測定 '+d.unmeasured+' 件）'
  return '達成率 '+d.percent+'%'
}

export function visibleWindow(scrollTop,scrollLeft,height,width,rowCount,colCount){
  const clamp=(start,count,total)=>{
    const s=Math.max(0,Math.min(start,Math.max(0,total-1)))
    return [s,Math.max(1,Math.min(count,MAX_WINDOW,Math.max(1,total-s)))]
  }
  const [row_start,row_size]=clamp(Math.floor(scrollTop/CELL),Math.ceil(height/CELL)+1,rowCount)
  const [col_start,col_size]=clamp(Math.floor(scrollLeft/CELL),Math.ceil(width/CELL)+1,colCount)
  return {row_start,row_size,col_start,col_size}
}

export function defaultFetch(snapshotId){
  return async(params,signal)=>{
    const q=new URLSearchParams(params)
    const response=await fetch('/api/browse/'+snapshotId+'/functional-coverage/view?'+q,{signal})
    const body=await response.json().catch(()=>({}))
    if(!response.ok)throw Object.assign(Error(body.message||'取得できません'),{status:response.status,details:body.details})
    return body
  }
}

export function renderFunctionalCoverage(host,{snapshotId,profileId,artifactId,fetchJson,onSelect,onNavigate}){
  host.replaceChildren()
  host.dataset.functionalCoverage=''
  const pin=add(host,'p',undefined,'fc-pin')
  pin.dataset.pin=''
  const status=add(host,'p');status.setAttribute('role','status')
  const groups=add(host,'div');groups.dataset.groups=''
  const table=add(host,'div');table.dataset.table=''
  const denom=add(host,'div');denom.dataset.denominator=''
  const matrixHost=add(host,'div');matrixHost.dataset.matrixHost=''
  const detail=add(host,'div');detail.dataset.detail=''
  let run=null
  let selectionEpoch=0, detailEpoch=0
  const ctl={}

  async function call(params,signal){
    const body=await fetchJson({artifact:artifactId,...(run?{run}:{}),...params},signal)
    if(body.snapshotId!==snapshotId||(profileId&&body.profileId!==profileId))
      throw Error('snapshot/profile が一致しません。再読み込みしてください。')
    return body
  }
  function showPin(b){
    pin.textContent=`snapshot ${b.snapshotId.slice(0,12)} · profile ${b.profileId} · artifact ${b.artifactId} · run ${b.runId??'なし'} (${b.runEvidence??'unknown'}) · digest ${b.definitionDigest.slice(0,12)}`
    pin.dataset.snapshot=b.snapshotId;pin.dataset.profile=b.profileId;pin.dataset.run=b.runId??''
  }
  function fail(error){
    status.textContent=error.message
    status.dataset.error=String(error.status||'')
    const runs=error.details?.runs
    if(error.status===409&&Array.isArray(runs)&&runs.length>1){
      const choose=add(host,'div');choose.dataset.runChoice=''
      add(choose,'span','複数の run があります。合算せず 1 つを選択してください:')
      for(const r of runs)add(choose,'button',r).onclick=()=>{run=r;choose.remove();start()}
    }
  }

  async function showDetail(binId,instance){
    const epoch=selectionEpoch, detailRequest=++detailEpoch
    try{
      const {cell}=await call({op:'cell',bin:binId,instance})
      if(epoch!==selectionEpoch||detailRequest!==detailEpoch)return
      detail.replaceChildren()
      detail.dataset.bin=cell.binId;detail.dataset.state=cell.state
      add(detail,'strong','選択セル '+cell.binId)
      add(detail,'p','sample event: '+(cell.sampleEvent||'未定義'),'fc-sample').dataset.field='sampleEvent'
      add(detail,'p','iff: '+(cell.iffRef||'なし'),'fc-iff').dataset.field='iff'
      add(detail,'p','範囲: '+(cell.rangeSpec??'未定義')).dataset.field='range'
      if(cell.transitionSpec!=null)add(detail,'p','遷移: '+JSON.stringify(cell.transitionSpec))
      if(cell.wildcard!=null)add(detail,'p','wildcard: '+cell.wildcard)
      add(detail,'p','hit: '+(cell.hitCount===null?'—':cell.hitCount)+'（'+stateLabel(cell.state)+'）').dataset.field='hit'
      add(detail,'p','run: '+(cell.runId??'なし')).dataset.field='run'
      const src=add(detail,'p',cell.sourceMissing?'原文根拠: なし（未確認）':'原文根拠: '+cell.sourceAnchors.map(a=>typeof a==='string'?a:JSON.stringify(a)).join(', '))
      src.dataset.field='source';src.dataset.missing=String(!!cell.sourceMissing)
      for(const location of cell.sourceLocations||[]){
        const link=add(detail,'button',(location.scope==='bin'?'bin 原文 · ':'定義原文 · ')+location.id)
        link.onclick=()=>onNavigate?.({artifact:location.artifactId,span:location.span,search:true})
        link.disabled=!onNavigate
      }
      if(cell.unresolvedSources?.length)add(detail,'p','原文位置未解決: '+cell.unresolvedSources.join(', '))
      for(const artifact of cell.runArtifacts||[]){
        const link=add(detail,'button','run 証跡 · '+artifact)
        link.onclick=()=>onNavigate?.({artifact,search:true});link.disabled=!onNavigate
      }
      onSelect?.({binId:cell.binId,instanceRef:instance,state:cell.state,snapshotId,profileId:cell.profileId,
        runId:cell.runId,sourceAnchors:cell.sourceAnchors})
    }catch(error){if(epoch===selectionEpoch&&detailRequest===detailEpoch)fail(error)}
  }

  async function showDenominator(group,instance){
    const epoch=selectionEpoch
    try{
      const {denominator:d}=await call({op:'denominator',group,instance})
      if(epoch!==selectionEpoch)return
      denom.replaceChildren()
      const btn=add(denom,'button','分母 '+d.denominator+' · 到達 '+d.knownCovered+' · '+rateText(d))
      btn.dataset.denominatorButton=''
      const list=add(denom,'ul');list.hidden=true;list.dataset.exclusions=''
      btn.onclick=()=>{list.hidden=!list.hidden}
      if(!d.excluded.length)add(list,'li','除外なし')
      for(const e of d.excluded)add(list,'li',`${e.binId} · ${e.kind==='ignore'?'ignore（分母外）':'illegal（分母外）'} · hit ${e.hitCount??'—'}`).dataset.excluded=e.binId
      if(d.illegalHits.length)add(denom,'p','illegal bin に hit あり: '+d.illegalHits.join(', ')).dataset.illegalHits=d.illegalHits.join()
    }catch(error){if(epoch===selectionEpoch)fail(error)}
  }

  async function showTable(group,instance){
    const epoch=selectionEpoch
    let pageRequest=0
    let offset=0
    async function page(start){
    const request=++pageRequest
    try{
      const {table:t}=await call({op:'bins',group,instance,start,size:100})
      if(epoch!==selectionEpoch||request!==pageRequest)return
      offset=t.start
      table.replaceChildren()
      add(table,'strong',`bin 表 ${group}/${instance}（${t.total} 件）`)
      const tbl=add(table,'table'),body=add(tbl,'tbody')
      for(const r of t.items){
        const tr=add(body,'tr');tr.dataset.bin=r.binId;tr.dataset.state=r.state
        add(tr,'td',r.binId);add(tr,'td',r.kind);add(tr,'td',r.rangeSpec??'未定義')
        add(tr,'td',r.hitCount===null?'—':String(r.hitCount));add(tr,'td',stateLabel(r.state))
        tr.tabIndex=0;tr.onclick=()=>showDetail(r.binId,instance)
        tr.onkeydown=e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();showDetail(r.binId,instance)}}
      }
      const nav=add(table,'nav')
      const prev=add(nav,'button','前へ');prev.disabled=offset===0;prev.onclick=()=>page(Math.max(0,offset-100))
      const next=add(nav,'button','次へ');next.disabled=offset+100>=t.total;next.onclick=()=>page(offset+100)
    }catch(error){if(epoch===selectionEpoch&&request===pageRequest)fail(error)}
    }
    await page(0)
  }

  async function showMatrix(cross,instance){
    const epoch=selectionEpoch
    const box=add(matrixHost,'div');box.dataset.cross=cross
    add(box,'strong','cross '+cross)
    const view=add(box,'div');view.dataset.matrix=cross
    view.style.cssText='overflow:auto;width:420px;height:224px;position:relative'
    const inner=add(view,'div');inner.style.cssText='position:relative'
    let controller=null,timer=null
    async function load(){
      controller?.abort();controller=new AbortController()
      const w=visibleWindow(view.scrollTop,view.scrollLeft,view.clientHeight||224,view.clientWidth||420,
        Number(inner.dataset.rows||1),Number(inner.dataset.cols||1))
      try{
        const {matrix:m}=await call({op:'matrix',cross,instance,...w},controller.signal)
        if(epoch!==selectionEpoch)return
        inner.style.width=m.colCount*CELL+'px';inner.style.height=m.rowCount*CELL+'px'
        inner.dataset.rows=m.rowCount;inner.dataset.cols=m.colCount;inner.dataset.total=m.totalCells
        inner.replaceChildren()
        view.dataset.window=`${w.row_start},${w.col_start}`
        for(const c of m.cells){
          const symbol=c.kind==='ignore'?'I':c.kind==='illegal'?'!':c.state==='hit'?'●':c.state==='zero'?'0':'?'
          const b=add(inner,'button',symbol)
          b.dataset.bin=c.binId;b.dataset.state=c.state;b.dataset.row=c.row;b.dataset.col=c.col
          b.title=c.binId+' · '+c.kind+' · '+stateLabel(c.state)
          b.setAttribute('aria-label',b.title)
          b.style.cssText=`position:absolute;width:${CELL-2}px;height:${CELL-2}px;top:${c.row*CELL}px;left:${c.col*CELL}px;padding:0`
          b.onclick=()=>showDetail(c.binId,instance)
        }
        box.querySelector('[data-unplaced]')?.remove()
        if(m.unplacedBins){const note=add(box,'small',`座標未定義 ${m.unplacedBins} bin は bin 表で確認してください。`);note.dataset.unplaced=''}
        if(!m.cells.length&&!m.totalCells&&!m.unplacedBins)add(box,'small','この cross に bin 定義がありません').dataset.empty=''
      }catch(error){if(epoch===selectionEpoch&&error.name!=='AbortError'){fail(error);view.dataset.error=String(error.status||'')}}
    }
    view.addEventListener('scroll',()=>{clearTimeout(timer);timer=setTimeout(load,30)})
    await load()
  }

  async function select(group,instance){
    const epoch=++selectionEpoch
    detailEpoch++
    table.replaceChildren();denom.replaceChildren();matrixHost.replaceChildren();detail.replaceChildren()
    await Promise.all([showTable(group.id,instance),showDenominator(group.id,instance)])
    if(epoch!==selectionEpoch)return
    matrixHost.replaceChildren()
    for(const cross of group.crossRefs||[]){
      if(epoch!==selectionEpoch)return
      await showMatrix(cross,instance)
    }
  }

  async function start(){
    selectionEpoch++;detailEpoch++
    status.textContent='取得中…'
    try{
      const b=await call({op:'groups'})
      showPin(b);run=b.runId||run
      status.textContent=b.rejected.length?`${b.rejected.length} 件の測定値は定義と一致せず除外しました`:''
      groups.replaceChildren()
      if(!b.covergroups.length)add(groups,'p','covergroup がありません')
      for(const g of b.covergroups){
        for(const inst of g.instances.length?g.instances:[]){
          const btn=add(groups,'button',`${g.id} / ${inst}`)
          btn.dataset.group=g.id;btn.dataset.instance=inst
          btn.onclick=()=>select(g,inst)
        }
        if(!g.instances.length)add(groups,'p',g.id+'：instance なし（未測定）').dataset.group=g.id
      }
    }catch(error){fail(error)}
  }
  ctl.start=start
  start()
  return ctl
}
