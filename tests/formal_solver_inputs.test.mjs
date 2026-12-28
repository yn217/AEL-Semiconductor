import test from 'node:test'
import assert from 'node:assert/strict'
import {renderSolverInputs} from '../viewer/features/verification-plan/formal-verification.mjs'

class Element {
  constructor(tag){this.tag=tag;this.children=[];this.textContent=''}
  setAttribute(k,v){this[k]=v}
  append(x){this.children.push(x)}
  replaceChildren(...x){this.children=x}
}
const doc={createElement:tag=>new Element(tag)}

test('bounded solver inputs can be inspected at each depth',()=>{
  const host=new Element('div')
  renderSolverInputs(doc,host,{depth:1,smtQueries:[
    {depth:0,result:'UNSAT',smtlib:'initial',digest:'d0'},
    {depth:1,result:'SAT',smtlib:'transition',digest:'d1'}]})
  const [select,status,input]=host.children
  assert.equal(select.value,'1');assert.equal(input.textContent,'transition')
  select.value='0';select.onchange()
  assert.equal(input.textContent,'initial');assert.match(status.textContent,/T0.*UNSAT.*d0/)
})

test('static and unavailable solver input remain readable',()=>{
  const host=new Element('div')
  renderSolverInputs(doc,host,{smtlib:'static'});assert.equal(host.textContent,'static')
  renderSolverInputs(doc,host,{});assert.match(host.textContent,/未取得/)
})

test('dead-end feasibility is distinct from the target query',()=>{
  const host=new Element('div')
  renderSolverInputs(doc,host,{smtQueries:[{depth:0,result:'UNSAT',smtlib:'target'}],
    frontierCheck:{depth:1,result:'UNSAT',smtlib:'dead end',digest:'frontier-digest'}})
  const [select,status,input]=host.children
  assert.equal(input.textContent,'dead end');assert.match(status.textContent,/到達範囲.*frontier-digest/)
  select.value='0';select.onchange();assert.equal(input.textContent,'target')
})
