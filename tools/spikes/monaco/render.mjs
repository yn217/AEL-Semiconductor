// Opt-in local browser measurements. Timings include two animation frames.
export async function measureRendering(){
  const frame=()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)))
  async function reveal(editor,line){
    const start=performance.now()
    editor.revealLineInCenter(line)
    let stable=0
    while(stable<3){
      await new Promise(requestAnimationFrame)
      stable=editor.getVisibleRanges().some(r=>r.startLineNumber<=line&&r.endLineNumber>=line)?stable+1:0
      if(performance.now()-start>30000)throw Error('Line reveal timeout')
    }
    return performance.now()-start
  }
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
        const openWindowMs=await reveal(editor,1)
        const revealMs=await reveal(editor,lines)
        const visible=editor.getVisibleRanges()
        if(!visible.some(range=>range.endLineNumber===lines))throw Error('Last line not visible')
        const renderedRows=host.querySelectorAll('.view-line').length
        if(renderedRows>=lines)throw Error('Expected viewport rendering')
        results.push({lines,sample,modelMs,initialMs,openWindowMs,revealMs,renderedRows})
      }finally{editor.dispose();model.dispose()}
    }
  }
  return results
}
