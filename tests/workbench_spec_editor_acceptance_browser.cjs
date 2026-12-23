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
  const mountDiff=currentDigest=>{
    const editor=m.createSpecEditor({draftId:'d',artifactId:'a',baseSnapshotId:'S1',baseDigest:'old'});editor.startEdit()
    const host=new El('div')
    const els=[{id:'c1',kind:'table_cell',text:'旧文',sourceMap:{resolved:true,byteSpan:{start:0,end:3}}}]
    const v=m.mountSpecEditor(doc,host,{editor,elements:els,snapshotId:'S1',currentDigest,baseText:'旧版',currentText:'現行',
      impact:{requirements:['REQ-1'],anchors:['A-1'],patterns:['PAT-1']},
      newOp:()=>({id:'n1',kind:'replace_span',range:{start:0,end:3},replacement:'候補'})})
    v.select('table_cell','gutter','c1');v.action('add');v.action('diff')
    log.push({op:'diff',currentDigest})
    const nodes=host.all()
    const text=k=>nodes.find(x=>k in x.dataset)?.textContent
    return {kind:nodes.find(x=>x.dataset.pane==='right').dataset.kind,
      autoMerge:nodes.find(x=>x.dataset.pane==='right').dataset.autoMerge,
      old:text('old'),candidate:text('candidate'),requirements:text('requirements'),anchors:text('anchors'),patterns:text('patterns'),
      base:text('base'),theirs:text('theirs'),mine:text('mine'),ops:editor.draft.operations.length}
  }
  out.diffSame=mountDiff('old')
  out.diffChanged=mountDiff('new')
  out.noInspector=!ed.some(n=>n.attrs.role==='complementary'||n.tag==='aside')
  out.opLog=log.length
  console.log(JSON.stringify(out))
})().catch(e=>{console.error(e);process.exit(1)})
