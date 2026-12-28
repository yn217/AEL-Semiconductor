import assert from 'node:assert/strict'
import * as s from '../viewer/components/selection-event.mjs'

const TK=['rtl','source','s1','p1'], PANES={L:{tabKey:['spec','source','s1','p1']},R:{tabKey:TK}}
const resp=(c,kinds,extra={})=>({token:c.selection.token,contextEpoch:c.epoch,snapshotId:'s1',profileId:'p1',
  links:kinds.map((kind,i)=>({paneId:'R',tabKey:TK,kind,target:'t'+i})),...extra})
const fresh=()=>{const c=s.createCoordinator('s1','p1');c.userSelect('req','L');return c}

// fake DOM
class El extends EventTarget{
  constructor(doc){super();this.ownerDocument=doc;this.children=[];this.dataset={};this.textContent=''}
  append(...n){this.children.push(...n)}
  replaceChildren(){this.children=[]}
}
const doc={createElement:()=>new El(doc)}

// late responses: only the newest token is adopted, selection is never overwritten
let c=s.createCoordinator('s1','p1'), rs=[]
for(let i=0;i<100;i++){c.userSelect('r'+i,'L');rs.push(resp(c,['direct']))}
const out=rs.reverse().map(r=>c.resolve(r,PANES).status)
assert.equal(out.filter(x=>x==='accepted').length,1);assert.equal(out[0],'accepted');assert.equal(c.selection.stableId,'r99')

// mismatches
c=fresh()
for(const [kw,why] of [[{token:0},'token'],[{contextEpoch:9},'contextEpoch'],[{snapshotId:'s0'},'snapshot/profile'],[{profileId:'p0'},'snapshot/profile']]){
  const r=c.resolve(resp(c,['direct'],kw),PANES);assert.equal(r.status,'discarded');assert.ok(r.reasons.includes(why))}
assert.equal(c.resolve(resp(c,['direct']),{R:{tabKey:['rtl','source','s0','p1']}}).outcomes.R,'tab-mismatch')

// no-jump outcomes and unknown
const outcome=(kinds,panes=PANES)=>{const k=fresh();return k.resolve(resp(k,kinds),panes)}
assert.equal(outcome(['candidate']).outcomes.R,'candidate-only');assert.equal(outcome(['indirect']).outcomes.R,'indirect-only')
assert.equal(outcome(['direct','direct']).outcomes.R,'ambiguous');assert.equal(outcome([]).outcomes.R,'missing')
assert.equal(outcome(['weird']).outcomes.R,'unknown')
assert.equal(outcome(['direct'],{R:{tabKey:TK,follow:false}}).outcomes.R,'follow-off')
assert.equal(outcome(['direct'],{R:{tabKey:TK,pinned:true}}).outcomes.R,'reveal')
{
  const k=fresh(), response=resp(k,['direct'])
  response.links[0].tabKey=['other','source','s1','p1']
  const result=k.resolve(response,{R:{tabKey:TK,pinned:true}})
  assert.equal(result.outcomes.R,'pinned');assert.equal(result.reveals.length,0)
  assert.equal(result.related.length,1)
  response.links[0].tabKey=['other','source','s0','p1']
  assert.equal(k.resolve(response,{R:{tabKey:TK,pinned:true}}).outcomes.R,'tab-mismatch')
}
for(const k of [['candidate'],['indirect'],['direct','direct'],[],['weird']])assert.equal(outcome(k).reveals.length,0)
assert.equal(outcome(['direct']).reveals.length,1)
assert.equal(outcome(['direct'],{R:{tabKey:TK,follow:false,pinned:true}}).outcomes.R,'follow-off')

// Search and reveal delivery are independently fenced against late responses,
// changed tabs, Follow changes and context changes.
{
  const coordinator=s.createCoordinator('s1','p1'), guard=s.createUserEventGuard()
  const first=coordinator.userSelect('a','L')
  let complete
  const pending=coordinator.search(first,()=>new Promise(resolve=>{complete=resolve}),()=>PANES)
  const second=coordinator.userSelect('b','L')
  complete([{paneId:'R',tabKey:TK,kind:'direct',target:'old'}])
  assert.equal((await pending).status,'discarded')
  const result=await coordinator.search(second,async()=>[{paneId:'R',tabKey:TK,kind:'direct',target:'new'}],()=>PANES)
  const request=result.reveals[0], applied=[]
  assert.equal(coordinator.deliver(request,{R:{tabKey:TK,follow:false}},guard,r=>applied.push(r)),false)
  assert.equal(coordinator.deliver(request,{R:{tabKey:['other','source','s1','p1']}},guard,r=>applied.push(r)),false)
  assert.equal(coordinator.deliver(request,PANES,guard,r=>applied.push(r)),true)
  assert.equal(applied[0].target,'new')
  coordinator.changeContext({snapshotId:'s2'})
  assert.equal(coordinator.deliver(request,PANES,guard,r=>applied.push(r)),false)
  assert.equal(coordinator.selection,null);assert.deepEqual(coordinator.related,[])
}

// related list UI: unknown shown as 未判定, never as a confirmed kind
const list=new El(doc), r1=outcome(['weird','candidate'])
s.renderRelated(list,r1.related,r1.outcomes)
assert.equal(list.children[0].dataset.kind,'unknown');assert.match(list.children[0].textContent,/^未判定/)
assert.match(list.children[1].textContent,/^候補/);assert.match(list.children.at(-1).textContent,/未判定/)

// DOM: scroll is not a selection; programmatic reveal does not refire; user click does
c=s.createCoordinator('s1','p1');const guard=s.createUserEventGuard(), pane=new El(doc)
s.bindPane(pane,{coordinator:c,guard,paneId:'R',stableIdOf:e=>e.detail})
pane.dispatchEvent(new Event('scroll'));assert.equal(c.selection,null)
guard.reveal(()=>pane.dispatchEvent(new CustomEvent('click',{detail:'x'})));assert.equal(c.selection,null)
pane.dispatchEvent(new CustomEvent('click',{detail:'x'}));assert.equal(c.selection.token,1)
pane.dispatchEvent(new Event('scroll'));assert.equal(c.selection.token,1)
console.log('selection-event: ok')
