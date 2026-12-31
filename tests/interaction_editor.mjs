import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {createInteractionEditor,renameInteractionItem} from '../viewer/features/operation-combination/interaction-editor.mjs'

class Element {
  constructor(tag){this.tag=tag;this.children=[];this.value='';this.style={};this.parentElement=null}
  set value(value){this._value=String(value)}
  get value(){return this._value}
  append(...nodes){for(const node of nodes){node.parentElement=this;this.children.push(node)}}
  replaceChildren(...nodes){this.children=[];this.append(...nodes)}
}
globalThis.document={createElement:tag=>new Element(tag)}
globalThis.alert=message=>{throw Error(message)}
globalThis.confirm=()=>true
const fixture=JSON.parse(readFileSync(new URL('../examples/sync_fifo/analysis/interaction-preview.json',import.meta.url)))
const original=fixture.cases[0],root=new Element('section'),raw=new Element('textarea'),label=new Element('label')
label.append(raw)
const editor=createInteractionEditor(root,raw)
editor.load(original,fixture.operations)
const [toggle,form]=root.children
const selects=()=>form.children.filter(n=>n.tag==='select')
const labels=()=>form.children.filter(n=>n.tag==='label')
labels()[0].children[0].value='Edited'
selects()[0].value='expectations';selects()[0].onchange()
assert.equal(editor.read().title,'Edited')
assert.notEqual(original.title,'Edited')
toggle.onclick()
assert.equal(JSON.parse(raw.value).id,original.id)
toggle.onclick()
assert.equal(editor.read().title,'Edited')

// A phase belongs to its operation; changing the operation must not retain
// an unrelated phase or offer phases from other operations.
const operations={A:{phases:[{id:'start'}]},B:{phases:[{id:'complete'}]}}
const sample=structuredClone(original)
sample.occurrences[0].operationId='A';sample.occurrences[0].phaseId='start'
editor.load(sample,operations)
selects()[0].value='occurrences';selects()[0].onchange()
const operation=labels().find(n=>n.textContent==='動作 ').children[0]
const phase=labels().find(n=>n.textContent==='Phase ').children[0]
assert.deepEqual(phase.children.map(n=>n.value),['','start'])
operation.value='B';operation.onchange()
assert.deepEqual(phase.children.map(n=>n.value),['','complete'])
assert.equal(phase.value,'')
phase.value='complete'
assert.equal(editor.read().occurrences[0].phaseId,'complete')

const refs={steps:[{id:'S'},{id:'T'}],occurrences:[{id:'A',stepRef:'S',resourceLabels:['R'],resourceLabel:'R'}],
  relations:[{from:'A',to:'B',fromEnd:'A'}],resourceBindings:[{label:'R'}],
  resourceRelations:[{leftLabel:'R',rightLabel:'X'}],expectations:[{stepRef:'S'}]}
renameInteractionItem(refs,'steps','S','S2')
assert.equal(refs.occurrences[0].stepRef,'S2');assert.equal(refs.expectations[0].stepRef,'S2')
renameInteractionItem(refs,'occurrences','A','A2')
assert.deepEqual(refs.relations[0],{from:'A2',to:'B',fromEnd:'A2'})
renameInteractionItem(refs,'resourceBindings','R','R2')
assert.deepEqual(refs.occurrences[0].resourceLabels,['R2'])
assert.equal(refs.occurrences[0].resourceLabel,'R2');assert.equal(refs.resourceRelations[0].leftLabel,'R2')
assert.throws(()=>renameInteractionItem(refs,'steps','S2','T'),/重複/)
assert.equal(refs.steps[0].id,'S2')
