import {buildHighlightIndex,buildPackedHighlight,anchorsAt,visibleHighlights,columnHighlights,groupRangesByArtifact,createArtifactGroups} from '../viewer/rendering/span-index.js'

{
  const ranges=Array.from({length:20000},(_,i)=>({artifact:i%2?'RTL-B':'RTL-A',i}))
  let yields=0
  const groups=await groupRangesByArtifact(ranges,async()=>{yields++})
  if(yields!==2||groups.get('RTL-A').length!==10000||groups.get('RTL-B')[1]!==ranges[3])
    throw Error('artifact grouping lost order or did not yield')
  const controller=new AbortController()
  try{
    await groupRangesByArtifact(ranges,async()=>controller.abort(),controller.signal)
    throw Error('grouping ignored cancellation')
  }catch(error){if(error.name!=='AbortError')throw error}
}

{
  let resume, signal, calls=0
  const groups=createArtifactGroups((owner,_yield,abort)=>{
    calls++;signal=abort
    return new Promise((resolve,reject)=>{
      resume=()=>resolve(new Map([['RTL',owner]]))
      abort.addEventListener('abort',()=>reject(new DOMException('Superseded','AbortError')),{once:true})
    })
  })
  const owner=[{}], replacement=[{}]
  const first=groups.read('spec',owner,1), second=groups.read('rtl',owner,2)
  groups.supersede('spec',replacement)
  if(signal.aborted||calls!==1)throw Error('shared grouping canceled early')
  resume()
  if((await first).get('RTL')!==owner||(await second).get('RTL')!==owner)throw Error('shared grouping mismatch')
  const abandoned=groups.read('spec',replacement,3)
  groups.supersede('spec',[])
  try{await abandoned;throw Error('abandoned grouping completed')}
  catch(error){if(error.name!=='AbortError')throw error}
}

let seed=42
function random(n){seed=(Math.imul(seed,1664525)+1013904223)>>>0;return seed%n}
function covers(span,line,col){
  return (line>span.startLine||line===span.startLine&&col>=span.startColumn)&&
    (line<span.endLine||line===span.endLine&&col<span.endColumn)
}
for(let run=0;run<100;run++){
  const anchors=Array.from({length:1+random(100)},()=>{
    const startLine=1+random(20),endLine=startLine+random(5),startColumn=1+random(10)
    const endColumn=endLine===startLine?startColumn+1+random(10):1+random(10)
    return {snapshot:{span:{startLine,endLine,startColumn,endColumn}}}
  })
  const index=buildHighlightIndex('rtl',anchors)
  const coordinates=Float64Array.from(anchors.flatMap(a=>{
    const s=a.snapshot.span
    return [s.startLine,s.startColumn,s.endLine,s.endColumn]
  }))
  const packed=buildPackedHighlight('rtl',coordinates)
  const spansOf=items=>items.map(({snapshot:{span:s}})=>[s.startLine,s.startColumn,s.endLine,s.endColumn].join(',')).sort()
  for(let line=1;line<=25;line++){
    assertSame(spansOf(visibleHighlights(packed,line,21)),spansOf(visibleHighlights(index,line,21)))
    assertSame(spansOf(columnHighlights(packed,line,5,12)),spansOf(columnHighlights(index,line,5,12)))
    const merged=anchorsAt(index,line).map(a=>a.snapshot.span)
    const columns=columnHighlights(index,line,5,12).map(a=>a.snapshot.span)
    for(let col=1;col<=21;col++){
      if(anchors.some(a=>covers(a.snapshot.span,line,col))!==merged.some(s=>covers(s,line,col)))
        throw Error('highlight union mismatch at '+line+':'+col)
      if(col>=5&&col<12&&anchors.some(a=>covers(a.snapshot.span,line,col))!==columns.some(s=>covers(s,line,col)))
        throw Error('column highlight mismatch at '+line+':'+col)
    }
  }
}
function assertSame(a,b){if(a.join('|')!==b.join('|'))throw Error('packed highlight mismatch '+JSON.stringify({a,b}))}
console.log('100 highlight union cases: PASS')
const dense=Array.from({length:50_000},(_,i)=>({snapshot:{span:{
  startLine:1,endLine:1,startColumn:i*3+1,endColumn:i*3+2}}}))
const visible=visibleHighlights(buildHighlightIndex('rtl',dense),1,10)
if(visible.length!==4)throw Error('visible column filtering mismatch')
console.log('50,000 disjoint columns: PASS')
const densePacked=buildPackedHighlight('rtl',Float64Array.from(dense.flatMap(({snapshot:{span:s}})=>
  [s.startLine,s.startColumn,s.endLine,s.endColumn])))
let reads=0
const packed=densePacked.packed
densePacked.packed=new Proxy(packed,{get(target,key){
  if(typeof key==='string'&&/^\d+$/.test(key))reads++
  return Reflect.get(target,key,target)
}})
const tail=columnHighlights(densePacked,1,149990,150000)
if(tail.length!==3||reads>200)throw Error(`dense column seek: ${tail.length} spans, ${reads} reads`)
console.log('Packed dense column seek: PASS')
