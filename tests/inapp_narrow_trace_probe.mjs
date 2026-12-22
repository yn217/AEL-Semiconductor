const checks=[],frame=document.createElement('iframe')
frame.style.cssText='position:fixed;left:0;top:0;width:782px;height:846px;border:0;opacity:0;pointer-events:none'
frame.src='/?layoutChild=1'
document.body.append(frame)
const wait=async(test,label,timeout=12000)=>{
  const end=performance.now()+timeout
  while(performance.now()<end){
    if(test())return
    await new Promise(resolve=>setTimeout(resolve,50))
  }
  throw Error(label)
}
try{
  await wait(()=>frame.contentDocument?.querySelector('#jump option[value="REQ-FIFO-003-A"]'),'catalog ready')
  const doc=frame.contentDocument,find=s=>doc.querySelector(s)
  const jump=find('#jump')
  jump.value='REQ-FIFO-003-A'
  jump.dispatchEvent(new frame.contentWindow.Event('change',{bubbles:true}))
  await wait(()=>!find('#candidate-preview').hidden,'candidate')
  find('#candidate-preview').click()
  await wait(()=>find('#rtl mark'),'RTL highlight')
  const split=find('#mobile-split')
  if(split.getAttribute('aria-pressed')!=='true')split.click()
  if(find('#workspace').classList.contains('stacked'))find('#mobile-orientation').click()
  await wait(()=>find('#link-lines').title.includes('要求とRTLのTrace単位の関連')&&
    find('.link-overlay > path').style.display!=='none'&&
    find('.link-overlay > path').getAttribute('d')?.startsWith('M'),'trace geometry')
  checks.push({check:'Narrow split displays registered trace',passed:true})
  checks.push({check:'Both source panes retain at least 110px',
    passed:['spec','rtl'].every(id=>find('#'+id).getBoundingClientRect().height>=110)})
  checks.push({check:'Auxiliary interface collapsed in narrow split',
    passed:frame.contentWindow.getComputedStyle(find('#interface')).display==='none'})
}catch(error){
  const doc=frame.contentDocument
  const details=['spec','rtl'].map(id=>{
    const pane=doc?.getElementById(id),r=pane?.getBoundingClientRect()
    return {id,bounds:r&&[r.left,r.top,r.right,r.bottom],scroll:[pane?.scrollLeft,pane?.scrollTop],
      selected:[...pane?.querySelectorAll('.selected')||[]].slice(0,4).map(row=>{
        const b=row.getBoundingClientRect();return [row.dataset.sourceLine,b.top,b.bottom]
      })}
  })
  checks.push({check:error.message+' '+JSON.stringify({details,title:doc?.querySelector('#link-lines')?.title}),passed:false})
}finally{frame.remove()}
let snapshotId=null
try{snapshotId=(await (await fetch('/api/snapshot')).json()).snapshotId}catch{}
await fetch('/__probe/result',{method:'POST',headers:{'Content-Type':'application/json'},
  body:JSON.stringify({scope:'Narrow comparison trace',checks,passed:checks.every(c=>c.passed),snapshotId})})
