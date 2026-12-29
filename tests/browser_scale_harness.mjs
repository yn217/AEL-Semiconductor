import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import vm from 'node:vm'

// Exercise the benchmark's event protocol without launching a browser.
const source=readFileSync(new URL('./browser_scale.py',import.meta.url),'utf8')
const matches=[...source.matchAll(/selection = page\.evaluate\("""([\s\S]*?)""", (?:samples|\{"samples")/g)]
assert.equal(matches.length,2)
const listeners=new Set()
const emit=(pane,id)=>{for(const fn of [...listeners])fn({detail:{pane,requirementId:id,windowMove:false,hydrated:true,linked:true,painted:true}})}
const select={
  value:'REQ-SCALE-000000',
  options:['REQ-SCALE-000000','REQ-SCALE-000001','REQ-SCALE-000002','REQ-SCALE-000003'].map(value=>({value})),
  dispatchEvent(){const id=this.value;links.dataset.owner=id;queueMicrotask(()=>emit('spec',id));queueMicrotask(()=>emit('rtl',id))}
}
const links={
  dataset:{owner:null},
  querySelector(){return {textContent:'rtl/test.sv L12',dataset:{id:'ANC-1'},click(){const id=select.value;queueMicrotask(()=>emit('rtl',id))}}},
  querySelectorAll(){return [{textContent:'承認済 rtl/test.sv L12'}]}
}
const context={
  document:{querySelector:s=>s==='#follow'?{getAttribute:()=> 'true'}:s==='#jump'?select:s==='#links'?links:s==='#rtl'?{
    getBoundingClientRect:()=>({top:0,bottom:100}),querySelector:()=>({getBoundingClientRect:()=>({top:20,bottom:40})})}:null},
  window:{addEventListener:(_,fn)=>listeners.add(fn),removeEventListener:(_,fn)=>listeners.delete(fn),
    __saelWindowTiming:()=>({origin:'missing',coreMs:null}),__saelDomOracle:(id,expected)=>({ok:expected?.id===id,reason:'identity'})},
  Event:class {},performance,location:{href:'http://127.0.0.1/'},URL,setTimeout,clearTimeout
}
const run=vm.runInNewContext('('+matches[1][1]+')',context)
const result=await run(2)
for(const key of ['spec','candidate','total']){
  assert.equal(result[key].length,2)
  assert.ok(result[key].every(n=>n>=0))
}
assert.equal(listeners.size,0)
const follow=vm.runInNewContext('('+matches[0][1]+')',context)
const oracle=Object.fromEntries(select.options.map(({value})=>[value,{id:value}]))
const followed=await follow({samples:2,warm:false,oracle})
for(const key of ['spec','rtl','total','httpWait','httpTransfer','render'])assert.equal(followed[key].length,2)
assert.equal(listeners.size,0)

const warm=await follow({samples:2,warm:true,oracle})
assert.equal(warm.firstPass.httpWait.length,2)
assert.equal(warm.firstPass.render.length,2)
assert.equal(warm.httpWait.length,2)
assert.ok(warm.domOracleVerified.every(Boolean))
assert.equal(listeners.size,0)

await assert.rejects(follow({samples:5,warm:false}),/Not enough scale requirements/)
assert.equal(listeners.size,0)

const splitSource=source.match(/const union=[\s\S]*?(?=\n\s*const chosen=)/)?.[0]
assert.ok(splitSource,'split helper not found')
const cases=JSON.parse(readFileSync(new URL('./browser_breakdown_cases.json',import.meta.url),'utf8'))
for(const c of cases){
  const split=vm.runInNewContext(`(()=>{${splitSource}\nreturn split})()`,{
    performance:{getEntriesByType:()=>c.entries},location:{href:'http://127.0.0.1/'},URL
  })
  const got=split(c.start,c.now)
  for(const [key,expected] of Object.entries(c.expected))assert.equal(got[key],expected,`${c.name}: ${key}`)
}

let pendingTimeout=null
const silentSelect={...select,dispatchEvent(){}}
const silent=vm.runInNewContext('('+matches[0][1]+')',{
  ...context,
  document:{querySelector:s=>s==='#jump'?silentSelect:context.document.querySelector(s)},
  setTimeout:fn=>{pendingTimeout=fn;return 0},clearTimeout(){}
})
const stalled=silent({samples:2,warm:false})
pendingTimeout()
await assert.rejects(stalled,/Follow timeout/)
assert.equal(listeners.size,0)
// The independent DOM check rejects a wrong range even when render events claim success.
const oracleSource=readFileSync(new URL('./browser_follow_dom_oracle.js',import.meta.url),'utf8')
const rect={top:0,bottom:100,left:0,right:100,width:100,height:100}
const row={dataset:{sourceArtifact:'ART-SCALE-RTL',sourceLine:'12'}}
const mark={textContent:'wire sig_000000 = clk;',closest:()=>row,getBoundingClientRect:()=>rect}
const specRow={textContent:'Signals follow clk.',getBoundingClientRect:()=>rect}
const panes={
  '#jump':{value:'REQ-SCALE-000000'},'#links':{dataset:{owner:'REQ-SCALE-000000'}},
  '#spec':{getBoundingClientRect:()=>rect,querySelector:()=>specRow},
  '#rtl':{getBoundingClientRect:()=>rect,querySelectorAll:()=>[mark]}
}
const check=vm.runInNewContext('('+oracleSource+')',{document:{querySelector:s=>panes[s]}})
const expected={spec:{artifact:'ART-SCALE-SPEC',line:1,text:'Signals follow clk.'},
  rtl:[{artifact:'ART-SCALE-RTL',line:12,text:'wire sig_000000 = clk;'}]}
assert.equal(check('REQ-SCALE-000000',expected).ok,true)
row.dataset.sourceLine='13'
assert.equal(check('REQ-SCALE-000000',expected).ok,false)
row.dataset.sourceLine='12';mark.textContent='wire wrong = clk;'
assert.equal(check('REQ-SCALE-000000',expected).ok,false)
mark.textContent=expected.rtl[0].text
panes['#links'].dataset.owner='REQ-SCALE-000001'
assert.equal(check('REQ-SCALE-000000',expected).ok,false)
console.log('browser scale event protocol OK')
