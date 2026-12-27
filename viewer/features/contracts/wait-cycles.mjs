// The Core classifies the supplied wait model. The viewer only renders evidence.
export function setupWaitCycles(button,{request,snapshot,jump}){
  const dialog=document.createElement('dialog')
  dialog.id='wait-cycles-view';dialog.className='decision-preview'
  dialog.setAttribute('aria-label','待ち依存の循環候補')
  dialog.innerHTML='<header><strong>待ち依存の循環候補</strong><button data-close>閉じる</button></header>'+
    '<label>登録済みモデル ID <input data-artifact placeholder="空欄は合成例"></label> '+
    '<label>対象シナリオ <select data-scenario></select></label> <button data-reload>再取得</button>'+
    '<p role="status" data-status></p><section><h3>待ち依存グラフ</h3><div data-graph></div></section>'+
    '<section><h3>待ち条件と解除選択肢</h3><div data-clauses></div></section>'+
    '<section><h3>循環候補・根拠</h3><div data-findings></div></section><p data-limits></p>'
  document.body.append(dialog)
  const q=s=>dialog.querySelector(s), select=q('[data-scenario]'), status=q('[data-status]')
  let scenarios=[], generation=0, controller=null
  const paragraph=(parent,text)=>{const p=document.createElement('p');p.textContent=text;parent.append(p)}
  function drawGraph(model){
    const host=q('[data-graph]');host.replaceChildren()
    if(model.nodes.length>200){paragraph(host,'ノードが多いため条件一覧を表示します。');return}
    const ns='http://www.w3.org/2000/svg'
    const el=(tag,attrs)=>{const n=document.createElementNS(ns,tag)
      for(const [k,v] of Object.entries(attrs))n.setAttribute(k,String(v));return n}
    const svg=el('svg',{viewBox:'0 0 640 340',role:'img','aria-label':'待ち依存グラフ',width:'100%'})
    const defs=el('defs',{}), marker=el('marker',{id:'wait-arrow',viewBox:'0 0 10 10',
      refX:9,refY:5,markerWidth:6,markerHeight:6,orient:'auto-start-reverse'})
    marker.append(el('path',{d:'M 0 0 L 10 5 L 0 10 z',fill:'currentColor'}));defs.append(marker);svg.append(defs)
    const points=new Map(model.nodes.map((n,i)=>{
      const a=2*Math.PI*i/Math.max(1,model.nodes.length)-Math.PI/2
      return [n.id,{x:320+235*Math.cos(a),y:170+125*Math.sin(a)}]
    }))
    for(const c of model.clauses)for(const choice of c.alternatives||[])for(const target of choice){
      const a=points.get(c.waiterRef), b=points.get(target)
      if(!a||!b)continue
      if(a===b){svg.append(el('path',{d:'M '+(a.x-18)+' '+(a.y-14)+' C '+(a.x-52)+' '+(a.y-50)+' '+(a.x+52)+' '+(a.y-50)+' '+(a.x+18)+' '+(a.y-14),
        fill:'none',stroke:'currentColor','marker-end':'url(#wait-arrow)'}));continue}
      const dx=b.x-a.x,dy=b.y-a.y,scale=Math.max(Math.abs(dx)/43,Math.abs(dy)/20)
      if(scale<=1)continue
      svg.append(el('line',{x1:a.x+dx/scale,y1:a.y+dy/scale,x2:b.x-dx/scale,y2:b.y-dy/scale,
        stroke:'currentColor','marker-end':'url(#wait-arrow)'}))
    }
    for(const n of model.nodes){
      const p=points.get(n.id), box=el('rect',{x:p.x-42,y:p.y-19,width:84,height:38,rx:6,
        fill:'var(--panel, #526479)',stroke:'currentColor'})
      const label=el('text',{x:p.x,y:p.y+4,'text-anchor':'middle',fill:'currentColor','font-size':12})
      label.textContent=n.id;svg.append(box,label)
    }
    host.append(svg)
  }
  function draw(){
    const model=scenarios.find(s=>s.id===select.value)
    const clauses=q('[data-clauses]'), findings=q('[data-findings]')
    clauses.replaceChildren();findings.replaceChildren()
    if(!model)return
    status.textContent=status.dataset.provenance+' · '+model.analysis.classification
    drawGraph(model)
    for(const c of model.clauses){
      const alternatives=c.alternatives==null?'未取得':!c.alternatives.length?'解除不能':
        c.alternatives.map(and=>and.length?'('+and.join(' AND ')+')':'即時解除').join(' OR ')
      const row=document.createElement('p')
      row.textContent=(c.id||'')+' · '+c.waiterRef+' → '+alternatives+' · '
      for(const ref of c.sourceRefs||[]){
        const link=document.createElement('button');link.textContent=ref
        link.addEventListener('click',async()=>{
          if(await jump(ref))dialog.close()
          else status.textContent='根拠anchorを解決できません: '+ref
        })
        row.append(link)
      }
      clauses.append(row)
    }
    for(const f of model.analysis.findings){
      const closure=f.closed==null?'前提不足で閉包未判定':f.closed?'構造上の閉路':'解除代替候補あり'
      paragraph(findings,(f.cycleWitness?.nodeRefs||f.members).join(' → ')+' · '+f.status+' · '+closure+
        ' · 根拠 '+f.waitClauseRefs.join(', ')+' · 解除候補 '+f.escapeCandidateClauseRefs.join(', '))
      for(const edge of f.cycleWitness?.edges||[]){
        paragraph(findings,edge.waiterRef+' → '+edge.targetRef+' · '+edge.waitClauseRefs.join(', '))
      }
      if(f.sourceRefs?.length)paragraph(findings,'原文参照 · '+f.sourceRefs.join(', '))
    }
    for(const gap of model.analysis.premiseGaps)
      paragraph(findings,(gap.clauseRef||'')+' · '+gap.reason)
    q('[data-limits]').textContent='デッドロック成立・不存在は未判定。 '+model.analysis.limitations.join(' / ')
  }
  async function load(){
    controller?.abort();controller=new AbortController()
    const current=++generation
    status.textContent='取得中…';select.replaceChildren()
    q('[data-graph]').replaceChildren();q('[data-clauses]').replaceChildren()
    q('[data-findings]').replaceChildren();q('[data-limits]').textContent=''
    try{
      const query=new URLSearchParams({snapshot:snapshot.snapshotId,profile:snapshot.profileId})
      const artifact=q('[data-artifact]').value.trim()
      if(artifact)query.set('artifact',artifact)
      const response=await request('/api/v1/wait-cycles?'+query,{signal:controller.signal,
        headers:{'X-SAEL-Session':snapshot.session||''}})
      if(!response.ok)throw Error('待ちモデルを取得できません。')
      const payload=await response.json()
      if(current!==generation)return
      if(payload.snapshotId!==snapshot.snapshotId||payload.profileId!==snapshot.profileId)
        throw Error('版またはprofileが一致しません。')
      if(payload.data.status!=='ok')throw Error(payload.data.status)
      scenarios=payload.data.scenarios
      status.dataset.provenance=payload.data.provenance||'出所未確認'
      for(const s of scenarios)select.add(new Option(s.id,s.id))
      draw()
    }catch(error){if(current===generation&&!controller.signal.aborted)status.textContent=error.message}
  }
  select.addEventListener('change',draw)
  q('[data-reload]').addEventListener('click',load)
  q('[data-close]').addEventListener('click',()=>dialog.close())
  dialog.addEventListener('close',()=>{generation++;controller?.abort()})
  button.addEventListener('click',()=>{dialog.showModal();void load()})
  return {load}
}
