import assert from 'node:assert/strict'
import {createTraceScrollGeometry} from '../viewer/rendering/trace-scroll-geometry.mjs'

const geometry=createTraceScrollGeometry(), pane={scrollLeft:0,scrollTop:0}
const rect={left:10,top:20,width:400,height:300}
const row={}, text={}
let reads=0
function measure(node){
  reads++
  const x=rect.left-pane.scrollLeft+30,y=rect.top-pane.scrollTop+(node===row?100:104)
  return {left:x,right:x+50,top:y,bottom:y+12}
}
for(let i=0;i<100;i++){
  pane.scrollLeft=i;pane.scrollTop=i*2
  const get=geometry.begin(pane,rect)
  assert.deepEqual(get(row,measure),{left:40-i,right:90-i,top:120-i*2,bottom:132-i*2,width:50,height:12})
  assert.equal(get(text,measure).top,124-i*2)
}
assert.equal(reads,2,'scrolling should not measure unchanged rows or text again')
geometry.invalidate(pane)
geometry.begin(pane,rect)(row,measure)
assert.equal(reads,3)
geometry.begin(pane,{...rect,width:200})(row,measure)
assert.equal(reads,4,'pane resize must invalidate cached geometry')
geometry.invalidate()
geometry.begin(pane,rect)(row,measure)
assert.equal(reads,5)
const bounded=createTraceScrollGeometry({maxFragments:2}).begin(pane,rect)
const a={},b={},c={}
let fragmentReads=0
const fragments=()=>{fragmentReads++;return [{left:10,top:20,right:30,bottom:40}]}
bounded.fragments(a,0,1,fragments)
bounded.fragments(b,0,1,fragments)
bounded.fragments(a,0,1,fragments)
bounded.fragments(c,0,1,fragments)
bounded.fragments(a,0,1,fragments)
assert.equal(fragmentReads,3,'recent fragments survive cache pressure')
bounded.fragments(b,0,1,fragments)
assert.equal(fragmentReads,4,'oldest fragments are measured again')
let emptyReads=0
const empty=()=>{emptyReads++;return []}
const negative=createTraceScrollGeometry({maxFragments:2})
const first=negative.begin(pane,rect)
assert.deepEqual(first.fragments(a,3,4,empty),[])
pane.scrollTop+=20
assert.deepEqual(negative.begin(pane,rect).fragments(a,3,4,empty),[])
assert.equal(emptyReads,1,'empty ranges are cached across scroll frames')
first.fragments(b,3,4,empty);first.fragments(c,3,4,empty)
first.fragments(a,3,4,empty)
assert.equal(emptyReads,4,'empty entries participate in bounded eviction')
negative.invalidate(pane)
negative.begin(pane,rect).fragments(a,3,4,empty)
assert.equal(emptyReads,5,'layout invalidation removes empty entries')
console.log('Trace scroll geometry: PASS')
