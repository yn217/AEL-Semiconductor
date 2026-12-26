import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import vm from 'node:vm'

// Exercise the benchmark's event protocol without launching a browser.
const source=readFileSync(new URL('./browser_scale.py',import.meta.url),'utf8')
const matches=[...source.matchAll(/selection = page\.evaluate\("""([\s\S]*?)""", (?:samples|\{"samples")/g)]
assert.equal(matches.length,2)
const listeners=new Set()
const emit=(pane,id)=>{for(const fn of [...listeners])fn({detail:{pane,requirementId:id,windowMove:false,hydrated:true,linked:true}})}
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
  window:{addEventListener:(_,fn)=>listeners.add(fn),removeEventListener:(_,fn)=>listeners.delete(fn)},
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
const followed=await follow({samples:2,warm:false})
for(const key of ['spec','rtl','total','httpWait','httpTransfer','render'])assert.equal(followed[key].length,2)
assert.equal(listeners.size,0)
console.log('browser scale event protocol OK')
