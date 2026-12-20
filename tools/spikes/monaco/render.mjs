// Opt-in local browser measurements. Timings include two animation frames.
export async function measureRendering(){
  const frame=()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)))
  const host=document.getElementById('editor'), results=[]
  for(const lines of [10000,100000]){
    const text=Array.from({length:lines},(_,i)=>'assign sig_'+i+' = req & !full;').join('\n')
    for(let sample=0;sample<3;sample++){
      let start=performance.now()
      const model=monaco.editor.createModel(text,'systemverilog')
      if(model.getLanguageId()!=='systemverilog')throw Error('SystemVerilog language unavailable')
      const modelMs=performance.now()-start
      const editor=monaco.editor.create(host,{model,readOnly:true,automaticLayout:false,
        minimap:{enabled:false},scrollBeyondLastLine:false})
      try{
        await frame()
        const initialMs=performance.now()-start
        start=performance.now()
        editor.revealLine(lines)
        await frame()
        const revealMs=performance.now()-start
        const visible=editor.getVisibleRanges()
        if(!visible.some(range=>range.endLineNumber===lines))throw Error('Last line not visible')
        const renderedRows=host.querySelectorAll('.view-line').length
        if(renderedRows>=lines)throw Error('Expected viewport rendering')
        results.push({lines,sample,modelMs,initialMs,revealMs,renderedRows})
      }finally{editor.dispose();model.dispose()}
    }
  }
  return results
}
