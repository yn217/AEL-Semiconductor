import assert from 'node:assert/strict'
import {splitGeometry,pointerRatio,stackedGeometry,stackedPointerRatio,setupSplitLayout,compareInline,compareRatio,setupCompareLayout,threePaneAvailable} from '../viewer/components/split-layout.mjs'
import {threePaneLayout} from '../viewer/components/multi-pane.mjs'

const geometry=splitGeometry(1920,14,14,28,45)
assert.equal(compareInline(619),false)
assert.equal(compareInline(620),true)
assert.equal(threePaneAvailable(1125,600),false)
assert.equal(threePaneAvailable(1126,359),false)
assert.equal(threePaneAvailable(1126,360),true)
assert.equal(threePaneAvailable(1920,800),true)
const three=splitGeometry(1146,14,14,28,70,730)
assert.ok(three.pixels>=360)
assert.ok(three.available-three.pixels>=730-1e-9)
assert.equal(splitGeometry(1100,14,14,28,40,730).pixels,null)
const wide=threePaneLayout(2046)
assert.equal(wide.mode,'three')
assert.deepEqual(wide.panes.map(p=>Math.round(p)),[800,700,500])
const tight=threePaneLayout(1126)
assert.equal(tight.mode,'three')
assert.ok(tight.panes.every(p=>p>=360-1e-9))
assert.ok(Math.abs(tight.panes.reduce((a,b)=>a+b)-1080)<1e-9)
assert.equal(threePaneLayout(1125).mode,'two')
assert.equal(threePaneLayout(1125).panes,null)
assert.equal(threePaneLayout(NaN).mode,'two')
assert.equal(threePaneLayout(0).mode,'two')
assert.equal(compareRatio(1008,1,360,360).ratio,100*360/1000)
assert.equal(compareRatio(1008,60).ratio,60)
assert.equal(compareRatio(1008,1).ratio,26)
assert.equal(compareRatio(1008,99).ratio,78)
assert.equal(geometry.available,1864)
assert.ok(Math.abs(geometry.pixels-838.8)<1e-9)
assert.equal(splitGeometry(950,14,14,28,1).pixels,360)
assert.equal(splitGeometry(950,14,14,28,99).pixels,534)
assert.equal(splitGeometry(375,6,6,28,45).pixels,null)
const rect={left:20,right:980,width:960}
assert.equal(pointerRatio(rect,14,14,28,500,false),50)
assert.equal(pointerRatio(rect,14,14,28,500,true),50)
assert.equal(pointerRatio(rect,14,14,28,274,false),25)
assert.equal(pointerRatio(rect,14,14,28,726,true),25)
assert.equal(stackedGeometry(640,0,12,20,50).pixels,304)
assert.equal(stackedGeometry(200,0,12,20,50).pixels,null)
assert.equal(stackedPointerRatio({top:0,bottom:640,height:640},0,12,20,162,false),25)
assert.equal(stackedPointerRatio({top:0,bottom:640,height:640},0,12,20,466,true),25)
const storage=new Map(), handlers=new Map(), properties=new Map()
let swapped=false, captured=null, width=1920, resize, stacked=false
let nextFrame=0
const frames=new Map()
globalThis.requestAnimationFrame=fn=>{frames.set(++nextFrame,fn);return nextFrame}
globalThis.cancelAnimationFrame=id=>frames.delete(id)
function flushFrames(){
  for(const [id,fn] of [...frames]){frames.delete(id);fn()}
}
globalThis.localStorage={getItem:key=>storage.get(key)??null,setItem:(key,value)=>storage.set(key,value)}
globalThis.window={dispatchEvent(){}}
globalThis.getComputedStyle=()=>({paddingLeft:'14px',paddingRight:'14px',paddingTop:'0px',paddingBottom:'12px'})
globalThis.ResizeObserver=class{constructor(callback){resize=callback}observe(){}}
const comparePane={dataset:{}}
setupCompareLayout(comparePane)
resize([{contentRect:{width:700}}])
assert.equal(comparePane.dataset.compareInline,'true')
resize([{contentRect:{width:500}}])
assert.equal(comparePane.dataset.compareInline,'false')
const workspace={
  classList:{contains:()=>swapped,toggle:(key,value)=>{if(key==='stacked')stacked=value}},
  style:{setProperty:(key,value)=>properties.set(key,value)},
  getBoundingClientRect:()=>({left:0,right:width,width,top:0,bottom:640,height:640})
}
const splitter={
  value:'45',getBoundingClientRect:()=>({width:28,height:20}),
  setAttribute(){},addEventListener:(name,fn)=>handlers.set(name,fn),
  setPointerCapture:id=>captured=id,hasPointerCapture:id=>captured===id
}
const fire=(name,event={})=>handlers.get(name)({preventDefault(){},...event})
let orient
const button={addEventListener:(_,fn)=>orient=fn,setAttribute(){}}
const layout=setupSplitLayout(workspace,splitter,'test',button)
assert.equal(properties.get('--left'),'838.8px')
fire('dblclick')
assert.equal(storage.get('test'),'50')
swapped=true
fire('pointerdown',{pointerId:1})
fire('pointermove',{pointerId:1,clientX:1500})
fire('pointermove',{pointerId:1,clientX:1426})
assert.equal(frames.size,1)
assert.equal(storage.get('test'),'50')
fire('pointerup',{pointerId:1})
assert.equal(frames.size,0)
flushFrames()
assert.ok(Math.abs(Number(storage.get('test'))-25)<1e-9)
fire('keydown',{key:'ArrowRight'})
assert.ok(Math.abs(Number(storage.get('test'))-25)<1e-9)
layout.flushSave()
assert.ok(Math.abs(Number(storage.get('test'))-24)<1e-9)
width=950;resize()
assert.ok(parseFloat(properties.get('--left'))>=360)
width=375;resize()
width=1920;resize()
assert.ok(parseFloat(properties.get('--left'))>=360)
orient()
assert.equal(stacked,true)
assert.equal(storage.get('test:orientation'),'stacked')
fire('pointerdown',{pointerId:1})
fire('pointermove',{pointerId:1,clientY:466})
flushFrames()
fire('pointerup',{pointerId:1})
assert.equal(storage.get('test:stacked-ratio'),'25')
fire('keydown',{key:'ArrowDown'})
assert.equal(storage.get('test:stacked-ratio'),'25')
layout.flushSave()
assert.equal(storage.get('test:stacked-ratio'),'24')
orient()
assert.equal(stacked,false)
layout.setOrientation(true)
assert.equal(layout.isStacked(),true)
assert.equal(stacked,true)
assert.equal(storage.get('test:orientation'),'side')
layout.setOrientation(false)
assert.equal(layout.isStacked(),false)
assert.equal(stacked,false)
console.log('Split layout geometry: PASS')
