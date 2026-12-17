// This report measures sampled antecedents, without implying proof or a
// functional-coverage percentage. Accept only bounded, nonnegative counters.
export function antecedentReport(value){
  if(value?.metric!=='posedge_antecedent_hits'||!value.counts||Array.isArray(value.counts)||
    typeof value.counts!=='object')return null
  const entries=Object.entries(value.counts)
  if(!entries.length||entries.length>1000||entries.some(([name,count])=>
    !/^a_[a-zA-Z0-9_]{1,120}$/.test(name)||!Number.isSafeInteger(count)||count<0))return null
  return entries.map(([name,count])=>({name,count})).sort((a,b)=>a.name.localeCompare(b.name))
}

export function setupAntecedentCoverage(files,snapshot){
  const sources=files.filter(f=>f.artifactKind==='coverage'&&/\.json$/i.test(f.path)&&
    Number.isInteger(f.lines)&&f.lines>0&&f.lines<=2000)
  if(!sources.length)return
  const button=document.createElement('button');button.textContent='前件カバレッジ';button.dataset.coverageOpen=''
  document.querySelector('header').append(button)
  const dialog=document.createElement('dialog');dialog.className='uvm-dialog'
  dialog.setAttribute('aria-label','SVA 前件カバレッジ')
  dialog.innerHTML='<header><strong>SVA 前件カバレッジ</strong><button data-close>閉じる</button></header>'+
    '<p>前件のサンプリング回数です。証明結果や機能カバレッジ率を示しません。</p>'+
    '<label>レポート <select data-file></select></label><label><input data-zero type="checkbox">未ヒットのみ</label>'+
    '<p data-status role="status"></p><div data-rows></div>'
  document.body.append(dialog)
  const el=k=>dialog.querySelector('[data-'+k+']')
  for(const f of sources){const opt=document.createElement('option');opt.value=f.id;opt.textContent=f.path;el('file').append(opt)}
  let controller=null, rows=[]
  function paint(){
    const visible=rows.filter(r=>!el('zero').checked||r.count===0)
    el('rows').replaceChildren()
    for(const row of visible){
      const item=document.createElement('article')
      item.textContent=row.name+' · '+row.count+' hits'+(row.count===0?' · 未ヒット':'')
      el('rows').append(item)
    }
    el('status').textContent=rows.length+' 前件 · 未ヒット '+rows.filter(r=>r.count===0).length+' · 表示 '+visible.length
  }
  async function load(){
    controller?.abort();const owner=controller=new AbortController()
    rows=[];el('rows').replaceChildren();el('status').textContent='レポート取得中…'
    const file=sources.find(f=>f.id===el('file').value)
    try{
      let text='', first=1
      while(first<=file.lines){
        const response=await fetch('/api/lines/'+file.id+'/'+file.hash+'/'+first,{signal:owner.signal})
        if(!response.ok)throw Error('レポートの版を確認してください。')
        const page=await response.json()
        if(!Array.isArray(page)||!page.length||page.some(line=>typeof line!=='string'))throw Error('レポートを読み取れません。')
        text+=page.join('\n')+'\n';first+=page.length
        if(text.length>131072)throw Error('レポートが大きすぎます。')
      }
      const parsed=antecedentReport(JSON.parse(text))
      if(!parsed)throw Error('対応する前件カバレッジ形式ではありません。')
      if(owner.signal.aborted)return
      rows=parsed;paint()
    }catch(error){if(!owner.signal.aborted)el('status').textContent=error.message}
  }
  button.onclick=()=>{dialog.showModal();load()}
  el('file').onchange=load;el('zero').onchange=()=>{if(rows.length)paint()}
  el('close').onclick=()=>dialog.close();dialog.onclose=()=>controller?.abort()
}
