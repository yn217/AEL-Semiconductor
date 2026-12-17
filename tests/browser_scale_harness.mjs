import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import vm from 'node:vm'

// Exercise the benchmark's event protocol without launching a browser.
const source=readFileSync(new URL('./browser_scale.py',import.meta.url),'utf8')
const match=source.match(/selection = page\.evaluate\("""([\s\S]*?)""", samples\)/)
assert.ok(match)
const listeners=new Set()
const emit=(pane,id)=>{for(const fn of [...listeners])fn({detail:{pane,requirementId:id,windowMove:false}})}
const select={
  value:'REQ-SCALE-000000',
  options:['REQ-SCALE-000000','REQ-SCALE-000001'].map(value=>({value})),
  dispatchEvent(){const id=this.value;links.dataset.owner=id;queueMicrotask(()=>emit('spec',id))}
}
const links={
  dataset:{owner:null},
  querySelector(){return {click(){const id=select.value;queueMicrotask(()=>emit('rtl',id))}}}
}
const context={
  document:{querySelector:s=>s==='#jump'?select:s==='#links'?links:null},
  window:{addEventListener:(_,fn)=>listeners.add(fn),removeEventListener:(_,fn)=>listeners.delete(fn)},
  Event:class {},performance,setTimeout,clearTimeout
}
const run=vm.runInNewContext('('+match[1]+')',context)
const result=await run(2)
for(const key of ['spec','candidate','total']){
  assert.equal(result[key].length,2)
  assert.ok(result[key].every(n=>n>=0))
}
assert.equal(listeners.size,0)
console.log('browser scale event protocol OK')
