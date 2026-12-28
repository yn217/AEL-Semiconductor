import assert from 'node:assert/strict'
import test from 'node:test'
import {renderClockResetDomain} from '../viewer/features/contracts/clock-reset-domain.mjs'

class Element {
  constructor(tag){this.tag=tag;this.dataset={};this.children=[];this.textContent=''}
  append(...c){this.children.push(...c)}
  replaceChildren(...c){this.children=c}
  all(pred){return this.children.flatMap(c=>[...(pred(c)?[c]:[]),...c.all(pred)])}
}
const doc={createElement:t=>new Element(t)}
test('reset and mode evidence link to their original anchors',()=>{
  const host=new Element('div'),jumps=[]
  const view={snapshotId:'s',cells:[{source:'a',dest:'b',relation:'unknown',crossingIds:[],
    relationEvidence:[{id:'CR',mode:'test',relation:'async',reviewState:'candidate',anchors:['A-1']}]}],
    resets:[{id:'RD',signalRef:'rst',targetClockRefs:['a','missing'],unresolvedClockRefs:['missing'],
      releaseCondition:'unknown',anchors:['A-2']}]}
  renderClockResetDomain(doc,host,view,{current:'s',jump:(...args)=>jumps.push(args)})
  host.all(n=>n.dataset.select)[0].onclick()
  const links=host.all(n=>n.tag==='button'&&n.textContent.includes('原文'))
  assert.equal(links.length,2);links.forEach(b=>b.onclick())
  assert.deepEqual(jumps,[['source','A-1','CR'],['source','A-2','RD']])
  assert.match(host.all(n=>n.dataset.reset)[0].textContent,/解除条件 未判定/)
  const stale=new Element('div')
  renderClockResetDomain(doc,stale,view,{current:'other'})
  assert.equal(stale.all(n=>n.tag==='button'&&n.textContent.includes('原文'))[0].disabled,true)
})
