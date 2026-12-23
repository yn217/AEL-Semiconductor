// docs/67 acceptance observations from DOM + selection ids + operation log (no images).
// Prints JSON; test_spec_editor_acceptance.py judges it. Runs against a fake DOM, not a real browser.
const path = require('path')
const { pathToFileURL } = require('url')
class El{constructor(t){this.tag=t;this.children=[];this.dataset={};this.attrs={};this.textContent=''}
  addEventListener(){} append(...c){this.children.push(...c)} replaceChildren(...c){this.children=c} setAttribute(k,v){this.attrs[k]=v}
  all(){return this.children.flatMap(c=>[c,...c.all()])}}
const doc={createElement:t=>new El(t)}
;(async()=>{
  const m = await import(pathToFileURL(path.join(__dirname,'..','viewer','features/spec-rtl/spec-editor.mjs')).href)
  const log=[]
  const render=input=>{log.push({op:'render',input});const h=new El('div');m.renderSpecEditorShell(doc,h,input);return h.all()}
  const out={}
  const ro=render({draftState:'read_only',snapshotId:'S1'})
  const ed=render({draftState:'editing',snapshotId:'S1'})
  const good={sourceMap:{resolved:true,byteSpan:{start:3,end:9}}}
  const sel=[m.acceptSelection('chapter','navigator','CH-A'),m.acceptSelection('table_cell','navigator','T1:r1c1')]
  log.push({op:'select',result:sel})
  out.edD01={
    readOnlyToolbar:ro.filter(n=>n.dataset.action).map(n=>n.dataset.action),
    editingToolbar:ed.filter(n=>n.dataset.action).map(n=>n.dataset.action),
    readOnlyElement:m.elementEditability(good,{readOnly:true}),
    editableElement:m.elementEditability(good,{readOnly:false}),
    unresolvedElement:m.elementEditability({sourceMap:{resolved:false,byteSpan:{start:3,end:9}}},{readOnly:false})
  }
  out.guiSelection={chapter:sel[0],cellFromWrongSource:sel[1]}
  out.version=[render({snapshotId:'S1'}),render({snapshotId:'S2'})].map(n=>n.find(x=>'version' in x.dataset).textContent)
  out.noInspector=!ed.some(n=>n.attrs.role==='complementary'||n.tag==='aside')
  out.opLog=log.length
  console.log(JSON.stringify(out))
})().catch(e=>{console.error(e);process.exit(1)})
