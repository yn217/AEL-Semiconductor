import assert from 'node:assert/strict'
import test from 'node:test'
import {mountTraceGraphView} from '../viewer/features/trace-graph/trace-graph-view.mjs'

// Minimal DOM: enough to render the view and observe text, attributes and buttons.
class El{
  constructor(tag){this.tagName=tag;this.children=[];this.attrs={};this._text='';this.hidden=false;this.disabled=false
    this.value='';this.onclick=null;this.onchange=null}
  setAttribute(k,v){this.attrs[k]=String(v)}
  getAttribute(k){return k in this.attrs?this.attrs[k]:null}
  set textContent(v){this.children=[];this._text=String(v)}
  get textContent(){return this._text+this.children.map(c=>c.textContent).join('')}
  append(...n){this.children.push(...n)}
  replaceChildren(...n){this.children=n;this._text=''}
  *walk(){for(const c of this.children){yield c;yield* c.walk()}}
  matches(sel){
    const m=sel.match(/^([a-z0-9]*)(?:\[([a-z-]+)(?:="([^"]*)")?\])?$/)
    if(!m)throw Error('unsupported selector '+sel)
    const [,tag,attr,val]=m
    if(tag&&tag!==this.tagName)return false
    if(attr===undefined)return true
    return val===undefined?attr in this.attrs:this.attrs[attr]===val
  }
  all(sel){return [...this.walk()].filter(n=>n.matches(sel))}
  one(sel){const r=this.all(sel);assert.equal(r.length,1,sel+' x'+r.length);return r[0]}
  click(){if(!this.disabled&&this.onclick)return this.onclick()}
  choose(v){this.value=v;return this.onchange?.()}
}
const doc={createElement:t=>new El(t)}
const ref=id=>({id})
const node=(id,kind,quality)=>({entityRef:ref(id),kind,label:id,quality})
const edge=(traceId,a,b,extra={})=>({traceId,from:ref(a),to:ref(b),relation:'implemented_by',role:'main',
  reviewState:'candidate',...extra})
const flush=()=>new Promise(r=>setTimeout(r,0))

function setup({neighbors,current}={}){
  const calls={source:[],review:[],compare:[]}
  const sources={REQ:[{id:'a1',label:'spec L1'}],RTL1:[{id:'a2',label:'rtl L9'}]}
  const host={
    sourcesFor:r=>sources[r.id]||[],
    openSource:s=>calls.source.push(s.id),
    openReviewDrawer:e=>calls.review.push(e.traceId),
    compare:(a,b,e)=>calls.compare.push([a.id,b.id,e.traceId]),
    neighbors:neighbors||(async()=>({snapshotId:'S1',profileId:'P',
      nodes:[node('RTL1','rtl','exact'),node('V1','verification')],
      edges:[edge('t1','REQ','RTL1'),edge('t2','REQ','V1',{direct:false,reviewState:'approved'}),
        edge('t3','V1','REQ',{direct:true,reviewState:'approved'})]}))}
  const root=new El('section')
  const view=mountTraceGraphView({root,doc,snapshotId:'S1',profileId:'P',nodes:[node('REQ','requirement')],host,current})
  return {root,view,calls}
}
async function expanded(opts){
  const s=setup(opts)
  s.root.one('[data-node-id="REQ"]').click()
  await s.root.one('[data-graph-expand]').click()
  return s
}

test('node select shows related sources; missing sources are unknown (node)',async()=>{
  const {root,calls}=await expanded()
  root.one('[data-node-id="RTL1"]').click()
  assert.deepEqual(root.all('[data-graph-source]').map(b=>b.textContent),['rtl L9'])
  root.one('[data-node-id="V1"]').click()
  assert.equal(root.all('[data-graph-source]').length,0)
  assert.match(root.one('[data-graph-unknown]').textContent,/未判定/)
  assert.equal(root.one('[data-node-id="V1"]').getAttribute('aria-pressed'),'true')
  assert.deepEqual(calls.source,[])
})

test('expand adds neighbors once; unknown directness and quality are never shown as confirmed',async()=>{
  const {root}=await expanded()
  assert.deepEqual(root.all('[data-node-id]').map(b=>b.getAttribute('data-node-id')).sort(),['REQ','RTL1','V1'])
  const rows=Object.fromEntries(root.all('tr[data-trace-id]').map(r=>[r.getAttribute('data-trace-id'),r.textContent]))
  assert.match(rows.t1,/未判定$/);assert.doesNotMatch(rows.t1,/direct|indirect/)
  assert.match(rows.t2,/indirect$/);assert.match(rows.t3,/[^n]direct$|^t3.*\bdirect$/)
  assert.match(root.one('[data-node-id="V1"]').textContent,/品質未判定/)
  assert.doesNotMatch(root.one('[data-node-id="RTL1"]').textContent,/未判定/)
  root.one('[data-node-id="REQ"]').click()
  await root.one('[data-graph-expand]').click()
  assert.equal(root.all('tr[data-trace-id]').length,3)
  assert.match(root.one('[data-graph-notice]').textContent,/展開済み/)
})

test('edge select shows both ends and records the comparison',async()=>{
  const {root,calls,view}=await expanded()
  root.one('[data-edge-id="t1"]').click()
  const from=root.one('[data-graph-compare="from"]'),to=root.one('[data-graph-compare="to"]')
  assert.match(from.textContent,/REQ/);assert.match(from.textContent,/spec L1/)
  assert.match(to.textContent,/RTL1/);assert.match(to.textContent,/rtl L9/)
  assert.deepEqual(calls.compare,[['REQ','RTL1','t1']])
  assert.deepEqual(view.compared(),{from:ref('REQ'),to:ref('RTL1'),traceId:'t1'})
  assert.match(root.one('[data-graph-detail]').textContent,/未判定/)
})

test('edge navigates to both source texts and back to the graph (edge-to-source)',async()=>{
  const {root,calls}=await expanded()
  root.one('[data-edge-id="t1"]').click()
  root.one('[data-graph-compare="from"]').one('[data-graph-source]').click()
  assert.deepEqual(calls.source,['a1'])
  root.one('[data-graph-back]').click()
  assert.equal(root.one('[data-edge-id="t1"]').getAttribute('aria-pressed'),'true')
  root.one('[data-graph-compare="to"]').one('[data-graph-source]').click()
  assert.deepEqual(calls.source,['a1','a2'])
  root.one('[data-graph-back]').click()
  assert.equal(root.one('[data-edge-id="t1"]').getAttribute('aria-pressed'),'true')
})

test('edge-to-source is rejected when an end has no source: unknown shown, no navigation',async()=>{
  const {root,calls}=await expanded()
  root.one('[data-edge-id="t2"]').click()
  const to=root.one('[data-graph-compare="to"]'),from=root.one('[data-graph-compare="from"]')
  assert.equal(to.all('[data-graph-source]').length,0)
  assert.match(to.one('[data-graph-unknown]').textContent,/未判定/)
  assert.equal(from.all('[data-graph-source]').length,1)
  assert.deepEqual(calls.source,[])
})

test('filter and collapse keep the selection and say it is hidden',async()=>{
  const {root,view}=await expanded()
  root.one('[data-edge-id="t1"]').click()
  root.one('[data-graph-filter="review"]').choose('approved')
  assert.match(root.one('[data-graph-notice]').textContent,/非表示/)
  assert.deepEqual(view.graph.selection,{kind:'edge',id:'t1'})
  assert.equal(root.all('tr[data-trace-id]').length,2)
  root.one('[data-graph-filter="review"]').choose('')
  assert.doesNotMatch(root.one('[data-graph-notice]').textContent,/非表示/)
  assert.equal(root.all('tr[data-trace-id]').length,3)
  root.one('[data-node-id="RTL1"]').click()
  root.one('[data-graph-collapse]').click()
  assert.match(root.one('[data-graph-notice]').textContent,/非表示/)
  assert.deepEqual(view.graph.selection,{kind:'node',id:'RTL1'})
  assert.equal(root.all('[data-node-id="RTL1"]').length,0)
  root.one('[data-graph-restore="RTL1"]').click()
  assert.equal(root.one('[data-node-id="RTL1"]').getAttribute('data-node-id'),'RTL1')
  assert.doesNotMatch(root.one('[data-graph-notice]').textContent,/非表示/)
})

test('back restores expansion, selection, pan and zoom',async()=>{
  const {root,calls}=await expanded()
  root.one('[data-graph-view="zoom-in"]').click();root.one('[data-graph-view="pan-right"]').click()
  root.one('[data-node-id="RTL1"]').click()
  const before=['data-zoom','data-pan-x'].map(a=>root.one('[data-graph-canvas]').getAttribute(a))
  root.one('[data-graph-source]').click()
  assert.deepEqual(calls.source,['a2'])
  root.one('[data-graph-view="zoom-out"]').click();root.one('[data-graph-view="pan-left"]').click()
  root.one('[data-node-id="REQ"]').click()
  assert.notDeepEqual(['data-zoom','data-pan-x'].map(a=>root.one('[data-graph-canvas]').getAttribute(a)),before)
  root.one('[data-graph-back]').click()
  assert.deepEqual(['data-zoom','data-pan-x'].map(a=>root.one('[data-graph-canvas]').getAttribute(a)),before)
  assert.equal(root.one('[data-node-id="RTL1"]').getAttribute('aria-pressed'),'true')
  assert.equal(root.all('[data-node-id]').length,3)
  assert.equal(root.one('[data-graph-back]').disabled,true)
})

test('back is rejected when the snapshot differs, and nothing to restore is stated',async()=>{
  let now={snapshotId:'S1',profileId:'P'}
  const {root}=await expanded({current:()=>now})
  root.one('[data-graph-view="zoom-in"]').click()
  root.one('[data-node-id="RTL1"]').click()
  root.one('[data-graph-source]').click()
  root.one('[data-graph-view="zoom-out"]').click()
  const zoom=root.one('[data-graph-canvas]').getAttribute('data-zoom')
  now={snapshotId:'S2',profileId:'P'}
  root.one('[data-graph-back]').click()
  assert.match(root.one('[data-graph-notice]').textContent,/版またはprofile/)
  assert.equal(root.one('[data-graph-canvas]').getAttribute('data-zoom'),zoom)
  root.one('[data-graph-back]').click()
  assert.match(root.one('[data-graph-notice]').textContent,/戻る状態がありません/)
})

test('stale, failed and partial expansions are reported, not shown as complete',async()=>{
  let r=await expanded({neighbors:async()=>({snapshotId:'OLD',profileId:'P',nodes:[node('Z','rtl')],edges:[]})})
  assert.match(r.root.one('[data-graph-notice]').textContent,/版またはprofile/)
  assert.equal(r.root.all('[data-node-id="Z"]').length,0)
  r=await expanded({neighbors:async()=>{throw Error('x')}})
  assert.match(r.root.one('[data-graph-notice]').textContent,/取得できません/)
  r=await expanded({neighbors:async()=>({snapshotId:'S1',profileId:'P',nodes:[node('RTL1','rtl')],
    edges:[edge('t1','REQ','RTL1')],remaining:2})})
  assert.match(r.root.one('[data-graph-notice]').textContent,/部分表示 · 未取得 2/)
})

test('selecting an unknown node/edge is reported as unknown; approval is delegated only',async()=>{
  const {root,view,calls}=await expanded()
  view.selectNode('NOPE');assert.match(root.one('[data-graph-notice]').textContent,/未判定/)
  view.selectEdge('NOPE');assert.match(root.one('[data-graph-notice]').textContent,/未判定/)
  assert.equal(root.one('[data-graph-review]').disabled,true)
  root.one('[data-edge-id="t1"]').click()
  root.one('[data-graph-review]').click()
  assert.deepEqual(calls.review,['t1'])
  assert.equal(view.graph.edges.get('t1').reviewState,'candidate')
  assert.match(root.one('tr[data-trace-id="t1"]').textContent,/candidate/)
})

test('table rows expose a focusable button per edge',async()=>{
  const {root}=await expanded()
  const rows=root.all('tr[data-trace-id]')
  assert.equal(rows.length,3)
  for(const row of rows)assert.equal(row.all('button[data-edge-id]').length,1)
  // GRAPH-D06: native buttons can be reached by keyboard. A disabled
  // control must fail the same oracle as the working table.
  const keyboardOperable=()=>rows.every(row=>{
    const buttons=row.all('button[data-edge-id]')
    return buttons.length===1&&buttons[0].getAttribute('type')==='button'&&!buttons[0].disabled
  })
  assert.equal(keyboardOperable(),true)
  rows[0].one('button[data-edge-id]').disabled=true
  assert.equal(keyboardOperable(),false)
})

test('review styling never presents stale or proposed edges as approved',async()=>{
  const {root}=await expanded({neighbors:async()=>({snapshotId:'S1',profileId:'P',
    nodes:[node('RTL1','rtl')],edges:[edge('A','REQ','RTL1',{reviewState:'approved',resolutionState:'stale'}),
      edge('B','REQ','RTL1',{reviewState:'proposed'}),edge('C','REQ','RTL1',{reviewState:'approved'})]})})
  assert.equal(root.one('tr[data-trace-id="A"]').getAttribute('data-graph-review-class'),'stale')
  assert.equal(root.one('tr[data-trace-id="B"]').getAttribute('data-graph-review-class'),'candidate')
  assert.equal(root.one('tr[data-trace-id="C"]').getAttribute('data-graph-review-class'),'approved')
})
