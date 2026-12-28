import assert from 'node:assert/strict'
import {buildCoverageView,renderCodeCoverage,acceptCodeCoverageResponse} from '../viewer/features/coverage/code-coverage.mjs'

class El {
  constructor(tag){this.tag=tag;this.dataset={};this.children=[];this.textContent=''}
  append(...c){this.children.push(...c)}
  all(pred,out=[]){for(const c of this.children){if(pred(c))out.push(c);c.all(pred,out)}return out}
}
const doc={createElement:t=>new El(t)}
const sp=(s,e=s,a='rtl/f.sv')=>[{artifactRef:a,startLine:s,endLine:e}]
const R=(id,metricKind,s,extra={})=>({id,metricKind,instanceRef:'top.u',artifactRef:'rtl/f.sv',sourceSpans:sp(s),...extra})
const report={runId:'r1',snapshot:'S',profile:'P',regions:[
  R('l1','line',1),R('b1','branch',3,{branchOutcome:'true'}),R('b2','branch',3,{branchOutcome:'false'}),
  R('t1','toggle',4,{toggleDirection:'0->1'}),R('f1','fsm',5,{fsmStateOrTransition:'IDLE->RUN'}),R('bad','line',99),
  R('b3','branch',6)],
 exclusions:[{id:'EX-1',approval:'approved',snapshotId:'S',profileId:'P',anchor:{artifactRef:'rtl/f.sv',startLine:4,endLine:4}}],
 measurements:[{regionRef:'l1',status:'measured',hitCount:3},{regionRef:'b1',status:'measured',hitCount:1},
  {regionRef:'b2',status:'measured',hitCount:0},{regionRef:'t1',status:'excluded',exclusionRef:'EX-1'},
  {regionRef:'f1',status:'unmeasured'},{regionRef:'bad',status:'measured',hitCount:5},{regionRef:'b3',status:'measured',hitCount:1}]}
const ctx={snapshot:'S',profile:'P',lineCounts:{'rtl/f.sv':10},waiverIds:['EX-1']}
const q=(host,f)=>host.all(f)
const render=(rep=report,c=ctx,opts={})=>renderCodeCoverage(doc,buildCoverageView(rep,c),opts)

// breakdown is shown on the screen: branch true/false, toggle direction, FSM transition; missing detail is 未判定
{
  const root=render()
  const line=(m,d)=>q(root,e=>e.dataset.breakdownMetric===m&&e.dataset.breakdownDetail===d)[0]?.textContent
  assert.match(line('branch','true'),/^branch true: hit 1 \/ hit 0 0 /)
  assert.match(line('branch','false'),/^branch false: hit 0 \/ hit 0 1 /)
  assert.match(line('toggle','0->1'),/除外 1/)
  assert.match(line('fsm','IDLE->RUN'),/未計測 1/)
  assert.match(line('branch','unknown'),/^branch 未判定:/)
}

// invalid span: no jump button, a visible blocked marker, and no gutter entry
{
  const jumps=[],root=render(report,ctx,{onJump:j=>jumps.push(j)})
  const bad=q(root,e=>e.dataset.regionId==='bad')[0]
  assert.equal(q(bad,e=>e.dataset.jump==='source').length,0)
  assert.equal(q(bad,e=>e.dataset.jumpBlocked==='true').length,1)
  const good=q(root,e=>e.dataset.regionId==='l1')[0]
  q(good,e=>e.dataset.jump==='source')[0].onclick()
  assert.deepEqual(jumps,[{artifactRef:'rtl/f.sv',line:1}])
  assert.equal(q(root,e=>e.dataset.line==='99').length,0)
  assert.equal(q(root,e=>e.dataset.gutterArtifact!==undefined).length,1)
}

// hierarchy row jumps to each unique valid source line under it; invalid spans are not offered
{
  const jumps=[],root=render(report,ctx,{onJump:j=>jumps.push(j)})
  const rowJumps=q(root,e=>e.dataset.rowJump==='top')[0]
  const buttons=q(rowJumps,e=>e.dataset.jump==='source')
  assert.deepEqual(buttons.map(b=>b.textContent),['rtl/f.sv L1','rtl/f.sv L3','rtl/f.sv L4','rtl/f.sv L5','rtl/f.sv L6'])
  buttons[1].onclick()
  assert.deepEqual(jumps,[{artifactRef:'rtl/f.sv',line:3}])
  assert.equal(q(root,e=>e.dataset.rowJump==='top.u')[0].children.length,buttons.length)
}

// gutter rows show per-metric state with text (not colour only); a hit-0 branch outcome is a miss
{
  const root=render()
  const row=q(root,e=>e.dataset.line==='3')[0]
  const mark=q(row,e=>e.dataset.metric==='branch')[0]
  assert.equal(mark.dataset.gutterState,'miss');assert.match(mark.textContent,/✗ hit 0/)
  assert.equal(q(q(root,e=>e.dataset.line==='1')[0],e=>e.dataset.gutterState==='hit').length,1)
}

// table: percent is unknown, not a number, while a region is unmeasured/unknown
{
  const root=render()
  const cell=m=>q(q(root,e=>e.dataset.instance==='top.u')[0],e=>e.dataset.metric===m)[0]
  assert.equal(cell('line').dataset.percent,'unknown');assert.match(cell('line').textContent,/^不明/)
  assert.equal(cell('fsm').dataset.percent,'unknown')
  assert.equal(q(root,e=>e.dataset.instance==='top').length,1)
}

// exclusion reason links to chapter 65 through the callback
{
  const refs=[],root=render(report,ctx,{onExclusion:r=>refs.push(r)})
  const b=q(root,e=>e.dataset.exclusionRef==='EX-1')[0]
  assert.match(b.textContent,/65章/);b.onclick()
  assert.deepEqual(refs,['EX-1'])
}

// other snapshot/profile: nothing is displayed as a value, rejection is explicit
for(const bad of [{...ctx,profile:'Q'},{...ctx,snapshot:'T'}]){
  const root=render(report,bad)
  assert.equal(q(root,e=>e.dataset.ccRejected==='snapshot-or-profile-mismatch').length,1)
  assert.equal(q(root,e=>e.dataset.regionId!==undefined).length,0)
  assert.equal(q(root,e=>e.dataset.gutterArtifact!==undefined).length,0)
}

// response acceptance
const ok={state:'ready',snapshotId:'S',profileId:'P',status:'ok',lineCounts:{},report}
assert.equal(acceptCodeCoverageResponse(ok,'S').ok,true)
assert.equal(acceptCodeCoverageResponse(ok,'T').reason,'version-mismatch')
for(const x of [null,{},{...ok,state:'running'},{...ok,status:'weird'},{...ok,lineCounts:null}])
  assert.equal(acceptCodeCoverageResponse(x,'S').ok,false)
console.log('code coverage dom ok')
