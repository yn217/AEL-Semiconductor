import assert from 'node:assert/strict'
import {createDecisionEditor,renameDecisionPartition,reconcileDecisionPartitions,removeDecisionItem} from '../viewer/features/decision-table/decision-editor.mjs'

class Element {
  constructor(tag){this.tag=tag;this.children=[];this.value='';this.style={};this.parentElement=null}
  append(...nodes){for(const node of nodes){node.parentElement=this;this.children.push(node)}}
  replaceChildren(...nodes){this.children=[];this.append(...nodes)}
  setAttribute(){}
  get selectedOptions(){return this.children.filter(node=>node.selected)}
}
globalThis.document={createElement:tag=>new Element(tag)}
globalThis.alert=message=>{throw Error(message)}
globalThis.confirm=()=>true
const root=new Element('section'), raw=new Element('textarea'), label=new Element('label')
label.append(raw)
const editor=createDecisionEditor(root,raw)
const table={id:'DT',profileId:'default',title:'FIFO',
  axes:[{id:'rst',partitions:[{id:'0'},{id:'1'}]}],outputs:[{id:'accept'}],
  rules:[{id:'R',selector:{rst:['1']},expectations:{accept:{kind:'unknown',sourceAnchorRefs:[]}},
    priority:null,priorityAnchorRefs:[],sourceAnchorRefs:[]}]}
const renamed=structuredClone(table)
renameDecisionPartition(renamed,renamed.axes[0],'1','high')
assert.deepEqual(renamed.axes[0].partitions,[{id:'0'},{id:'high'}])
assert.deepEqual(renamed.rules[0].selector.rst,['high'])
assert.throws(()=>renameDecisionPartition(renamed,renamed.axes[0],'high','0'),/重複/)
assert.throws(()=>renameDecisionPartition(renamed,renamed.axes[0],'missing','x'),/確認/)
const described=structuredClone(table)
described.axes[0].partitions[1].predicateText='Reset asserted'
described.axes[0].partitions[1].sourceAnchorRefs=['A-1']
assert.deepEqual(reconcileDecisionPartitions(described,described.axes[0],['1','2']),[
  {id:'1',predicateText:'Reset asserted',sourceAnchorRefs:['A-1']},{id:'2'}])
assert.throws(()=>reconcileDecisionPartitions(described,described.axes[0],['0']),/規則 R/)
assert.throws(()=>reconcileDecisionPartitions(described,described.axes[0],['1','1']),/重複/)
const deletion=structuredClone(table)
deletion.axes.push({id:'occ',partitions:[{id:'empty'}]})
deletion.outputs.push({id:'count'})
assert.throws(()=>removeDecisionItem(deletion,'axes',0),/規則 R/)
assert.throws(()=>removeDecisionItem(deletion,'outputs',0),/規則 R/)
removeDecisionItem(deletion,'axes',1);removeDecisionItem(deletion,'outputs',1)
assert.throws(()=>removeDecisionItem(deletion,'axes',0),/1件以上/)
removeDecisionItem(deletion,'rules',0)
assert.equal(deletion.rules.length,0)
editor.load(table)
const [mode,form]=root.children
// Locate the ID input in the active axis form.
const labels=()=>form.children.filter(n=>n.tag==='label')
labels()[1].children[0].value='reset'
let result=editor.read()
assert.equal(result.axes[0].id,'reset')
assert.deepEqual(result.rules[0].selector,{reset:['1']})
assert.equal(table.axes[0].id,'rst')
const selects=()=>form.children.filter(n=>n.tag==='select')
selects()[0].value='rules'
selects()[0].onchange()
// A cleared selection removes the axis constraint.
const axisSelect=form.children.find(n=>n.tag==='label'&&n.children[0]?.tag==='select').children[0]
for(const option of axisSelect.children)option.selected=false
result=editor.read()
assert.deepEqual({...result.rules[0].selector},{})
mode.onclick()
assert.equal(JSON.parse(raw.value).axes[0].id,'reset')
raw.value=raw.value.replace('FIFO','Edited')
mode.onclick()
assert.equal(editor.read().title,'Edited')
