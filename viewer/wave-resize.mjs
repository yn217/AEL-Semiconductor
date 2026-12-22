// Collapse resize notifications into one frame and ignore height-only changes.
export function createWaveResizeScheduler(readSize,draw,requestFrame=cb=>requestAnimationFrame(cb),cancelFrame=id=>cancelAnimationFrame(id)){
  let frame=null, last=null
  return {
    notify(){
      if(frame!==null)return
      frame=requestFrame(()=>{
        frame=null
        const size=readSize()
        if(!size){last=null;return}
        const key=size.join(':')
        if(key===last)return
        last=key;draw()
      })
    },
    reset(){if(frame!==null)cancelFrame(frame);frame=null;last=null}
  }
}
