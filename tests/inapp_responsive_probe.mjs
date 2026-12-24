// Layout-equivalent CSS viewports. This does not change the browser's zoom.
const report=document.createElement('pre')
report.style.cssText='position:fixed;inset:0;z-index:2147483647;background:white;color:#17202a;overflow:auto;padding:16px;margin:0;white-space:pre-wrap;font:13px monospace'
document.body.append(report)
const frame=document.createElement('iframe')
frame.title='Responsive Workbench fixture'
frame.style.cssText='position:fixed;left:0;top:0;opacity:0;pointer-events:none;border:0'
frame.style.width='1280px';frame.style.height='720px'
frame.src='/?responsiveChild=1';document.body.append(frame)
const results=[]
const sleep=()=>new Promise(r=>setTimeout(r,50))
async function wait(test,label){
  const end=performance.now()+20000
  while(performance.now()<end){if(test())return;await sleep()}
  throw Error('Timeout: '+label)
}
const rect=e=>e?.getBoundingClientRect()
const visible=e=>{const r=rect(e);return !!r&&r.width>0&&r.height>0}
try{
  await wait(()=>frame.contentDocument?.querySelector('#jump option[value="REQ-FIFO-002"]')&&
    frame.contentDocument.querySelector('#spec .raw'),'workspace')
  const doc=frame.contentDocument, win=frame.contentWindow, find=s=>doc.querySelector(s)
  for(const [width,height] of [[1280,720],[1920,1080],[2560,1440]]){
    for(const zoom of [1,1.25,1.5]){
      const w=Math.floor(width/zoom), h=Math.floor(height/zoom)
      frame.style.width=w+'px';frame.style.height=h+'px'
      await wait(()=>win.innerWidth===w&&win.innerHeight===h,'resize')
      await new Promise(resolve=>win.requestAnimationFrame(()=>win.requestAnimationFrame(resolve)))
      for(const theme of ['dark','light']){
        if(doc.body.classList.contains('light')!==(theme==='light'))find('#theme').click()
        const checks={theme:doc.body.classList.contains('light')===(theme==='light'),
          noPageOverflow:doc.documentElement.scrollWidth<=win.innerWidth}
        const spec=find('#spec'), rtl=find('#rtl')
        if(w<=900){
          checks.paneSwitch=visible(find('#pane-switch'))
          find('[data-pane="spec"]').click();checks.spec=visible(spec)&&rect(spec).height>=110
          find('[data-pane="right"]').click();checks.rtl=visible(rtl)&&rect(rtl).height>=100
          find('[data-pane="spec"]').click()
        }else{
          checks.panes=visible(spec)&&visible(rtl)&&[spec,rtl].every(p=>rect(p).width>=300&&rect(p).height>=110)
          if(w<=1100&&h<=650){
            const split=find('#split-orientation'), swap=find('#swap')
            const wasStacked=split.getAttribute('aria-pressed')
            split.click()
            checks.alternateSplit=[spec,rtl].every(p=>visible(p)&&rect(p).width>=300&&rect(p).height>=100)
            swap.click()
            checks.swapped=[spec,rtl].every(p=>visible(p)&&rect(p).height>=100)
            swap.click();split.click()
            checks.orientationRestored=split.getAttribute('aria-pressed')===wasStacked
          }
        }
        results.push({window:[width,height],zoomEquivalent:zoom,viewport:[win.innerWidth,win.innerHeight],theme,
          panes:[spec,rtl].map(e=>[rect(e).width,rect(e).height].map(Math.round)),
          checks,passed:Object.values(checks).every(Boolean)})
      }
    }
  }
}catch(error){results.push({error:String(error),passed:false})}
finally{
  frame.remove()
  const result={scope:'CSS viewport equivalents; browser zoom untested',results}
  report.textContent=JSON.stringify(result,null,2)
  if(new URLSearchParams(location.search).has('record')){
    const response=await fetch('/__responsive/report',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(result)})
    if(!response.ok)report.textContent+='\nReport recording failed: '+response.status
  }
}
