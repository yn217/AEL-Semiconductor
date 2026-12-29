import assert from 'node:assert/strict'
import {renderBmcWitness} from '../viewer/features/verification-plan/formal-verification.mjs'

class Element {
  constructor(tag){this.tag=tag;this.children=[]}
  setAttribute(name,value){this[name]=value}
  append(...items){this.children.push(...items)}
}
const doc={createElement:tag=>new Element(tag)}
const host=new Element('div')
assert.equal(renderBmcWitness(doc,host,{witness:[{a:0},{a:null},{a:1}],depth:2}),true)
const [prev,range,next,jump,status,frame]=host.children
assert.equal(range['aria-label'],'形式反例の時点')
assert.match(status.textContent,/T2.*Solver/)
assert.equal(next.disabled,true)
prev.onclick();assert.match(status.textContent,/T1/);assert.match(frame.textContent,/null/)
range.value='0';range.oninput();assert.equal(prev.disabled,true)
jump.onclick();assert.match(status.textContent,/T2.*Solver/)
const annotated=new Element('div')
renderBmcWitness(doc,annotated,{witness:[{a:0,b:null},{a:1,b:null}],depth:1,
  modelCompletion:[{time:1,symbol:'b'},{time:0,symbol:'a'},{time:100,symbol:'invalid'}]})
assert.match(annotated.children[4].textContent,/任意補完: b/)
assert.match(annotated.children[6].textContent,/変化: a$/)
annotated.children[0].onclick()
assert.match(annotated.children[4].textContent,/任意補完: a/)
assert.match(annotated.children[6].textContent,/初期時点/)
const unknown=new Element('div')
renderBmcWitness(doc,unknown,{witness:[{a:0}]})
assert.equal(unknown.children[3].disabled,true)
assert.equal(renderBmcWitness(doc,new Element('div'),{witness:null}),false)
