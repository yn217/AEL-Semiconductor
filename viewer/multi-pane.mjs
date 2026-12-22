export const PANE_MINIMUM=360
export const THREE_PANE_WEIGHTS=Object.freeze({spec:40,rtl:35,pattern:25})
// 28px padding + 28px workspace divider + 8px compare divider + 2px section borders.
export const THREE_PANE_CHROME=66

export function threePaneMinimumWidth(){return PANE_MINIMUM*3+THREE_PANE_CHROME}

// Initial 40:35:25 widths, raised to the 360px floor; 'two' when the floors cannot fit.
export function threePaneLayout(width){
  const available=width-THREE_PANE_CHROME
  if(!Number.isFinite(available)||available<PANE_MINIMUM*3)return {mode:'two',panes:null}
  const raw=[THREE_PANE_WEIGHTS.spec,THREE_PANE_WEIGHTS.rtl,THREE_PANE_WEIGHTS.pattern]
  const panes=raw.map(w=>available*w/100)
  const pinned=new Set()
  for(let pass=0;pass<3;pass++){
    const short=panes.findIndex((p,i)=>!pinned.has(i)&&p<PANE_MINIMUM)
    if(short<0)break
    panes[short]=PANE_MINIMUM;pinned.add(short)
    const free=[0,1,2].filter(i=>!pinned.has(i))
    const rest=available-pinned.size*PANE_MINIMUM
    const weight=free.reduce((s,i)=>s+raw[i],0)
    for(const i of free)panes[i]=rest*raw[i]/weight
  }
  return {mode:'three',panes}
}
