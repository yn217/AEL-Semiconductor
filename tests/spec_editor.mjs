import assert from 'node:assert/strict'
import {shellModel,elementEditability,acceptSelection,renderSpecEditorShell,tabs} from '../viewer/features/spec-rtl/spec-editor.mjs'

assert.deepEqual(tabs.map(t=>t.label),['原文','Markdown','要求構造'])
let m=shellModel({tab:'markdown',snapshotId:'S1',draftState:'read_only',rightKind:'rtl'})
assert.deepEqual([m.tab,m.version,m.editability,m.toolbar,m.inspector],['markdown','S1','read_only',[],false])
m=shellModel({draftState:'dirty',rightKind:'diff',snapshotId:'S1'})
assert.deepEqual(m.toolbar,['add','delete','undo','redo','validate','diff'])
assert.equal(m.editability,'editable')
for(const s of ['conflict','submitted','discarded'])assert.equal(shellModel({draftState:s}).toolbar.length,0)
m=shellModel({tab:'bogus',draftState:'weird',rightKind:'x'})
assert.deepEqual([m.tab,m.version,m.draft,m.editability,m.rightKind,m.toolbar],['source','unknown','unknown','unknown','unknown',[]])

const edit={readOnly:false}
const good={sourceMap:{resolved:true,byteSpan:{start:3,end:9}}}
assert.equal(elementEditability(good,edit).editable,true)
assert.equal(elementEditability(good,{readOnly:true}).reason,'read_only')
assert.equal(elementEditability(good,undefined).reason,'read_only')
assert.equal(elementEditability({sourceMap:{resolved:false,byteSpan:{start:3,end:9}}},edit).reason,'source_map_unresolved')
assert.equal(elementEditability({},edit).reason,'source_map_unresolved')
for(const span of [null,{start:3,end:3},{start:5,end:2},{start:-1,end:2},{start:1.5,end:4},{start:'1',end:4}])
  assert.equal(elementEditability({sourceMap:{resolved:true,byteSpan:span}},edit).reason,'no_byte_span')

assert.equal(acceptSelection('chapter','navigator','C1').accepted,true)
assert.equal(acceptSelection('chapter','gutter','C1').reason,'wrong_source')
assert.equal(acceptSelection('table_cell','gutter','T1:r1c2').accepted,true)
assert.equal(acceptSelection('table_cell','navigator','T1').reason,'wrong_source')
assert.equal(acceptSelection('table_cell','gutter','').reason,'missing_id')
assert.equal(acceptSelection('para','gutter','P').reason,'unknown_kind')

class El{constructor(t){this.tag=t;this.children=[];this.dataset={};this.attrs={};this.textContent=''}
  append(...c){this.children.push(...c)} replaceChildren(...c){this.children=c} setAttribute(k,v){this.attrs[k]=v}
  all(){return this.children.flatMap(c=>[c,...c.all()])}}
const doc={createElement:t=>new El(t)}
function render(input){const host=new El('div');renderSpecEditorShell(doc,host,input);return host.all()}
let nodes=render({tab:'structure',snapshotId:'S9',draftState:'read_only'})
assert.equal(nodes.filter(n=>n.attrs.role==='tab').length,3)
assert.equal(nodes.find(n=>n.attrs.role==='tab'&&n.dataset.tab==='structure').attrs['aria-selected'],'true')
assert.equal(nodes.find(n=>'version' in n.dataset).textContent,'版 S9')
assert.ok(!nodes.some(n=>'editToolbar' in n.dataset))
assert.ok(!nodes.some(n=>n.attrs.role==='complementary'||n.tag==='aside'))
nodes=render({draftState:'editing',snapshotId:'S9'})
assert.deepEqual(nodes.filter(n=>n.dataset.action).map(n=>n.dataset.action),['add','delete','undo','redo','validate','diff'])
console.log('spec_editor ok')
