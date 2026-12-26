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
    const els=[{id:'c1',kind:'table_cell',text:'旧文',sourceMap:{resolved:true,byteSpan:{start:0,end:3},anchorRef:'A1',digest:'a'.repeat(64)}}]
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
  const mk=()=>m.createSpecEditor({draftId:'draft:1',artifactId:'a',baseSnapshotId:'S1',baseDigest:'d'})
  const rep=(id,t)=>({id,kind:'replace_span',range:{start:0,end:3},replacement:t})
  const tryIt=f=>{try{f();return null}catch(e){return e.message}}
  const ro2=mk()
  out.edD01.readOnlyApplyError=tryIt(()=>ro2.apply(rep('o1','x')))
  out.edD01.readOnlyOps=ro2.draft.operations.length
  const ime=mk();ime.startEdit();ime.compositionStart()
  ime.apply(rep('i1','に'));ime.apply(rep('i2','にほ'));ime.apply(rep('i3','にほん'))
  out.edD03={undoDuring:ime.undo(),opsDuring:ime.draft.operations.length,
    validateDuring:await ime.validate(async()=>({ok:true})).then(()=>null,e=>e.message)}
  ime.compositionEnd()
  out.edD03.opsAfterEnd=ime.draft.operations.length
  out.edD03.replacement=ime.draft.operations[0]?.replacement
  out.edD03.undoAfter=ime.undo();out.edD03.opsAfterUndo=ime.draft.operations.length
  const plain=mk();plain.startEdit();plain.apply(rep('p1','に'))
  out.edD03.plainOverlapError=tryIt(()=>plain.apply(rep('p2','にほ')))
  const dirty=mk();dirty.startEdit();dirty.apply(rep('c1','候補'))
  out.edD05={cancel:dirty.close('cancel'),unspecified:dirty.close(),stateAfterCancel:dirty.state,
    opsAfterCancel:dirty.draft.operations.length,badChoice:tryIt(()=>dirty.close('x'))}
  out.edD05.discard=dirty.close('discard')
  const clean=mk();clean.startEdit()
  out.edD05.cleanClose=clean.close('cancel')
  const gate=m.createResponseGate('S1')
  const t1=gate.request();gate.setVersion('S2');const t2=gate.request()
  out.late={staleOld:gate.accept(t1),fresh:gate.accept(t2)}
  const g2=m.createResponseGate('S1');const a=g2.request();const b=g2.request()
  out.late.superseded=g2.accept(a);out.late.latest=g2.accept(b)
  const nav=m.createNavigator([{sourceId:'CH-A',artifactId:'RTL-1'}])
  nav.select('source','CH-A')
  out.nav={toArtifact:nav.jump(),toSource:nav.jump(),back:nav.back(),back2:nav.back(),forward:nav.forward(),
    noLink:(()=>{nav.select('source','CH-Z');return nav.jump()})(),emptyJump:m.createNavigator([]).jump()}
  out.noInspector=!ed.some(n=>n.attrs.role==='complementary'||n.tag==='aside')
  out.opLog=log.length
  console.log(JSON.stringify(out))
})().catch(e=>{console.error(e);process.exit(1)})
