import assert from 'node:assert/strict'
import {renderToolbar,renderLocationBar,renderGutterCell,renderSymbolPopup,acceptViewerResponse,viewerFiles,wordAt,renderDecoratedLine,currentDecorations}
  from '../viewer/features/spec-rtl/code-viewer.mjs'
import {codeToolbarModel,sourceLocationBarModel,traceGutterModel,symbolPopupModel} from '../viewer/features/spec-rtl/rtl-viewer.mjs'

class El {
  constructor(tag){this.tag=tag;this.dataset={};this.children=[];this.textContent='';this.hidden=false;this.title=''}
  append(...c){this.children.push(...c)}
  replaceChildren(...c){this.children=c;this.textContent=''}
  all(pred,out=[]){for(const c of this.children){if(pred(c))out.push(c);c.all(pred,out)}return out}
}
const doc={createElement:t=>new El(t)}
const field=(host,k)=>host.all(e=>e.dataset.field===k)[0]

// Toolbar: known values shown, unspecified ones are 未判定 and never confirmed.
const bar=new El('div')
renderToolbar(doc,bar,codeToolbarModel({kind:'SVA',file:'rtl/a.sv',version:'a'.repeat(64),profile:'P',state:'ready'}))
assert.equal(field(bar,'kind').textContent,'種別: SVA')
assert.equal(field(bar,'version').textContent,'版: '+'a'.repeat(12))
assert.equal(field(bar,'scope').textContent,'scope: 未判定');assert.equal(field(bar,'scope').dataset.known,'false')
assert.equal(field(bar,'level').textContent,'解析level: 未判定')
renderToolbar(doc,bar,codeToolbarModel({kind:'FOO',level:'L9'}))
assert.equal(field(bar,'kind').textContent,'種別: 未判定');assert.equal(field(bar,'level').textContent,'解析level: 未判定')
assert.equal(field(bar,'state').textContent,'状態: 未判定')
for(const k of ['RTL','UVM','SVA']){renderToolbar(doc,bar,codeToolbarModel({kind:k}));assert.equal(field(bar,'kind').textContent,'種別: '+k)}

// Location bar: unknown cursor and anchor index are not shown as numbers.
const loc=new El('div')
renderLocationBar(doc,loc,sourceLocationBarModel(null,[{id:'a'}],null))
assert.match(loc.children[0].textContent,/未判定:未判定 \/ -\/1/)
renderLocationBar(doc,loc,sourceLocationBarModel({line:3,column:5},[{id:'a'},{id:'b'}],'b'))
assert.equal(loc.children[0].textContent,'3:5 / 2/2');assert.equal(loc.dataset.anchorIndex,'2')

// Gutter: unknown anchors -> '?', never a count.
const cell=new El('span')
renderGutterCell(doc,cell,null);assert.equal(cell.dataset.state,'unknown');assert.equal(cell.textContent,'?')
renderGutterCell(doc,cell,traceGutterModel([{id:'a',startLine:1,state:'ready',role:'impl'}],1))
assert.equal(cell.textContent,'1');assert.equal(cell.dataset.state,'ready')
renderGutterCell(doc,cell,traceGutterModel([],1));assert.equal(cell.dataset.state,'none')

// Symbol popup: unresolved / ambiguous never show a target.
const pop=new El('div')
renderSymbolPopup(doc,pop,symbolPopupModel({name:'x',definitions:[],references:[]}))
assert.equal(pop.dataset.status,'unresolved');assert.match(pop.children[0].textContent,/未判定: x \(no-definition\)/)
renderSymbolPopup(doc,pop,symbolPopupModel({name:'x',definitions:[{qualifiedName:'a.x'},{qualifiedName:'b.x'}]}))
assert.equal(pop.dataset.status,'ambiguous');assert.equal(pop.all(e=>e.dataset.field==='definition').length,0)
renderSymbolPopup(doc,pop,symbolPopupModel({name:'x',definitions:[{qualifiedName:'a.x'}],references:[1,2]}))
assert.equal(field(pop,'definition').textContent,'定義: a.x');assert.equal(field(pop,'references').textContent,'参照: 2')
renderSymbolPopup(doc,pop,symbolPopupModel(null));assert.match(pop.children[0].textContent,/symbol-missing/)

// Response acceptance: other snapshot/artifact or non read-only payloads are discarded.
const ok={state:'ready',lines:[],window:{first:1,last:0},readOnly:true,snapshotId:'S',artifact:'A'}
assert.deepEqual(acceptViewerResponse(ok,'S','A'),{ok:true})
assert.equal(acceptViewerResponse({...ok,snapshotId:'X'},'S','A').reason,'version-mismatch')
assert.equal(acceptViewerResponse({...ok,artifact:'B'},'S','A').reason,'version-mismatch')
assert.equal(acceptViewerResponse({...ok,readOnly:false},'S','A').reason,'invalid')
assert.equal(acceptViewerResponse(null,'S','A').reason,'invalid')

// RTL/UVM/SVA share one list; other kinds and non-SV files are excluded.
assert.deepEqual(viewerFiles([{id:'1',path:'a.sv',artifactKind:'rtl'},{id:'2',path:'u.svh',artifactKind:'uvm'},{id:'3',path:'t.sv',artifactKind:'test'},
  {id:'4',path:'p.sv',artifactKind:'sva'},{id:'5',path:'s.md',artifactKind:'spec'},{id:'6',path:'x.txt',artifactKind:'rtl'}]).map(f=>f.kind),['RTL','UVM','UVM','SVA'])

// Decoration layers rendered into the DOM: primary wins, gutter counts, unknown is never a confirmed layer.
{
  const row=new El('div'),gut=new El('span'),code=new El('span')
  const ranges=[{id:'p',layer:'primary',span:{startLine:1,startColumn:1,endLine:1,endColumn:3}},
    {id:'s',layer:'secondary',span:{startLine:1,startColumn:2,endLine:1,endColumn:4}},
    {id:'f',layer:'search',span:{startLine:1,startColumn:2,endLine:1,endColumn:4}}]
  renderDecoratedLine(doc,row,code,'a😀bc',1,ranges,gut)
  const segs=code.children
  assert.equal(segs.map(s=>s.textContent).join(''),'a😀bc')
  assert.equal(segs[0].dataset.top,'primary')
  assert.equal(segs[1].dataset.layers,'primary secondary search');assert.equal(segs[1].dataset.top,'primary')
  assert.equal(segs[2].dataset.layers,'secondary search');assert.equal(segs[2].dataset.top,'unknown')
  assert.equal(segs[3].dataset.layers,undefined)
  assert.equal(row.dataset.decoPrimary,'true');assert.equal(row.dataset.decoCount,'3');assert.equal(gut.dataset.decoCount,'3')
  const bad=new El('div'),bc=new El('span')
  renderDecoratedLine(doc,bad,bc,'ab',1,[{id:'x',layer:'primary',span:{startLine:1,startColumn:2,endLine:1,endColumn:9}}])
  assert.equal(bad.dataset.decoDiagnostic,'x');assert.equal(bad.dataset.decoPrimary,'false');assert.equal(bc.children.every(s=>s.dataset.layers===undefined),true)
  // version / profile differences
  assert.deepEqual(currentDecorations({version:'v2',decorations:[{id:1,version:'v1'},{id:2,version:'v2'},{id:3}]}).map(r=>r.id),[2,3])
  assert.deepEqual(currentDecorations({version:'v2'}),[]);assert.deepEqual(currentDecorations(null),[])
  const p1=new El('div');renderToolbar(doc,p1,codeToolbarModel({version:'v1',profile:'A'}))
  renderToolbar(doc,p1,codeToolbarModel({version:'v2'}))
  assert.equal(field(p1,'profile').textContent,'profile: 未判定');assert.equal(field(p1,'profile').dataset.known,'false')
  assert.equal(field(p1,'version').title,'v2')
}

assert.equal(wordAt('assign y = a;',8),'y');assert.equal(wordAt('assign y = a;',9),null);assert.equal(wordAt('x',0),null)
console.log('ok')
